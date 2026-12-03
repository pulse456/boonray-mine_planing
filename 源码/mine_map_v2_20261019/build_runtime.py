"""Generate an isolated compatibility runtime from frozen legacy sources.

Only the generated copy changes. AST patches make home depots and unload
destinations explicit while preserving the frozen MCF and clearing weights.
"""
from pathlib import Path
import ast,copy,hashlib,json,shutil,textwrap

W=Path(__file__).resolve().parent;REPO=W.parent;SRC=REPO/'real_mine_reconstruction/src';DST=W/'runtime/src'
if not SRC.exists():SRC=W/'inputs/legacy_src'
def parse(s):return ast.parse(textwrap.dedent(s))
def fn(s):return parse(s).body[0]
def replace_method(cls,name,text):
    cls.body=[fn(text) if isinstance(n,ast.FunctionDef) and n.name==name else n for n in cls.body]

LAYOUT='''
def animation_resource_layout():
    data=json.loads((Path(__file__).resolve().parents[2]/'model/mine.json').read_text(encoding='utf-8'))
    items=[]
    for f in data['facilities']:
        material='coal' if f['type'] in ['coal_shovel','coal_unload'] else 'spoil' if f['type'] in ['overburden_shovel','spoil_dump'] else None
        items.append({**f,'label':f['label'],'x':f['lonlat'][0],'y':f['lonlat'][1],'material':material})
    return {'parking':next(x for x in items if x['type']=='parking'),
            'parkings':[x for x in items if x['type']=='parking'],
            'coal_dump':next(x for x in items if x['type']=='coal_unload'),
            'spoil_dump':next(x for x in items if x['type']=='spoil_dump'),
            'dumps':[x for x in items if x['type'] in ['coal_unload','spoil_dump']],
            'shovels':[x for x in items if x['type'] in ['coal_shovel','overburden_shovel']],
            'stations':[x for x in items if x['type']=='swap_station'],'all_facilities':items}
'''
SHOVELS='''
def make_shovels(self):
    n=int(self.scenario.get('shovel_count',10));nc=max(1,round(n*.4));ns=n-nc
    selected=[x for x in RESOURCE_LAYOUT['shovels'] if x['material']=='coal'][:nc]+[x for x in RESOURCE_LAYOUT['shovels'] if x['material']=='spoil'][:ns]
    allids=[x['id'] for x in RESOURCE_LAYOUT['shovels']];out=[]
    for f in selected:
        idx=allids.index(f['id']);factor=[.82,.88,.95,1,1.05,1.10,1.16,1.22,1.30,1.38][idx]
        load=4.2+(idx%4)*.35+(.25 if f['material']=='spoil' else 0)
        out.append(Shovel(f['id'],f['material'],load*float(self.scenario['loading_time_factor']),factor,.92+factor*.12))
    return out
'''
STATIONS='''
def make_stations(self):
    return [Station(f['id'],.85+i*.09,full_battery_ready=[0.]*int(self.scenario['battery_packs_per_station'])) for i,f in enumerate(RESOURCE_LAYOUT['stations'][:int(self.scenario.get('station_count',5))])]
'''
ESTIMATE='''
def estimate_cycle(self,from_id,truck_type,soc,shovel,now,safety_soc=15.,soc_delta_scale=1.,home_parking_id=None,dump_id_override=None):
    home_parking_id=home_parking_id or RESOURCE_LAYOUT['parking']['id']
    empty=self.apply_road_congestion(self.route(from_id,shovel.shovel_id,truck_type,'empty'),now)
    arrival_load=now+empty.travel_time_min
    duration=shovel.loading_min*(1+max(0.,float(self.scenario.get('loading_time_variation_pct',0.))))
    start_load=self.resource_service_start(shovel.shovel_id,max(arrival_load,shovel.available_at),duration)
    finish_load=start_load+duration
    options=[]
    for d in self.dump_servers[shovel.material]:
        if dump_id_override is not None and d.resource_id!=dump_id_override:continue
        route=self.apply_road_congestion(self.route(shovel.shovel_id,d.resource_id,truck_type,'loaded'),finish_load)
        arrival=finish_load+route.travel_time_min
        start_dump=self.resource_service_start(d.resource_id,max(arrival,d.available_at),self.unload_time(shovel.material))
        options.append((start_dump+self.unload_time(shovel.material),d.resource_id,route,arrival,start_dump))
    for finish,dump_id,loaded,arrival_dump,start_dump in sorted(options,key=lambda v:(v[0],v[1])):
        soc_need=(empty.soc_delta_pct+loaded.soc_delta_pct)*soc_delta_scale
        if soc-soc_need<safety_soc:continue
        if self.hard_constraints_enabled:
            if self.return_required and self.shift_min-finish<=float(self.scenario.get('endgame_direct_return_horizon_min',90.)):
                plan=self.direct_return_feasible(dump_id,truck_type,soc-soc_need,finish,safety_soc,soc_delta_scale,home_parking_id=home_parking_id)
            else:plan=self.return_plan(dump_id,truck_type,soc-soc_need,finish,safety_soc,soc_delta_scale,home_parking_id=home_parking_id)
            if plan is None:continue
        else:plan={'finish':finish}
        return {'cycle_time':finish-now,'finish':finish,'load_wait':start_load-arrival_load,'dump_wait':start_dump-arrival_dump,'soc_need':soc_need,'remaining_soc':soc-soc_need,'dump_id':dump_id,'return_finish':plan['finish']}
    return None
'''
LOADED='''
def loaded_route_to_dump(self,truck,shovel):
    routes=[self.route(shovel.shovel_id,d.resource_id,truck.truck_type,'loaded') for d in self.dump_servers[shovel.material]]
    r=min(routes,key=lambda r:(r.travel_time_min,r.to_id));return r.travel_time_min,r.soc_delta_pct
'''
CACHED_ESTIMATE='''
def estimate_cycle(self,from_id,truck_type,soc,shovel,now,safety_soc=15.,soc_delta_scale=1.,home_parking_id=None,dump_id_override=None):
    token=(now,len(self.reservations),self.shift_min)
    if getattr(self,'_estimate_cache_token',None)!=token:
        self._estimate_cache_token=token
        self._estimate_cache={}
    key=(from_id,truck_type,soc,shovel.shovel_id,safety_soc,soc_delta_scale,home_parking_id,dump_id_override)
    if key not in self._estimate_cache:
        self._estimate_cache[key]=self._estimate_cycle_uncached(from_id,truck_type,soc,shovel,now,safety_soc,soc_delta_scale,home_parking_id,dump_id_override)
    return self._estimate_cache[key]
'''

class Homes(ast.NodeTransformer):
    def __init__(self):self.function='';self.params=set()
    def visit_FunctionDef(self,n):
        old=self.function,self.params;self.function=n.name;self.params={x.arg for x in n.args.args}
        if n.name in ['direct_return_feasible','return_plan']:
            n.args.args.append(ast.arg(arg='home_parking_id'));n.args.defaults.append(ast.Constant(value=None));self.params.add('home_parking_id')
            n.body.insert(0,parse("home_parking_id=home_parking_id or RESOURCE_LAYOUT['parking']['id']").body[0])
        self.generic_visit(n);self.function,self.params=old;return n
    def visit_Constant(self,n):
        if n.value=='PARK':
            if self.function in ['direct_return_feasible','return_plan']:return ast.Name(id='home_parking_id',ctx=ast.Load())
            if self.function in ['schedule_return','swap_action_feasible','finish']:return ast.Attribute(value=ast.Name(id='truck',ctx=ast.Load()),attr='home_parking_id',ctx=ast.Load())
        return n
    def visit_Call(self,n):
        self.generic_visit(n)
        if isinstance(n.func,ast.Attribute) and n.func.attr in ['estimate_cycle','direct_return_feasible','return_plan'] and not any(k.arg=='home_parking_id' for k in n.keywords):
            owner=n.args[0].value if n.args and isinstance(n.args[0],ast.Attribute) and n.args[0].attr=='loc_id' else None
            if owner is not None:val=ast.Attribute(value=copy.deepcopy(owner),attr='home_parking_id',ctx=ast.Load())
            elif 'home_parking_id' in self.params:val=ast.Name(id='home_parking_id',ctx=ast.Load())
            elif 'truck' in self.params:val=ast.Attribute(value=ast.Name(id='truck',ctx=ast.Load()),attr='home_parking_id',ctx=ast.Load())
            else:val=None
            if val is not None:n.keywords.append(ast.keyword(arg='home_parking_id',value=val))
        if self.function=='execute_assignment' and isinstance(n.func,ast.Attribute) and n.func.attr=='estimate_cycle':
            n.keywords.append(ast.keyword(arg='dump_id_override',value=parse("assignment.get('dump_id')").body[0].value))
        return n

def main():
    DST.mkdir(parents=True,exist_ok=True);(W/'runtime/configs').mkdir(exist_ok=True)
    for name in ['__init__.py','dispatch_contract.py','event_pool.py','stream_json.py','solver_provenance.py']:
        shutil.copy2(SRC/name,DST/name)
    shutil.copy2(W/'network.py',DST/'real_route_network.py')
    for name in ['layer11_refined_loading_objective.json','layer12_learned_active.json']:
        source=REPO/'real_mine_reconstruction/configs'/name
        shutil.copy2(source if source.exists() else W/'inputs/legacy_configs'/name,W/'runtime/configs'/name)
    text=(SRC/'simulator.py').read_text(encoding='utf-8-sig');tree=ast.parse(text)
    for i,n in enumerate(tree.body):
        if isinstance(n,ast.FunctionDef) and n.name=='animation_resource_layout':tree.body[i]=fn(LAYOUT)
        if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='RESOURCE_BY_ID' for t in n.targets):
            tree.body[i]=parse("RESOURCE_BY_ID={f['id']:f for f in RESOURCE_LAYOUT['all_facilities']}").body[0]
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='SmallScaleSimulator')
    for name,code in [('make_shovels',SHOVELS),('make_stations',STATIONS),('estimate_cycle',CACHED_ESTIMATE),('loaded_route_to_dump',LOADED)]:replace_method(cls,name,code)
    cls.body.append(fn(ESTIMATE.replace('def estimate_cycle','def _estimate_cycle_uncached')))
    truck_cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Truck');truck_cls.body.append(parse("home_parking_id: str = ''").body[0])
    dump_cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='DumpServer');dump_cls.body.append(parse("resource_id: str = ''").body[0])
    make=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='make_trucks')
    homecode=parse('''
    for idx,truck in enumerate(trucks.values()):
        truck.home_station=idx%int(self.scenario.get('station_count',5))
        truck.home_parking_id=RESOURCE_LAYOUT['parkings'][idx%len(RESOURCE_LAYOUT['parkings'])]['id']
        truck.loc_id=truck.home_parking_id
    ''').body
    make.body[-1:-1]=homecode
    init=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='__init__')
    for i,n in enumerate(init.body):
        if isinstance(n,ast.Assign) and any(isinstance(t,ast.Attribute) and t.attr=='dump_servers' for t in n.targets):
            init.body[i]=parse("self.dump_servers={material:[DumpServer(material,resource_id=f['id']) for f in RESOURCE_LAYOUT['dumps'] if f['material']==material] for material in ['coal','spoil']}").body[0]
    prod=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='schedule_production')
    src=ast.unparse(prod)
    src=src.replace('loaded_route_override: Route | None=None','loaded_route_override: Route | None=None, dump_id_override=None')
    src=src.replace("dump_id = 'COAL_DUMP' if shovel.material == 'coal' else 'SPOIL_DUMP'", "candidate = self.estimate_cycle(truck.loc_id,truck.truck_type,truck.soc,shovel,now,safety_soc=float(self.scenario.get('transport_reserve_soc_pct',21.5808)),home_parking_id=truck.home_parking_id,dump_id_override=dump_id_override)\n    if candidate is None:\n        self.schedule_safe_exit(truck,now)\n        return\n    dump_id = candidate['dump_id']")
    src=src.replace('dump = self.dump_servers[shovel.material][0]',"dump = next(d for d in self.dump_servers[shovel.material] if d.resource_id==dump_id)")
    src=src.replace('start_dump = arrival_dump',"start_dump = self.resource_service_start(dump_id,max(arrival_dump,dump.available_at),self.unload_time(shovel.material),record=True,entity_id=truck.truck_id)")
    src=src.replace('dump.jobs += 1',"dump.jobs += 1\n    self.add_reservation(dump_id,truck.truck_id,start_dump,finish,'unloading')")
    replace_method(cls,'schedule_production',src)
    tree=Homes().visit(tree);ast.fix_missing_locations(tree)
    (DST/'simulator.py').write_text(ast.unparse(tree)+'\n',encoding='utf-8')
    ctree=Homes().visit(ast.parse((SRC/'centralized_dispatcher.py').read_text(encoding='utf-8-sig')))
    ccls=next(n for n in ctree.body if isinstance(n,ast.ClassDef) and n.name=='CentralizedMinCostFlowDispatcher')
    for n in ccls.body:
        if isinstance(n,ast.FunctionDef) and n.name=='transport_bid':
            d=next(x.value for x in reversed(n.body) if isinstance(x,ast.Return));d.keys.append(ast.Constant(value='dump_id'));d.values.append(parse("estimate['dump_id']").body[0].value)
        if isinstance(n,ast.FunctionDef) and n.name=='execute_assignment':
            for c in ast.walk(n):
                if isinstance(c,ast.Call) and isinstance(c.func,ast.Attribute) and c.func.attr=='schedule_production':c.keywords.append(ast.keyword(arg='dump_id_override',value=parse("assignment.get('dump_id')").body[0].value))
    ast.fix_missing_locations(ctree);(DST/'centralized_dispatcher.py').write_text(ast.unparse(ctree)+'\n',encoding='utf-8')
    audit=(SRC/'independent_audit.py').read_text(encoding='utf-8-sig')
    audit=audit.replace('!= "PARK"','!= str(initial["home_parking_id"])')
    audit=audit.replace('expected_state = "loading" if item["kind"] == "loading" else "swapping"','expected_state = {"loading":"loading","unloading":"dumping","battery_swap":"swapping"}[item["kind"]]')
    # Replay explicitly rejects negative safety margins; the old auditor only exposed them.
    point='    for key, value in list(margins.items()):'
    check='''    for key in ['minimum_soc_pct','minimum_transport_reserve_margin_pct','minimum_swap_arrival_margin_pct','minimum_return_margin_pct']:
        if margins[key] < -tolerance:
            violations.append({'kind':'soc_safety_margin_shortfall','margin':key,'value':margins[key]})
    for event in log['production_events']:
        facility=route_network.facilities.get(event['dump_id'])
        valid_type='coal_unload' if event['material']=='coal' else 'spoil_dump'
        if facility is None or facility['type']!=valid_type:
            violations.append({'kind':'material_destination_mismatch','truck_id':event['truck_id']})
'''
    audit=audit.replace(point,check+point)
    (DST/'independent_audit.py').write_text(audit,encoding='utf-8')
    for p in DST.glob('*.py'):compile(p.read_text(encoding='utf-8-sig'),str(p),'exec')
    # Reuse the operating facade and accounting, changing only the isolated model binding.
    esource=REPO/'operations_rebuild_20261014/operations_engine.py'
    e=(esource if esource.exists() else W/'inputs/legacy_app/operations_engine.py').read_text(encoding='utf-8-sig')
    e=e.replace("REPO/'real_mine_reconstruction'","W/'runtime'")
    e=e.replace('from src.energy_model import real_lookup_table','')
    e=e.replace("W/'results/query_table_30.json'","W/'model/query_joint_shrinkage_100.json'")
    e=e.replace("os.environ['BOONRAY_ENERGY_MODEL_TABLE']=str(self.table);real_lookup_table.cache_clear()",'')
    e=e.replace('self.network=RealRouteNetwork(TASK)','self.network=RealRouteNetwork(TASK,table=self.table)')
    e=e.replace("self.summary=json.loads((TASK/'outputs/task_type_inference.json').read_text(encoding='utf8'))['task_type_summary']", "self.summary=json.loads((W/'inputs/task_type_summary.json').read_text(encoding='utf8'))")
    e=e.replace("'name':'operations-calibrated-v1','scenario_version':'operations-v1'", "'name':'expanded-mine-frozen-transfer','scenario_version':'expanded-mine-v2-20261019'")
    e=e.replace("'soc_pct':float(t.soc)} for tid,t in engine.trucks.items()}","'soc_pct':float(t.soc),'home_parking_id':t.home_parking_id} for tid,t in engine.trucks.items()}",1)
    # Version all geometry, service assumptions, frozen strategy and generated runtime.
    e=e.replace('self.table_hash=hashlib.sha256(self.table.read_bytes()).hexdigest()',"self.table_hash=hash_payload({'table':hashlib.sha256(self.table.read_bytes()).hexdigest(),'mine':hashlib.sha256((W/'model/mine.json').read_bytes()).hexdigest(),'defaults':hashlib.sha256((W/'model/scenario_defaults.json').read_bytes()).hexdigest(),'runtime':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((W/'runtime/src').glob('*.py'))},'fixed':self.fixed,'learned':self.learned})")
    et=ast.parse(e)
    ec=next(n for n in et.body if isinstance(n,ast.ClassDef) and n.name=='OperationsSimulator')
    ec.body=[n for n in ec.body if not(isinstance(n,ast.FunctionDef) and n.name in ['make_trucks','make_shovels','make_stations'])]
    et=Homes().visit(et);ast.fix_missing_locations(et)
    (W/'operations_engine.py').write_text(ast.unparse(et)+'\n',encoding='utf-8')
    summary_source=REPO/'real_mine_reconstruction/outputs/task_type_inference.json'
    summary=json.loads(summary_source.read_text(encoding='utf-8'))['task_type_summary'] if summary_source.exists() else json.loads((W/'inputs/task_type_summary.json').read_text(encoding='utf-8'))
    (W/'inputs/task_type_summary.json').write_text(json.dumps(summary),encoding='utf-8')
    print(json.dumps({'runtime':str(DST),'generated_files':len(list(DST.glob('*.py'))),'legacy_source_modified':False}))

if __name__=='__main__':main()

"""Validate the specification and fixtures. This does NOT run the proposed API."""
from pathlib import Path
import sys,json,csv,hashlib,math,copy,argparse
from datetime import datetime
try:
    from jsonschema import Draft202012Validator,FormatChecker
    from openapi_spec_validator import validate_spec
except ImportError:
    raise SystemExit('Install validation dependencies: python -m pip install -r requirements.txt')

ROOT=Path(__file__).resolve().parents[1]
SPEC=json.loads((ROOT/'schemas/contract.schema.json').read_text(encoding='utf8'))
DEFS=SPEC['$defs']
def fail(code,field,message):raise ValueError(f'{code} {field}: {message}')
def validate(schema,data):
    sc={'$schema':SPEC['$schema'],'$ref':'#/$defs/'+schema,'$defs':DEFS}
    errors=list(Draft202012Validator(sc,format_checker=FormatChecker()).iter_errors(data))
    if errors:
        er=errors[0];fail('SCHEMA_INVALID','/'+('/'.join(map(str,er.absolute_path))),er.message)
    def finite(v):
        if isinstance(v,float) and not math.isfinite(v):fail('NONFINITE_NUMBER','/',str(v))
        if isinstance(v,dict):
            for x in v.values():finite(x)
        if isinstance(v,list):
            for x in v:finite(x)
    finite(data);semantic(schema,data)
def instant(v):return datetime.fromisoformat(v.replace('Z','+00:00'))
def semantic(schema,x):
    if schema in ['Task','CleanTask','ObservationInterval','Telemetry']:
        if 'end_time' in x and instant(x['end_time'])<=instant(x['start_time']):fail('INVALID_TIME_RANGE','/end_time','end must follow start')
    if schema=='ObservationInterval':
        if x['stop_min']>x['duration_min']:fail('INVALID_STOP_TIME','/stop_min','exceeds interval duration')
        if abs(sum(z['distance_km'] for z in x['condition_distances'])-x['distance_km'])>1e-6:fail('DISTANCE_SUM_MISMATCH','/condition_distances','distance conservation')
    if schema=='CalibrationConfig':
        tr,va,te=[set(x[k]) for k in ['train_dates','validation_dates','test_dates']]
        if tr&va or va&te or tr&te:fail('DATA_SPLIT_OVERLAP','/train_dates','dates must be disjoint')
        if not max(tr)<min(va) or not max(va)<min(te):fail('DATA_SPLIT_ORDER','/','chronological split required')
        if x['speed_bounds_kmh'][0]>=x['speed_bounds_kmh'][1]:fail('INVALID_RANGE','/speed_bounds_kmh','lower must precede upper')
    if schema=='ProcessingConfig':
        if x['odometer_to_gps_ratio'][0]>=x['odometer_to_gps_ratio'][1]:fail('INVALID_RANGE','/odometer_to_gps_ratio','lower must precede upper')
    if schema in ['Dataset','MineSource','MineModel','DemandModel','Scenario','Policy','RunResult']:
        expected={'Dataset':'dataset','MineSource':'mine','MineModel':'mine','DemandModel':'demand_model','Scenario':'scenario','Policy':'policy','RunResult':'run'}[schema]
        if x['object_ref']['object_type']!=expected:fail('WRONG_OBJECT_TYPE','/object_ref',expected)
    if schema=='DemandModel':
        if x['scope']=='mine_specific' and x['applicable_mine_ref'] is None:fail('MINE_SCOPE_MISSING','/applicable_mine_ref','required for mine-specific coefficients')
        if x['scope']=='condition_only' and (x['applicable_mine_ref'] is not None or x['direction_basis']!='grade_only'):fail('TRANSFER_SCOPE_INVALID','/direction_basis','arbitrary mine directions cannot transfer')
        if x['validation_status']=='task_validated' and x['validation_report'] is None:fail('VALIDATION_EVIDENCE_MISSING','/validation_report','validation report required')
        for k,c in enumerate(x['coefficients']):
            if (x['direction_basis']=='grade_only') != (c['direction'] is None):fail('DIRECTION_SCOPE_MISMATCH',f'/coefficients/{k}/direction','scope mismatch')
        keys=[(c['vehicle_type_id'],c['payload_state'],c['grade_class'],c['direction']) for c in x['coefficients']]
        if len(keys)!=len(set(keys)):fail('DUPLICATE_CONDITION','/coefficients','condition identity must be unique')
    if schema=='Policy':
        expected={'basic':'explicit_basic_v1','fixed_mcf':'legacy_fixed_v1','ss_ambc':'legacy_ss_ambc_v1'}[x['kind']]
        if x['runtime_profile_id']!=expected:fail('POLICY_PROFILE_MISMATCH','/runtime_profile_id',expected)
        if not x['minimum_batch_size']<=x['target_batch_size']<=x['max_batch_size']:fail('INVALID_BATCH_RANGE','/target_batch_size','minimum <= target <= maximum')
        if (x['kind']=='ss_ambc')!=(x['learned_weights'] is not None):fail('POLICY_WEIGHTS_MISMATCH','/learned_weights','weights required only for SS-AMBC')
    if schema=='ReplayEvent':
        if x['end_min']<x['start_min']:fail('NEGATIVE_EVENT_DURATION','/end_min','timeline reversed')
        if len(x['slice_ids'])!=len(x['slice_directions']):fail('ROUTE_DIRECTION_COUNT','/slice_directions','one direction per slice')
    if schema=='Reservation' and x['end_min']<x['start_min']:fail('NEGATIVE_EVENT_DURATION','/end_min','reservation reversed')
    if schema=='PackEvent' and x['ready_again_at_min']<x['used_at_min']:fail('PACK_CLOCK_REVERSED','/ready_again_at_min','readiness precedes consumption')
    if schema=='AuditReport':
        if x['passed']!=(x['violation_count']==0) or x['violation_count']!=len(x['issues']):fail('AUDIT_INCONSISTENT','/passed','pass, count and issues differ')
    if schema=='Job':
        if x['state']=='succeeded' and (x['result'] is None or x['result_schema'] is None or x['error'] is not None or x['progress_fraction']!=1):fail('JOB_RESULT_MISSING','/result','successful job requires result and progress=1')
        if x['state']=='failed' and (x['error'] is None or x['result'] is not None):fail('JOB_ERROR_MISSING','/error','failure requires error, no result')
        if x['state'] in ['queued','running','cancelled'] and (x['result'] is not None or x['error'] is not None):fail('JOB_STATE_INVALID','/state','no terminal result in this state')
    if schema=='MineRevisionRequest':
        a=x['base_mine_ref'];z=x['replacement_source']['object_ref']
        if a['id']!=z['id'] or z['revision']!=a['revision']+1:fail('REVISION_CONFLICT','/replacement_source/object_ref','same mine and next revision required')
    if schema=='CostResult':
        vals=[c['amount'] for c in x['components']]
        if any(abs(c['quantity']*c['unit_price']-c['amount'])>1e-6 for c in x['components']):fail('COST_PRODUCT_MISMATCH','/components','price times quantity')
        if (not vals and x['total_accounted_cost'] is not None) or (vals and (x['total_accounted_cost'] is None or abs(sum(vals)-x['total_accounted_cost'])>1e-6)):fail('COST_SUM_MISMATCH','/total_accounted_cost','sum of included costs')
    if schema=='ComparisonResult':
        for row in x['rows']:
            if row['eligible'] and not(row['all_audits_passed'] and row['all_targets_met']):fail('UNSAFE_RECOMMENDATION','/rows','unsafe or insufficient target')
        a,z=x['recommended_scenario_ref'],x['recommended_policy_ref']
        if (a is None)!=(z is None):fail('INCOMPLETE_RECOMMENDATION','/recommended_scenario_ref','both references or neither')
        if a is not None and not any(r['scenario_ref']==a and r['policy_ref']==z and r['eligible'] and r['mean_accounted_cost'] is not None for r in x['rows']):fail('INVALID_RECOMMENDATION','/recommended_policy_ref','no eligible cost-comparable row')
    if schema=='ModelValidateRequest':
        a,z=x['model_ref'],x['output_model_ref']
        if a['id']!=z['id'] or z['revision']!=a['revision']+1:fail('REVISION_CONFLICT','/output_model_ref','validation creates next model version')

def load_csv(path,schema):
    props=DEFS[schema]['properties'];out=[]
    with path.open(encoding='utf-8-sig',newline='') as f:
        rows=csv.DictReader(f)
        if set(rows.fieldnames or [])!=set(props):fail('CSV_HEADER_MISMATCH',str(path),'exact canonical header expected')
        for row in rows:
            rec={}
            for key,value in row.items():
                v=props[key];v=next((z for z in v.get('anyOf',[]) if z.get('type')!='null'),v)
                if value=='':rec[key]=None
                elif '$ref' in v or v.get('type') in ['object','array','boolean']:rec[key]=json.loads(value)
                elif v.get('type')=='integer':rec[key]=int(value)
                elif v.get('type')=='number':rec[key]=float(value)
                else:rec[key]=value
            out.append(rec)
    return out
def records(path,fmt,schema):
    if fmt=='csv':return load_csv(path,schema)
    if fmt=='jsonl':return [json.loads(z) for z in path.read_text(encoding='utf8').splitlines() if z.strip()]
    return [json.loads(path.read_text(encoding='utf8'))]
def resolve_file(path):
    resolved=(ROOT/path).resolve()
    if ROOT.resolve() not in resolved.parents:fail('PATH_OUTSIDE_PACKAGE','/path',path)
    if not resolved.is_file():fail('FILE_NOT_FOUND','/path',path)
    return resolved
def check_files(data):
    if isinstance(data,dict):
        if {'path','format','record_schema','sha256'}<=data.keys():
            p=resolve_file(data['path'])
            if hashlib.sha256(p.read_bytes()).hexdigest()!=data['sha256']:fail('FILE_HASH_MISMATCH','/sha256',data['path'])
        for v in data.values():check_files(v)
    if isinstance(data,list):
        for v in data:check_files(v)
def unique(rows,key):
    values=[key(x) for x in rows]
    if len(values)!=len(set(values)):fail('DUPLICATE_RECORD','/',str(values))

def hav(a,b):
    lon,lat=math.radians(b[0]-a[0]),math.radians(b[1]-a[1]);m=math.radians((a[1]+b[1])/2)
    return 6371000*math.hypot(lon*math.cos(m),lat)
def graph_for(roads,facilities,max_access_m=25):
    rd={r['properties']['road_id']:r for r in roads['features']};unique(roads['features'],lambda r:r['properties']['road_id'])
    unique(facilities['features'],lambda r:r['properties']['facility_id']);anchors={k:[] for k in rd};nodepos={};graph={}
    for rid,r in rd.items():
        p=r['properties'];pts=r['geometry']['coordinates']
        if any(not(-180<=c[0]<=180 and -90<=c[1]<=90) for c in pts):fail('INVALID_WGS84','/geometry/coordinates',rid)
        if sum(hav(a,b) for a,b in zip(pts,pts[1:]))<=1e-6:fail('ZERO_LENGTH_ROAD','/geometry',rid)
        for nid,point in [(p['from_node_id'],pts[0]),(p['to_node_id'],pts[-1])]:
            if nid in nodepos and hav(nodepos[nid],point)>.2:fail('NODE_GEOMETRY_CONFLICT','/properties',nid)
            nodepos[nid]=point
        if set(p['successor_road_ids'])-rd.keys():fail('UNKNOWN_ROAD','/successor_road_ids',rid)
        anchors[rid]=[(0,p['from_node_id']),(1,p['to_node_id'])]
    for f in facilities['features']:
        p=f['properties'];rid=p['access_road_id'];fid=p['facility_id']
        if rid not in rd:fail('UNKNOWN_ACCESS_ROAD','/access_road_id',rid)
        pts=rd[rid]['geometry']['coordinates'];lengths=[hav(a,b) for a,b in zip(pts,pts[1:])];target=sum(lengths)*p['access_fraction'];cur=0
        for a,z,length in zip(pts,pts[1:],lengths):
            if cur+length>=target-1e-8:
                frac=(target-cur)/max(length,1e-9);point=[a[k]+frac*(z[k]-a[k]) for k in [0,1]];break
            cur+=length
        if hav(point,f['geometry']['coordinates'])>max_access_m:fail('FACILITY_TOO_FAR','/geometry',fid)
        anchors[rid].append((p['access_fraction'],fid));graph[fid]=set()
    for rid,items in anchors.items():
        p=rd[rid]['properties'];items=sorted(items);groups=[]
        for frac,node in items:
            if groups and abs(frac-groups[-1][0])<1e-12:groups[-1][1].append(node)
            else:groups.append((frac,[node]))
            graph.setdefault(node,set())
        for _,nodes in groups:
            for a in nodes:graph[a].update(z for z in nodes if z!=a)
        if p['closed']:continue
        for (_,aa),(_,zz) in zip(groups,groups[1:]):
            for a in aa:
                for z in zz:
                    if p['permitted_direction'] in ['bidirectional','ab']:graph[a].add(z)
                    if p['permitted_direction'] in ['bidirectional','ba']:graph[z].add(a)
    return graph
def reachable(graph,a,z):
    todo=[a];seen=set()
    while todo:
        q=todo.pop()
        if q==z:return True
        if q not in seen:seen.add(q);todo.extend(graph.get(q,set())-seen)
    return False
def validate_scene(scene,roads,facilities,model):
    validate('Scenario',scene);validate('DemandModel',model)
    graph=graph_for(roads,facilities);fs={f['properties']['facility_id']:f['properties'] for f in facilities['features']}
    vt={v['vehicle_type_id']:v for v in scene['vehicle_types']};unique(scene['fleet'],lambda r:r['vehicle_id'])
    if model['scope']=='mine_specific' and model['applicable_mine_ref']!=scene['mine_ref']:fail('MODEL_MINE_MISMATCH','/model_ref','mine-specific model cannot transfer silently')
    if scene['adaptation_status']=='local_validated' and model['validation_status']!='task_validated':fail('MODEL_UNVALIDATED','/adaptation_status','model has no validation evidence')
    for v in scene['fleet']:
        if v['vehicle_type_id'] not in vt:fail('UNKNOWN_VEHICLE_TYPE','/fleet',v['vehicle_type_id'])
        if v['initial_facility_id'] not in fs or v['home_station_id'] not in fs:fail('UNKNOWN_FACILITY','/fleet',v['vehicle_id'])
        if fs[v['home_station_id']]['facility_type']!='swap':fail('INVALID_HOME_STATION','/fleet',v['vehicle_id'])
    services={r['facility_id']:r for r in scene['services']};unique(scene['services'],lambda r:r['facility_id'])
    for rid,r in services.items():
        if rid not in fs:fail('UNKNOWN_FACILITY','/services',rid)
        if fs[rid]['facility_type']=='swap':
            if r['battery_pack_count'] is None or len(r['initial_pack_ready_min'])!=r['battery_pack_count']:fail('PACK_COUNT_MISMATCH','/services',rid)
            if r['pack_turnaround_from_service_start_min'] is None or r['pack_turnaround_from_service_start_min']<r['service_time_min']:fail('INVALID_PACK_TURNAROUND','/services',rid)
        elif r['battery_pack_count'] is not None or r['initial_pack_ready_min'] or r['pack_turnaround_from_service_start_min'] is not None:fail('PACK_FIELDS_NOT_APPLICABLE','/services',rid)
    parking=[k for k,v in fs.items() if v['facility_type']=='parking'];stations=[k for k,v in fs.items() if v['facility_type']=='swap']
    if not parking or not stations:fail('FACILITY_ROLE_MISSING','/','parking and swap required')
    for flow in scene['production_flows']:
        a,z=flow['loader_id'],flow['dump_id']
        if a not in fs or z not in fs or fs[a]['facility_type']!='loader' or fs[z]['facility_type']!='dump':fail('FLOW_ROLE_INVALID','/production_flows',flow['flow_id'])
        if not {a,z,*stations}<=services.keys():fail('SERVICE_CONFIG_MISSING','/services',flow['flow_id'])
        if not set(flow['allowed_vehicle_type_ids'])<=vt.keys():fail('UNKNOWN_VEHICLE_TYPE','/production_flows',flow['flow_id'])
        if not reachable(graph,a,z):fail('TRANSPORT_UNREACHABLE','/production_flows',flow['flow_id'])
        if not any(reachable(graph,z,ss) for ss in stations):fail('SWAP_UNREACHABLE','/production_flows',flow['flow_id'])
        if scene['safety']['require_shift_end_return'] and not any(reachable(graph,z,p) for p in parking):fail('RETURN_UNREACHABLE','/production_flows',flow['flow_id'])
    specified=sum(f['target_tons'] or 0 for f in scene['production_flows'])
    if scene['target_tons'] is not None and specified>scene['target_tons']:fail('TARGET_SCOPE_CONFLICT','/target_tons','overall target below specified flow targets')
    return graph
def check_ref_types(data):
    expected={'dataset_ref':'dataset','training_dataset_ref':'dataset','source_dataset_ref':'dataset','output_dataset_ref':'dataset',
              'mine_ref':'mine','applicable_mine_ref':'mine','base_mine_ref':'mine','model_ref':'demand_model','output_model_ref':'demand_model',
              'scenario_ref':'scenario','recommended_scenario_ref':'scenario','policy_ref':'policy','recommended_policy_ref':'policy','run_ref':'run','validated_model_ref':'demand_model'}
    if isinstance(data,dict):
        for k,v in data.items():
            if k in expected and v is not None and v['object_type']!=expected[k]:fail('WRONG_REFERENCE_TYPE','/'+k,expected[k])
            check_ref_types(v)
    if isinstance(data,list):
        for v in data:check_ref_types(v)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--write-report',action='store_true');args=ap.parse_args()
    Draft202012Validator.check_schema(SPEC)
    api=json.loads((ROOT/'api/openapi.json').read_text(encoding='utf8'));validate_spec(api)
    index=json.loads((ROOT/'examples/index.json').read_text(encoding='utf8'))['examples'];record_count=0;objects=[]
    for item in index:
        rows=records(resolve_file(item['path']),item['format'],item['schema'])
        for data in rows:validate(item['schema'],data);check_files(data);check_ref_types(data);objects.append(data);record_count+=1
    byref={}
    for data in objects:
        if 'object_ref' in data:byref[json.dumps(data['object_ref'],sort_keys=True)]=True
        if 'output_dataset_ref' in data:byref[json.dumps(data['output_dataset_ref'],sort_keys=True)]=True
    def linked(v):
        if isinstance(v,dict):
            if set(v)=={'object_type','id','revision'} and json.dumps(v,sort_keys=True) not in byref:fail('UNRESOLVED_OBJECT_REFERENCE','/',str(v))
            for z in v.values():linked(z)
        if isinstance(v,list):
            for z in v:linked(z)
    for item in index:
        # A failed proposed revision can reference a not-yet-published next version.
        if item['schema']!='MineRevisionRequest':
            for data in records(resolve_file(item['path']),item['format'],item['schema']):linked(data)
    workflows=[]
    for workflow in sorted((ROOT/'examples').glob('*/workflow.json')):
        flow=json.loads(workflow.read_text(encoding='utf8'))
        for step in flow['steps']:
            op=next(v for pp in api['paths'].values() for v in pp.values() if v.get('operationId')==step['operation_id'])
            if step['request_file']:
                req=json.loads(resolve_file(step['request_file']).read_text(encoding='utf8'))
                name=op['requestBody']['content']['application/json']['schema']['$ref'].rsplit('/',1)[1];validate(name,req)
            resp=json.loads(resolve_file(step['response_file']).read_text(encoding='utf8'))
            name=op['responses'][str(step['http_status'])]['content']['application/json']['schema']['$ref'].rsplit('/',1)[1];validate(name,resp)
        workflows.append(flow['workflow_id'])
    get=lambda p:json.loads((ROOT/p).read_text(encoding='utf8'))
    validate_scene(get('examples/shared/scenario.json'),get('examples/shared/roads.geojson'),get('examples/shared/facilities.geojson'),get('examples/shared/manual_model.json'))
    tasks=records(ROOT/'examples/history/tasks.jsonl','jsonl','Task');unique(tasks,lambda t:(t['vehicle_id'],t['task_id']))
    assert len(workflows)==4
    report={'schema_definitions':len(DEFS),'api_operations':sum(len(v) for v in api['paths'].values()),'example_files':len(index),
            'validated_records':record_count,'workflow_ids':workflows,'openapi_3_1_valid':True,'file_hashes_valid':True,'object_references_valid':True,
            'scope':'contract and synthetic example checks; no proposed server or scientific simulation executed'}
    if args.write_report:
        (ROOT/'verification').mkdir(exist_ok=True);(ROOT/'verification/contract_validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()

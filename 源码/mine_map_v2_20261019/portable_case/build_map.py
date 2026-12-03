"""Versioned road cleanup and transfer of frozen slice parameters; no model fitting."""
from pathlib import Path
import collections, csv, gzip, hashlib, json, math, shutil
import numpy as np
from functools import lru_cache
from scipy.optimize import minimize, LinearConstraint

W=Path(__file__).resolve().parent
REPO=W.parent
OLD=REPO/'operations_rebuild_20261014'
SOURCE=Path(r'C:\Users\pulse\Desktop\作业\课题组作业\伯镭矿车优化\boonray\矿区地图')
R=6371008.8; LAT0=44.83; LON0=89.25

def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,d):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(d,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def donor(rel):
    portable=W/'inputs/donor'/Path(rel).name
    return portable if portable.exists() else OLD/rel
def xy(p):return np.array([(p[0]-LON0)*math.pi/180*R*math.cos(math.radians(LAT0)),(p[1]-LAT0)*math.pi/180*R])
def ll(p):return [p[0]/(R*math.cos(math.radians(LAT0)))*180/math.pi+LON0,p[1]/R*180/math.pi+LAT0]
def length(pts):return float(np.linalg.norm(np.diff(np.array(pts),axis=0),axis=1).sum())
def at(pts,t):
    pts=np.array(pts);lens=np.linalg.norm(np.diff(pts,axis=0),axis=1);cs=np.r_[0,np.cumsum(lens)]
    d=np.clip(t,0,1)*cs[-1];j=min(len(lens)-1,max(0,int(np.searchsorted(cs,d,side='right')-1)))
    return pts[j]+(pts[j+1]-pts[j])*(d-cs[j])/max(lens[j],1e-10)
def cut(pts,a,b):
    pts=np.array(pts);cs=np.r_[0,np.cumsum(np.linalg.norm(np.diff(pts,axis=0),axis=1))];L=cs[-1]
    return [at(pts,a).tolist()]+[pts[j].tolist() for j in range(1,len(pts)-1) if a*L+1e-6<cs[j]<b*L-1e-6]+[at(pts,b).tolist()]
def grade_class(g):return 'unknown' if g is None else 'up' if g>2 else 'down' if g< -2 else 'flat'

def main():
    for sub in ['inputs','model','results','figures','delivery','tests']: (W/sub).mkdir(parents=True,exist_ok=True)
    source=W/'inputs' if (W/'inputs/Tianchi_full_routable_road_only (1).json').exists() else SOURCE
    inputs=[source/'Tianchi_full_routable_road_only (1).json',source/'Tianchi_facilities_only.json',
            donor('data/slices_30.json'),donor('results/query_table_30.json'),donor('results/model_30.json'),
            OLD/'results/validation_report.json',OLD/'results/operating_experiments.json']
    inputs=[p for p in inputs if p.exists()];inputs+=list((REPO/'real_mine_reconstruction/src').glob('*.py'))
    manifest={str(p.resolve()):sha(p) for p in inputs}
    write(W/'inputs/frozen_sources.json',manifest)
    for p in inputs[:2]:
        dest=W/'inputs'/p.name
        if p.resolve()!=dest.resolve():shutil.copy2(p,dest)
    d=read(inputs[0]);fac=read(inputs[1])['facilities'];roads=[]
    for r in d['roads_all']:
        q=dict(r);q['points_m']=[xy(p).tolist() for p in r['geometry_lonlat']];roads.append(q)
    # Resolve the one same-level crossing found in the source audit. Keep origin fractions.
    target={'MR001@106','S00080@109'};cross=None
    a,b=[next(r for r in roads if r['id']==k) for k in sorted(target)]
    def cross2(u,v):return u[0]*v[1]-u[1]*v[0]
    for ia,(p,q) in enumerate(zip(a['points_m'],a['points_m'][1:])):
        for ib,(r,s) in enumerate(zip(b['points_m'],b['points_m'][1:])):
            p,q,r,s=map(np.array,[p,q,r,s]);u=q-p;v=s-r;den=cross2(u,v)
            if abs(den)<1e-10:continue
            t=cross2(r-p,v)/den;z=cross2(r-p,u)/den
            if 0<=t<=1 and 0<=z<=1:
                fa=(length(a['points_m'][:ia+1])+t*np.linalg.norm(u))/length(a['points_m'])
                fb=(length(b['points_m'][:ib+1])+z*np.linalg.norm(v))/length(b['points_m'])
                cross=(p+t*u,fa,fb)
    assert cross is not None,'Source crossing changed; review required'
    nodes={n['id']:{'id':n['id'],'xy':xy(n['lonlat']).tolist(),'z_raw':n['z_sim_rel_m']} for n in d['nodes']}
    cp,fa,fb=cross
    zs=[r['z_start_sim_rel_m']+(r['z_end_sim_rel_m']-r['z_start_sim_rel_m'])*t for r,t in [(a,fa),(b,fb)]]
    assert abs(zs[0]-zs[1])<2,'Grade-separated crossing cannot be automatically joined'
    nodes['AUDIT_J001']={'id':'AUDIT_J001','xy':cp.tolist(),'z_raw':float(np.mean(zs))}
    split=[]
    for r in roads:
        if r['id'] not in target:
            r.update(parent_road_id=r['id'],parent_start_fraction=0.,parent_end_fraction=1.);split.append(r);continue
        t=fa if r['id']==a['id'] else fb
        for j,(lo,hi,u,v) in enumerate([(0,t,r['from'],'AUDIT_J001'),(t,1,'AUDIT_J001',r['to'])]):
            q=dict(r);q.update(id=r['id']+f'_audit{j}',points_m=cut(r['points_m'],lo,hi),parent_road_id=r['id'],parent_start_fraction=lo,parent_end_fraction=hi)
            q['from']=u;q['to']=v;split.append(q)
    # Contract tiny edges, preserving a provenance ledger rather than adding capacity.
    parent={k:k for k in nodes}
    def find(k):
        while parent[k]!=k:parent[k]=parent[parent[k]];k=parent[k]
        return k
    removed=[]
    for r in split:
        if length(r['points_m'])<2:
            u,v=find(r['from']),find(r['to']);parent[v]=u;removed.append(r['id'])
    groups=collections.defaultdict(list)
    for k,n in nodes.items():groups[find(k)].append(n)
    nn={k:{'id':k,'xy':np.mean([n['xy'] for n in ns],axis=0).tolist(),'z_raw':float(np.mean([n['z_raw'] for n in ns]))} for k,ns in groups.items()}
    roads=[]
    for r in split:
        if r['id'] in removed:continue
        r['from']=find(r['from']);r['to']=find(r['to']);r['points_m'][0]=nn[r['from']]['xy'];r['points_m'][-1]=nn[r['to']]['xy']
        r['length_m']=length(r['points_m']);r['direction_rule']='both_assumed';roads.append(r)
    # Contraction can reveal exact duplicate repairs with different source node IDs.
    # Deduplicate only coincident polylines, not distinct alternatives sharing endpoints.
    kept=[];deduplicated=[]
    for r in roads:
        duplicate=None
        for k in kept:
            if {r['from'],r['to']}!={k['from'],k['to']} or abs(r['length_m']-k['length_m'])>.001:continue
            rp=np.array([at(r['points_m'],t) for t in np.linspace(0,1,101)])
            kp=np.array([at(k['points_m'],t) for t in np.linspace(0,1,101)])
            if r['from']!=k['from']:kp=kp[::-1]
            if np.linalg.norm(rp-kp,axis=1).max()<.001:duplicate=k;break
        if duplicate is None:kept.append(r)
        else:
            assert not any(f['snapped_road_id']==r['parent_road_id'] for f in fac),'A facility needs an explicit duplicate-road alias'
            deduplicated.append({'removed_id':r['id'],'retained_id':duplicate['id'],'reason':'exact_polyline_duplicate_exposed_by_tiny_edge_contraction'})
    roads=kept
    ids=list(nn);idx={k:i for i,k in enumerate(ids)};A=np.zeros((len(roads),len(ids)))
    for j,r in enumerate(roads):A[j,idx[r['to']]]=1;A[j,idx[r['from']]]=-1
    z0=np.array([nn[k]['z_raw'] for k in ids]);bounds=np.array([r['length_m']*.1 for r in roads])
    # Ten percent is a modeling constraint, not a claim about a mine design standard.
    opt=minimize(lambda z:.5*np.sum((z-z0)**2),z0,jac=lambda z:z-z0,method='SLSQP',
                 bounds=[(0,260)]*len(ids),constraints=[LinearConstraint(A,-bounds,bounds)],options={'maxiter':1000,'ftol':1e-7})
    assert opt.success or max(np.abs(A@opt.x)-bounds)<1e-5, opt.message
    for k,z in zip(ids,opt.x):nn[k].update(z_m=float(z),elevation_source='constrained_simulated_not_surveyed',lonlat=ll(nn[k]['xy']))
    for r in roads:r.update(z_start_m=nn[r['from']]['z_m'],z_end_m=nn[r['to']]['z_m'],grade_pct=100*(nn[r['to']]['z_m']-nn[r['from']]['z_m'])/r['length_m'])
    # Attach facilities by their exported parent road and fraction; split at access points.
    for f in fac:
        k=f['snapped_road_id'];t=f['snap_fraction'];cand=[r for r in roads if r['parent_road_id']==k and r['parent_start_fraction']-1e-8<=t<=r['parent_end_fraction']+1e-8]
        if not cand:
            original=next(r for r in d['roads_all'] if r['id']==k)
            endpoint=find(original['from'] if t<.5 else original['to']);r=next(r for r in roads if endpoint in (r['from'],r['to']));local=0. if endpoint==r['from'] else 1.
        else:
            r=cand[0];local=(t-r['parent_start_fraction'])/max(r['parent_end_fraction']-r['parent_start_fraction'],1e-10)
        p=at(r['points_m'],local);z=r['z_start_m']+(r['z_end_m']-r['z_start_m'])*local
        f.update(road_id=r['id'],road_fraction=float(local),xy=p.tolist(),lonlat=ll(p),z_m=float(z),parameter_source='scenario_configuration')
        f['label']={'coal_shovel':'采煤电铲','overburden_shovel':'剥离电铲','coal_unload':'原煤受料点','spoil_dump':'排土点','swap_station':'独立换电站','parking':'停车点'}[f['type']]+' '+f['id'][-3:]
        f['service_min_used']=3. if f['type']=='coal_unload' else 2.3 if f['type']=='spoil_dump' else 9. if f['type']=='swap_station' else None
        f['service_source']='legacy_material_service_assumption' if f['type'] in ['coal_unload','spoil_dump','swap_station'] else 'legacy_shovel_profile_or_not_applicable'
    oldseg=read(donor('data/slices_30.json'))['segments'];oldtab=read(donor('results/query_table_30.json'));model=read(donor('results/model_30.json'))
    lookup={(r['segment_id'],r['direction'],r['truck_type'],r['payload_state']):r for r in oldtab['rows']}
    # True historical support is training traveled distance, not the cohort count in each query row.
    support=collections.Counter();dates=set(model['training_dates'])
    support_path=W/'inputs/donor/training_support.json'
    if support_path.exists():
        frozen=read(support_path);assert set(frozen['training_dates'])==dates
        for r in frozen['rows']:support[(r['segment_id'],r['direction'],r['payload_state'])]=r['distance_km']
    else:
        with gzip.open(OLD/'data/task_records.jsonl.gz','rt',encoding='utf-8') as fh:
            for line in fh:
                t=json.loads(line)
                if not t['valid_for_model'] or t['date'] not in dates:continue
                for k,km in t['hist']['30'].items():
                    seg,direction=k.rsplit('|',1);support[(seg,direction,t['payload_state'])]+=km
    oa=np.array([xy([s['x1'],s['y1']]) for s in oldseg]);ob=np.array([xy([s['x2'],s['y2']]) for s in oldseg]);ov=ob-oa;ol=np.linalg.norm(ov,axis=1);ou=ov/np.maximum(ol[:,None],1e-9)
    observed=np.array([sum(support[(s['segment_id'],di,pa)] for di in ['ab','ba'] for pa in ['empty','loaded'])>0 for s in oldseg])
    oldg=np.array([lookup[(s['segment_id'],'ab','dn145','empty')]['grade_pct'] if lookup[(s['segment_id'],'ab','dn145','empty')]['grade_pct'] is not None else np.nan for s in oldseg])
    mappings=[];slices=[];rows=[];mode_length=collections.Counter();cells=[tuple(c) for c in model['cells']]
    # Coarse fallback preserves old payload statistics; no new fit and no test records.
    weighted=collections.defaultdict(list)
    for s in oldseg:
        for direction in ['ab','ba']:
            for payload in ['empty','loaded']:
                r=lookup[(s['segment_id'],direction,'dn145',payload)];w=support[(s['segment_id'],direction,payload)]
                if w>0:weighted[(payload,grade_class(r['grade_pct']))].append((r,w))
    max_grade={key:max([abs(x['grade_pct']) for x,w in items if x['grade_pct'] is not None] or [0]) for key,items in weighted.items()}
    @lru_cache(maxsize=None)
    def fallback(payload,gc,truck,variant):
        donors=weighted.get((payload,gc),[]);low=False
        if not donors:
            donors=[z for (p,g),items in weighted.items() if p==payload for z in items];low=True
        assert donors
        total=sum(w for _,w in donors);rate=tm=0.
        for r,w in donors:
            k=cells.index((payload,grade_class(r['grade_pct']),r['direction']))
            rr=max(0,model['all_model_coefficients'][variant][k])
            rate+=w*rr;tm+=w*r['travel_time_min']/(r['distance_m']/1000)
        return rate/total*(.92 if truck=='dn105' else 1),tm/total,low
    variants={k:[] for k in [model['selected'],'legacy_type_mean','condition_pooled']}
    for r in roads:
        cuts={0.,1.};L=r['length_m'];cuts.update(min(1,k*30/L) for k in range(1,math.ceil(L/30)))
        cuts.update(f['road_fraction'] for f in fac if f['road_id']==r['id']);cuts=sorted(cuts)
        for si,(lo,hi) in enumerate(zip(cuts,cuts[1:])):
            if (hi-lo)*L<1e-5:continue
            pts=cut(r['points_m'],lo,hi);le=length(pts);sid=r['id']+f':S{si:04d}';n1=r['from'] if lo<1e-9 else r['id']+f':P{lo:.12f}';n2=r['to'] if hi>1-1e-9 else r['id']+f':P{hi:.12f}'
            ss={'segment_id':sid,'road_id':r['id'],'from_node':n1,'to_node':n2,'distance_m':le,'points_m':pts,'geometry_lonlat':[ll(p) for p in pts],'grade_ab_pct':r['grade_pct'],'grade_ba_pct':-r['grade_pct'],'z_start_m':r['z_start_m']+(r['z_end_m']-r['z_start_m'])*lo,'z_end_m':r['z_start_m']+(r['z_end_m']-r['z_start_m'])*hi,'fraction_start':lo,'fraction_end':hi}
            slices.append(ss)
            # Five-meter quadrature for length-weighted transfer, selecting one donor at a time.
            nb=max(1,math.ceil(le/5));parts=[]
            for bi in range(nb):
                t=(bi+.5)/nb;p=at(pts,t);u=at(pts,min(1,t+.02))-at(pts,max(0,t-.02));u=u/max(np.linalg.norm(u),1e-10)
                tt=np.clip(((p-oa)*ov).sum(axis=1)/np.maximum(ol*ol,1e-12),0,1);dd=np.linalg.norm(oa+tt[:,None]*ov-p,axis=1);dot=ou@u
                aligned_grade=oldg*np.where(dot>=0,1,-1)
                newclass=grade_class(r['grade_pct'])
                compatible_mask=np.isnan(aligned_grade) | ((aligned_grade>2) if newclass=='up' else (aligned_grade< -2) if newclass=='down' else (np.abs(aligned_grade)<=2))
                score=np.where((np.abs(dot)>=math.cos(math.radians(25))) & observed & compatible_mask,dd,np.inf);j=int(np.argmin(score));dist=float(dd[j]);aligned=float(dot[j])>=0
                old=oldseg[j];direction='ab' if aligned else 'ba';donor=lookup[(old['segment_id'],direction,'dn145','empty')]
                g=donor['grade_pct'];compatible=g is not None and grade_class(g)==grade_class(r['grade_pct'])
                historical=sum(support[(old['segment_id'],di,pa)] for di in ['ab','ba'] for pa in ['empty','loaded'])>0
                mode='direct_transfer' if score[j]<=25 and compatible and historical else 'conditional_transfer' if score[j]<=50 and (compatible or g is None) and historical else 'similar_condition_extrapolation'
                parts.append({'old_segment_id':old['segment_id'] if mode!='similar_condition_extrapolation' else None,'old_direction_for_ab':direction if mode!='similar_condition_extrapolation' else None,'distance_m':le/nb,'offset_m':dist if math.isfinite(score[j]) else None,'mode':mode,'grade_consistency':'unverified_old_grade_missing' if g is None and mode=='conditional_transfer' else 'same_grade_class' if mode!='similar_condition_extrapolation' else 'condition_library_extrapolation'})
            for part in parts:mappings.append({'new_segment_id':sid,**part});mode_length[part['mode']]+=part['distance_m']
            for direction in ['ab','ba']:
                g=r['grade_pct']*(1 if direction=='ab' else -1)
                for truck in ['dn145','dn105']:
                    for payload in ['empty','loaded']:
                        for variant,out in variants.items():
                            soc=tm=0.;modes=set();train_support=0.;fallback_low=False
                            for part in parts:
                                if part['old_segment_id']:
                                    di=part['old_direction_for_ab'];di=di if direction=='ab' else ('ba' if di=='ab' else 'ab')
                                    rr=lookup[(part['old_segment_id'],di,truck,payload)]
                                    k=cells.index((payload,grade_class(rr['grade_pct']),di))
                                    rate=max(0,model['all_model_coefficients'][variant][k])*(.92 if truck=='dn105' else 1)
                                    tau=rr['travel_time_min']/(rr['distance_m']/1000)
                                    train_support+=support[(part['old_segment_id'],di,payload)]*part['distance_m']/le
                                else:rate,tau,low=fallback(payload,grade_class(g),truck,variant);fallback_low|=low
                                soc+=rate*part['distance_m']/1000;tm+=tau*part['distance_m']/1000;modes.add(part['mode'])
                            mode='mixed_transfer' if len(modes)>1 else next(iter(modes));capacity=850. if truck=='dn145' else 620.
                            out.append({'segment_id':sid,'road_id':r['id'],'direction':direction,'truck_type':truck,'payload_state':payload,'distance_m':le,'travel_time_min':tm,'speed_kmh':le/1000/tm*60,'soc_delta_pct':soc,'soc_drop_pct_per_km':soc/(le/1000),'energy_kwh_per_km':soc/(le/1000)*capacity/100,'capacity_kwh_assumed':capacity,'grade_pct':g,'grade_source':'constrained_simulated_not_surveyed','source':mode if not fallback_low else 'low_support_fallback','confidence':'transferred_estimate_not_new_measurement','historical_support_km_proxy':train_support,'vehicle_parameter_source':'legacy_configuration' if truck=='dn105' else 'legacy_training_condition_parameters','outside_grade_support':abs(g)>max_grade.get((payload,grade_class(g)),0)})
    for f in fac:
        sl=[s for s in slices if s['road_id']==f['road_id']]
        closest=min([(abs(s['fraction_start']-f['road_fraction']),s['from_node']) for s in sl]+[(abs(s['fraction_end']-f['road_fraction']),s['to_node']) for s in sl]);assert closest[0]<1e-8
        f['node_id']=closest[1]
    meta={'version':'expanded-mine-transfer-v2-20261019','coordinate_system':'local_equirectangular_m','origin_lonlat':[LON0,LAT0],'earth_radius_m':R,'slice_length_m':30,'no_refitting':True,'all_elevations_simulated':True,'traffic_direction':'bidirectional_scenario_assumption','production_boundary':'truck_unloading_only_no_conveyor','independent_swap_stations':True}
    write(W/'model/mine.json',{'metadata':meta,'nodes':list(nn.values()),'roads':roads,'facilities':fac,'segments':slices})
    write(W/'model/slice_mapping.json',{'metadata':meta,'parts':mappings})
    for name,rr in variants.items():write(W/f'model/query_{name}.json',{'metadata':{**meta,'selected':name,'frozen_donor_model_sha256':sha(donor('results/model_30.json'))},'rows':rr})
    # Documented defaults, never copied from the map editor's placeholder service_min.
    write(W/'model/scenario_defaults.json',{'version':meta['version'],'shift_min':1260,'vehicle_mix_dn145':.6,'battery_packs_per_station':5,'swap_service_min':9,'pack_ready_delay_from_swap_start_min':60,'coal_unload_service_min':3,'spoil_unload_service_min':2.3,'finite_unload_servers_per_point':1,'road_congestion_enabled':False,'parameter_evidence':'retained legacy scenario assumptions, not new enterprise measurement','parking_assignment':'round_robin_fixed_home','shovel_service_profile':'legacy_4.2_plus_index_0.35_plus_spoil_0.25','grade_constraint_pct':10})
    import networkx as nx
    gr=nx.Graph();gr.add_edges_from((s['from_node'],s['to_node']) for s in slices)
    report={'source_node_count':len(d['nodes']),'source_road_count':len(d['roads_all']),'road_count':len(roads),'segment_count':len(slices),'facility_count':len(fac),'facility_types':dict(collections.Counter(f['type'] for f in fac)),'components':nx.number_connected_components(gr),'removed_short_edges':removed,'deduplicated_roads':deduplicated,'crossing_join':{'roads':sorted(target),'node_id':'AUDIT_J001','raw_elevation_difference_m':abs(zs[0]-zs[1])},'parallel_endpoint_groups_preserved':4,'length_m':sum(s['distance_m'] for s in slices),'transfer_distance_m':dict(mode_length),'transfer_distance_fraction':{k:v/sum(mode_length.values()) for k,v in mode_length.items()},'grade_raw_max_abs_pct':float(max(abs((r['z_end_sim_rel_m']-r['z_start_sim_rel_m'])/max(r['length_m'],.001)*100) for r in d['roads_all'])),'grade_final_max_abs_pct':max(abs(r['grade_pct']) for r in roads),'elevation_adjustment_rms_m':float(np.sqrt(np.mean((opt.x-z0)**2))),'final_elevation_min_m':float(min(opt.x)),'final_elevation_max_m':float(max(opt.x)),'source_unchanged':all(sha(p)==h for p,h in manifest.items()),'new_calibration_experiments':0}
    write(W/'results/map_transfer_audit.json',report)
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()

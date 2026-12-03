"""Publish the user-provided spoil-only facilities on frozen V3 road parameters."""
from pathlib import Path
from collections import defaultdict,Counter
import copy,hashlib,json,math,shutil
import numpy as np

W=Path(__file__).resolve().parent
OLD=W.parent/'mine_operations_v3_20261020'
SOURCE=Path(r'C:\Users\pulse\Desktop\作业\课题组作业\伯镭矿车优化\boonray\矿区地图\Tianchi_facilities_only (1).json')

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def xy(p):return np.array([(p[0]-89.25)*math.pi/180*6371008.8*math.cos(math.radians(44.83)),(p[1]-44.83)*math.pi/180*6371008.8])
def ll(p):return [p[0]/(math.pi/180*6371008.8*math.cos(math.radians(44.83)))+89.25,p[1]/(math.pi/180*6371008.8)+44.83]
def line_at(points,fraction):
    pts=np.array(points);lengths=np.linalg.norm(np.diff(pts,axis=0),axis=1);s=np.r_[0,np.cumsum(lengths)]
    d=max(0,min(1,fraction))*s[-1];i=min(len(lengths)-1,max(0,int(np.searchsorted(s,d,side='right')-1)))
    return (pts[i]+(pts[i+1]-pts[i])*(d-s[i])/max(lengths[i],1e-12)).tolist()
def crop(points,a,b):
    pts=np.array(points);s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(pts,axis=0),axis=1))];s=s/s[-1]
    return [line_at(points,a)]+[p.tolist() for p,t in zip(pts,s) if a+1e-10<t<b-1e-10]+[line_at(points,b)]
def project(point,segments):
    p=xy(point);best=None
    for seg in segments:
        pts=np.array(seg['points_m']);lens=np.linalg.norm(np.diff(pts,axis=0),axis=1);distance=0
        for i,(a,b) in enumerate(zip(pts[:-1],pts[1:])):
            t=float(np.clip(np.dot(p-a,b-a)/max(np.dot(b-a,b-a),1e-20),0,1));q=a+t*(b-a)
            item=(float(np.linalg.norm(p-q)),seg['segment_id'],(distance+t*lens[i])/sum(lens),q.tolist())
            if best is None or item[:2]<best[:2]:best=item
            distance+=lens[i]
    return best

def main():
    if (W/'model/mine.json').exists():raise SystemExit('Prepared case already exists; refuse to overwrite')
    for folder in ['runtime','inputs']:
        shutil.copytree(OLD/folder,W/folder,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for file in ['operations_engine.py','charging.py','charging_simulator.py','replay_io.py']:
        shutil.copy2(OLD/file,W/file)
    (W/'inputs').mkdir(exist_ok=True);shutil.copy2(SOURCE,W/'inputs/facilities_user.json')
    frozen={str(p.relative_to(OLD)):sha(p) for folder in ['model','runtime'] for p in (OLD/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    frozen.update({name:sha(OLD/name) for name in ['operations_engine.py','charging.py','charging_simulator.py']})
    write(W/'inputs/v3_preservation_manifest.json',frozen)
    mine=read(OLD/'model/mine.json');original_segments=copy.deepcopy(mine['segments']);oldfac={f['id']:f for f in mine['facilities']}
    roads={r['id']:r for r in mine['roads']};segments_by_road=defaultdict(list)
    for s in mine['segments']:segments_by_road[s['road_id']].append(s)
    facilities=read(SOURCE)['facilities'];mapping=[];cuts=defaultdict(list)
    for f in facilities:
        rid=f['snapped_road_id']
        candidates=[s for r in mine['roads'] if r['id']==rid or r.get('parent_road_id')==rid for s in segments_by_road[r['id']]]
        if not candidates:raise ValueError(f'Unknown hinted road {rid}')
        gap,sid,t,point=project(f['lonlat'],candidates)
        if gap>1.:raise ValueError(f'Facility {f["id"]} is {gap:.3f}m away from hinted road')
        seg=next(s for s in candidates if s['segment_id']==sid)
        # Centimetre snapping avoids numerical duplicate nodes while remaining on the named road.
        if t*seg['distance_m']<.02:node=seg['from_node'];t=0.
        elif (1-t)*seg['distance_m']<.02:node=seg['to_node'];t=1.
        else:
            existing=next(((u,n) for u,n in cuts[sid] if abs(u-t)*seg['distance_m']<.02),None)
            if existing:t,node=existing
            else:node='FACNODE:'+f['id'];cuts[sid].append((t,node))
        f.update(node_id=node,road_id=seg['road_id'],road_fraction=float(f['snap_fraction']),xy=line_at(seg['points_m'],t),label=f['name'],parameter_source='user_scenario_not_surveyed',service_min_used=None,service_source='frozen_V3_identity_profile_or_new_facility_5min')
        f['lonlat']=ll(f['xy']);f['z_m']=seg['z_start_m']+t*(seg['z_end_m']-seg['z_start_m'])
        mapping.append({'facility_id':f['id'],'named_road':rid,'matched_old_segment':sid,'fraction':t,'offset_m':gap,'node_id':node,'old_type':oldfac.get(f['id'],{}).get('type'),'new_type':f['type'],'position_changed_m':float(np.linalg.norm(xy(oldfac[f['id']]['lonlat'])-np.array(f['xy']))) if f['id'] in oldfac else None,'elevation_source':'inherited_frozen_road_profile_not_facility_display_altitude'})
    expanded=[];splitmap={}
    for seg in original_segments:
        sid=seg['segment_id'];parts=sorted([(0.,seg['from_node'])]+cuts[sid]+[(1.,seg['to_node'])]);splitmap[sid]=[]
        for i,((a,na),(b,nb)) in enumerate(zip(parts[:-1],parts[1:])):
            out=copy.deepcopy(seg);out.update(segment_id=sid if len(parts)==2 else sid+f'~F{i}',from_node=na,to_node=nb,distance_m=seg['distance_m']*(b-a),points_m=crop(seg['points_m'],a,b),geometry_lonlat=[ll(p) for p in crop(seg['points_m'],a,b)],z_start_m=seg['z_start_m']+a*(seg['z_end_m']-seg['z_start_m']),z_end_m=seg['z_start_m']+b*(seg['z_end_m']-seg['z_start_m']),fraction_start=seg['fraction_start']+a*(seg['fraction_end']-seg['fraction_start']),fraction_end=seg['fraction_start']+b*(seg['fraction_end']-seg['fraction_start']))
            expanded.append(out);splitmap[sid].append((out['segment_id'],b-a,out['distance_m']))
    mine['segments']=expanded;mine['facilities']=facilities;mine['metadata'].update(version='spoil-only-facilities-v4-20261020',facilities_source_sha256=sha(SOURCE),parent_model_sha256=sha(OLD/'model/mine.json'),roads_unchanged=True,new_energy_calibration=False)
    # Existing graph nodes remain; new access nodes are added without cross-road connectors.
    known={n['id'] for n in mine['nodes']}
    for f in facilities:
        if f['node_id'] not in known:mine['nodes'].append({'id':f['node_id'],'xy':f['xy'],'lonlat':f['lonlat'],'z_m':f['z_m'],'elevation_source':'inherited_frozen_road_profile'});known.add(f['node_id'])
    write(W/'model/mine.json',mine)
    q=read(OLD/'model/query_joint_shrinkage_100.json');rows=[];maxerr=0.
    for row in q['rows']:
        parts=splitmap[row['segment_id']]
        for sid,fraction,dist in parts:
            out=copy.deepcopy(row);out.update(segment_id=sid,distance_m=dist,travel_time_min=row['travel_time_min']*fraction,soc_delta_pct=row['soc_delta_pct']*fraction,parameter_parent_segment_id=row['segment_id'],parameter_length_fraction=fraction)
            rows.append(out)
        for field in ['travel_time_min','soc_delta_pct']:
            maxerr=max(maxerr,abs(sum(row[field]*t for _,t,_ in parts)-row[field]))
    q['rows']=rows;q['metadata'].update(facility_case='spoil_only_v4',parent_query_sha256=sha(OLD/'model/query_joint_shrinkage_100.json'),new_calibration=False,transfer='length-conserving exact subdivision only')
    write(W/'model/query_joint_shrinkage_100.json',q)
    defaults=read(OLD/'model/scenario_defaults.json');defaults.update(version='spoil-only-v4-20261020',material_scope='spoil_only',facility_source_sha256=sha(SOURCE));write(W/'model/scenario_defaults.json',defaults)
    profiles={}
    oldids=[f['id'] for f in oldfac.values() if f['type'] in ['coal_shovel','overburden_shovel']]
    for f in facilities:
        if f['type']!='overburden_shovel':continue
        if f['id'] in oldids:
            i=oldids.index(f['id']);factor=[.82,.88,.95,1,1.05,1.1,1.16,1.22,1.3,1.38][i];load=4.2+i%4*.35+.25;source='frozen_V3_same_facility_identity'
        else:factor=1.;load=float(f['service_min']);source='user_scenario_service_min_and_neutral_energy_factor'
        profiles[f['id']]={'loading_min':load,'energy_factor':factor,'haul_factor':.92+factor*.12,'source':source}
    write(W/'model/shovel_profiles.json',profiles)
    write(W/'results/facility_integration.json',{'source':str(SOURCE),'source_sha256':sha(SOURCE),'old_facilities':len(oldfac),'new_facilities':len(facilities),'new_types':dict(Counter(f['type'] for f in facilities)),'removed_facilities':sorted(set(oldfac)-{f['id'] for f in facilities}),'roads_before':len(mine['roads']),'roads_after':len(mine['roads']),'segments_before':len(original_segments),'segments_after':len(expanded),'query_rows':len(rows),'parameter_max_conservation_error':maxerr,'road_length_before_m':sum(s['distance_m'] for s in original_segments),'road_length_after_m':sum(s['distance_m'] for s in expanded),'mapping':mapping,'profiles':profiles,'road_count_in_user_metadata':read(SOURCE)['metadata']['road_count'],'road_count_note':'279 is raw export count; retain the frozen cleaned 273-road network, not a new road export'})
    print(json.dumps({'prepared':str(W),'segments':len(expanded),'facilities':len(facilities),'max_conservation_error':maxerr},ensure_ascii=False))

if __name__=='__main__':main()

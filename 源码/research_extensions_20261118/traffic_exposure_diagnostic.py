"""Potential traffic exposure reconstructed from one archived run, no simulation.

The archive records whole-route execution times, not per-road actual timestamps.
Sub-route times are allocated by frozen query travel-time weights. Metrics are
therefore screening indicators, not measured collisions or congestion losses.
"""
from pathlib import Path
from collections import defaultdict
import json,gzip,hashlib,csv,math

P=Path(__file__).resolve().parent
PROJECT=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/矿山运营决策支持软件/项目数据/工程验收/三维回放只读验收')
RP=PROJECT/'runs/34ef128f101e43c5bbccaba24811df18'
files=[RP/'result.json',RP/'replay.json.gz',PROJECT/'models/mine.json',PROJECT/'models/query_joint_shrinkage_100.json']
before={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
result=json.loads(files[0].read_text(encoding='utf8'))
with gzip.open(files[1],'rt',encoding='utf8') as f:packed=json.load(f)
mine=json.loads(files[2].read_text(encoding='utf8'));query=json.loads(files[3].read_text(encoding='utf8'))
segments={s['segment_id']:s for s in mine['segments']};roads={r['id']:r for r in mine['roads']}
rates={(r['segment_id'],r['direction'],r['truck_type'],r['payload_state']):float(r['travel_time_min']) for r in query['rows']}
compiled={};skipped=[];intervals=defaultdict(list);tracecount=0;posfails=0
def dist(a,b):return math.hypot((a[0]-b[0])*math.cos(math.radians(a[1])),a[1]-b[1])*111320
for trace in packed['log']['trace_segments']:
 ref=trace.get('path_catalog_ref');shape=packed['catalog'].get(ref,{})
 ids=shape.get('segment_ids',[])
 if not ids or trace['end']<=trace['start']:continue
 payload='loaded' if trace['state']=='loaded_haul' or trace.get('material') and trace['state'] in ['haul_to_dump','loaded_transport'] else 'empty'
 # The authoritative truck state is recorded; validate its values below.
 if 'loaded' in trace['state'].lower() or trace['state'] in ['hauling','transport_loaded']:payload='loaded'
 key=(ref,trace['truck_type'],payload)
 if key not in compiled:
  pos=shape['points'][0];parts=[];bad=False
  for sid in ids:
   if sid not in segments:bad=True;break
   s=segments[sid];geom=s['geometry_lonlat'];da,db=dist(pos,geom[0]),dist(pos,geom[-1])
   if min(da,db)>2:bad=True;posfails+=1;break
   direction='ab' if da<=db else 'ba';pos=geom[-1] if direction=='ab' else geom[0]
   parts.append((s['road_id'],direction,rates[(sid,direction,trace['truck_type'],payload)]))
  compiled[key]=None if bad else parts
 parts=compiled[key]
 if parts is None:skipped.append(ref);continue
 total=sum(x[2] for x in parts)
 if total<=0:skipped.append(ref);continue
 begin=float(trace.get('travel_departure_min',trace['start']));end=float(trace['end'])
 if end<begin:skipped.append(ref);continue
 tracecount+=1;cursor=begin;chunk=None
 for road,direction,w in parts:
  nexttime=cursor+(end-begin)*w/total
  if chunk is None:chunk=[road,direction,cursor,nexttime]
  elif chunk[0]==road and chunk[1]==direction:chunk[3]=nexttime
  else:
   intervals[chunk[0]].append((chunk[2],chunk[3],chunk[1],trace['truck_id']));chunk=[road,direction,cursor,nexttime]
  cursor=nexttime
 if chunk:intervals[chunk[0]].append((chunk[2],chunk[3],chunk[1],trace['truck_id']))
def summary(v,lo,hi):
 events=[]
 for start,end,direction,tid in v:
  a,b=max(lo,start),min(hi,end)
  if b>a:events.extend([(a,1,direction),(b,-1,direction)])
 events.sort(key=lambda x:(x[0],x[1]));a=b=peak=0;opposite=multi=truckmin=0.;last=lo
 for t,delta,d in events:
  dt=t-last
  if a and b:opposite+=dt
  if a+b>=2:multi+=dt
  truckmin+=(a+b)*dt
  if d=='ab':a+=delta
  else:b+=delta
  peak=max(peak,a+b);last=t
 return {'peak_concurrent':peak,'opposite_overlap_min':opposite,'multi_vehicle_min':multi,'truck_min':truckmin}
rows=[]
for rid,v in intervals.items():
 core=summary(v,60.,1200.);initial=summary(v,0.,60.)
 rows.append({'road_id':rid,'length_m':float(roads[rid]['length_m']),'traversals':len(v),
 'core_peak_concurrent':core['peak_concurrent'],'core_opposite_overlap_min':core['opposite_overlap_min'],
 'core_multi_vehicle_min':core['multi_vehicle_min'],'core_truck_min':core['truck_min'],'initial_peak_concurrent':initial['peak_concurrent']})
rows.sort(key=lambda r:r['core_opposite_overlap_min'],reverse=True)
(P/'archived_road_intervals.json').write_text(json.dumps(dict(intervals),ensure_ascii=False),encoding='utf8')
with (P/'archived_traffic_exposure.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
states=defaultdict(int)
for t in packed['log']['trace_segments']:
 if t.get('path_catalog_ref') and packed['catalog'][t['path_catalog_ref']].get('segment_ids'):states[t['state']]+=1
report={'run_id':result['run_id'],'case':result['case'],'seed':result['parameters']['seed'],
 'old_research_payload_t':100,'new_payload_model_applied':False,'run_total_tons':result['kpi']['total_tons'],
 'moving_trace_states':dict(states),'reconstructed_travel_traces':tracecount,'skipped_traces':len(skipped),
 'orientation_failures_distinct_paths':posfails,'used_physical_roads':len(rows),'top10_potential_conflict_roads':rows[:10],
 'interpretation':'Reconstructed route-shared exposure only. Not measured collision, not actual congestion loss, not a counterfactual throughput estimate.',
 'subroute_timing':'Whole-route executed durations distributed by frozen directed payload-specific segment travel-time weights.',
 'core_period_min':[60,1200],'new_simulations':0,'source_sha256':before}
assert all(hashlib.sha256(Path(f).read_bytes()).hexdigest()==h for f,h in before.items())
(P/'archived_traffic_exposure_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({k:v for k,v in report.items() if k not in ['source_sha256','top10_potential_conflict_roads']},ensure_ascii=False,indent=2))
print('top3',json.dumps(rows[:3],ensure_ascii=False))

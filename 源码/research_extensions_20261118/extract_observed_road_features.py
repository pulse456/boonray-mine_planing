"""Targeted read-only extraction of observed road speed; no energy recalibration.

Only historically admitted haul tasks are read for features. Existing raw and
model files are never written. Map ambiguity is retained rather than hidden.
"""
from pathlib import Path
from collections import defaultdict,Counter
from datetime import datetime
import sys,json,gzip,csv,time,math,hashlib
import numpy as np
from scipy.spatial import cKDTree

P=Path(__file__).resolve().parent; R=P.parent
sys.path.insert(0,str(R/'real_mine_reconstruction'))
from src.stream_json import iter_json_array
S=json.loads((R/'operations_rebuild_20261014/data/slices_30.json').read_text(encoding='utf8'))['segments']
mx=111320*math.cos(math.radians(np.mean([s['y1'] for s in S])))
a=np.array([[s['x1']*mx,s['y1']*111320] for s in S]); b=np.array([[s['x2']*mx,s['y2']*111320] for s in S]);v=b-a;vv=np.maximum((v*v).sum(axis=1),1e-10)
tree=cKDTree((a+b)/2);radius=25+np.max(np.sqrt(vv))/2+1
admitted={}
with gzip.open(R/'operations_rebuild_20261014/data/task_records.jsonl.gz','rt',encoding='utf8') as f:
 for line in f:
  r=json.loads(line)
  if r['valid_for_model']:admitted[(r['vehicle'],r['task_id'])]=r
meta=json.loads((R/'operations_rebuild_20261014/data/extraction_summary.json').read_text(encoding='utf8'))
files=[]
for f in meta['raw_files']:
 path=Path(f['path'])
 if not path.exists():
  tail=str(path).split('boonray',1)[-1].lstrip('\\/');path=Path('D:/boonray')/tail
 assert path.exists() and path.stat().st_size==f['bytes'],str(path)
 files.append(path)
seen=set();counts=Counter();started=time.time();source=[]
output=P/'observed_road_intervals.csv.gz'
fields=['block_id','segment_id','direction','payload_state','task_id','vehicle','date','elapsed_s','distance_m','speed_mps','gps_speed_mps','turn_deg','ambiguous_parallel','near_task_endpoint']
with gzip.open(output,'wt',encoding='utf-8',newline='') as out:
 w=csv.DictWriter(out,fieldnames=fields);w.writeheader()
 for path in files:
  before=(path.stat().st_size,path.stat().st_mtime_ns);n=0
  for task in iter_json_array(path):
   key=(str(task.get('sn')),str(task.get('task_id')))
   if key in seen or key not in admitted:continue
   seen.add(key);r=admitted[key];start=datetime.fromisoformat(r['start_time']).timestamp();end=datetime.fromisoformat(r['end_time']).timestamp();pts=[]
   for p in task.get('rt_message',[]):
    try:
     ts=datetime.fromisoformat(p['received_at']).timestamp();x=float(p['longitude'])*mx;y=float(p['latitude'])*111320;sp=float(p['speed'])
     if start-1<=ts<=end+1 and 80*mx<x<100*mx and 40*111320<y<50*111320 and 0<=sp<=25:pts.append((ts,x,y,sp))
    except (ValueError,TypeError,KeyError):continue
   pts=sorted({p[0]:p for p in pts}.values());picked=[];last=-1e20
   for p in pts:
    if p[0]-last>=10 or p==pts[-1]:picked.append(p);last=p[0]
   if len(picked)<2:continue
   zz=np.asarray(picked);xy=zz[:,1:3];matches=tree.query_ball_point(xy,radius);prev_heading=None
   for j in range(1,len(zz)):
    dt=zz[j,0]-zz[j-1,0];motion=xy[j]-xy[j-1];distance=float(np.linalg.norm(motion))
    if not 0<dt<=60 or distance/dt>25:counts['gap_or_jump']+=1;continue
    ids=np.asarray(matches[j],dtype=int)
    if len(ids)==0:counts['unmatched']+=1;continue
    ratio=np.clip(((xy[j]-a[ids])*v[ids]).sum(axis=1)/vv[ids],0,1)
    dd=((xy[j]-a[ids]-ratio[:,None]*v[ids])**2).sum(axis=1);order=np.argsort(dd);idx=int(ids[order[0]])
    if dd[order[0]]>625:counts['unmatched']+=1;continue
    seg=S[idx];lane=str(seg['lane_uid']);amb=False
    for k in order[1:]:
     if str(S[int(ids[k])]['lane_uid'])!=lane and math.sqrt(dd[k])-math.sqrt(dd[order[0]])<3:
      amb=True;break
    direction='ab' if motion@v[idx]>=0 else 'ba'
    # At rest direction is unidentifiable. Use last moving direction only within
    # the same physical lane; unresolved stationary intervals are not clustered.
    if distance<1:counts['stationary_unresolved']+=1;continue
    hd=math.atan2(motion[1],motion[0]);turn=0 if prev_heading is None else abs((hd-prev_heading+math.pi)%(2*math.pi)-math.pi)*180/math.pi;prev_heading=hd
    seq=int(str(seg['segment_id']).rsplit('_S',1)[-1]);block=f'{lane}_B{seq//5:04d}'
    near=min(np.linalg.norm(xy[j]-xy[0]),np.linalg.norm(xy[j]-xy[-1]))<60
    w.writerow(dict(zip(fields,[block,seg['segment_id'],direction,r['payload_state'],r['task_id'],r['vehicle'],r['date'],round(dt,3),round(distance,4),round((zz[j,3]+zz[j-1,3])/2,4),round(distance/dt,4),round(turn,3),int(amb),int(near)])))
    counts['intervals']+=1;counts['ambiguous']+=int(amb);counts['near_task_endpoint']+=int(near)
   n+=1
  assert before==(path.stat().st_size,path.stat().st_mtime_ns)
  source.append({'file':str(path),'bytes':before[0],'mtime_ns':before[1],'admitted_unique_tasks':n,'unchanged':True})
  print(json.dumps({'file':path.name,'tasks':len(seen),'intervals':counts['intervals'],'seconds':round(time.time()-started,1)}),flush=True)
report={'schema':'observed-road-speed-extraction.v1','source_files':source,'admitted_tasks_expected':len(admitted),'processed_tasks':len(seen),'counts':dict(counts),'elapsed_s':time.time()-started,'output_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
 'limitations':['Spatial nearest-line matching is not topology-aware map matching.','Near-parallel ambiguity is flagged.','Block groups five consecutive historic 30 m slices; short tails permitted.','No per-slice SOC truth is constructed.','Completely stationary points have no observed direction and are excluded, so stop fraction is not estimated from these records.','Vehicle speed unit is provisionally m/s as in historical processing; compare with coordinate-derived speed before use.']}
(P/'observed_road_extraction_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')

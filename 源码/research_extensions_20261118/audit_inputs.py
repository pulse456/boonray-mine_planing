"""Read-only feasibility audit. Does not calibrate or run the simulator."""
from pathlib import Path
from collections import Counter,defaultdict
import json,gzip,hashlib,urllib.request,re
import numpy as np

P=Path(__file__).resolve().parent;ROOT=P.parent
def read(p):return json.loads((ROOT/p).read_text(encoding='utf8'))
def dump(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
def uniques(rows,keys):return len({tuple(round(float(r[k]),9) if isinstance(r[k],(float,int)) else r[k] for k in keys) for r in rows})
def query_audit(file):
 d=read(file);rows=d['rows'];report={}
 for typ,load in sorted({(r['truck_type'],r['payload_state']) for r in rows}):
  rr=[r for r in rows if r['truck_type']==typ and r['payload_state']==load]
  report[f'{typ}_{load}']={'n':len(rr),'unique_speed':uniques(rr,['speed_kmh']),
   'unique_soc_intensity':uniques(rr,['soc_drop_pct_per_km']),
   'unique_speed_energy_pairs':uniques(rr,['speed_kmh','soc_drop_pct_per_km']),
   'unknown_grade_count':sum(r.get('grade_pct') is None for r in rr),
   'grade_sources':dict(Counter(r.get('grade_source') for r in rr)),
   'source_counts':dict(Counter(r.get('source') for r in rr)),
   'capacity_kwh_assumed':sorted({r.get('capacity_kwh_assumed') for r in rr},key=str)}
 return report

summary={'historical_query':query_audit('operations_rebuild_20261014/results/query_table_30.json'),
 'expanded_query':query_audit('mine_map_v2_20261019/model/query_joint_shrinkage_100.json')}
model=read('operations_rebuild_20261014/results/model_30.json')
summary['model']={'cells':model['cells'],'coefficients':model['coefficients'],
 'time_coefficients':model['time_coefficients_min_per_km']}
obs=defaultdict(lambda:{'tasks':set(),'vehicles':set(),'dates':set(),'distance_km':0.})
task_count=valid=window_count=0;fields=Counter();loads=Counter();weights=Counter()
with gzip.open(ROOT/'operations_rebuild_20261014/data/task_records.jsonl.gz','rt',encoding='utf8') as f:
 for line in f:
  r=json.loads(line);task_count+=1;fields.update(r.keys());loads[r.get('payload_source','missing')]+=1
  if not r.get('valid_for_model'):continue
  valid+=1;window_count+=len(r.get('windows',[]))
  for key,dist in r['hist']['30'].items():
   sid,direction=key.rsplit('|',1);v=obs[sid];v['tasks'].add(r['task_id']);v['vehicles'].add(r['vehicle']);v['dates'].add(r['date']);v['distance_km']+=float(dist)
summary['historical_observations']={'task_records':task_count,'valid_tasks':valid,'valid_windows':window_count,
 'continuous_payload_fields':[x for x in fields if 'weight' in x.lower() or 'payload_t' in x.lower()],
 'payload_sources':dict(loads),'covered_slice_count':len(obs),
 'coverage_thresholds':{str(n):sum(len(o['tasks'])>=n for o in obs.values()) for n in [1,5,20,50]},
 'caution':'Road-specific measured moving speed is not retained in this processed task table. Task-average speed is not a road-specific speed measurement.'}
slices=read('operations_rebuild_20261014/data/slices_30.json')['segments']
summary['historical_slice_metadata']={'n':len(slices),'width_counts':dict(Counter(str(r.get('width')) for r in slices)),
 'speed_limit_counts':dict(Counter(str(r.get('speed_limit')) for r in slices))}
summary['expanded_migration']=read('mine_map_v2_20261019/results/map_transfer_audit.json')
selected=[ROOT/'operations_rebuild_20261014/results/model_30.json',ROOT/'mine_map_v2_20261019/model/query_joint_shrinkage_100.json',
 ROOT/'desktop_app/assets/research/mine_operations_v12_joint_20261021/mixed/runtime/src/simulator.py']
summary['source_sha256']={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in selected}
summary['no_simulation_or_training']=True
dump(P/'input_feasibility_audit.json',summary)
dump(P/'historical_slice_support.json',{sid:{'tasks':len(v['tasks']),'vehicles':len(v['vehicles']),'dates':len(v['dates']),'distance_km':v['distance_km']} for sid,v in obs.items()})
print(json.dumps({k:v for k,v in summary.items() if k not in ['expanded_migration','model','source_sha256']},ensure_ascii=False,indent=2))

# Download a public dataset's published landing metadata. Public file URLs are
# discovered from its embedded state; no account or authenticated endpoint.
dest=P/'sources';dest.mkdir(exist_ok=True)
u='https://data.mendeley.com/datasets/v3pv2ys3rz/1'
try:
 req=urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'})
 html=urllib.request.urlopen(req,timeout=30).read().decode('utf8')
 (dest/'mendeley_payload.html').write_text(html,encoding='utf8')
 for m in re.finditer('Dataset Before|download_url|downloadUrl|content_details|file_id|application/ld',html):
  print('PUBLIC_METADATA',html[max(0,m.start()-140):m.start()+430])
except Exception as e:dump(dest/'mendeley_access_error.json',{'url':u,'error':str(e)})

"""Fixed-demand single-corridor sensitivity; NOT a production policy comparison.

Reconstructed entry demands are held fixed from one archive. Delays do not feed
back to subsequent production jobs, batteries or dispatch. No throughput gain or
site congestion loss can be inferred. Actual archived duration is the base, so
no new exogenous noise is added to these engineering checks.
"""
from pathlib import Path
import json,csv,math
import numpy as np
from meso_traffic_prototype import Traffic,Road,step
P=Path(__file__).resolve().parent
exposure=list(csv.DictReader((P/'archived_traffic_exposure.csv').open(encoding='utf-8-sig')))
intervals=json.loads((P/'archived_road_intervals.json').read_text(encoding='utf8'))
rows=[];records={}
for road in exposure[:3]:
 rid=road['road_id'];length=float(road['length_m'])
 demands=[r for r in intervals[rid] if 60<=r[0]<1200 and r[1]>r[0]]
 for name,narrow,span,h in [('two_lanes_h3',False,length,3),('two_lanes_h6',False,length,6),('narrow_100m',True,100,3),('narrow_300m',True,300,3)]:
  storage=max(1,int(span/(10.535+15)))
  t=Traffic([Road(rid,span,storage,narrow,h)],noise=0)
  for i,(a,b,di,vid) in enumerate(demands):t.add(f'{i}:{vid}',[step(rid,di)],start=a*60,speed_mps=length/((b-a)*60))
  r=t.run(max_time_s=1000000);assert r['complete'] and r['audit']['passed'],(rid,name,r['audit'])
  waits=np.array([z['entry_s']-z['request_s']+z['exit_s']-z['free_exit_s'] for z in r['traversals']])/60
  row={'road_id':rid,'scenario':name,'demand_traversals':len(demands),'represented_length_m':span,'capacity_slots':storage,'headway_s':h,'mean_extra_wait_min':float(waits.mean()),'p95_extra_wait_min':float(np.quantile(waits,.95)),'max_extra_wait_min':float(waits.max()),'total_truck_delay_min':float(waits.sum()),'finished':len(r['vehicles']),'audit_passed':r['audit']['passed']}
  rows.append(row);records[rid+'|'+name]=r
with (P/'traffic_single_corridor_sensitivity.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
(P/'traffic_single_corridor_sensitivity.json').write_text(json.dumps({'status':'engineering_fixed_demand_only','rows':rows,'production_runs':0,'baseline_reruns':0,'source_run':'34ef128f101e43c5bbccaba24811df18','limitations':__doc__},ensure_ascii=False,indent=2),encoding='utf8')
import gzip
with gzip.open(P/'traffic_single_corridor_timelines.json.gz','wt',encoding='utf8') as f:json.dump(records,f)
print(json.dumps(rows,indent=2))

"""Coverage and leave-vehicle/day stability; no energy-label retraining."""
from pathlib import Path
from collections import defaultdict
import json,gzip,warnings
import pandas as pd
import numpy as np
from scipy.cluster.vq import kmeans2
P=Path(__file__).resolve().parent;R=P.parent
full=pd.read_csv(P/'observed_road_clusters.csv');keys=['block_id','direction','payload_state'];feat=['speed_median_mps','speed_iqr_mps','turn_median_deg']
d=pd.read_csv(P/'observed_road_intervals.csv.gz');d=d.loc[(d.speed_mps>=.5)&(d.gps_speed_mps>=.5)&(d.ambiguous_parallel==0)&(d.near_task_endpoint==0)]
med=full[feat].median().to_numpy();scale=np.maximum((full[feat].quantile(.75)-full[feat].quantile(.25)).to_numpy(),1e-6)
def aggregate(dd):
 g=dd.groupby(keys);z=g.agg(n=('task_id','size'),tasks=('task_id','nunique'),vehicles=('vehicle','nunique'),dates=('date','nunique'),speed_median_mps=('speed_mps','median'),turn_median_deg=('turn_deg','median'));z['speed_iqr_mps']=g.speed_mps.quantile(.75)-g.speed_mps.quantile(.25);return z.reset_index()
def ari(a,b):
 _,a=np.unique(a,return_inverse=True);_,b=np.unique(b,return_inverse=True);t=np.zeros((max(a)+1,max(b)+1));np.add.at(t,(a,b),1);comb=lambda z:np.sum(z*(z-1)/2);n=len(a);x,y=comb(t.sum(axis=0)),comb(t.sum(axis=1));e=x*y/(n*(n-1)/2);den=(x+y)/2-e;return float((comb(t)-e)/den) if den else 1.
def fit(z):
 best=None
 for seed in range(12):
  with warnings.catch_warnings():warnings.simplefilter('ignore');c,l=kmeans2(z,2,minit='++',iter=100,seed=800+seed)
  loss=np.sum((z-c[l])**2)
  if len(np.unique(l))==2 and (best is None or loss<best[0]):best=(loss,c,l)
 return best[2]
checks=[]
vehicles=sorted(d.vehicle.unique());dates=sorted(d.date.unique())
for label,dd in [('leave_vehicle_'+v,d.loc[d.vehicle!=v]) for v in vehicles]+[('first_half_dates',d.loc[d.date.isin(dates[:len(dates)//2])]),('last_half_dates',d.loc[d.date.isin(dates[len(dates)//2:])])]:
 a=aggregate(dd);a=a.loc[(a.tasks>=10)&(a.vehicles>=2)&(a.dates>=3)&(a.n>=20)];join=full.merge(a,on=keys,suffixes=('','_subset'));z=(join[[f+'_subset' for f in feat]].to_numpy()-med)/scale
 checks.append({'subset':label,'shared_rows':len(join),'ari_to_full_month':ari(join.cluster.to_numpy(),fit(z))});print(checks[-1],flush=True)
lookup={(r.block_id,r.direction,r.payload_state):int(r.cluster) for r in full.itertuples()};support=defaultdict(float);byload=defaultdict(lambda:defaultdict(float));taskcount=0
with gzip.open(R/'operations_rebuild_20261014/data/task_records.jsonl.gz','rt',encoding='utf8') as f:
 for line in f:
  r=json.loads(line)
  if not r['valid_for_model']:continue
  taskcount+=1
  for key,km in r['hist']['30'].items():
   sid,direction=key.rsplit('|',1);lane,seq=sid.rsplit('_S',1);block=lane+f'_B{int(seq)//5:04d}';c=lookup.get((block,direction,r['payload_state']));label=f'C{c}' if c is not None else 'unassigned'
   support[label]+=km;byload[r['payload_state']][label]+=km
total=sum(support.values());report={'status':'descriptive_stability_and_observed_distance_coverage','checks':checks,'valid_tasks':taskcount,'task_matched_distance_km_by_label':dict(support),'covered_matched_distance_fraction':1-support['unassigned']/total,'by_payload':{k:dict(v) for k,v in byload.items()},'warning':'Coverage is historic matched travelled distance, not fraction of expanded mine length. Cluster labels do not carry across unobserved new roads automatically.'}
(P/'cluster_transferability_checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps({k:v for k,v in report.items() if k!='checks'},indent=2))

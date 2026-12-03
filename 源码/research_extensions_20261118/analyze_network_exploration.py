"""Summarize the frozen new-environment exploration without legacy comparators."""
from pathlib import Path
from collections import defaultdict,Counter
import json,gzip,csv,math,statistics,sys
import numpy as np
from verify_network_archive import audit
P=Path(__file__).resolve().parent;plan=json.loads((P/'network_exploration_plan.json').read_text(encoding='utf8'));partial='--partial' in sys.argv
rows=[];verification=[];details={};missing=[]
for j in plan['jobs']:
 key=f'mixed_{j["mode"]}_{j["narrow_m"]:g}m_q{j["fraction"]:g}_n100_s{j["seed"]}_T1260';file=P/'network_runs/v3'/(key+'.json.gz')
 if not file.exists():missing.append(key);continue
 with gzip.open(file,'rt',encoding='utf8') as f:d=json.load(f)
 assert d['implementation_sha256']==plan['code_sha256']
 verified=audit(file);verification.append(verified);params=d['parameters'];T=d['shift_min']*60
 busy=defaultdict(float)
 for z in d['services']:
  if z['end_s'] is not None:busy[z['resource']]+=max(0,min(T,z['end_s'])-min(T,z['start_s']))
 manifest=json.loads((P/'network_model_manifests'/f'{j["mode"]}_{j["narrow_m"]}.json').read_text(encoding='utf8'));loaders=[f['id'] for f in manifest['facilities'] if f['type'] in ['coal_shovel','overburden_shovel']]
 utilization=np.array([busy.get(fid,0)/T for fid in loaders]);row={'mode':j['mode'],'narrow_m':j['narrow_m'],'fraction':j['fraction'],'seed':j['seed'],'audit_passed':d['audit']['passed'],'external_audit_passed':verified['passed'],'loader_mean_utilization':float(utilization.mean()),'loader_min_utilization':float(utilization.min()),'loader_max_utilization':float(utilization.max()),**d['kpi']}
 # Monetary re-evaluation on the same archived movement, without resimulation.
 # beta=0 recovers distance-related wear. beta=1/2 add a supra-reference speed
 # penalty. Expected repair is kept separate from simulated production.
 damage_base=damage_extra=exposure=0.
 edges={(e['road'],e['direction']):e for e in manifest['edges']}
 for z in d['road_events']:
  if z['exit_s'] is None:continue
  e=edges[(z['road'],z['direction'])];km=e['length_m']/1000;mass_ratio=(58+z['payload_t'])/145;speed=z['realized_speed_mps']*3.6
  damage_base+=2*km*mass_ratio**2;damage_extra+=2*km*mass_ratio**2*max(0,speed/20-1)**2
  exposure+=(z['free_exit_s']-z['entry_s'])/3600*mass_ratio**2*(speed/20)**2
 assert abs(damage_base-d['kpi']['wear_scenario_cny'])<1e-5,'wear time/distance conversion mismatch'
 # First-failure expected exposure aggregated per truck rather than treating
 # every road event as an independent Bernoulli failure.
 truck_exposure=defaultdict(float)
 for z in d['road_events']:
  if z['exit_s'] is not None:truck_exposure[z['physical_vehicle']]+=(z['free_exit_s']-z['entry_s'])/3600*((58+z['payload_t'])/145)**2*(z['realized_speed_mps']*3.6/20)**2
 for rate in [0,.0025,.01]:
  failures=sum(-math.expm1(-rate*x) for x in truck_exposure.values());expected_repair=failures*5000;downtime_h=failures*4
  for beta in [0,1,2]:
   # The whole fixed shift already includes every truck's occupied hours.
   # Do not add those same within-shift downtime hours a second time. Expected
   # downtime remains a separate capacity-risk indicator, not simulated loss.
   conditional=d['kpi']['conditional_cost_cny']-d['kpi']['wear_scenario_cny']+damage_base+beta*damage_extra+expected_repair
   row[f'cost_beta{beta}_hazard{rate:g}_cny_per_t']=conditional/d['kpi']['total_tons']
  row[f'expected_failures_hazard{rate:g}']=failures;row[f'expected_downtime_hazard{rate:g}_h']=downtime_h
 rows.append(row);details[(j['mode'],j['narrow_m'],j['fraction'],j['seed'])]=d
if missing and not partial:raise RuntimeError(f'Not complete: {len(missing)} missing. No partial final summary written.')
if not rows:raise RuntimeError('no completed records')
fields=list(rows[0])
with (P/('network_exploration_partial.csv' if partial else 'network_exploration_metrics.csv')).open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
groups=defaultdict(list)
for r in rows:groups[(r['mode'],r['narrow_m'],r['fraction'])].append(r)
summary=[]
numeric=[k for k,v in rows[0].items() if isinstance(v,(int,float)) and k not in ['mode','narrow_m','fraction','seed','audit_passed','external_audit_passed','wall_seconds']]
for (mode,length,q),rr in groups.items():
 s={'mode':mode,'narrow_m':length,'fraction':q,'n_runs':len(rr),'audits_passed':sum(r['external_audit_passed'] for r in rr)}
 for key in numeric:
  vals=[r[key] for r in rr if r[key] is not None]
  s[key+'_mean']=float(np.mean(vals)) if vals else None;s[key+'_min']=min(vals) if vals else None;s[key+'_max']=max(vals) if vals else None
 summary.append(s)
pairs=[]
for q in [.5,.7,.85,1]:
 for mode,length in [('narrow',300),('narrow',100),('free',300)]:
  rr=[]
  for seed in [20883001,20883002,20883003]:
   a=next((r for r in rows if r['mode']=='ordinary' and r['fraction']==q and r['seed']==seed),None);b=next((r for r in rows if r['mode']==mode and r['narrow_m']==length and r['fraction']==q and r['seed']==seed),None)
   if a and b:rr.append({'seed':seed,**{key:b[key]-a[key] for key in ['total_tons','coal_tons','spoil_tons','conditional_cny_per_t','traffic_wait_truck_min','loading_wait_truck_min','swaps','min_swap_arrival_soc'] if a[key] is not None and b[key] is not None}})
  if rr:pairs.append({'mode_vs_ordinary':mode,'narrow_m':length,'fraction':q,'paired_runs':len(rr),'differences':rr,'mean_difference':{key:float(np.mean([r[key] for r in rr])) for key in rr[0] if key!='seed'}})
report={'status':'partial_exploration' if missing else 'completed_exploration_not_confirmatory','planned':len(plan['jobs']),'completed':len(rows),'missing':missing,'external_audits_passed':sum(v['passed'] for v in verification),'groups':summary,'paired_physical_effects':pairs,'scope':'Three exploration seeds, new fixed reference controller. No legacy strategy comparison or new independent confirmation. Risk costs are post-hoc expectations, not simulated failures. Fixed-shift occupied downtime is not charged twice.'}
out='network_exploration_partial_summary.json' if partial else 'network_exploration_summary.json';(P/out).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
if not partial:
 ad=P/'network_archive_verification';ad.mkdir(exist_ok=True)
 for v in verification:(ad/(Path(v['file']).stem+'.audit.json')).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({'planned':len(plan['jobs']),'completed':len(rows),'missing':len(missing),'external_audits_passed':sum(v['passed'] for v in verification),'groups':[{k:r[k] for k in ['mode','narrow_m','fraction','n_runs','audits_passed','total_tons_mean','coal_tons_mean','spoil_tons_mean','conditional_cny_per_t_mean']} for r in summary]},ensure_ascii=False,indent=2))

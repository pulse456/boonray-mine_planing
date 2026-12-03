"""Explicit expected-failure sensitivity; no empirical hazard is claimed."""
from pathlib import Path
import csv,json,math
from collections import Counter
P=Path(__file__).resolve().parent
base=list(csv.DictReader((P/'payload_cost_sensitivity.csv').open(encoding='utf-8-sig')))
base=[{k:float(v) for k,v in r.items()} for r in base if float(r['wear_load_exponent'])==2 and float(r['wear_speed_exponent'])==1 and float(r['wear_multiplier'])==1 and any(abs(float(r['payload_t'])-q)<1e-6 for q in [43.5,60.9,73.95,87])]
assert len(base)==20
config={'status':'hypothetical_risk_sensitivity','currency':'CNY','price_year':2026,'reference_failure_rate_per_moving_h':[0,.001,.005,.01],'load_exponent':[1,2,4],'direct_repair_cny':[1000,5000,20000],'repair_duration_h':[1,4,12],
 'assumption':'Effective cycle exposure = empty moving hours*(58/145)^p + loaded moving hours*((58+q)/145)^p. A first-failure Bernoulli approximation uses 1-exp(-lambda*exposure).',
 'not_measured':['failure rate','load exponent','repair cost','repair duration'],
 'double_count_rule':'Charge direct repair and occupied vehicle time during downtime. Reduce capacity by expected downtime. Do not also add lost-output revenue to this cost.'}
(P/'payload_failure_risk_scenario.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf8')
# Obtain leg times from the same isolated physical calculation, without importing
# and re-executing the authoring script. Recorded aggregate rows contain loaded
# speed; the empty leg has mass 58 t and opposite grade, solved here identically.
def empty_hours(grade):
 theta=math.atan(-grade/100);v=25/3.6
 def force(x):return 58000*9.81*(.02*math.cos(theta)+math.sin(theta))+.5*1.2*12*x*x
 if force(v)*v>600000:
  lo,hi=0,v
  for _ in range(60):
   mid=(lo+hi)/2
   if force(mid)*mid>600000:hi=mid
   else:lo=mid
  v=(lo+hi)/2
 return 4000/v/3600
rows=[];winners=[]
for rate in config['reference_failure_rate_per_moving_h']:
 for p in config['load_exponent']:
  for repair in config['direct_repair_cny']:
   for duration in config['repair_duration_h']:
    for grade in [-8,-4,0,4,8]:
     rr=[]
     for b in [r for r in base if r['loaded_grade_pct']==grade]:
      q=b['payload_t'];exposure=empty_hours(grade)*(58/145)**p+(4/b['loaded_speed_kmh'])*((58+q)/145)**p
      prob=-math.expm1(-rate*exposure);extra_h=prob*duration;direct=prob*repair;occupied=extra_h*180
      total=b['cycle_cny']+direct+occupied;hours=b['cycle_h']+extra_h
      r={'payload_t':q,'loaded_grade_pct':grade,'reference_hazard_per_h':rate,'load_hazard_exponent':p,'repair_cny':repair,'repair_h':duration,'cycle_failure_probability':prob,'expected_direct_repair_cny':direct,'expected_downtime_h':extra_h,'expected_occupied_downtime_cny':occupied,'conditional_cycle_cny':total,'conditional_cny_per_t':total/q,'effective_t_per_truck_h':q/hours}
      assert 0<=prob<1 and total>=b['cycle_cny'] and hours>=b['cycle_h']
      if rate==0:assert abs(total-b['cycle_cny'])<1e-9
      rows.append(r);rr.append(r)
     winners.append(min(rr,key=lambda r:r['conditional_cny_per_t'])['payload_t'])
with (P/'payload_failure_risk_sensitivity.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
report={'status':'expected_cost_capacity_sensitivity_not_production_simulation','rows':len(rows),'scenarios':len(winners),'best_payload_counts':dict(Counter(str(round(q,2)) for q in winners)),'probability_range':[min(r['cycle_failure_probability'] for r in rows),max(r['cycle_failure_probability'] for r in rows)],'checks':['zero hazard exactly recovers base cost','probability range valid','repair and downtime costs nonnegative','lost production revenue not double counted'],
 'limits':['Hypothesized failure response is not fitted to DN145.','First-failure expectation omits multiple repairs and queue feedback.','Material volume and component ratings still require separate constraints.','No strategy or fleet throughput comparison.']}
(P/'payload_failure_risk_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,indent=2))

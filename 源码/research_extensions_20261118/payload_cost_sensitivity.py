"""Transparent synthetic one-vehicle cycle sensitivity, NOT mine calibration.

Purpose: test whether half-load economics follows from assumptions. All prices,
wear elasticities, power and efficiency are scenario inputs, not DN145 field
measurements. Manufacturer mass/battery/box dimensions are used as references.
"""
from pathlib import Path
import math,json,csv
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
P=Path(__file__).resolve().parent
config={'schema':'payload-cost-research-scenario.v1','currency':'CNY','price_year':2026,'price_evidence':'illustrative sensitivity, not supplier quotations',
 'manufacturer_reference':{'url':'https://en.boonray.com/p/zccp.html','curb_mass_t':58,'gross_mass_t':145,'battery_kwh':800,'box_volume_m3':55},
 'temporary_payload_upper_t':87,'old_100t_runs_changed':False,
 'physical_scenario':{'one_way_distance_km':4,'empty_target_kmh':25,'loaded_target_kmh':20,'rolling_coefficient':.02,'traction_efficiency':.9,'regen_efficiency':.6,'aux_kw':8,'CdA_m2':12,'air_density_kg_m3':1.2,'power_kw':600,'loading_setup_min':.5,'loading_t_per_min':25,'unloading_min':2.3,'charge_minutes_0_to_100':75,'swap_min':6,'usable_soc_pp':60},
 'cost_scenario':{'electricity_cny_per_kwh':.8,'occupancy_cny_per_h':180,'swap_service_cny':60,'tyre_count_assumed':10,'tyre_price_cny':8000,'reference_tyre_life_h':4000,'other_wear_cny_per_reference_h':20,'reference_speed_kmh':20},
 'sensitivity':{'grade_loaded_pct':[-8,-4,0,4,8],'power_kw':[400,600,800],'rolling_coefficient':[.01,.02,.04],'wear_load_exponent':[0,1,2,4],'wear_speed_exponent':[0,1,2],'wear_multiplier':[0,.5,1,2,4],'tyre_price_cny':[4000,8000,12000],'reference_tyre_life_h':[2000,4000,6000],'bulk_density_t_per_m3':[.9,1.4,1.8]},
 'scope':['Empty and loaded legs have opposite equal grade; net altitude change of a cycle is zero.','No queue, following, breakdown, discrete bucket or dynamic dispatch in this initial calculation.','No measured mining payload-energy or tyre life calibration.','Amortized charging time is turnover demand, not an added vehicle stop; only swap service occupies truck time.','Tyre count is assumed, pending confirmation; generic tyre load ratings cannot certify DN145 compatibility.']}
(P/'payload_cost_scenario.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf8')
def leg(q,grade,loaded,power=None,rolling=None):
 p=config['physical_scenario'];mass=(58+q)*1000;speed=(p['loaded_target_kmh'] if loaded else p['empty_target_kmh'])/3.6;distance=p['one_way_distance_km']*1000
 rolling=p['rolling_coefficient'] if rolling is None else rolling;power=p['power_kw'] if power is None else power
 theta=math.atan(grade/100)
 def force(v):return mass*9.81*(rolling*math.cos(theta)+math.sin(theta))+.5*p['air_density_kg_m3']*p['CdA_m2']*v*v
 if force(speed)>0 and force(speed)*speed>power*1000:
  lo,hi=0.,speed
  for _ in range(60):
   mid=(lo+hi)/2
   if force(mid)*mid>power*1000:hi=mid
   else:lo=mid
  speed=(lo+hi)/2
 sec=distance/speed;work=force(speed)*distance/3600000
 electric=work/p['traction_efficiency'] if work>=0 else work*p['regen_efficiency']
 electric+=p['aux_kw']*sec/3600
 return {'duration_h':sec/3600,'energy_kwh':electric,'speed_kmh':speed*3.6}
def cycle(q,grade,exp=2,speedexp=1,mult=1,power=None,rolling=None,tyre_price=None,tyre_life=None):
 p=config['physical_scenario'];c=config['cost_scenario'];empty=leg(0,-grade,False,power,rolling);full=leg(q,grade,True,power,rolling)
 energy=empty['energy_kwh']+full['energy_kwh'];assert energy>0
 # Expected swaps per cycle, not integer event simulation. Battery recharge
 # demand is computed separately and is not charged as truck idle time.
 swaps=energy/(800*p['usable_soc_pp']/100);handling=(p['loading_setup_min']+q/p['loading_t_per_min']+p['unloading_min'])/60
 hours=empty['duration_h']+full['duration_h']+handling+swaps*p['swap_min']/60
 tyre_price=c['tyre_price_cny'] if tyre_price is None else tyre_price;tyre_life=c['reference_tyre_life_h'] if tyre_life is None else tyre_life
 wear_base=c['tyre_count_assumed']*tyre_price/tyre_life+c['other_wear_cny_per_reference_h']
 # Reference is 145 t total moving mass. No stress discontinuity at 87 t is
 # asserted; exponents are sensitivity hypotheses, not a fatigue law.
 damage=sum(z['duration_h']*((58+m)/145)**exp*(z['speed_kmh']/c['reference_speed_kmh'])**speedexp for m,z in [(0,empty),(q,full)])
 wear=wear_base*damage*mult;occupancy=hours*c['occupancy_cny_per_h'];electric=energy*c['electricity_cny_per_kwh'];swap=swaps*c['swap_service_cny'];total=wear+occupancy+electric+swap
 return {'payload_t':q,'loaded_grade_pct':grade,'wear_load_exponent':exp,'wear_speed_exponent':speedexp,'wear_multiplier':mult,'power_kw':power or p['power_kw'],'rolling_coefficient':rolling if rolling is not None else p['rolling_coefficient'],'tyre_price_cny':tyre_price,'reference_tyre_life_h':tyre_life,'cycle_h':hours,'cycle_energy_kwh':energy,'loaded_speed_kmh':full['speed_kmh'],'expected_swaps_per_cycle':swaps,'station_charge_channel_h_per_cycle':energy/800*75/60,'wear_cny':wear,'occupancy_cny':occupancy,'electricity_cny':electric,'swap_cny':swap,'cycle_cny':total,'cny_per_t':total/q,'tons_per_truck_h':q/hours}
levels=np.arange(43.5,87.0001,2.175);rows=[]
for grade in [-8,-4,0,4,8]:
 for exp in [0,1,2,4]:
  for mult in [0,.5,1,2,4]:
   rows.extend(cycle(float(q),grade,exp,1,mult) for q in levels)
with (P/'payload_cost_sensitivity.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
optimal=[]
for grade in [-8,-4,0,4,8]:
 for exp in [0,1,2,4]:
  for mult in [0,.5,1,2,4]:
   rr=[r for r in rows if r['loaded_grade_pct']==grade and r['wear_load_exponent']==exp and r['wear_multiplier']==mult];best=min(rr,key=lambda r:r['cny_per_t']);optimal.append({'grade_pct':grade,'load_exponent':exp,'wear_multiplier':mult,'minimum_cny_per_t_payload_t':best['payload_t'],'minimum_cny_per_t':best['cny_per_t']})
checks={}
assert leg(87,8,True,400)['speed_kmh']<leg(87,8,True,800)['speed_kmh'];checks['power_limit_reduces_uphill_speed']=True
assert cycle(87,8)['cycle_energy_kwh']>cycle(87,0)['cycle_energy_kwh'];checks['climb_recovery_roundtrip_losses']=True
assert all(r['payload_t']<=87.000001 for r in rows);checks['no_overload_operating_recommendation']=True
assert all(r['station_charge_channel_h_per_cycle']>0 for r in rows);checks['charging_resource_demand_separate_from_truck_time']=True
break_even=[]
for grade in [-8,-4,0,4,8]:
 full=cycle(87,grade)
 for smaller in [43.5,60.9,73.95]:
  small=cycle(smaller,grade)
  # How much EXTRA direct repair/wear risk per full cycle, beyond the already
  # included illustrative costs, would reverse the per-tonne ranking?
  threshold=87/smaller*small['cycle_cny']-full['cycle_cny']
  break_even.append({'loaded_grade_pct':grade,'smaller_payload_t':smaller,'full_payload_t':87,'extra_full_cycle_cny_to_tie_smaller':threshold,'scope':'All base prices and wear parameters are illustrative. Not an estimated breakdown cost.'})
overload=[]
for pct in [1.05,1.10]:
 for grade in [0,4,8]:
  r=cycle(87*pct,grade);r.update({'within_temporary_mass_limit':False,'operating_recommendation':False,'status':'hypothetical_exceedance_only_no_manufacturer_authorization'});overload.append(r)
factorial=[];factorial_optima=[]
for grade in [-8,-4,0,4,8]:
 for power in [400,600,800]:
  for rolling in [.01,.02,.04]:
   for price in [4000,8000,12000]:
    for life in [2000,4000,6000]:
     rr=[cycle(q,grade,power=power,rolling=rolling,tyre_price=price,tyre_life=life) for q in [43.5,60.9,73.95,87]];factorial.extend(rr)
     winner=min(rr,key=lambda r:r['cny_per_t']);factorial_optima.append({'grade_pct':grade,'power_kw':power,'rolling':rolling,'tyre_price_cny':price,'life_h':life,'best_payload_t_among_four_levels':winner['payload_t']})
with (P/'payload_cost_physical_price_factorial.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(factorial[0]));w.writeheader();w.writerows(factorial)
report={'status':'synthetic_cycle_sensitivity_not_mine_result','evaluated_rows':len(rows),'physical_price_factorial_rows':len(factorial),'physical_price_scenarios':len(factorial_optima),'factorial_optimal_load_counts':{str(q):sum(r['best_payload_t_among_four_levels']==q for r in factorial_optima) for q in [43.5,60.9,73.95,87]},'checks':checks,'optimal_by_scenario':optimal,'volume_limited_upper_t':{str(rho):min(87,55*rho) for rho in config['sensitivity']['bulk_density_t_per_m3']},'minimum_density_to_reach_87t_in_55m3':87/55,'break_even_extra_costs':break_even,'hypothetical_overload_excluded_from_recommendations':overload,'baseline_reruns':0,'production_runs':0}
(P/'payload_cost_sensitivity_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none','pdf.fonttype':42})
fig,axs=plt.subplots(1,3,figsize=(14,4.7),layout='constrained');cols=['#386985','#bb7039','#438879','#9276a5','#af5257']
for grade,col in zip([-8,-4,0,4,8],cols):
 rr=[r for r in rows if r['loaded_grade_pct']==grade and r['wear_load_exponent']==2 and r['wear_multiplier']==1]
 axs[0].plot([r['payload_t'] for r in rr],[r['cny_per_t'] for r in rr],color=col,label=f'{grade:+d}%')
 axs[1].plot([r['payload_t'] for r in rr],[r['tons_per_truck_h'] for r in rr],color=col,label=f'{grade:+d}%')
axs[0].set_title('(a) Conditional unit cost');axs[0].set_ylabel('Illustrative CNY/t');axs[0].legend(title='Loaded-leg grade',fontsize=8,frameon=False)
axs[1].set_title('(b) Isolated cycle capacity');axs[1].set_ylabel('t / truck-hour')
for mult,col in zip([0,.5,1,2,4],cols):
 rr=[r for r in rows if r['loaded_grade_pct']==4 and r['wear_load_exponent']==4 and r['wear_multiplier']==mult]
 axs[2].plot([r['payload_t'] for r in rr],[r['cny_per_t'] for r in rr],color=col,label=f'{mult:g}x')
axs[2].set_title('(c) Nonlinear-wear sensitivity (+4%)');axs[2].set_ylabel('Illustrative CNY/t');axs[2].legend(title='Wear-cost scale',frameon=False,fontsize=8)
for ax in axs:ax.set_xlabel('Payload (t), temporary ceiling 87 t');ax.grid(alpha=.2)
fig.suptitle('Scenario calculation: prices and wear laws are assumptions',fontsize=15,fontweight='bold');fig.get_layout_engine().set(rect=(0,.1,1,.86));fig.text(.5,.025,'4 km loaded + 4 km empty. No production queues or failures. Results test assumptions, not enterprise profitability.\nMaterial box-volume limits must also be applied. Old 100 t experiments remain unchanged.',ha='center',fontsize=9)
for ext in ['png','svg','pdf']:fig.savefig(P/f'payload_cost_sensitivity.{ext}',dpi=220)
print(json.dumps({'rows':len(rows),'checks':checks,'interior_minima_in_test_grid':sum(43.5<x['minimum_cny_per_t_payload_t']<86.999 for x in optimal),'volume_limits':report['volume_limited_upper_t']},indent=2))

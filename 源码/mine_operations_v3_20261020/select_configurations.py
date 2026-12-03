"""Exploration-only candidate selection. Confirmation seeds are never read here."""
from pathlib import Path
from collections import defaultdict,Counter
import json,statistics,math
from operations_engine import OperatingEngine
W=Path(__file__).resolve().parent
PROFILE_BASE={'energy':1.,'vehicle_hour':10.,'shovel_hour':100.,'station_hour':20.,'turnover_slot_hour':2.,'swap_event':20.}
PROFILES={'illustrative_reference':PROFILE_BASE,**{f'{name}_{factor}':{**PROFILE_BASE,name:PROFILE_BASE[name]*factor} for name in ['energy','vehicle_hour','turnover_slot_hour'] for factor in [.5,2.]}}
GOALS=[{'total_tons':q} for q in [100000,150000,180000,200000,210000]]+[{'coal_tons':50000,'spoil_tons':90000},{'coal_tons':60000,'spoil_tons':100000}]

def cost(r,prices):
    p=r['parameters'];k=r['kpi'];h=p['shift_min']/60
    return prices['energy']*k['equivalent_energy_kwh_assumed']+h*(prices['vehicle_hour']*p['truck_count']+prices['shovel_hour']*p['shovel_count']+prices['station_hour']*p['station_count']+prices['turnover_slot_hour']*p['station_count']*p['battery_packs_per_station'])+prices['swap_event']*k['swap_count']

def read_stage(name):
    pointer=json.loads((W/f'results/{name}_latest.json').read_text(encoding='utf-8'))
    data=json.loads((W/'results'/pointer['path']).read_text(encoding='utf-8'))
    return data

def resource(p):return {k:p[k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']}
def rid(p):return tuple(resource(p).values())

def main():
    grid=read_stage('grid');fleet=read_stage('fleet');engine=OperatingEngine()
    assert grid['design']['model_sha256']==fleet['design']['model_sha256']==engine.table_hash
    assert all(r['parameters']['seed'] in range(20281001,20281006) for d in [grid,fleet] for r in d['runs'])
    groups=defaultdict(list)
    for r in grid['runs']+fleet['runs']:groups[(rid(r['parameters']),r['parameters']['policy'])].append(r)
    groups={k:list({r['parameters']['seed']:r for r in v}.values()) for k,v in groups.items()}
    qualified={k:rr for k,rr in groups.items() if len(rr)==5 and all(r['physical_audit']['passed'] for r in rr)}
    wins=Counter();decisions=[]
    for pname,prices in PROFILES.items():
        for goal in GOALS:
            candidates=[(statistics.mean(cost(r,prices) for r in rr),key) for key,rr in qualified.items() if all(all(r['kpi'][k]>=v for k,v in goal.items()) for r in rr)]
            chosen=min(candidates) if candidates else None
            if chosen:wins[chosen[1][0]]+=1
            decisions.append({'price_profile':pname,'goal':goal,'selected':{'configuration':dict(zip(['truck_count','shovel_count','station_count','battery_packs_per_station'],chosen[1][0])),'policy':chosen[1][1],'cost':chosen[0]} if chosen else None})
    ordered=[]
    # Include the nominal configuration and the high-throughput physical candidate.
    def add(p):
        item=resource(p)
        if item not in ordered:ordered.append(item)
    add({'truck_count':100,'shovel_count':10,'station_count':5,'battery_packs_per_station':5})
    if qualified:
        best=max(qualified,key=lambda k:statistics.mean(r['kpi']['total_tons'] for r in qualified[k]))
        add(dict(zip(['truck_count','shovel_count','station_count','battery_packs_per_station'],best[0])))
    for config,weight in sorted(wins.items(),key=lambda x:(-x[1],x[0])):
        if len(ordered)<10:add(dict(zip(['truck_count','shovel_count','station_count','battery_packs_per_station'],config)))
    # Fill by diverse throughput levels among feasible exploration configurations.
    byq=sorted(qualified,key=lambda k:statistics.mean(r['kpi']['total_tons'] for r in qualified[k]))
    for fraction in [.25,.5,.75,0,1,.125,.375,.625,.875]:
        if byq and len(ordered)<10:
            key=byq[round(fraction*(len(byq)-1))]
            add(dict(zip(['truck_count','shovel_count','station_count','battery_packs_per_station'],key[0])))
    reference=grid['design']['jobs'][0]['parameters']
    out={'model_sha256':engine.table_hash,'selection_scope':'five exploration seeds only; no confirmation outcomes read','charge_reference_soc_pct':reference['charge_reference_soc_pct'],'charge_reference_minutes':reference['charge_reference_minutes'],'fee_profiles_are_illustrative_not_empirical':True,'turnover_slot_fee_scope':'spare pack plus associated charger/capacity allowance, not a measured rental tariff','price_profiles':PROFILES,'goals':GOALS,'exploration_winners':decisions,'qualified_exploration_policy_configurations':len(qualified),'configurations':ordered}
    (W/'results/selected_configurations.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'selected_configurations':len(ordered),'confirmation_runs':len(ordered)*40,'extra_four_policy_crosscheck_runs':min(3,len(ordered))*40},ensure_ascii=False))

if __name__=='__main__':main()

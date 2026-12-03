"""Postprocess stopped trucks without changing or completing their archived runs."""
from pathlib import Path
from collections import defaultdict,Counter
import json
from operations_engine import OperatingEngine
from replay_io import load
W=Path(__file__).resolve().parent

def main():
    ptr=json.loads((W/'results/benchmark_latest.json').read_text())
    data=json.loads((W/'results'/ptr['path']).read_text(encoding='utf-8'))
    engine=OperatingEngine();assert engine.table_hash==data['design']['model_sha256']
    allrows=[];summary={}
    for row in data['runs']:
        if row['physical_audit']['passed']:continue
        log=load(W/row['replay_file']);p=row['parameters'];end=log['shift_min']
        for e in log['hard_constraint_events']:
            tid=e['truck_id'];initial=log['initial_trucks'][tid];typ=initial['truck_type'];home=initial['home_parking_id']
            now=e['time'];soc=e['soc_pct'];loc=e['location_id']
            direct=engine.network.shortest_route(loc,home,typ,'empty')
            home_soc=soc-direct.soc_delta_pct*p['executed_energy_factor']
            stations=[]
            for f in engine.network.mine['facilities']:
                if f['type']!='swap_station':continue
                active=[x for x in engine.network.mine['facilities'] if x['type']=='swap_station'][:p['station_count']]
                if f not in active:continue
                route=engine.network.shortest_route(loc,f['id'],typ,'empty')
                stations.append({'station':f['id'],'arrival_soc_pct':soc-route.soc_delta_pct*p['executed_energy_factor'],'arrival_time':now+route.travel_time_min})
            allrows.append({'group':row['group'],'policy':p['policy'],'seed':p['seed'],'truck_id':tid,'reason':e['reason'],'stop_time':now,'stop_soc_pct':soc,'home':home,'location':loc,'hypothetical_direct_home_soc_pct':home_soc,'hypothetical_direct_home_time':now+direct.travel_time_min,'direct_home_positive_and_within_shift':home_soc>0 and now+direct.travel_time_min<=end,'direct_home_19pct_and_within_shift':home_soc>=19 and now+direct.travel_time_min<=end,'any_station_positive_and_arrival_within_shift':any(s['arrival_soc_pct']>0 and s['arrival_time']<=end for s in stations),'hypothetical_station_arrivals':stations})
    for group in sorted({r['group'] for r in allrows}):
        summary[group]={}
        for policy in sorted({r['policy'] for r in allrows if r['group']==group}):
            rr=[r for r in allrows if r['group']==group and r['policy']==policy]
            summary[group][policy]={'stopped_trucks':len(rr),'reasons':dict(Counter(r['reason'] for r in rr)),**{key:sum(r[key] for r in rr) for key in ['direct_home_positive_and_within_shift','direct_home_19pct_and_within_shift','any_station_positive_and_arrival_within_shift']}}
    result={'model_sha256':engine.table_hash,'scope':'Counterfactual energy and direct travel only. Does not insert a rescue into the event timeline, allocate a charged pack, or prove swap-return scheduling feasibility. No archived result or audit changed.','summaries':summary,'trucks':allrows}
    (W/'results/analysis/stopped_truck_diagnostics.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False),flush=True)

if __name__=='__main__':main()

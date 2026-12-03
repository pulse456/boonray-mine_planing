"""Check frozen safe-stop states against existing routes; no policies changed."""
from pathlib import Path
from collections import Counter
import json,sys,statistics
from replay_io import load
from network import RealRouteNetwork
W=Path(__file__).resolve().parent

def main():
    sys.stdout.reconfigure(encoding='utf-8')
    d=json.loads((W/'results/operating_experiments.json').read_text(encoding='utf-8'))
    net=RealRouteNetwork(W/'runtime',W/'model/query_joint_shrinkage_100.json')
    stations=[f for f in net.facilities.values() if f['type']=='swap_station']
    print('station_count',len(stations))
    result={}
    for policy in ['fixed_0p050','ss_ambc']:
        counts=Counter();details=[]
        for r in d['runs']:
            if r['scenario_id']!='planned_energy_factor_0.9' or r['parameters']['policy']!=policy:continue
            log=load(W/'portable_case'/r['replay_file'])
            for ev in log['hard_constraint_events']:
                tid=ev['truck_id'];soc=ev['soc_pct'];loc=ev['location_id'];now=ev['time'];typ=log['initial_trucks'][tid]['truck_type'];home=log['initial_trucks'][tid]['home_parking_id']
                home_route=net.shortest_route(loc,home,typ,'empty')
                home_oktime=now+home_route.travel_time_min<=1260+1e-9
                swaps=[]
                for sta in stations:
                    rt=net.shortest_route(loc,sta['id'],typ,'empty');back=net.shortest_route(sta['id'],home,typ,'empty')
                    swaps.append({'station_id':sta['id'],'soc_need':rt.soc_delta_pct,'planned_arrival':soc-.9*rt.soc_delta_pct,'actual_arrival':soc-rt.soc_delta_pct,'optimistic_return_finish':now+rt.travel_time_min+9+back.travel_time_min,'distance_km':rt.distance_m/1000})
                min_swap=min(swaps,key=lambda a:a['soc_need'])
                flags={'planned_direct_arrival_ge19':home_oktime and soc-.9*home_route.soc_delta_pct>=19-1e-9,'planned_direct_arrival_ge21p5808':home_oktime and soc-.9*home_route.soc_delta_pct>=21.5808-1e-9,'actual_direct_arrival_ge19':home_oktime and soc-home_route.soc_delta_pct>=19-1e-9,'planned_swap_energy_reachable':any(s['planned_arrival']>=19-1e-9 for s in swaps),'actual_swap_energy_reachable':any(s['actual_arrival']>=19-1e-9 for s in swaps),'actual_swap_optimistic_return_feasible':any(s['actual_arrival']>=19-1e-9 and s['optimistic_return_finish']<=1260+1e-9 for s in swaps)}
                counts['total']+=1;counts.update(k for k,v in flags.items() if v)
                last=[t for t in log['trace_segments'] if t['truck_id']==tid and t['state'] in ['to_loader','loaded_haul']][-2:]
                predicted_end=soc+sum(t['realized_soc_delta_pct']-t['planned_soc_delta_pct'] for t in last)
                details.append({'seed':r['parameters']['seed'],'truck_id':tid,'time':now,'location':loc,'soc':soc,'home':home,'planned_direct_arrival':soc-.9*home_route.soc_delta_pct,'actual_direct_arrival':soc-home_route.soc_delta_pct,'home_distance_km':home_route.distance_m/1000,'home_finish':now+home_route.travel_time_min,'lowest_energy_swap':min_swap,'flags':flags,'previous_cycle_predicted_final_soc':predicted_end,'previous_cycle_predicted_min_swap_arrival':predicted_end-.9*min_swap['soc_need']})
        result[policy]={'counts':dict(counts),'details':details}
        print(policy,json.dumps(dict(counts)))
        print('FIRST',json.dumps(details[0],ensure_ascii=False))
        print('LOWEST_DIRECT_SAFETY_CASE',json.dumps(next((x for x in details if x['flags']['actual_direct_arrival_ge19']),None),ensure_ascii=False))
    (W/'results/fallback_diagnostic_analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()

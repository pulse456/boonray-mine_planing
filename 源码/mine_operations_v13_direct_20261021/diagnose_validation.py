"""Non-tuning diagnostic replay of the already failed validation seed.

Private calendar snapshots are post-hoc diagnostics only and never policy inputs.
"""
from pathlib import Path
import json
import study

W = Path(__file__).resolve().parent


def main():
    study.init('mixed')
    import direct_policy as dp
    from replay_io import load
    dp.TRAINING_SEED = None
    weights = study.read(W/'models/mixed_episode6.json')
    original = dp.DirectDispatcher.execute_assignment
    records = []
    def diagnostic(self, truck, action, now):
        rec = None
        if action['kind']=='swap' and now>1100:
            base = self.base
            station = action['station']
            with base.bounded_planning():
                route = base.apply_road_congestion(base.route(truck.loc_id,station.station_id,truck.truck_type,'empty'),now)
                wait = base.predicted_station_wait(station,now+route.travel_time_min)
                home = base.road_congestion_upper_bound(base.route(station.station_id,truck.home_parking_id,truck.truck_type,'empty'))
            rec = {'truck_id':truck.truck_id,'now':now,'station':station.station_id,
                   'soc':truck.soc,'bounded_travel':route.travel_time_min,'bounded_wait':wait,
                   'bounded_home_travel':home.travel_time_min,
                   'predicted_return_finish':now+route.travel_time_min+wait+base.swap_service_time+home.travel_time_min,
                   'public_station':base.public_station_state(station),
                   'private_station_diagnostic_only':[list(station.full_battery_ready),station.service_available_at],
                   'pending_at_station':[{k:v for k,v in p.items() if k in ['arrival','depart','planned_route_soc_pct','order']}
                       for p in base.pending_swap_arrivals.values() if p['station'].station_id==station.station_id]}
        result = original(self,truck,action,now)
        if rec:
            records.append(rec)
        return result
    dp.DirectDispatcher.execute_assignment = diagnostic
    r = study.invoke(20603002,weights,log=True)
    previous = study.read(W/'results/validation/mixed/6_20603002.json')
    assert r['kpi']['total_tons']==previous['kpi']['total_tons']
    assert r['replay_log']==load(W/previous['replay_file']), 'Diagnostic instrumentation altered execution'
    bad = {e['truck_id'] for e in r['replay_log']['hard_constraint_events']}
    output = {'not_an_additional_test':True,'validation_seed':20603002,'exact_replay_match':True,
              'records':[x for x in records if x['truck_id'] in bad],
              'hard_events':r['replay_log']['hard_constraint_events'],
              'charging_events':[e for e in r['replay_log']['charging_events'] if e['truck_id'] in bad]}
    study.write(W/'results/validation_failure_diagnostic.json',output)
    print(json.dumps(output),flush=True)


if __name__=='__main__':
    main()

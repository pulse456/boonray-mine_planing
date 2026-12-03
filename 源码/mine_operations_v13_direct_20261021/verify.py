"""Fresh-process pilot replay checks; failures are retained, not waived."""
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from collections import defaultdict
import hashlib
import json
import sys

W = Path(__file__).resolve().parent
P = W.parent/'mine_operations_v12_joint_20261021'


def read(p):
    return json.loads(Path(p).read_text(encoding='utf8'))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def worker(case):
    sys.path[:0] = [str(P/case),str(P)]
    from joint_engine import OperatingEngine
    from src.independent_audit import audit_serialized_log
    from replay_io import load
    from joint_fields import route_factor
    engine = OperatingEngine()
    rows = []
    for stage in ['validation','test']:
        for path in sorted((W/'results'/stage/case).glob('*.json')):
            r = read(path)
            logpath = W/r['replay_file']
            assert sha(logpath)==r['replay_sha256']
            log = load(logpath)
            sc = log['scenario']
            assert sc['risk_events']==[] and sc['soc_observation_error_pct']==0 and sc['charging_time_variation_pct']==0
            check = audit_serialized_log(log,engine.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
            assert check==r['audit']
            assert r['kpi']['mcf_solver_calls']==0
            streams = defaultdict(list)
            travel = 0
            for seg in log['trace_segments']:
                if seg['state'] in ['to_loader','loaded_haul','to_swap','returning']:
                    route = engine.network.shortest_route(seg['from'],seg['to'],seg['truck_type'],
                                 'loaded' if seg['state']=='loaded_haul' else 'empty')
                    at = seg['travel_departure_min']
                    expected = route.travel_time_min*route_factor(sc['joint_seed'],route,'forecast_travel',sc,at)
                    assert abs(seg['forecast_travel_time_min']-expected)<1e-6
                    actual = route.travel_time_min*route_factor(sc['joint_seed'],route,'execution_travel',sc,at)
                    # Legacy trace endpoints are rounded to .001 minute;
                    # departure metadata and forecast values are not rounded.
                    assert abs((seg['end']-seg['start'])-actual)<.0011
                    travel += 1
                if 'service_ordinal' in seg:
                    streams[(seg['state'],seg['target_id'])].append(seg['service_ordinal'])
            for key, values in streams.items():
                assert sorted(values)==list(range(len(values))), key
            failures = []
            for tid,t in log['final_trucks'].items():
                if t['location_id'] != log['initial_trucks'][tid]['home_parking_id']:
                    trace = [seg for seg in log['trace_segments'] if seg['truck_id']==tid]
                    failures.append({'truck_id':tid,'final':t,
                        'hard_events':[e for e in log['hard_constraint_events'] if e['truck_id']==tid],
                        'last_traces':trace[-6:]})
            rows.append({'case':case,'stage':stage,'seed':r['parameters']['seed'],'source':str(path.relative_to(W)),
                         'audit_passed':check['passed'],'violations':check['violations'],
                         'travel_records_checked':travel,'nonreturn_diagnostics':failures})
    return rows


def main():
    d = read(W/'inputs/design.json')
    assert not set(d['training_environment_seeds']+d['validation_seeds']) & set(d['paired_test_seeds'])
    assert all(sha(P/name)==digest for name,digest in d['parent_sha256'].items())
    assert all(sha(W/name)==digest for name,digest in d['source_sha256'].items())
    rows = []
    with ProcessPoolExecutor(max_workers=2) as pool:
        for f in as_completed([pool.submit(worker,case) for case in ['mixed','spoil']]):
            rows += f.result()
    out = {'verified_runs':len(rows),'test_runs':sum(r['stage']=='test' for r in rows),
           'test_audit_passed':sum(r['audit_passed'] for r in rows if r['stage']=='test'),
           'travel_records_checked':sum(r['travel_records_checked'] for r in rows),
           'parent_unchanged':True,'frozen_sources_match':True,'disjoint_seeds':True,'runs':rows}
    (W/'results/verification.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({k:v for k,v in out.items() if k!='runs'}))


if __name__=='__main__':
    main()

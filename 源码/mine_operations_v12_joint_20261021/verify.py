"""Fresh-process audit of all formal replays, manifests, and noise fields."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import hashlib
import json
import os
import sys
from collections import defaultdict

W=Path(__file__).resolve().parent
ENGINE=None
def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def init(case):
    global ENGINE
    sys.path[:0]=[str(W/case),str(W)]
    from joint_engine import OperatingEngine
    ENGINE=OperatingEngine()
def check(r):
    from replay_io import load
    from joint_fields import route_factor
    from src.independent_audit import audit_serialized_log
    path=W/r['replay_file'];assert sha(path)==r['replay_sha256']
    log=load(path);sc=log['scenario']
    audit=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==r['audit']
    assert sc['risk_events']==[] and sc['soc_observation_error_pct']==0 and sc['charging_time_variation_pct']==0
    seen=defaultdict(list);travel=0
    for s in log['trace_segments']:
        if s['state'] in ['to_loader','loaded_haul','to_swap','returning']:
            payload='loaded' if s['state']=='loaded_haul' else 'empty'
            route=ENGINE.network.shortest_route(s['from'],s['to'],s['truck_type'],payload)
            depart=float(s['travel_departure_min'])
            expected=route.travel_time_min*route_factor(sc['joint_seed'],route,'forecast_travel',sc,depart)
            assert abs(s['forecast_travel_time_min']-expected)<1e-6
            travel+=1
        if 'service_ordinal' in s:seen[(s['state'],s['target_id'])].append(int(s['service_ordinal']))
    for stream,values in seen.items():assert sorted(values)==list(range(len(values))),stream
    return {'case':r['case'],'policy':r['label'],'seed':r['parameters']['seed'],
            'configuration':[r['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']],
            'passed':audit['passed'],'travel_records_verified':travel,'noise_fields_verified':True}
def main():
    for name in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[name]='1'
    d=read(W/'inputs/design.json');rows=read(W/'results/completed.json')['runs']
    assert len(rows)==320
    assert all(sha(W/name)==digest for name,digest in d['source_hashes'].items())
    parent=W.parent/'mine_operations_v10_confirm_20261021'
    assert all(sha(parent/name)==digest for name,digest in d['parent_preservation'].items())
    assert not set(d['formal_seeds'])&set(d['training_seeds']+d['validation_seeds']+d['model_seeds'])
    results=[]
    for case in ['mixed','spoil']:
        with ProcessPoolExecutor(max_workers=6,initializer=init,initargs=(case,)) as pool:
            for f in as_completed([pool.submit(check,r) for r in rows if r['case']==case]):results.append(f.result())
    outcome={'verified_runs':len(results),'audit_passed':sum(r['passed'] for r in results),
             'travel_records_verified':sum(r['travel_records_verified'] for r in results),
             'source_hashes_match':True,'parents_unchanged':True,'disjoint_seeds':True,'runs':results}
    (W/'results/verification.json').write_text(json.dumps(outcome,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({k:v for k,v in outcome.items() if k!='runs'}),flush=True)
if __name__=='__main__':main()

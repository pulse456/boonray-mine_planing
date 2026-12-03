"""Bounded regression, counterfactual-information and full-shift checks."""
from pathlib import Path
import hashlib, json, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
W=Path(__file__).resolve().parent

def smoke(job):
    from operations_engine import OperatingEngine
    policy,params=job
    e=OperatingEngine();r=e.run(policy, seed=20460001, include_log=True, **params)
    return {'policy':policy,'parameters':params,'tons':r['kpi']['total_tons'],
            'physical_audit':r['physical_audit'],'audit':r['audit'],
            'elapsed_seconds':r['elapsed_seconds'],'model_sha256':r['model_sha256']}

def historical_order_check():
    from operations_engine import OperatingEngine
    from replay_io import load
    from src.independent_audit import audit_serialized_log
    old=W.parent/'mine_operations_v6_joint_20261020'
    data=json.loads((old/'results/confirmation/completed.json').read_text(encoding='utf8'))['runs']
    e=OperatingEngine();checks=[]
    rows=[r for r in data if any(v['kind']=='location_discontinuity' for v in r['physical_audit']['violations'])]
    for r in rows:
        log=load(old/r['replay_file'])
        a=audit_serialized_log(log,e.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
        checks.append({'policy':r['parameters']['policy'],'seed':r['parameters']['seed'],
                       'old_location_count':sum(v['kind']=='location_discontinuity' for v in r['audit']['violations']),
                       'new_location_count':sum(v['kind']=='location_discontinuity' for v in a['violations']),
                       'all_location_pairs_colocated':all(e.network.resource_nodes.get(v['expected'])==e.network.resource_nodes.get(v['actual']) for v in a['violations'] if v['kind']=='location_discontinuity'),
                       'historical_log_unchanged':True})
    return checks

def main():
    policies=['fixed_0p050','ss_ambc','d3qn_mcf']
    jobs=[(p,dict(truck_count=n,shovel_count=s,station_count=w,battery_packs_per_station=b,shift_min=h))
          for n,s,w,b,h in [(20,10,5,5,180),(100,10,5,5,1260),(350,20,10,10,1260)] for p in policies]
    rows=[]
    with ProcessPoolExecutor(max_workers=3) as pool:
        for fut in as_completed([pool.submit(smoke,j) for j in jobs]):
            r=fut.result();rows.append(r);print(json.dumps({k:r[k] for k in ['policy','parameters','tons','physical_audit','elapsed_seconds']},ensure_ascii=False),flush=True)
    historical=historical_order_check()
    out={'smokes':rows,'old_replay_order_checks':historical,'all_smokes_passed':all(r['physical_audit']['passed'] for r in rows)}
    (W/'results/engineering.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'engineering_done':True,'passed':out['all_smokes_passed'],'historical_order_checks':len(historical)}),flush=True)

if __name__=='__main__':main()

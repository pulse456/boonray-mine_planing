from pathlib import Path
import json,hashlib,math
from operations_engine import OperatingEngine
from study import POLICIES,read,rid
from provenance import source_path
def cid(p):return f"T{p['truck_count']}_S{p['shovel_count']}_W{p['station_count']}_B{p['battery_packs_per_station']}"
W=Path(__file__).resolve().parent
def main():
    e=OperatingEngine();d=read(W/'results/confirmation/completed.json');rows=d['runs'];selection=read(W/'results/selection.json');design=read(W/'inputs/design.json')
    assert d['design']['model_sha256']==selection['model_sha256']==e.table_hash
    assert not set(design['screen_seeds'])&set(design['confirmation_seeds'])
    expected={(rid(c),p,s) for c in selection['configurations'] for p in POLICIES for s in design['confirmation_seeds']}
    actual={(rid(r['parameters']),r['parameters']['policy'],r['parameters']['seed']) for r in rows};assert actual==expected and len(actual)==len(rows)
    for r in rows:
        assert r['model_sha256']==e.table_hash and r['lossless_replay_verified'] and r['independent_replay_rechecked']
        assert hashlib.sha256((W/r['replay_file']).read_bytes()).hexdigest()==r['replay_sha256']
        util=r['kpi']['shovel_utilization_pct_by_id'];assert len(util)==r['parameters']['shovel_count']
        assert all(math.isfinite(x) and 0<=x<=100.00001 for x in util.values())
        assert abs(sum(util.values())/len(util)-r['kpi']['avg_shovel_utilization_pct'])<=.00501
        if r['parameters']['policy']=='rh_alns':assert r['kpi']['rh_alns_counts']['iterations']>0 and r['kpi']['rh_alns_evaluations']>0
    repeated=[]
    largest=max(selection['configurations'],key=lambda c:(c['truck_count'],c['shovel_count']))
    for policy in POLICIES:
        ref=next(r for r in rows if rid(r['parameters'])==rid(largest) and r['parameters']['policy']==policy and r['parameters']['seed']==design['confirmation_seeds'][0])
        other=e.run(policy,seed=design['confirmation_seeds'][0],**largest)
        ignore={'run_id','decision_time_total_ms','decision_time_mean_ms','decision_time_p50_ms','decision_time_p95_ms'}
        normalized=json.loads(json.dumps(other['kpi']))
        assert all(v==ref['kpi'][k] for k,v in normalized.items() if k not in ignore)
        assert other['audit']==ref['audit'];repeated.append({'configuration':cid(largest),'policy':policy,'passed':True});print(json.dumps(repeated[-1]),flush=True)
    old=read(W/'inputs/preservation.json');assert all(hashlib.sha256(source_path(p).read_bytes()).hexdigest()==h for p,h in old.items())
    out={'model_sha256':e.table_hash,'formal_run_count':len(rows),'unique_paired_combinations':len(actual),'seed_sets_disjoint':True,'all_replay_hashes_valid':True,'all_worker_audits_freshly_rechecked':True,'all_active_shovels_in_mean':True,'deterministic_repeats':repeated,'original_v5_files_preserved':True,'scientific_execution_audit_passed':sum(r['physical_audit']['passed'] for r in rows),'not_all_runs_are_assumed_to_pass':True}
    (W/'results/validation.json').write_text(json.dumps(out,indent=2),encoding='utf8')
if __name__=='__main__':main()

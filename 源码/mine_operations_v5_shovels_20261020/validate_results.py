"""Validate paired contracts and determinism after formal completion."""
from pathlib import Path
import json,hashlib
from operations_engine import OperatingEngine
from provenance import source_path
W=Path(__file__).resolve().parent
def main():
    d=json.loads((W/'results/completed.json').read_text(encoding='utf8'));rows=d['runs'];e=OperatingEngine()
    assert len(rows)==160 and len({(r['parameters']['shovel_count'],r['parameters']['policy'],r['parameters']['seed']) for r in rows})==160
    for r in rows:
        assert r['model_sha256']==e.table_hash
        assert hashlib.sha256((W/r['replay_file']).read_bytes()).hexdigest()==r['replay_sha256']
        for k,v in {'truck_count':100,'station_count':5,'battery_packs_per_station':5,'shift_min':1260,'energy_factor':1.,'executed_energy_factor':1.}.items():assert r['parameters'][k]==v
    checks=[]
    for n,p in [(15,'basic'),(20,'ss_ambc')]:
        ref=next(r for r in rows if r['parameters']['shovel_count']==n and r['parameters']['policy']==p and r['parameters']['seed']==20271441)
        params={k:v for k,v in ref['parameters'].items() if k in ['seed','truck_count','shovel_count','station_count','battery_packs_per_station','shift_min','energy_factor','executed_energy_factor','charge_reference_soc_pct','charge_reference_minutes','vehicle_mix_dn145']}
        new=e.run(p,**params)
        ignore={'run_id','decision_time_total_ms','decision_time_mean_ms','decision_time_p50_ms','decision_time_p95_ms'}
        k=json.loads(json.dumps(new['kpi']));assert all(v==ref['kpi'][name] for name,v in k.items() if name not in ignore)
        assert new['audit']==ref['audit'] and new['physical_audit']==ref['physical_audit']
        checks.append({'shovels':n,'policy':p,'seed':20271441,'non_timing_kpi_and_audits_exact':True})
        print(json.dumps(checks[-1]),flush=True)
    # Exercise the real MCF solver for the expanded action set, without changing it.
    import src.centralized_dispatcher as cd
    assert cd.ortools_min_cost_flow is not None
    original=cd.CentralizedMinCostFlowDispatcher.clear_batch_ortools_min_cost_flow;calls=[0]
    def traced(self,*args,**kwargs):
        calls[0]+=1
        return original(self,*args,**kwargs)
    cd.CentralizedMinCostFlowDispatcher.clear_batch_ortools_min_cost_flow=traced
    per_policy={}
    try:
        for p in ['fixed_0p050','ss_ambc','d3qn_mcf']:
            before=calls[0];e.run(p,shovel_count=20,shift_min=60);per_policy[p]=calls[0]-before;assert per_policy[p]>0
    finally:cd.CentralizedMinCostFlowDispatcher.clear_batch_ortools_min_cost_flow=original
    preserved=json.loads((W/'inputs/source_preservation.json').read_text())
    assert all(hashlib.sha256(source_path(p).read_bytes()).hexdigest()==h for p,h in preserved.items())
    report={'run_count':160,'unique_paired_combinations':160,'all_replay_hashes_valid':True,'all_worker_lossless_and_fresh_replay_audits':all(r['lossless_replay_verified'] and r['independent_replay_rechecked'] for r in rows),'determinism_checks':checks,'expanded_action_set_actual_ortools_calls':per_policy,'source_preservation_passed':True,'model_sha256':e.table_hash}
    (W/'results/validation.json').write_text(json.dumps(report,indent=2),encoding='utf8')
if __name__=='__main__':main()

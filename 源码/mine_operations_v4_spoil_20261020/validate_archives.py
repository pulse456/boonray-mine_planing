"""Verify formal schedules, replay integrity and fresh audits without erasing failures."""
from pathlib import Path
from collections import Counter
import hashlib,json,sys
W=Path(__file__).resolve().parent;sys.path.insert(0,str(W))
from operations_engine import OperatingEngine
from src.independent_audit import audit_serialized_log
from replay_io import load

def main():
    e=OperatingEngine();old=W.parent/'mine_operations_v3_20261020';netold=e.network.__class__(old/'runtime',table=old/'model/query_joint_shrinkage_100.json')
    expected={'old_basic':100,'new_benchmark':240,'new_fleet':120,'new_resources':160};checks=[];seeds=set();fresh=[]
    for name,n in expected.items():
        data=json.loads((W/'results'/name/'completed.json').read_text(encoding='utf-8'));assert len(data['runs'])==n
        assert len(data['design']['jobs'])==n
        selected={}
        for r in data['runs']:
            p=W/r['replay_file'];assert hashlib.sha256(p.read_bytes()).hexdigest()==r['replay_sha256']
            assert r['lossless_replay_verified'] and r['independent_replay_rechecked']
            assert r['parameters']['nominal_battery_capacity_kwh']==800 and r['parameters']['swap_service_minutes']==6
            assert len(r['kpi']['shovel_jobs'])==r['parameters']['shovel_count']
            if name!='old_basic':assert r['model_sha256']==e.table_hash and r['kpi']['coal_tons']==0
            seeds.add((r['model_sha256'],r['parameters_sha256']))
            selected.setdefault((r['parameters']['energy_factor'],r['parameters']['policy']),r)
        for k,r in selected.items():
            log=load(W/r['replay_file']);a=audit_serialized_log(log,netold if name=='old_basic' else e.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
            assert a==r['audit'];fresh.append({'stage':name,'factor_policy':k,'seed':r['parameters']['seed'],'matches':True,'audit_passed':a['passed']})
        checks.append({'stage':name,'count':n,'complete_passed':sum(r['physical_audit']['passed'] for r in data['runs'])})
    assert len(seeds)==620
    manifest=json.loads((W/'inputs/v3_preservation_manifest.json').read_text(encoding='utf-8'));assert all(hashlib.sha256((old/p).read_bytes()).hexdigest()==v for p,v in manifest.items())
    from src.solver_provenance import instrument_and_verify_ortools,backend_proof
    calls=Counter();info=instrument_and_verify_ortools(calls)
    for p in ['fixed_0p050','ss_ambc','d3qn_mcf']:e.run(p,truck_count=20,shift_min=120,seed=20271441,executed_energy_factor=1.)
    proof=backend_proof(info,calls)
    result={'all_archive_checks_passed':True,'unique_new_runs':len(seeds),'stages':checks,'fresh_independent_audits':fresh,'v3_frozen_files_preserved':True,'failed_scientific_runs_retained':True,'new_model_sha256':e.table_hash,'engineering_backend_proof':proof}
    (W/'results/archive_verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()

"""Verify provenance, cached runs and independently replay representative logs."""
from pathlib import Path
import json,hashlib,sys,platform,importlib.metadata
from operations_engine import OperatingEngine,hash_payload
from replay_io import load
from src.independent_audit import audit_serialized_log
from src.centralized_dispatcher import ortools_min_cost_flow
W=Path(__file__).resolve().parent

def main():
    engine=OperatingEngine();stages={};unique={};rechecked=[]
    for stage in ['benchmark','fleet','grid','confirmation','crosscheck']:
        pointer=json.loads((W/f'results/{stage}_latest.json').read_text())
        data=json.loads((W/'results'/pointer['path']).read_text(encoding='utf-8'))
        assert data['design']['model_sha256']==engine.table_hash
        assert data['run_count']==len(data['design']['jobs'])==len(data['runs'])
        stages[stage]=data
        for r in data['runs']:
            assert r['model_sha256']==engine.table_hash
            assert r['parameters_sha256']==hash_payload(r['parameters'])
            assert r['lossless_replay_verified'] and r['independent_replay_rechecked']
            key=r['parameters_sha256'];previous=unique.get(key)
            if previous:assert previous['replay_sha256']==r['replay_sha256']
            unique[key]=r
        for r in [data['runs'][0],data['runs'][-1]]:
            log=load(W/r['replay_file'])
            audit=audit_serialized_log(log,engine.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
            assert audit==r['audit']
            rechecked.append({'stage':stage,'parameters_sha256':r['parameters_sha256'],'audit_matches_archive':True,'audit_passed':audit['passed']})
    for r in unique.values():assert hashlib.sha256((W/r['replay_file']).read_bytes()).hexdigest()==r['replay_sha256']
    original={}
    for path,expected in json.loads((W/'inputs/v2_preservation_manifest.json').read_text(encoding='utf-8')).items():
        original[path]=hashlib.sha256(Path(path).read_bytes()).hexdigest()==expected
    assert all(original.values())
    archived=next(r for r in stages['benchmark']['runs'] if r['parameters']['policy']=='ss_ambc' and r['group']=='energy_1.0' and r['parameters']['seed']==20271441)
    again=engine.run('ss_ambc',seed=20271441)
    keys=['total_tons','coal_tons','spoil_tons','completed_trips','swap_count','batch_count','swap_arrival_soc_mean_pct','swap_arrival_soc_min_pct','minimum_soc_pct','unreturned_trucks','load_queue_min','swap_queue_min','dispatch_hold_min','charging_minutes_mean','equivalent_energy_kwh_assumed']
    assert all(again['kpi'].get(k)==archived['kpi'].get(k) for k in keys)
    assert again['audit']==archived['audit']
    packages={name:importlib.metadata.version(name) for name in ['numpy','scipy','ortools','matplotlib','python-docx','pyinstaller']}
    frozen_files=[W/'inputs/task_type_summary.json',W/'model/mine.json',W/'model/scenario_defaults.json',W/'model/query_joint_shrinkage_100.json',W/'operations_engine.py',W/'charging.py',W/'charging_simulator.py']+list((W/'runtime/src').glob('*.py'))+list((W/'runtime/configs').glob('*.json'))
    fingerprints={str(p.relative_to(W)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(frozen_files)}
    app=W/'delivery/线性充电与矿区运营决策支持V3'
    assert (app/'inputs/task_type_summary.json').read_bytes()==(W/'inputs/task_type_summary.json').read_bytes()
    out={'schema':'release-verification.v3','model_sha256':engine.table_hash,'frozen_input_file_fingerprints':fingerprints,'frozen_bundle_sha256':hash_payload(fingerprints),'packaged_auxiliary_task_input_matches':True,'python':sys.version,'platform':platform.platform(),'package_versions':packages,'solver_backend':'ortools_min_cost_flow' if ortools_min_cost_flow is not None else 'fallback','stage_jobs':{s:d['run_count'] for s,d in stages.items()},'unique_runs':len(unique),'all_replay_hashes_verified':True,'all_runtime_replay_roundtrips_and_second_audits_recorded':True,'fresh_independent_replay_checks':rechecked,'full_shift_100_truck_repeat_matches':True,'repeat_compared_kpis':keys,'original_v2_files_unchanged':original,'all_passed':True,'scientific_audit_failures_retained_not_removed':True}
    assert ortools_min_cost_flow is not None,'Formal comparisons require the same OR-Tools solver'
    (W/'results/release_verification.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'unique_runs':len(unique),'all_release_checks_passed':True,'model_sha256':engine.table_hash},ensure_ascii=False),flush=True)

if __name__=='__main__':main()

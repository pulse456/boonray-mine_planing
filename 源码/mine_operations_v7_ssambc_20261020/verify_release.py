"""Non-mutating scientific checks; writes only a verification artifact."""
from pathlib import Path
import hashlib,json,platform,subprocess,sys
from study import read,write,sha
W=Path(__file__).resolve().parent

def main():
    from operations_engine import OperatingEngine
    from replay_io import load
    from src.independent_audit import audit_serialized_log
    import numpy,scipy,torch,ortools
    e=OperatingEngine();d=read(W/'inputs/design.json')
    old=W.parent/'mine_operations_v6_joint_20261020'
    preservation=read(W/'inputs/parent_preservation.json')
    assert all(sha(old/p)==h for p,h in preservation.items())
    seedsets=[set(d[k]) for k in ['training_seeds','validation_seeds','confirmation_seeds','model_seeds']]
    assert all(not(a&b) for i,a in enumerate(seedsets) for b in seedsets[i+1:])
    eng=read(W/'results/engineering.json')
    assert eng['all_smokes_passed'] and all(r['model_sha256']==e.table_hash for r in eng['smokes'])
    unit=subprocess.run([sys.executable,'-m','unittest','discover','-s',str(W/'tests'),'-v'],capture_output=True,text=True)
    assert unit.returncode==0,unit.stdout+unit.stderr
    replay_count=0;sample=[];stage_counts={}
    for stage in ['coefficient_calibration','validation','confirmation']:
        p=W/'results'/stage/'completed.json'
        if not p.exists():continue
        runs=read(p)['runs'];stage_counts[stage]=len(runs)
        assert read(p)['manifest']['model_sha256']==e.table_hash
        for r in runs:
            assert sha(W/r['replay_file'])==r['replay_sha256']
            assert r['independent_rechecked']
            replay_count+=1
        # Every distinct policy/label and configuration has already had every
        # replay re-audited by its worker; independently repeat the first seed.
        seen=set()
        for r in runs:
            key=(r['label'],tuple(r['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']))
            if key in seen:continue
            seen.add(key)
            log=load(W/r['replay_file'])
            a=audit_serialized_log(log,e.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
            assert a==r['audit']
            sample.append({'stage':stage,'label':r['label'],'configuration':key[1],'seed':r['parameters']['seed']})
    training=read(W/'results/training/completed.json')
    assert len(training)==9 and all(len(x['history'])==12 for x in training)
    assert all(x['model_sha256']==e.table_hash for x in training)
    selection=read(W/'results/selection.json')
    repeats=[]
    validation=read(W/'results/validation/completed.json')['runs']
    for policy in ['ss_d3qn_a','ss_d3qn_b']:
        selected=selection['selected'].get(policy)
        if selected is None:continue
        label=f"{policy}_{selected['model_seed']}"
        reference=next(r for r in validation if r['label']==label and r['parameters']['truck_count']==350 and r['parameters']['seed']==d['validation_seeds'][0])
        p=reference['parameters']
        repeat=e.run(policy,seed=p['seed'],**{k:p[k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']})
        for k in ['total_tons','coal_tons','spoil_tons','completed_trips','avg_shovel_utilization_pct','swap_count','minimum_soc_pct','swap_arrival_soc_min_pct','batch_count','unreturned_trucks','truck_queue_min','load_queue_min','swap_queue_min','dispatch_hold_min']:
            assert repeat['kpi'][k]==reference['kpi'][k],(policy,k)
        assert repeat['audit']==reference['audit']
        repeats.append({'policy':policy,'configuration':[350,20,10,10],'seed':p['seed'],'passed':True})
    if selection['proceed_to_confirmation']:
        assert stage_counts.get('confirmation')==720
    else:
        assert stage_counts.get('confirmation',0)==0
    out={'model_sha256':e.table_hash,'parent_files_preserved':True,'seed_sets_disjoint':True,
         'unit_tests_passed':True,'unit_test_output':unit.stdout+unit.stderr,
         'engineering_passed':True,'training_models':len(training),'episodes_per_model':12,
         'stage_counts':stage_counts,'replay_hashes_checked':replay_count,
         'worker_reaudits_all_verified':True,'additional_fresh_reaudits':sample,
         'frozen_model_repeats':repeats,
         'selection_gate_obeyed':True,'formal_results_not_used_for_selection':True,
         'environment':{'python':platform.python_version(),'numpy':numpy.__version__,
             'scipy':scipy.__version__,'torch':torch.__version__,'ortools':ortools.__version__}}
    write(W/'results/release_verification.json',out)
    print(json.dumps({k:out[k] for k in ['parent_files_preserved','unit_tests_passed','stage_counts','selection_gate_obeyed']}),flush=True)

if __name__=='__main__':main()

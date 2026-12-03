"""Release verification without replacing or filtering scientific outcomes."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json
import hashlib
from study import read,write,sha,init,call,cid

W=Path(__file__).resolve().parent


def repeat(payload):
    case,prior=payload
    job={'policy':prior['label'],'seed':prior['parameters']['seed'],
         'parameters':{k:prior['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station','shift_min']}}
    r=call(job,log=False)
    keys=[k for k in prior['kpi'] if 'decision_time' not in k and k not in ['run_id','mcf_profile']]
    assert all(prior['kpi'][k]==r['kpi'][k] for k in keys)
    assert prior['audit']==r['audit']
    return {'case':case,'policy':prior['label'],'config':cid(prior['parameters']),'seed':prior['parameters']['seed'],
            'non_timing_repeat_equal':True,'audit_repeat_equal':True}


def reaudit(payload):
    from replay_io import load
    from src.independent_audit import audit_serialized_log
    from study import ENGINE
    r=payload
    log=load(W/r['replay_file'])
    a=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert a==r['audit']
    return {'case':r['case'],'label':r['label'],'config':cid(r['parameters']),'seed':r['parameters']['seed'],'matched':True,'passed':a['passed']}


def main():
    rows=read(W/'results/completed.json')['runs'];design=read(W/'inputs/design.json')
    assert len(rows)==320
    assert all(sha(W/r['replay_file'])==r['replay_sha256'] for r in rows)
    assert all(r['independent_rechecked'] for r in rows)
    assert all(sha(W.parent/path)==digest for path,digest in design['parent_preservation'].items())
    # Verify effective policy dictionaries as well as shared model versions.
    for case in ['mixed','spoil']:
        configs=W/case/'runtime/configs'
        fixed=read(configs/'layer11_refined_loading_objective.json');fixed['batch_window_min']=.05
        immediate=dict(fixed,batch_window_min=0.)
        old=read(configs/'zhao_hrl_d3qn_mcf.json')
        b=dict(old);b.update(read(W/case/'configs/ss_d3qn_b.json'))
        expected={'basic':None,'immediate_mcf':immediate,
                  'ss_ambc':read(configs/'layer12_learned_active.json'),'d3qn_mcf':old,'ss_d3qn_b':b}
        for r in [r for r in rows if r['case']==case]:
            value=expected[r['label']]
            digest=None if value is None else hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
            assert r['parameters']['policy_config_sha256']==digest
    repeats=[];reaudits=[]
    for case in ['mixed','spoil']:
        prior=next(r for r in rows if r['case']==case and r['label']=='ss_d3qn_b' and r['group']=='main' and r['parameters']['seed']==design['seeds'][-1])
        picked={}
        for r in rows:
            if r['case']==case:
                picked.setdefault((r['label'],cid(r['parameters'])),r)
        with ProcessPoolExecutor(max_workers=1,initializer=init,initargs=(case,)) as pool:
            repeats.append(pool.submit(repeat,(case,prior)).result())
            reaudits += list(pool.map(reaudit,picked.values()))
    result={'scientific_runs':320,'independent_worker_reaudits':320,'replay_hashes_checked':320,
            'additional_reaudits':reaudits,'deterministic_repeats':repeats,'parents_unchanged':True,
            'b_config_unchanged':all(sha(W/case/'configs/ss_d3qn_b.json')==sha(W.parent/'mine_operations_v7_ssambc_20261020/configs/ss_d3qn_b.json') for case in ['mixed','spoil']),
            'main_n_per_method_case':20,'pressure_n_per_method_config':20,'no_failures_removed':True,
            'effective_policy_hashes_verified':320,
            'full_passed':sum(r['audit']['passed'] for r in rows),'physical_passed':sum(r['physical_audit']['passed'] for r in rows)}
    assert result['b_config_unchanged']
    write(W/'results/release_verification.json',result)
    print(json.dumps({'verified':True,'runs':320,'full_passed':result['full_passed'],'additional_reaudits':len(reaudits)}))


if __name__=='__main__':main()

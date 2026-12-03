"""Approved learning-rate-only continuation of the frozen direct-task D3QN."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import importlib.util
import json
import math
import statistics as st
import sys
import time

W = Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent/'mine_operations_v14_longtrain_20261021'))
import extend as ex
FIXED = ex.R
R = FIXED.parent/'学习率衰减归档'
ex.R = R
MIN_EXTRA, MAX_EXTRA = 180, 360


def lr_for(extra):
    # Two conventional exponential decades, then a nonzero constant tail.
    return 3e-4 * 10**(-min(120,extra)/60)


def freeze():
    parents = {}
    for case in ['mixed','spoil']:
        pointer = ex.read(FIXED/'progress'/f'{case}_recovery.json')
        progress = ex.read(FIXED/'progress'/f'{case}.json')
        assert ex.sha(FIXED/pointer['path'])==pointer['sha256']
        parents[case] = {'recovery':pointer,'last_metrics_episode':progress['episode'],
                        'metrics_without_full_state':progress['episode']-pointer['episode']}
        target = R/'fixed_phase_snapshot'/f'{case}.json'
        if not target.exists():
            ex.write(target,progress)
    design = {'schema':'direct-d3qn-lr-continuation.v1','source':ex.sha(W/'anneal.py'),
      'parent_design_sha256':ex.sha(FIXED/'design.json'),'parent_checkpoints':parents,
      'agent_sha256':ex.sha(ex.V13/'direct_policy.py'),
      'configuration':[100,10,5,5],'validation_seeds':ex.VALID,'test_seeds':ex.TEST,
      'user_authorized_change':'late learning-rate decay only; prioritize empirical stability',
      'schedule':'3e-4 * 10**(-min(additional_episode,120)/60); floor3e-6',
      'minimum_additional_episodes':MIN_EXTRA,'maximum_additional_episodes':MAX_EXTRA,
      'checkpoint_interval':20,'plateau_rule':ex.read(FIXED/'design.json')['plateau'],
      'selection':'maximum validation mean tonnes across fixed and annealed checkpoints; cost tie-break; tests unopened until freeze; audit separate',
      'unchanged':['network','reward','actions','masks','epsilon schedule','return protection','environment','resource configuration'],
      'resume':'complete online/target/Adam/replay/RNG state; metrics beyond complete checkpoint retained but are not claimed resumed'}
    path = R/'design.json'
    if path.exists():
        assert ex.read(path)==design
    else:
        ex.write(path,design)


def train_case(case):
    ex.init(case)
    import direct_policy as dp
    dp.TRAINING_SEED = ex.MODEL_SEED
    design = ex.read(R/'design.json')
    base = design['parent_checkpoints'][case]['recovery']['episode']
    completed = R/'completion'/f'{case}.json'
    if completed.exists():
        return ex.read(completed)
    if (R/'progress'/f'{case}_recovery.json').exists():
        last,history = ex.restore()
    else:
        ex.R = FIXED
        last,history = ex.restore()
        ex.R = R
        assert last==base
        ex.save_recovery(dp.ACTIVE_AGENT,last,history,dp.LAST_CATALOG)
    old_curve = [ex.read(p) for p in (FIXED/'validation'/case).glob('summary_ep*.json')]
    old_curve = sorted([v for v in old_curve if v['episode']<=base],key=lambda v:v['episode'])
    curve = sorted([ex.read(p) for p in (R/'validation'/case).glob('summary_ep*.json')
                    if ex.read(p)['episode']<=last],key=lambda v:v['episode'])
    started = time.time()
    for ep in range(last+1,base+MAX_EXTRA+1):
        extra = ep-base
        lr = lr_for(extra)
        for group in dp.ACTIVE_AGENT.optimizer.param_groups:
            group['lr'] = lr
        result = ex.OLD.invoke(ex.seed_for(ep))
        item = dict(episode=ep,additional_episode=extra,learning_rate=lr,
                    **ex.summarize(result),steps=dp.ACTIVE_AGENT.steps,updates=dp.ACTIVE_AGENT.updates,
                    epsilon=dp.ACTIVE_AGENT.epsilon(),
                    loss_tail_mean=st.mean(dp.ACTIVE_AGENT.losses[-500:]))
        history.append(item)
        ex.write(R/'progress'/f'{case}.json',{'case':case,'episode':ep,'base_episode':base,
            'additional_episode':extra,'elapsed_this_session':time.time()-started,
            'last_training':item,'history':history,'validation':curve,'plateau':ex.plateau(curve)})
        if extra%5==0:
            print(json.dumps({'stage':'annealing','case':case,'episode':ep,'extra':extra,
                'lr':lr,'tons':item['tons'],'audit_passed':item['audit_passed']}),flush=True)
        if extra%20==0:
            weights = dp.ACTIVE_AGENT.export(dp.LAST_CATALOG)
            ex.write(R/'models'/case/f'episode_{ep:04d}.json',weights)
            ex.save_recovery(dp.ACTIVE_AGENT,ep,history,dp.LAST_CATALOG)
            summary = ex.evaluate(ep,weights)
            summary.update(phase='annealed',additional_episode=extra,learning_rate=lr)
            ex.write(R/'validation'/case/f'summary_ep{ep}.json',summary)
            curve.append(summary)
            status = ex.plateau(curve)
            status['minimum_tail_completed'] = extra>=MIN_EXTRA
            status['stable'] = status['stable'] and extra>=MIN_EXTRA
            ex.write(R/'progress'/f'{case}_plateau.json',status)
            if status['stable']:
                break
    status = ex.plateau(curve)
    status['stable'] = status['stable'] and history[-1]['episode']-base>=MIN_EXTRA
    candidates = [dict(v,phase='fixed') for v in old_curve]+curve
    best = max(candidates,key=lambda v:(v['mean_tons'],-v['mean_unit_example_cost']))
    origin = FIXED if best['phase']=='fixed' else R
    source = origin/'models'/case/f"episode_{best['episode']:04d}.json"
    chosen = R/'selected_models'/f'{case}.json'
    ex.write(chosen,ex.read(source))
    out = {'case':case,'base_episode':base,'training_episodes':history[-1]['episode'],
       'additional_episodes':history[-1]['episode']-base,'stable':status['stable'],'plateau':status,
       'stop_reason':'held-out empirical plateau after learning-rate decay' if status['stable'] else 'additional360 episode guard; empirical plateau not established',
       'selected_episode':best['episode'],'selected_phase':best['phase'],'selected_validation':best,
       'selected_model':str(chosen.relative_to(R)),'selected_model_sha256':ex.sha(chosen),
       'validation_curve':candidates,'annealed_validation_curve':curve,
       'last_checkpoint':curve[-1],
       'selection':'validation production-first across both phases; all audits retained; no test-based selection'}
    ex.write(completed,out)
    return out


def worker(case):
    result = train_case(case)
    # The process is dedicated to one map; clear only the active training agent.
    import direct_policy as dp
    dp.ACTIVE_AGENT = None
    return {'training':result,'test':ex.test_case(case)}


def main():
    freeze()
    # Distinct process pools prevent case-local module caches crossing maps.
    with ProcessPoolExecutor(max_workers=1) as mixed, ProcessPoolExecutor(max_workers=1) as spoil:
        futures = [mixed.submit(worker,'mixed'),spoil.submit(worker,'spoil')]
        results = [f.result() for f in futures]
    ex.write(R/'test_completion.json',results)
    print(json.dumps({'completed':True,'root':str(R)},ensure_ascii=True),flush=True)


if __name__=='__main__':
    main()

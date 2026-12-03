"""Extend the exact V13 direct-action learner, with held-out plateau checks.

The environment, reward, masks, optimizer and return protection are unchanged.
Large recovery checkpoints live on D:, not on the nearly-full system drive.
"""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
from collections import deque
import argparse
import hashlib
import importlib.util
import json
import os
import statistics as st
import sys
import time

W = Path(__file__).resolve().parent
V13 = W.parent/'mine_operations_v13_direct_20261021'
V12 = W.parent/'mine_operations_v12_joint_20261021'
R = Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/直接任务D3QN延长训练_20261021/实验归档')
VALID = [20603001,20603002,20703003]
TEST = list(range(20485001,20485006))
MODEL_SEED = 20601001
MIN_EPISODES = 100
CHECK_INTERVAL = 20
MAX_EPISODES = 600
OLD = None
CASE = None


def read(p):
    return json.loads(Path(p).read_text(encoding='utf8'))


def write(p,obj):
    p = Path(p)
    p.parent.mkdir(parents=True,exist_ok=True)
    # Atomic publication prevents a killed process leaving a partial manifest.
    temp = p.with_suffix(p.suffix+'.writing')
    temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
    temp.replace(p)


def sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for chunk in iter(lambda:f.read(4*1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()


def canonical(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def init(case):
    global OLD, CASE
    CASE = case
    for name in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:
        os.environ[name] = '1'
    spec = importlib.util.spec_from_file_location('v13_study_readonly',V13/'study.py')
    OLD = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(OLD)
    OLD.init(case)


def summarize(r):
    x = OLD.brief(r)
    k = r['kpi']
    x.update(queue_min_per_trip=k['truck_queue_min']/max(1,k['completed_trips']),
             shovel_utilization_pct=k['avg_shovel_utilization_pct'],
             swap_arrival_soc_min_pct=k['swap_arrival_soc_min_pct'],
             observed_objective=k['total_tons']/1000-.001*k['truck_queue_min']-1000*k['hard_constraint_violations'])
    return x


def save_run(r,stage,ep,seed):
    from replay_io import save,compact,expand
    log = r.pop('replay_log')
    assert expand(compact(log))==log
    replay = R/'replays'/f'{CASE}_{stage}_ep{ep}_{seed}.json.gz'
    replay.parent.mkdir(parents=True,exist_ok=True)
    save(replay,log)
    r['replay_file'] = str(replay.relative_to(R))
    r['replay_sha256'] = sha(replay)
    r['engine_original_parameters_sha256'] = r['parameters_sha256']
    r['parameters_sha256'] = canonical(r['parameters'])
    r['extension_source_sha256'] = sha(W/'extend.py')
    r['checkpoint_episode'] = ep
    write(R/stage/CASE/f'ep{ep}_{seed}.json',r)
    return r


def save_recovery(agent,ep,history,catalog):
    import torch
    path = R/'recovery'/CASE/f'episode_{ep:04d}.pt'
    path.parent.mkdir(parents=True,exist_ok=True)
    data = {'schema':'direct-d3qn-full-state.v1','episode':ep,'case':CASE,
            'online':agent.online.state_dict(),'target':agent.target.state_dict(),
            'optimizer':agent.optimizer.state_dict(),'replay':list(agent.replay),
            'rng_state':agent.rng.getstate(),'torch_rng':torch.get_rng_state(),
            'steps':agent.steps,'updates':agent.updates,'losses':agent.losses,
            'catalog':catalog,'history':history,'source_sha256':sha(V13/'direct_policy.py')}
    tmp = path.with_suffix('.pt.writing')
    with tmp.open('wb') as f:
        torch.save(data,f)
    tmp.replace(path)
    write(R/'progress'/f'{CASE}_recovery.json',{'path':str(path.relative_to(R)),'sha256':sha(path),'episode':ep})


def restore():
    import torch
    import direct_policy as dp
    pointer = R/'progress'/f'{CASE}_recovery.json'
    if not pointer.exists():
        dp.ACTIVE_AGENT = None
        return 0,[]
    meta = read(pointer)
    path = R/meta['path']
    assert sha(path)==meta['sha256']
    # Only load our own local recovery artifact, verified against its manifest.
    with path.open('rb') as f:
        data = torch.load(f,map_location='cpu',weights_only=False)
    assert data['case']==CASE and data['source_sha256']==sha(V13/'direct_policy.py')
    size = data['online']['shared.0.weight'].shape[1]
    actions = data['online']['advantage.bias'].shape[0]
    agent = dp.Agent(size,actions,MODEL_SEED)
    agent.online.load_state_dict(data['online'])
    agent.target.load_state_dict(data['target'])
    agent.optimizer.load_state_dict(data['optimizer'])
    agent.replay = deque(data['replay'],maxlen=20000)
    agent.rng.setstate(data['rng_state'])
    torch.set_rng_state(data['torch_rng'])
    agent.steps,agent.updates,agent.losses = data['steps'],data['updates'],data['losses']
    dp.ACTIVE_AGENT = agent
    dp.LAST_CATALOG = data['catalog']
    return data['episode'],data['history']


def evaluate(ep,weights):
    import direct_policy as dp
    training_seed = dp.TRAINING_SEED
    dp.TRAINING_SEED = None
    rows = []
    try:
        for seed in VALID:
            path = R/'validation'/CASE/f'ep{ep}_{seed}.json'
            r = read(path) if path.exists() else save_run(OLD.invoke(seed,weights,log=True),'validation',ep,seed)
            rows.append(summarize(r))
    finally:
        dp.TRAINING_SEED = training_seed
    summary = {'case':CASE,'episode':ep,'runs':rows,
         'mean_tons':st.mean(x['tons'] for x in rows),
         'mean_queue_min_per_trip':st.mean(x['queue_min_per_trip'] for x in rows),
         'audit_passed':sum(x['audit_passed'] for x in rows),
         'mean_unit_example_cost':st.mean(x['unit_example_cost'] for x in rows),
         'mean_observed_objective':st.mean(x['observed_objective'] for x in rows)}
    write(R/'validation'/CASE/f'summary_ep{ep}.json',summary)
    print(json.dumps({'stage':'validation','case':CASE,'episode':ep,
                      **{k:summary[k] for k in ['mean_tons','mean_queue_min_per_trip','audit_passed']} }),flush=True)
    return summary


def plateau(curve):
    if len(curve)<4 or curve[-1]['episode']<MIN_EPISODES:
        return {'stable':False,'reason':'minimum training/checkpoints not reached'}
    recent = curve[-4:]
    q = [x['mean_tons'] for x in recent]
    wait = [x['mean_queue_min_per_trip'] for x in recent]
    mean = st.mean(q)
    span = (max(q)-min(q))/max(1.,mean)
    slope = sum((i-1.5)*(v-mean) for i,v in enumerate(q))/5.
    slope_fraction = abs(slope)/max(1.,mean)
    wait_span = (max(wait)-min(wait))/max(1.,st.mean(wait))
    return {'stable':span<=.05 and slope_fraction<=.01 and wait_span<=.15,
            'production_span_fraction':span,'absolute_slope_per20_fraction':slope_fraction,
            'wait_span_fraction':wait_span,'episodes':[x['episode'] for x in recent],
            'audit_counts_reported_not_used_for_stopping':[x['audit_passed'] for x in recent]}


def seed_for(ep):
    return 20602000+ep if ep<=12 else 20710000+ep


def train_case(case):
    init(case)
    import direct_policy as dp
    dp.TRAINING_SEED = MODEL_SEED
    last,history = restore()
    curve = []
    for p in sorted((R/'validation'/case).glob('summary_ep*.json')) if (R/'validation'/case).exists() else []:
        s = read(p)
        if s['episode']<=last:
            curve.append(s)
    curve.sort(key=lambda x:x['episode'])
    completed = R/'completion'/f'{case}.json'
    if completed.exists():
        return read(completed)
    start = time.time()
    old_history = OLD.read(V13/'results/training'/f'{case}.json')['episodes']
    for ep in range(last+1,MAX_EPISODES+1):
        r = OLD.invoke(seed_for(ep))
        item = dict(episode=ep,**summarize(r),steps=dp.ACTIVE_AGENT.steps,
                    updates=dp.ACTIVE_AGENT.updates,epsilon=dp.ACTIVE_AGENT.epsilon(),
                    loss_tail_mean=st.mean(dp.ACTIVE_AGENT.losses[-500:]) if dp.ACTIVE_AGENT.losses else None)
        if ep<=12:
            old = old_history[ep-1]
            for key in ['tons','audit_passed','actions','steps','updates']:
                assert item[key]==old[key], f'Original episode mismatch {case}/{ep}/{key}'
        history.append(item)
        write(R/'progress'/f'{case}.json',{'case':case,'episode':ep,'elapsed_this_session':time.time()-start,
              'last_training':item,'history':history,'validation':curve,'plateau':plateau(curve)})
        if ep%5==0:
            print(json.dumps({'stage':'training','case':case,'episode':ep,'tons':item['tons'],
                              'audit_passed':item['audit_passed'],'steps':item['steps']}),flush=True)
        if ep==12:
            weights = dp.ACTIVE_AGENT.export(dp.LAST_CATALOG)
            original = read(V13/'models'/f'{case}_episode12.json')
            assert weights==original, 'Full replay did not reconstruct exact original weights'
            write(R/'checks'/f'{case}_original12.json',{'passed':True,'episodes_and_weights_exact':True})
            save_recovery(dp.ACTIVE_AGENT,ep,history,dp.LAST_CATALOG)
        if ep%CHECK_INTERVAL==0:
            weights = dp.ACTIVE_AGENT.export(dp.LAST_CATALOG)
            write(R/'models'/case/f'episode_{ep:04d}.json',weights)
            save_recovery(dp.ACTIVE_AGENT,ep,history,dp.LAST_CATALOG)
            curve.append(evaluate(ep,weights))
            status = plateau(curve)
            write(R/'progress'/f'{case}_plateau.json',status)
            if status['stable']:
                break
    status = plateau(curve)
    # Production-first model selection, because this study asks about production
    # learning rather than repairing the inherited return-admission protection.
    # All failures remain visible; selected model is not automatically deployable.
    best = max(curve,key=lambda x:(x['mean_tons'],-x['mean_unit_example_cost']))
    out = {'case':case,'training_episodes':history[-1]['episode'],
           'stable':status['stable'],'stop_reason':'held-out production/wait plateau' if status['stable'] else '600-episode operational guard, plateau not established',
           'plateau':status,'selected_episode':best['episode'],'selection':'validation production first; audits reported separately, no test tuning',
           'selected_validation':best,'validation_curve':curve,
           'selected_model':str((R/'models'/case/f"episode_{best['episode']:04d}.json").relative_to(R))}
    out['selected_model_sha256'] = sha(R/out['selected_model'])
    write(completed,out)
    return out


def test_case(case):
    init(case)
    import direct_policy as dp
    dp.TRAINING_SEED = None
    selection = read(R/'completion'/f'{case}.json')
    weights = read(R/selection['selected_model'])
    assert sha(R/selection['selected_model'])==selection['selected_model_sha256']
    rows = []
    for seed in TEST:
        path = R/'test'/case/f"ep{selection['selected_episode']}_{seed}.json"
        r = read(path) if path.exists() else save_run(OLD.invoke(seed,weights,log=True),'test',selection['selected_episode'],seed)
        rows.append(r)
        print(json.dumps({'stage':'test','case':case,**summarize(r)}),flush=True)
    write(R/'test'/f'{case}.json',{'runs':rows})
    return {'case':case,'runs':len(rows),'passed':sum(r['audit']['passed'] for r in rows)}


def freeze():
    d = {'schema':'direct-d3qn-longtrain.v1','configuration':[100,10,5,5],
         'cases':['mixed','spoil'],'unchanged_agent_source':sha(V13/'direct_policy.py'),
         'unchanged_v13_runner':sha(V13/'study.py'),'source':sha(W/'extend.py'),
         'v12_manifest':read(V13/'inputs/design.json')['parent_sha256'],
         'v13_input_hashes':{str(p.relative_to(V13)):sha(p) for p in V13.rglob('*') if p.is_file() and p.suffix in ['.py','.json'] and '__pycache__' not in p.parts},
         'training_seed':MODEL_SEED,'first12':'exact reconstruction with original seeds, full-weight equality required',
         'additional_training_environment_seeds':'20710000 + episode, for episode>=13',
         'validation_seeds':VALID,'paired_test_seeds':TEST,
         'minimum_episodes':MIN_EPISODES,'check_interval':CHECK_INTERVAL,'operational_guard_episodes':MAX_EPISODES,
         'plateau':'last4 held-out checks: production range/mean<=5%, abs linear slope/checkpoint/mean<=1%, queue/trip range/mean<=15%; audit rates separate, not used to mask production learning',
         'selection':'highest validation mean tonnes, then lower illustrative cost; all failures retained; no test-based stopping or selection',
         'scope':'Exact V13 algorithm, reward, LR, epsilon, action catalog, masks and return protection; no repairs, no MCF teacher, no new maps/resources. Full optimizer/target/replay/RNG recovery checkpoints.',
         'stable_means':'Empirical plateau on fixed validation seeds, not proof of global RL convergence or safety feasibility.'}
    target = R/'design.json'
    if target.exists():
        assert read(target)==d,'Frozen experiment source or parent changed'
    else:
        write(target,d)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('stage',choices=['train','test','all'])
    args = parser.parse_args()
    freeze()
    for stage in ['train','test'] if args.stage=='all' else [args.stage]:
        fn = train_case if stage=='train' else test_case
        results = []
        with ProcessPoolExecutor(max_workers=2) as pool:
            for f in as_completed([pool.submit(fn,case) for case in ['mixed','spoil']]):
                results.append(f.result())
        write(R/f'{stage}_completion.json',results)
    print(json.dumps({'completed':args.stage,'root':str(R)},ensure_ascii=True),flush=True)


if __name__=='__main__':
    main()

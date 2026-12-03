"""Exploratory 100/10/5/5 direct-D3QN experiment, immutable V12 parent."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse
import gzip
import hashlib
import json
import os
import statistics as st
import sys
import time

W = Path(__file__).resolve().parent
PARENT = W.parent/'mine_operations_v12_joint_20261021'
ENGINE = None
CASE = None
TEST_SEEDS = list(range(20485001, 20485006))
TRAIN_SEEDS = list(range(20602001, 20602013))
VALID_SEEDS = [20603001, 20603002]


def read(p):
    return json.loads(Path(p).read_text(encoding='utf8'))


def write(p, x):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x, ensure_ascii=False, indent=2), encoding='utf8')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def init(case):
    global ENGINE, CASE
    CASE = case
    for key in ['OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS']:
        os.environ[key] = '1'
    sys.path[:0] = [str(W), str(PARENT/case), str(PARENT)]
    from joint_engine import OperatingEngine
    import frozen_engine
    import direct_policy
    frozen_engine.ClockedFixed = direct_policy.DirectDispatcher
    ENGINE = OperatingEngine()


def cost(r):
    p, k = r['parameters'], r['kpi']
    h = p['shift_min']/60
    return k['equivalent_energy_kwh_assumed'] + h*(10*p['truck_count']+100*p['shovel_count']+
        20*p['station_count']+2*p['station_count']*p['battery_packs_per_station']) + 20*k['swap_count']


def invoke(seed, weights=None, shift=1260, log=False):
    import direct_policy as dp
    dp.ACTIVE_WEIGHTS = weights
    r = ENGINE.run('fixed_0p050', seed=seed, truck_count=100, shovel_count=10,
          station_count=5, battery_packs_per_station=5, shift_min=shift,
          config_override={'batch_window_min': 0.}, include_log=log)
    r['parameters']['policy'] = 'direct_masked_d3qn'
    r['case'] = CASE
    r['label'] = 'direct_masked_d3qn'
    r['direct_policy_sha256'] = sha(W/'direct_policy.py')
    r['selected_weights_sha256'] = hashlib.sha256(json.dumps(weights, sort_keys=True).encode()).hexdigest() if weights else None
    if log:
        from src.independent_audit import audit_serialized_log
        check = audit_serialized_log(r['replay_log'], ENGINE.network,
                    transport_reserve_soc_pct=21.5808, swap_arrival_soc_pct=19.)
        assert check == r['audit']
        r['independent_rechecked'] = True
    if CASE == 'spoil':
        assert r['kpi']['coal_tons'] == 0
    return r


def brief(r):
    return {'seed': r['parameters']['seed'], 'tons': r['kpi']['total_tons'],
            'audit_passed': r['audit']['passed'], 'physical_passed': r['physical_audit']['passed'],
            'violations': r['audit']['violations'], 'unit_example_cost': cost(r)/max(1, r['kpi']['total_tons']),
            'actions': r['kpi']['direct_action_counts'], 'elapsed_seconds': r['elapsed_seconds']}


def save_run(r, stage, suffix):
    from replay_io import save, compact, expand
    log = r.pop('replay_log')
    assert expand(compact(log)) == log
    path = W/'results/replays'/f'{CASE}_{stage}_{suffix}.json.gz'
    path.parent.mkdir(parents=True, exist_ok=True)
    save(path, log)
    r['replay_file'] = str(path.relative_to(W))
    r['replay_sha256'] = sha(path)
    write(W/'results'/stage/CASE/f'{suffix}.json', r)
    return r


def engineering(_):
    import direct_policy as dp
    import torch
    assert int(dp.masked_argmax(torch.tensor([[100., 3., 2.]]), torch.tensor([[False, True, True]]))[0]) == 1
    dp.TRAINING_SEED = 20600001
    a = invoke(20600002, shift=120, log=True)
    assert a['kpi']['mcf_solver_calls'] == 0
    assert a['audit']['passed'], a['audit']['violations']
    # No future execution draw is allowed while constructing action masks/state.
    from joint_engine import JointSimulator
    from direct_policy import DirectDispatcher
    from src.centralized_dispatcher import CentralizedDispatchConfig
    import frozen_engine
    import joint_simulator
    d = DirectDispatcher(frozen_engine.FACADE, ENGINE.summary, ENGINE.network,
           seed=20600002, scenario=dict(a['replay_log']['scenario']), truck_count=100,
           config=CentralizedDispatchConfig.from_mapping(ENGINE.fixed))
    original = joint_simulator.route_factor
    def forbidden(seed, route, field, scenario, depart=0):
        if field == 'execution_travel':
            raise AssertionError('Direct policy accessed future execution travel')
        return original(seed, route, field, scenario, depart)
    joint_simulator.route_factor = forbidden
    def service_forbidden(*args, **kwargs):
        raise AssertionError('Direct policy accessed future service draws')
    d.base.sample_loading_time = d.base.sample_unloading_time = d.base.sample_swap_time = service_forbidden
    try:
        s, mask, opts = d.choices(next(iter(d.base.trucks.values())), 0.)
        assert mask.any() and len(s) == d.agent.size
    finally:
        joint_simulator.route_factor = original
    # Greedy inference must exactly reproduce an identical seed.
    weights = dp.ACTIVE_AGENT.export(d.catalog)
    dp.TRAINING_SEED = None
    b = invoke(20600003, weights, shift=120, log=True)
    c = invoke(20600003, weights, shift=120, log=True)
    assert b['replay_log'] == c['replay_log']
    assert b['audit']['passed'], b['audit']['violations']
    save_run(a, 'engineering', 'exploration')
    save_run(b, 'engineering', 'deterministic')
    out = {'case': CASE, 'passed': True, 'action_count': len(d.catalog),
           'state_size': len(s), 'masking_checked': True, 'no_mcf': True,
           'future_draw_poison_checked': True, 'deterministic_checked': True}
    write(W/'results/engineering'/f'{CASE}.json', out)
    return out


def train(_):
    import direct_policy as dp
    path = W/'results/training'/f'{CASE}.json'
    if path.exists():
        return read(path)
    dp.ACTIVE_AGENT = None
    dp.TRAINING_SEED = 20601001
    rows = []
    began = time.time()
    for i, seed in enumerate(TRAIN_SEEDS, 1):
        r = invoke(seed)
        rows.append(dict(episode=i, **brief(r), steps=dp.ACTIVE_AGENT.steps, updates=dp.ACTIVE_AGENT.updates))
        # Stable catalog exposed by the active dispatcher, no cost ranking.
        catalog = dp.LAST_CATALOG
        if i in [6, 12]:
            write(W/'models'/f'{CASE}_episode{i}.json', dp.ACTIVE_AGENT.export(catalog))
        write(W/'results/training'/f'{CASE}_progress.json', {'case': CASE, 'done': i, 'total': 12,
                    'elapsed_seconds': time.time()-began, 'history': rows})
        print(json.dumps({'stage': 'training', 'case': CASE, 'episode': i, **brief(r)}), flush=True)
    out = {'case': CASE, 'model_seed': dp.TRAINING_SEED, 'episodes': rows, 'elapsed_seconds': time.time()-began}
    write(path, out)
    return out


def validate(_):
    import direct_policy as dp
    dp.TRAINING_SEED = None
    rows = []
    for ep in [6, 12]:
        weights = read(W/'models'/f'{CASE}_episode{ep}.json')
        for seed in VALID_SEEDS:
            path = W/'results/validation'/CASE/f'{ep}_{seed}.json'
            r = read(path) if path.exists() else save_run(invoke(seed, weights, log=True), 'validation', f'{ep}_{seed}')
            rows.append(dict(checkpoint=ep, **brief(r)))
            print(json.dumps({'stage': 'validation', 'case': CASE, 'checkpoint': ep, **brief(r)}), flush=True)
    score = lambda ep: (sum(r['audit_passed'] for r in rows if r['checkpoint']==ep),
                       st.mean(r['tons'] for r in rows if r['checkpoint']==ep),
                       -st.mean(r['unit_example_cost'] for r in rows if r['checkpoint']==ep))
    chosen = max([6, 12], key=score)
    out = {'case': CASE, 'checkpoint': chosen, 'weights_path': f'models/{CASE}_episode{chosen}.json',
           'weights_sha256': sha(W/'models'/f'{CASE}_episode{chosen}.json'), 'validation': rows}
    write(W/'results/selection'/f'{CASE}.json', out)
    return out


def test(_):
    import direct_policy as dp
    dp.TRAINING_SEED = None
    selected = read(W/'results/selection'/f'{CASE}.json')
    weights = read(W/selected['weights_path'])
    assert sha(W/selected['weights_path']) == selected['weights_sha256']
    rows = []
    for seed in TEST_SEEDS:
        path = W/'results/test'/CASE/f'{seed}.json'
        r = read(path) if path.exists() else save_run(invoke(seed, weights, log=True), 'test', str(seed))
        rows.append(r)
        print(json.dumps({'stage': 'test', 'case': CASE, **brief(r)}), flush=True)
    write(W/'results/test'/f'{CASE}.json', {'runs': rows})
    return {'case': CASE, 'runs': len(rows), 'passed': sum(r['audit']['passed'] for r in rows)}


def freeze():
    parent_files = {str(p.relative_to(PARENT)): sha(p) for p in PARENT.rglob('*')
                    if p.is_file() and p.suffix in ['.py', '.json'] and '__pycache__' not in p.parts}
    data = {'schema': 'direct-d3qn-pilot.v1', 'configuration': [100,10,5,5],
       'cases': ['mixed', 'spoil'], 'training_seed': 20601001, 'training_environment_seeds': TRAIN_SEEDS,
       'validation_seeds': VALID_SEEDS, 'paired_test_seeds': TEST_SEEDS,
       'checkpoints': [6,12], 'test_count': 10, 'training_episodes': 24, 'validation_count': 8,
       'training': 'from scratch, single initialization per case, 2x64 hidden layers, masked Double-DQN targets, Huber loss, Adam 3e-4, gamma .999, target soft update .01, update each 4 actions, batch 64, replay 20000, epsilon .5 to .03 over 24000 actions',
       'reward': 'observed total tonnes/1000 - .001*observed cumulative queue minutes -1000*hard violations; interval increments, no MCF cost or teacher',
       'actions': 'all material-compatible shovel/dump pairs, any feasible station (SOC<99), one-minute wait (up to two consecutive), safe home return when endgame or no feasible production',
       'selection': '2 validation seeds; audit count, mean tonnes, unit illustrative cost; only checkpoint6/12, no test tuning',
       'boundaries': 'Exploratory small-budget comparison, not a converged or equal-training-budget superiority test. Fleet-ready order and shortest-route model remain fixed; safety masks, execution and audit retained. No MCF assignment.',
       'parent_sha256': parent_files,
       'source_sha256': {p.name: sha(p) for p in [W/'study.py', W/'direct_policy.py']}}
    path = W/'inputs/design.json'
    if path.exists():
        assert read(path)==data, 'Frozen parent or source changed'
    else:
        write(path, data)
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('stage', choices=['engineering', 'train', 'validate', 'test', 'all'])
    args = parser.parse_args()
    freeze()
    for stage in ['engineering', 'train', 'validate', 'test'] if args.stage=='all' else [args.stage]:
        if stage != 'engineering':
            assert all(read(W/'results/engineering'/f'{case}.json')['passed'] for case in ['mixed','spoil'])
        function = {'engineering': engineering, 'train': train, 'validate': validate, 'test': test}[stage]
        out = []
        # Separate spawned processes prevent case-local modules from sharing maps.
        with ProcessPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(case_worker, case, stage) for case in ['mixed','spoil']]
            for f in as_completed(futures):
                out.append(f.result())
        write(W/'results'/f'{stage}_completion.json', out)
    print(json.dumps({'completed': args.stage}), flush=True)


def case_worker(case, stage):
    init(case)
    return {'engineering': engineering, 'train': train, 'validate': validate, 'test': test}[stage](None)


if __name__ == '__main__':
    main()

"""Frozen-weight 2x2 ablation. Exactly 80 new full-shift runs, no training."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
import argparse, copy, hashlib, json, os, sys, time

ROOT = Path('D:/boonray_codex_worktrees/5931/boonray')
sys.path.insert(0, 'D:/boonray_migration_20261021')
import resume_v20  # Historical path identities only; no scientific changes.
W = ROOT / 'mine_operations_v23_ablation_20261022'
PARENT = ROOT / 'mine_operations_v12_joint_20261021'
DEST = Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/SSAMBCB双因素消融_20261022')
R = DEST / '实验归档'
SEEDS = list(range(20485001, 20485021))
ENGINE = None
CASE = None
CONFIG = None
NAMES = {'M00': '立即MCF', 'M10': '仅D3QN触发', 'M01': '仅瓶颈代价', 'M11': '完整SS-AMBC-B'}


def read(p): return json.loads(Path(p).read_text(encoding='utf8'))
def write(p, x):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    q = p.with_suffix(p.suffix + '.writing')
    q.write_text(json.dumps(x, ensure_ascii=False, indent=2), encoding='utf8'); q.replace(p)
def sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda: f.read(4*1024*1024), b''): h.update(block)
    return h.hexdigest()
def digest(x): return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def init(case):
    global ENGINE, CASE, CONFIG
    for key in ['OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS']: os.environ[key] = '1'
    CASE = case
    sys.path[:0] = [str(W), str(PARENT/case), str(PARENT)]
    from joint_engine import OperatingEngine
    ENGINE = OperatingEngine()
    CONFIG = read(PARENT/'results/selection.json')[case]['ss_d3qn_b']['config']


def baseline(case):
    rows = read(PARENT/f'results/confirmation/{case}/completed.json')['runs']
    return [r for r in rows if r['label'] in ['immediate_mcf', 'ss_d3qn_b']
            and [r['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']] == [100,10,5,5]]


def contract():
    from src.centralized_dispatcher import CentralizedDispatchConfig
    from joint_fields import SPEC
    fixed = asdict(CentralizedDispatchConfig.from_mapping(dict(ENGINE.fixed, batch_window_min=0.)))
    base = asdict(CentralizedDispatchConfig.from_mapping(CONFIG))
    differences = {k: [fixed[k], base[k]] for k in fixed if fixed[k] != base[k]}
    assert not set(differences) - {'name','batch_window_min'}, differences
    rows = baseline(CASE)
    assert len(rows) == 40
    archived = []
    for row in rows:
        assert row['model_sha256'] == ENGINE.table_hash
        assert row['parameters']['seed'] in SEEDS and row['parameters']['shift_min'] == 1260
        assert row['parameters']['nominal_battery_capacity_kwh'] == 800
        assert row['joint_noise_spec'] == SPEC
        effective = dict(ENGINE.d3qn); effective.update(CONFIG)
        expected = digest(effective) if row['label']=='ss_d3qn_b' else digest(dict(ENGINE.fixed,batch_window_min=0.))
        assert row['parameters']['policy_config_sha256'] == expected
        replay = PARENT/row['replay_file']; assert sha(replay) == row['replay_sha256']
        archived.append(dict(policy=row['label'], seed=row['parameters']['seed'],
          replay_file=str(replay), replay_sha256=row['replay_sha256']))
    record = dict(schema='ssambcb-factorial-frozen.v1', case=CASE, resources=[100,10,5,5],
      seeds=SEEDS, shift_min=1260, reuse_rows=40, new_rows=40, new_methods=['M10','M01'],
      config=CONFIG, selected_config_sha256=digest(CONFIG), parent_model_sha256=ENGINE.table_hash,
      baseline_sha256=sha(PARENT/f'results/confirmation/{CASE}/completed.json'),
      selection_sha256=sha(PARENT/'results/selection.json'),
      sources={str(W/n):sha(W/n) for n in ['study.py','controller.py']},
      common_base_config_differences=differences, noise=SPEC, baseline_replays=archived,
      no_training=True, no_parameter_selection=True,
      inference='Exploratory frozen deployed-policy ablation on reused paired seeds, not retrained-policy optimum',
      price_off={'alpha':0.,'beta':0.}, trigger_off='effective_window always zero; all simultaneous observed requests remain eligible',
      primary='paired total transport tons; 4 simple effects and interaction per case, Holm over all 10 tests')
    path=R/CASE/'design.json'
    if path.exists(): assert read(path)==record, 'Frozen sources or inputs changed'
    else: write(path,record)
    return record


def job(method, seed, shift=1260, stage='formal'):
    target=R/CASE/stage/f'{method}_{seed}.json'
    if target.exists():
        old=read(target); assert old['design_sha256']==sha(R/CASE/'design.json')
        assert sha(R/old['replay_file'])==old['replay_sha256']; return old
    from controller import InstrumentedB, ImmediatePricedB
    from src.independent_audit import audit_serialized_log
    from replay_io import save, load
    import frozen_engine
    assert method in ['M10','M01']
    config=copy.deepcopy(CONFIG)
    if method=='M10': config.update(alpha=0.,beta=0.)
    prior=frozen_engine.EnhancedD3QN
    frozen_engine.EnhancedD3QN=InstrumentedB if method=='M10' else ImmediatePricedB
    try:
        row=ENGINE.run('ss_d3qn_b',seed=seed,truck_count=100,shovel_count=10,station_count=5,
          battery_packs_per_station=5,shift_min=shift,config_override=config,include_log=True)
    finally: frozen_engine.EnhancedD3QN=prior
    log=row.pop('replay_log')
    audit=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==row['audit']
    assert row['model_sha256']==read(R/CASE/'design.json')['parent_model_sha256']
    if CASE=='spoil': assert row['kpi']['coal_tons']==0
    if method=='M01':
        assert row['kpi']['dispatch_hold_min']==0
        assert row['kpi']['d3qn_q_count']==0
    else:
        assert row['kpi']['b_price_diagnostics']['priced_transport_candidates']==0
    replay=R/'replays'/f'{CASE}_{stage}_{method}_{seed}.json.gz'
    replay.parent.mkdir(parents=True,exist_ok=True); save(replay,log); assert load(replay)==log
    row.update(case=CASE,label=method,stage=stage,design_sha256=sha(R/CASE/'design.json'),
      replay_file=str(replay.relative_to(R)),replay_sha256=sha(replay),independent_rechecked=True,
      effective_ablation_config=config,method_sources=read(R/CASE/'design.json')['sources'])
    write(target,row)
    print(json.dumps(dict(case=CASE,method=method,seed=seed,tons=row['kpi']['total_tons'],
      audit=audit['passed'],seconds=round(row['elapsed_seconds'],1))),flush=True)
    return row


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('stage',choices=['check','engineering','formal'])
    ap.add_argument('--case',choices=['mixed','spoil','both'],default='both')
    ap.add_argument('--workers',type=int,default=8); args=ap.parse_args()
    cases=['mixed','spoil'] if args.case=='both' else [args.case]
    # Initializers run in fresh processes to prevent case-specific import leakage.
    for case in cases:
        began=time.time()
        with ProcessPoolExecutor(max_workers=1,initializer=init,initargs=(case,)) as pool:
            design=pool.submit(contract).result()
        print(json.dumps(dict(case=case,contract=True,parent=design['parent_model_sha256'])),flush=True)
        if args.stage=='check': continue
        if args.stage=='engineering':
            with ProcessPoolExecutor(max_workers=2,initializer=init,initargs=(case,)) as pool:
                rows=[f.result() for f in [pool.submit(job,m,20994001,120,'engineering') for m in ['M10','M01']]]
            assert all(r['audit']['passed'] for r in rows)
            continue
        assert len(list((R/case/'engineering').glob('*.json')))==2
        rows=[]
        with ProcessPoolExecutor(max_workers=args.workers,initializer=init,initargs=(case,)) as pool:
            futures=[pool.submit(job,m,seed) for m in ['M10','M01'] for seed in SEEDS]
            for future in as_completed(futures):
                rows.append(future.result())
                write(R/case/'progress.json',dict(done=len(rows),total=40,audit_passed=sum(r['audit']['passed'] for r in rows),elapsed_seconds=time.time()-began))
        assert len(rows)==40
        write(R/case/'completed.json',dict(runs=sorted(rows,key=lambda r:(r['label'],r['parameters']['seed']))))


if __name__=='__main__': main()

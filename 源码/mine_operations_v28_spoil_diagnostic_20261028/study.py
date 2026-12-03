"""Three new frozen variants, 20 paired seeds each; reuse archived S1.

This study diagnoses an already-viewed comparison set; it does not tune,
replace manuscripts, retrain weights, or execute archived baseline methods.
"""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse, copy, hashlib, json, os, sys, time

ROOT=Path('D:/boonray_codex_worktrees/5931/boonray')
W=ROOT/'mine_operations_v28_spoil_diagnostic_20261028'
PARENT=ROOT/'mine_operations_v12_joint_20261021'
PROTO=ROOT/'experiment_protocol_20261023'
OLD=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/SSAMBCB固定种子分工况优化_20261023/实验归档_精确记忆实现')
DEST=OLD.parent.parent/'纯剥离简化机制诊断_20261028'
R=DEST/'实验归档_同源运行时'
METHODS={
    'F_S':dict(planning='full',release='spoil'),
    'S_M':dict(planning='short',release='mixed'),
    'F_M':dict(planning='full',release='mixed'),
}
SEEDS=list(range(20885001,20885021))
ENGINE=None
BASE_CONFIG=None
BASE_METHOD=None

def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,value):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    temp=p.with_suffix(p.suffix+'.writing')
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')
    temp.replace(p)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
    return h.hexdigest()
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def weight_keys(c):
    return [k for k in c if k.startswith('d3qn_') and isinstance(c[k],list) and 'training' not in k]
def weight_digest(c):return digest({k:c[k] for k in weight_keys(c)})
def init():
    global ENGINE,BASE_CONFIG,BASE_METHOD
    for k in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[k]='1'
    # Use the installed runtime used by the frozen experiments, not the
    # document-authoring runtime, which has no OR-Tools and could fall back.
    import numpy, scipy, ortools
    from ortools.graph.python import min_cost_flow
    assert numpy.__version__=='2.2.6' and scipy.__version__=='1.14.1' and ortools.__version__=='9.15.6755'
    sys.path.insert(0,'D:/boonray_migration_20261021')
    import resume_v20
    sys.path[:0]=[str(W),str(ROOT/'mine_operations_v21_production_20261022'),
        str(ROOT/'mine_operations_v20_consistent_20261021'),str(ROOT/'mine_operations_v19_intent_20261021'),
        str(ROOT/'mine_operations_v18_fair_chain_20261021'),str(ROOT/'mine_operations_v17_mixed_chain_20261021'),
        str(ROOT/'mine_operations_v16_six_20261021'),str(PARENT/'spoil'),str(PARENT),str(PROTO)]
    from joint_engine import OperatingEngine
    from src.centralized_dispatcher import ortools_min_cost_flow
    assert ortools_min_cost_flow is not None, 'No assignment-solver fallback allowed'
    ENGINE=OperatingEngine()
    candidate=read(OLD/'spoil/selection.json')['candidate']
    assert candidate['id']=='S1'
    BASE_CONFIG=copy.deepcopy(candidate['config'])
    BASE_METHOD=candidate['method']

def configuration(method):
    config=copy.deepcopy(BASE_CONFIG)
    if method['release']=='mixed':config['batch_window_min']=1.
    assert weight_digest(config)==weight_digest(BASE_CONFIG)
    return config

def freeze():
    from joint_fields import SPEC
    from archived_comparison import baseline
    protocol=read(PROTO/'protocol.json')
    assert protocol['paired_seeds']==SEEDS and protocol['joint_noise_spec']==SPEC
    old=read(OLD/'spoil/formal.json')['runs']
    assert len(old)==20 and sorted(r['parameters']['seed'] for r in old)==SEEDS
    assert all(r['joint_noise_spec']==SPEC and r['parent_model_sha256']==ENGINE.table_hash for r in old)
    assert all(r['config']==BASE_CONFIG and r['job']['method']==BASE_METHOD for r in old)
    assert all(sha(OLD/r['replay_file'])==r['replay_sha256'] for r in old)
    baseline_sources={m:baseline('spoil',m) for m in ['alns','ga','fixed_1min','basic']}
    assert all(r['parent_model_sha256']==ENGINE.table_hash for rows in baseline_sources.values() for r in rows)
    source_paths=[W/'study.py',W/'controller.py',PROTO/'protocol.json',PROTO/'archived_comparison.py']
    for directory in ['mine_operations_v25_case_refine_20261023','mine_operations_v26_cached_refine_20261023','mine_operations_v27_memo_refine_20261023']:
        source_paths.append(ROOT/directory/'tuned_dispatch.py')
    for directory in ['mine_operations_v21_production_20261022','mine_operations_v20_consistent_20261021','mine_operations_v19_intent_20261021',
                      'mine_operations_v18_fair_chain_20261021','mine_operations_v17_mixed_chain_20261021']:
        source_paths.extend((ROOT/directory).glob('*dispatch.py'))
    mixed=read(OLD/'mixed/selection.json')['candidate']
    design=dict(schema='spoil-simplification-diagnostic.v1',case='spoil',resources=protocol['resources'],
        seeds=SEEDS,noise=SPEC,physical_model_sha256=ENGINE.table_hash,
        archived_S_S_source=str(OLD/'spoil/formal.json'),archived_S_S_sha256=sha(OLD/'spoil/formal.json'),
        variants=METHODS,all_configs={name:configuration(m) for name,m in METHODS.items()},
        weight_hash=weight_digest(BASE_CONFIG),mixed_weight_hash=weight_digest(mixed['config']),
        networks_equal_between_archived_cases=weight_digest(BASE_CONFIG)==weight_digest(mixed['config']),
        release_factor={'spoil':'Original S1 effective_window, max 0.430226 min, no WAIT bias',
                        'mixed':'Existing L2 linear end-shift contraction, max 1 min, public-cohort WAIT bias 0.5'},
        planning_factor={'short':'Archived S1 short-horizon allocation',
                         'full':'Existing 120-min, two-cycle preview, shared arrival calendar, persistent intentions, at most 32 exchanges; early credit 2000'},
        controlled='All cells use archived spoil S1 weights, SOC thresholds, alpha/beta, resources, physical guards and full routine noise',
        budget='60 new full shifts; archived S_S 20 reused; no baseline reruns; no training',
        inference='Frozen diagnostic on previously viewed fixed20; no test-guided tuning or independent-confirmation claim',
        no_parameter_selection=True,no_manuscript_changes=True,
        runtime=dict(python=sys.executable,numpy='2.2.6',scipy='1.14.1',ortools='9.15.6755'),
        sources={str(p):sha(p) for p in source_paths})
    path=R/'design.json'
    if path.exists():assert read(path)==design,'Frozen design changed'
    else:write(path,design)
    write(R/'archive_S_S.json',dict(runs=old,archive_only=True))
    print(json.dumps(dict(design=str(path),new_formal_runs=60,archived_runs=20,weights_equal=design['networks_equal_between_archived_cases']),ensure_ascii=False),flush=True)
    return design

def run_job(name,seed,shift=1260,stage='formal',verify=False):
    target=R/stage/f'{name}_{seed}.json'
    if target.exists():
        row=read(target)
        assert row['design_sha256']==sha(R/'design.json')
        assert sha(R/row['replay_file'])==row['replay_sha256']
        return row
    import frozen_engine,controller
    from replay_io import save,load
    from src.independent_audit import audit_serialized_log
    method=dict(METHODS[name])
    if verify:method['verify_score']=True
    config=configuration(method)
    original=frozen_engine.EnhancedD3QN
    frozen_engine.EnhancedD3QN=controller.policy(method)
    try:
        row=ENGINE.run('ss_d3qn_b',seed=seed,truck_count=100,shovel_count=10,station_count=5,
            battery_packs_per_station=5,shift_min=shift,config_override=config,include_log=True)
    finally:frozen_engine.EnhancedD3QN=original
    log=row.pop('replay_log')
    audit=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==row['audit']
    from joint_fields import SPEC
    assert row['joint_noise_spec']==SPEC and all(log['scenario'].get(k)==v for k,v in SPEC.items())
    assert log['scenario']['ideal_execution_guard'] is False
    assert row['model_sha256']==read(R/'design.json')['physical_model_sha256']
    assert row['kpi']['coal_tons']==0
    replay=R/'replays'/f'{stage}_{name}_{seed}.json.gz'
    replay.parent.mkdir(parents=True,exist_ok=True)
    save(replay,log);assert load(replay)==log
    row.update(case='spoil',label=name,diagnostic_method=method,config=config,
        design_sha256=sha(R/'design.json'),parent_model_sha256=ENGINE.table_hash,
        replay_file=str(replay.relative_to(R)),replay_sha256=sha(replay),independent_rechecked=True)
    write(target,row)
    gate=row['kpi']['trigger_observations']
    print(json.dumps(dict(stage=stage,variant=name,seed=seed,tons=row['kpi']['total_tons'],
        waits=gate['d3qn_wait_count'],clears=gate['d3qn_clear_count'],audit=audit['passed'],
        seconds=round(row['elapsed_seconds'],1)),ensure_ascii=False),flush=True)
    return row

def jobs(items,workers,stage):
    rows=[];start=time.time()
    with ProcessPoolExecutor(max_workers=workers,initializer=init) as pool:
        future={pool.submit(run_job,*j):j for j in items}
        for f in as_completed(future):
            rows.append(f.result())
            write(R/f'progress_{stage}.json',dict(done=len(rows),total=len(items),elapsed_seconds=time.time()-start,
                completed=[dict(variant=r['label'],seed=r['parameters']['seed']) for r in rows]))
    rows.sort(key=lambda r:(r['label'],r['parameters']['seed']))
    write(R/f'{stage}.json',dict(runs=rows))
    return rows

def main():
    parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['freeze','check','formal','all'])
    parser.add_argument('--workers',type=int,default=8);args=parser.parse_args()
    init();freeze()
    if args.stage=='freeze':return
    if args.stage in ['check','all']:
        checks=jobs([(name,20880091,120,'engineering',True) for name in METHODS],3,'engineering')
        assert all(r['audit']['passed'] for r in checks),'Engineering audit failed; inspect before formal runs'
        repeat=jobs([('F_S',20880091,120,'determinism',True)],1,'determinism')[0]
        first=next(r for r in checks if r['label']=='F_S')
        # Machine timing is not deterministic. Serialized event replay is.
        from replay_io import load
        assert load(R/first['replay_file'])==load(R/repeat['replay_file'])
        write(R/'engineering_passed.json',dict(audits=True,exact_score_checks=True,deterministic_event_replay=True))
    if args.stage in ['formal','all']:
        assert (R/'engineering_passed.json').exists()
        rows=jobs([(name,seed,1260,'formal',False) for name in METHODS for seed in SEEDS],args.workers,'formal')
        from archived_comparison import validate_new
        for name in METHODS:assert validate_new([r for r in rows if r['label']==name],'spoil')
        write(R/'completed.json',dict(new_formal_runs=60,baseline_runs=0,training_runs=0,
            all_audits_passed=all(r['audit']['passed'] for r in rows),runs=rows))

if __name__=='__main__':main()

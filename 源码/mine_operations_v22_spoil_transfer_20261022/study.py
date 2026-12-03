"""Frozen mixed R14 transfer to spoil-only; no training or baseline reruns."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import argparse,hashlib,json,os,sys,statistics as st,time,math

ROOT=Path('D:/boonray_codex_worktrees/5931/boonray')
sys.path.insert(0,'D:/boonray_migration_20261021')
import resume_v20  # Preserve historical path identities after migration.
W=ROOT/'mine_operations_v22_spoil_transfer_20261022'
METHOD=ROOT/'mine_operations_v21_production_20261022'
PARENT=ROOT/'mine_operations_v12_joint_20261021'
HIST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/六策略独立元启发式比较_20261021/实验归档')
MIXED=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合生产优先与任务延续改进_20261022/实验归档/r14')
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/R14冻结参数全剥离直接验证_20261022')
R=DEST/'实验归档'
TEST=list(range(20885001,20885021))
ENGINE=None;POLICY=None;CONFIG=None;SPEC=None
NAMES={'r14':'R14冻结迁移版','alns':'ALNS','basic':'Basic','fixed_1min':'固定1 min MCF','ss_ambc_b':'原SS-AMBC-B','ga':'GA','vns':'VNS'}

def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def write(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    q=p.with_suffix(p.suffix+'.writing');q.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8');q.replace(p)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda:f.read(4*1024*1024),b''):h.update(block)
    return h.hexdigest()
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def init():
    global ENGINE,POLICY,CONFIG,SPEC
    for k in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[k]='1'
    sys.path[:0]=[str(METHOD),str(ROOT/'mine_operations_v20_consistent_20261021'),
      str(ROOT/'mine_operations_v19_intent_20261021'),str(ROOT/'mine_operations_v18_fair_chain_20261021'),
      str(ROOT/'mine_operations_v17_mixed_chain_20261021'),str(ROOT/'mine_operations_v16_six_20261021'),
      str(PARENT/'spoil'),str(PARENT)]
    from joint_engine import OperatingEngine
    ENGINE=OperatingEngine()
    from revision14_dispatch import ProductionContinuityMCF,SPEC as method_spec
    import continuity_dispatch as common
    common.ProductionContinuityMCF=ProductionContinuityMCF;common.SPEC=method_spec
    POLICY=ProductionContinuityMCF;SPEC=method_spec
    CONFIG=read(PARENT/'results/selection.json')['mixed']['ss_d3qn_b']['config']
    import frozen_engine
    assert all(s.material=='spoil' for s in [type('S',(),x)() for x in frozen_engine.legacy.RESOURCE_LAYOUT['shovels']])

def freeze():
    original=read(MIXED/'design.json')
    assert SPEC==original['spec']
    for n,h in original['new_sources'].items():assert sha(METHOD/n)==h,n
    parent_design=ROOT/'mine_operations_v20_consistent_20261021'
    p=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合到达感知与持续意向修正版_20261021/实验归档/design.json')
    assert sha(p)==original['parent_design_sha256']
    for n,h in read(p)['sources'].items():assert sha(n)==h,n
    for n,h in read(p)['new_sources'].items():assert sha(parent_design/n)==h,n
    baseline=read(HIST/'formal/spoil.json')['runs']
    assert len(baseline)==120
    for row in baseline:
        assert row['parent_model_sha256']==ENGINE.table_hash
        assert [row['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']]==[100,10,5,5]
        assert row['parameters']['shift_min']==1260 and row['parameters']['seed'] in TEST
        assert row['kpi']['coal_tons']==0
    data=dict(schema='r14-frozen-spoil-transfer.v1',case='spoil',resources=[100,10,5,5],shift_min=1260,seeds=TEST,
      spec=SPEC,method_sources=original['new_sources'],mixed_design_sha256=sha(MIXED/'design.json'),
      mixed_config_sha256=digest(CONFIG),physical_model_sha256=ENGINE.table_hash,
      driver_sha256=sha(W/'study.py'),baseline_archive_sha256=sha(HIST/'formal/spoil.json'),
      no_retraining=True,no_parameter_selection=True,baseline_new_runs=0,
      baseline_policies=sorted({x['label'] for x in baseline}),
      inference='frozen-parameter cross-scenario comparison on existing paired seeds; not fresh independent confirmation',
      primary_comparisons=['alns','fixed_1min','ss_ambc_b','basic'],
      primary_metric='completed spoil transportation tons',
      no_guaranteed_rank=True,no_changes_after_observing_spoil_outcomes=True)
    path=R/'design.json'
    if path.exists():assert read(path)==data,'Frozen experiment changed'
    else:write(path,data)
    return data

def job(seed,shift=1260,stage='formal'):
    path=R/stage/f'{seed}.json'
    if path.exists():
        row=read(path);assert row['design_sha256']==sha(R/'design.json');assert sha(R/row['replay_file'])==row['replay_sha256'];return row
    from replay_io import save,load
    from joint_fields import SPEC as noise_spec
    from src.independent_audit import audit_serialized_log
    import frozen_engine
    previous=frozen_engine.EnhancedD3QN;frozen_engine.EnhancedD3QN=POLICY
    try:row=ENGINE.run('ss_d3qn_b',seed=seed,truck_count=100,shovel_count=10,station_count=5,
      battery_packs_per_station=5,shift_min=shift,config_override=CONFIG,include_log=True)
    finally:frozen_engine.EnhancedD3QN=previous
    log=row.pop('replay_log')
    assert log['scenario']['material_scope']=='spoil_only'
    assert all(log['scenario'][k]==v for k,v in noise_spec.items())
    assert row['kpi']['coal_tons']==0 and all(x['material']=='spoil' for x in log['production_events'])
    assert row['kpi']['chain_method_spec']==SPEC
    assert sum(row['kpi']['accepted_material_commitments'].values())==row['kpi']['transport_assignments']
    audit=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==row['audit']
    rp=R/'replays'/f'{stage}_{seed}.json.gz';rp.parent.mkdir(parents=True,exist_ok=True);save(rp,log);assert load(rp)==log
    row['parameters'].update(native_policy='ss_d3qn_b',policy='r14_frozen_spoil',chain_method_spec=SPEC)
    row['parameters_sha256']=digest(row['parameters']);row['parent_model_sha256']=row['model_sha256']
    row['model_sha256']=digest(dict(parent=ENGINE.table_hash,method=read(R/'design.json')['method_sources'],spec=SPEC))
    row.update(label='r14',case='spoil',stage=stage,design_sha256=sha(R/'design.json'),
      replay_file=str(rp.relative_to(R)),replay_sha256=sha(rp),independently_rechecked=True)
    write(path,row)
    print(json.dumps(dict(seed=seed,stage=stage,tons=row['kpi']['total_tons'],audit=audit['passed'],seconds=row['elapsed_seconds'])),flush=True)
    return row

def main():
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['check','engineering','formal']);ap.add_argument('--workers',type=int,default=6);args=ap.parse_args()
    init();d=freeze()
    if args.stage=='check':print(json.dumps(d,ensure_ascii=False));return
    if args.stage=='engineering':
        row=job(20993001,120,'engineering');assert row['audit']['passed'];return
    assert read(R/'engineering/20993001.json')['audit']['passed']
    rows=[]
    with ProcessPoolExecutor(max_workers=args.workers,initializer=init) as pool:
        for future in as_completed([pool.submit(job,s) for s in TEST]):
            rows.append(future.result());write(R/'progress.json',dict(done=len(rows),requested=20,audit_passed=sum(r['audit']['passed'] for r in rows)))
    write(R/'completed.json',dict(runs=sorted(rows,key=lambda x:x['parameters']['seed'])))

if __name__=='__main__':main()

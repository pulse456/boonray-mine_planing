"""Only new mixed-case runs. Archived V3 and ALNS are read-only references."""
import sys,json,time,hashlib,argparse,os
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed

ROOT=Path('D:/boonray_codex_worktrees/5931/boonray')
MIGRATION=Path('D:/boonray_migration_20261021')
sys.path.insert(0,str(MIGRATION))
import resume_v20 # preserve frozen logical identities across the D-drive move
import experiment as parent # when executed as __main__, this resolves V20

W=ROOT/'mine_operations_v21_production_20261022'
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合生产优先与任务延续改进_20261022')
R=DEST/'实验归档'/'r1'
TEST=list(range(20885001,20885021))

def initialize():
    parent.init();sys.path.insert(0,str(W))

def freeze():
    from continuity_dispatch import SPEC
    sources=dict(parent.freeze()['new_sources'])
    d=dict(schema='production-continuity.v1',resources=[100,10,5,5],seeds=TEST,
           spec=SPEC,parent_design_sha256=parent.sha(parent.R/'design.json'),
           sources=sources,new_sources={n:parent.sha(W/n) for n in ['continuity_dispatch.py','experiment.py']},
           comparison_only_gate='all20 audit; mean coal, spoil and total each >= archived ALNS; do not feed outcomes into policy',
           exploratory_reused_seeds=True,baseline_new_runs=0)
    p=R/'design.json'
    if p.exists() and parent.read(p)!=d:
        assert not (R/'formal').exists() and not (R/'engineering').exists(),'Frozen source changed; create a new revision'
        parent.write(R/'preflight_revisions'/f'{parent.sha(p)}.json',parent.read(p));parent.write(p,d)
    else:parent.write(p,d)

def job(seed,shift=1260,stage='formal'):
    from continuity_dispatch import ProductionContinuityMCF,SPEC
    from replay_io import save,load
    from src.independent_audit import audit_serialized_log
    import frozen_engine
    p=R/stage/f'{seed}.json'
    if p.exists():
        old=parent.read(p);assert old['design_sha256']==parent.sha(R/'design.json');return old
    config=parent.read(parent.PARENT/'results/selection.json')['mixed']['ss_d3qn_b']['config']
    old=frozen_engine.EnhancedD3QN;frozen_engine.EnhancedD3QN=ProductionContinuityMCF
    try:r=parent.ENGINE.run('ss_d3qn_b',seed=seed,truck_count=100,shovel_count=10,station_count=5,
        battery_packs_per_station=5,shift_min=shift,config_override=config,include_log=True)
    finally:frozen_engine.EnhancedD3QN=old
    log=r.pop('replay_log');audit=audit_serialized_log(log,parent.ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==r['audit']
    r['kpi'].update(parent.extra_metrics(log));r['parameters'].update(policy='production_continuity_v4',chain_method_spec=SPEC)
    r['parent_model_sha256']=r['model_sha256'];r['parameters_sha256']=parent.digest(r['parameters'])
    r['model_sha256']=parent.digest(dict(parent=r['model_sha256'],method=parent.sha(W/'continuity_dispatch.py')))
    r.update(label='production_continuity_v4',case='mixed',stage=stage,design_sha256=parent.sha(R/'design.json'))
    rp=R/'replays'/f'{stage}_{seed}.json.gz';rp.parent.mkdir(parents=True,exist_ok=True);save(rp,log);assert load(rp)==log
    r.update(replay_file=str(rp.relative_to(R)),replay_sha256=parent.sha(rp));parent.write(p,r)
    print(json.dumps(dict(seed=seed,stage=stage,coal=r['kpi']['coal_tons'],spoil=r['kpi']['spoil_tons'],total=r['kpi']['total_tons'],audit=audit['passed'],seconds=r['elapsed_seconds'])),flush=True)
    return r

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['check','engineering','screen','formal']);p.add_argument('--workers',type=int,default=5);args=p.parse_args()
    initialize();freeze()
    if args.stage=='check':print('Frozen sources and parent valid');return
    if args.stage=='engineering':
        r=job(20992001,120,'engineering');assert r['audit']['passed'];return
    seeds=TEST[:3] if args.stage=='screen' else TEST
    assert parent.read(R/'engineering/20992001.json')['audit']['passed']
    rows=[]
    with ProcessPoolExecutor(max_workers=args.workers,initializer=initialize) as pool:
        for f in as_completed([pool.submit(job,s) for s in seeds]):
            rows.append(f.result());parent.write(R/'progress.json',dict(done=len(rows),requested=len(seeds),audit_passed=sum(x['audit']['passed'] for x in rows)))
    if args.stage=='formal':parent.write(R/'completed.json',dict(runs=sorted(rows,key=lambda r:r['parameters']['seed'])))

if __name__=='__main__':main()

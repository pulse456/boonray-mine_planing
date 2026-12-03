"""Bounded per-case parameter tuning of unchanged SS-AMBC-B; no neural retraining."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import argparse,copy,hashlib,json,os,random,statistics as st,sys,time

ROOT=Path('D:/boonray_codex_worktrees/5931/boonray')
sys.path.insert(0,'D:/boonray_migration_20261021')
import resume_v20
W=ROOT/'mine_operations_v24_case_tuning_20261022'
PARENT=ROOT/'mine_operations_v12_joint_20261021'
SIX=ROOT/'mine_operations_v16_six_20261021'
HIST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/六策略独立元启发式比较_20261021/实验归档')
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/SSAMBCB分工况参数优化_20261022')
R=DEST/'实验归档'
EXPLORE=list(range(20883001,20883004))
VALID=list(range(20884001,20884006))
TEST=list(range(22604301,22604321))
ENGINE=None;CASE=None;BASE=None;FIXED=None
KNOBS=['alpha','beta','force_swap_soc','preventive_swap_soc','swap_service_cost',
       'payload_reward_weight','top_k_transport','batch_window_min']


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
def cost(row):
    k=row['kpi'];return (k['equivalent_energy_kwh_assumed']+45150+20*k['swap_count'])/max(1,k['total_tons'])


def init(case):
    global ENGINE,CASE,BASE,FIXED
    for key in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[key]='1'
    CASE=case;sys.path[:0]=[str(W),str(SIX),str(PARENT/case),str(PARENT)]
    from joint_engine import OperatingEngine
    import frozen_engine
    ENGINE=OperatingEngine();FIXED=frozen_engine.ClockedFixed
    BASE=read(PARENT/'results/selection.json')[case]['ss_d3qn_b']['config']


def initial_candidates(base):
    patches=[{},dict(alpha=0.,beta=0.),dict(alpha=.25,beta=.25),dict(alpha=0.,beta=.25),
      dict(alpha=.25,beta=0.),dict(alpha=.5,beta=.5,swap_service_cost=12.),
      dict(alpha=0.,beta=0.,force_swap_soc=25.,preventive_swap_soc=45.,swap_service_cost=12.,payload_reward_weight=.15,top_k_transport=30),
      dict(alpha=.25,beta=.25,force_swap_soc=25.,preventive_swap_soc=50.,swap_service_cost=24.,payload_reward_weight=.3,top_k_transport=30),
      dict(alpha=0.,beta=.25,force_swap_soc=22.,preventive_swap_soc=40.,swap_service_cost=24.,payload_reward_weight=.3,top_k_transport=30),
      dict(alpha=.25,beta=0.,force_swap_soc=28.,preventive_swap_soc=60.,swap_service_cost=12.,payload_reward_weight=.3,top_k_transport=30),
      dict(alpha=0.,beta=0.,force_swap_soc=25.,preventive_swap_soc=50.,swap_service_cost=24.,payload_reward_weight=.6,top_k_transport=30),
      dict(alpha=.5,beta=.25,force_swap_soc=28.,preventive_swap_soc=50.,swap_service_cost=24.,payload_reward_weight=.6,top_k_transport=12),
      dict(alpha=0.,beta=0.,force_swap_soc=22.,preventive_swap_soc=60.,swap_service_cost=32.,payload_reward_weight=.6,top_k_transport=30),
      dict(alpha=.25,beta=.5,force_swap_soc=25.,preventive_swap_soc=45.,swap_service_cost=16.,payload_reward_weight=.15,top_k_transport=30,batch_window_min=.15),
      dict(alpha=1.,beta=.25,force_swap_soc=28.,preventive_swap_soc=60.,swap_service_cost=24.,payload_reward_weight=.3,top_k_transport=30,batch_window_min=.75),
      dict(alpha=0.,beta=0.,force_swap_soc=25.,preventive_swap_soc=50.,swap_service_cost=16.,payload_reward_weight=.3,top_k_transport=30,batch_window_min=0.)]
    return [dict(id=f'I{i:02}',config=dict(base,**p),patch=p) for i,p in enumerate(patches)]


def refine_candidates(config):
    # One predeclared six-point coordinate neighborhood; no further extension.
    patches=[dict(swap_service_cost=max(4.,config['swap_service_cost']/2)),
      dict(swap_service_cost=min(48.,config['swap_service_cost']*1.5)),
      dict(payload_reward_weight=max(.038,config['payload_reward_weight']/2)),
      dict(payload_reward_weight=min(.9,config['payload_reward_weight']*1.5)),
      dict(force_swap_soc=max(22.,config['force_swap_soc']-3),preventive_swap_soc=max(35.,config['preventive_swap_soc']-5)),
      dict(force_swap_soc=min(34.,config['force_swap_soc']+3),preventive_swap_soc=min(65.,config['preventive_swap_soc']+5))]
    return [dict(id=f'R{i:02}',config=dict(config,**p),patch=p) for i,p in enumerate(patches)]


def freeze():
    from joint_fields import SPEC
    chosen=read(HIST/f'formal_selection/{CASE}.json')['selected']
    d=dict(schema='ssambcb-case-parameter-tuning.v1',case=CASE,resources=[100,10,5,5],shift_min=1260,
      sources={str(p):sha(p) for p in [W/'study.py',W/'tuning_dispatch.py',SIX/'meta_search.py']},
      physical_model_sha256=ENGINE.table_hash,base_config=BASE,
      parent_selection_sha256=sha(PARENT/'results/selection.json'),
      historical_selection_sha256=sha(HIST/f'formal_selection/{CASE}.json'),
      historical_validation_sha256=sha(HIST/f'validate/{CASE}.json'),noise=SPEC,
      initial_candidates=initial_candidates(BASE),knobs=KNOBS,explore_seeds=EXPLORE,validation_seeds=VALID,test_seeds=TEST,
      search_budget='16 initial candidates x3 exploration; top3 x5 validation; one six-point neighborhood x3 exploration; top2 x5 validation',
      selection='audit pass fraction first; mean total tons second; mean coal tons third; unit illustrative cost fourth; deterministic candidate id tie-break',
      gate='Formal only if both cases have all5 validation audits passed and selected mean total tons strictly exceeds each target baseline validation mean',
      targets=['alns','fixed_1min','ga'],not_required_to_beat='immediate_mcf',
      neural_training=False,architecture_changes=False,safety_and_return_guards_unchanged=True,
      protected_fields=['safety_soc','swap_arrival_safety_soc','swap_safety_penalty_weight','big_m'],
      baseline_configs={m:chosen[m]['config'] if m in chosen else None for m in ['alns','ga','fixed_1min']},
      inference='reuse historical validation only; final new paired seeds locked before tuning; no optimization on test outputs',
      no_guaranteed_rank=True,coal_spoil_separately=True,material_quotas=None)
    for item in d['initial_candidates']:
        assert not set(item['patch'])-set(KNOBS)
        assert item['config']['force_swap_soc']<item['config']['preventive_swap_soc']
        for key in d['protected_fields']:assert item['config'][key]==BASE[key]
    path=R/CASE/'design.json'
    if path.exists():assert read(path)==d,'Frozen experiment changed'
    else:write(path,d)
    return d


def invoke(policy,seed,config=None,shift=1260):
    import frozen_engine,meta_search
    from tuning_dispatch import ObservedB
    from src.centralized_dispatcher import CentralizedMinCostFlowDispatcher
    old_b=frozen_engine.EnhancedD3QN;old_fixed=frozen_engine.ClockedFixed
    calls=[0];old_clear=CentralizedMinCostFlowDispatcher.clear_batch
    def counted(*args,**kwargs):
        calls[0]+=1
        if policy in ['alns','ga']:raise AssertionError('MCF called from independent baseline')
        return old_clear(*args,**kwargs)
    CentralizedMinCostFlowDispatcher.clear_batch=counted
    try:
        if policy=='case_b':
            frozen_engine.EnhancedD3QN=ObservedB;native='ss_d3qn_b';override=config
        elif policy=='fixed_1min':
            frozen_engine.ClockedFixed=FIXED;native='fixed_0p050';override=dict(batch_window_min=1.,max_batch_size=20)
        elif policy in ['alns','ga']:
            meta_search.ACTIVE_CONFIG=dict(config);frozen_engine.ClockedFixed=meta_search.MetaDispatcher
            native='fixed_0p050';override=dict(batch_window_min=1.,max_batch_size=20)
        else:raise ValueError(policy)
        row=ENGINE.run(native,seed=seed,truck_count=100,shovel_count=10,station_count=5,
          battery_packs_per_station=5,shift_min=shift,config_override=override,include_log=True)
    finally:
        frozen_engine.EnhancedD3QN=old_b;frozen_engine.ClockedFixed=old_fixed
        CentralizedMinCostFlowDispatcher.clear_batch=old_clear
    row['kpi']['mcf_solver_calls']=calls[0]
    return row


def job(j):
    token=digest(dict(case=CASE,job=j,design=sha(R/CASE/'design.json')))
    path=R/'runs'/f'{token}.json'
    if path.exists():
        row=read(path);assert row['design_sha256']==sha(R/CASE/'design.json')
        assert sha(R/row['replay_file'])==row['replay_sha256'];return row
    from replay_io import save,load
    from src.independent_audit import audit_serialized_log
    row=invoke(j['policy'],j['seed'],j.get('config'),j.get('shift',1260));log=row.pop('replay_log')
    audit=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==row['audit'] and row['model_sha256']==ENGINE.table_hash
    if CASE=='spoil':assert row['kpi']['coal_tons']==0
    replay=R/'replays'/f'{token}.json.gz';replay.parent.mkdir(parents=True,exist_ok=True);save(replay,log);assert load(replay)==log
    row.update(case=CASE,label=j['policy'],job=j,config=j.get('config'),design_sha256=sha(R/CASE/'design.json'),
      replay_file=str(replay.relative_to(R)),replay_sha256=sha(replay),independent_rechecked=True)
    write(path,row)
    print(json.dumps(dict(case=CASE,stage=j['stage'],candidate=j.get('candidate_id'),policy=j['policy'],seed=j['seed'],
      tons=row['kpi']['total_tons'],coal=row['kpi']['coal_tons'],audit=audit['passed'],seconds=round(row['elapsed_seconds'],1))),flush=True)
    return row


def rank(rows):
    return (sum(r['audit']['passed'] for r in rows)/len(rows),st.mean(r['kpi']['total_tons'] for r in rows),
      st.mean(r['kpi']['coal_tons'] for r in rows),-st.mean(cost(r) for r in rows))


def run_jobs(case,jobs,stage,workers):
    rows=[];began=time.time()
    with ProcessPoolExecutor(max_workers=workers,initializer=init,initargs=(case,)) as pool:
        for future in as_completed([pool.submit(job,j) for j in jobs]):
            rows.append(future.result());write(R/case/f'progress_{stage}.json',dict(done=len(rows),total=len(jobs),
              passed=sum(r['audit']['passed'] for r in rows),elapsed=time.time()-began))
    write(R/case/f'{stage}.json',dict(runs=rows));return rows


def definitions(case):
    with ProcessPoolExecutor(max_workers=1,initializer=init,initargs=(case,)) as pool:return pool.submit(freeze).result()


def parameter_jobs(candidates,seeds,stage):
    return [dict(policy='case_b',config=c['config'],candidate_id=c['id'],seed=seed,stage=stage) for c in candidates for seed in seeds]


def grouped(rows):
    names=sorted({r['job']['candidate_id'] for r in rows})
    return {name:[r for r in rows if r['job']['candidate_id']==name] for name in names}


def baseline_validation(case,d,workers):
    cached=read(HIST/f'validate/{case}.json')['runs'];rows=[]
    for method in ['alns','ga']:
        selected=[r for r in cached if r['label']==method and r['parameters']['seed'] in VALID
          and r['job'].get('config')==d['baseline_configs'][method]]
        assert len(selected)==5
        for row in selected:
            assert row['parent_model_sha256']==d['physical_model_sha256']
            assert sha(HIST/row['replay_file'])==row['replay_sha256']
        rows+=selected
    rows+=run_jobs(case,[dict(policy='fixed_1min',seed=seed,stage='baseline_validation') for seed in VALID],'baseline_validation',workers)
    out={method:dict(n=5,mean_tons=st.mean(r['kpi']['total_tons'] for r in rows if r['label']==method),
      mean_coal_tons=st.mean(r['kpi']['coal_tons'] for r in rows if r['label']==method),
      audits_passed=sum(r['audit']['passed'] for r in rows if r['label']==method)) for method in ['alns','ga','fixed_1min']}
    write(R/case/'validation_targets.json',out);return out


def tune(case,workers):
    d=definitions(case);targets=baseline_validation(case,d,workers)
    screened=run_jobs(case,parameter_jobs(d['initial_candidates'],EXPLORE,'screen'),'screen',workers)
    groups=grouped(screened);order=sorted(groups,key=lambda name:(rank(groups[name]),name),reverse=True)[:3]
    top=[x for x in d['initial_candidates'] if x['id'] in order]
    validated=run_jobs(case,parameter_jobs(top,VALID,'validate'),'validate',workers)
    vg=grouped(validated);winner=max(vg,key=lambda name:(rank(vg[name]),name))
    candidate=next(x for x in top if x['id']==winner)
    neighbors=refine_candidates(candidate['config'])
    neighbor_path=R/case/'refinement_definition.json'
    record=dict(parent=winner,neighbors=neighbors,source='validation best; predeclared coordinate neighborhood')
    if neighbor_path.exists():assert read(neighbor_path)==record
    else:write(neighbor_path,record)
    refined=run_jobs(case,parameter_jobs(neighbors,EXPLORE,'refine_screen'),'refine_screen',workers)
    rg=grouped(refined);order=sorted(rg,key=lambda name:(rank(rg[name]),name),reverse=True)[:2]
    finalists=[x for x in neighbors if x['id'] in order]
    rv=run_jobs(case,parameter_jobs(finalists,VALID,'refine_validate'),'refine_validate',workers)
    allgroups=grouped(validated+rv);winner=max(allgroups,key=lambda name:(rank(allgroups[name]),name))
    selected=next(x for x in top+finalists if x['id']==winner);results=allgroups[winner]
    summary=dict(id=winner,config=selected['config'],rank=rank(results),mean_tons=st.mean(r['kpi']['total_tons'] for r in results),
      mean_coal_tons=st.mean(r['kpi']['coal_tons'] for r in results),mean_spoil_tons=st.mean(r['kpi']['spoil_tons'] for r in results),
      mean_unit_cost=st.mean(cost(r) for r in results),validation_audits=sum(r['audit']['passed'] for r in results),
      targets=targets,exceeds={name:st.mean(r['kpi']['total_tons'] for r in results)>z['mean_tons'] for name,z in targets.items()},
      candidate_scores={name:dict(rank=rank(items),mean_tons=st.mean(r['kpi']['total_tons'] for r in items),
        mean_coal_tons=st.mean(r['kpi']['coal_tons'] for r in items)) for name,items in allgroups.items()},
      design_sha256=sha(R/case/'design.json'),test_outputs_seen=False)
    summary['formal_gate_passed']=summary['validation_audits']==5 and all(summary['exceeds'].values())
    write(R/case/'selection.json',summary)
    print(json.dumps(dict(case=case,selection=winner,tons=summary['mean_tons'],targets=targets,gate=summary['formal_gate_passed'])),flush=True)
    return summary


def formal(workers):
    selected={case:read(R/case/'selection.json') for case in ['mixed','spoil']}
    assert all(x['formal_gate_passed'] for x in selected.values()),'Predeclared validation gate failed; do not open test seeds'
    freeze_path=R/'formal_freeze.json'
    record={case:sha(R/case/'selection.json') for case in selected}
    if freeze_path.exists():assert read(freeze_path)==record
    else:write(freeze_path,record)
    for case in selected:
        d=definitions(case)
        jobs=[dict(policy=method,seed=seed,stage='formal',config=selected[case]['config'] if method=='case_b' else d['baseline_configs'].get(method))
          for method in ['case_b','fixed_1min','alns','ga'] for seed in TEST]
        run_jobs(case,jobs,'formal',workers)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['check','engineering','tune','formal','all'])
    ap.add_argument('--case',choices=['mixed','spoil','both'],default='both');ap.add_argument('--workers',type=int,default=6)
    args=ap.parse_args();cases=['mixed','spoil'] if args.case=='both' else [args.case]
    if args.stage=='formal':formal(args.workers);return
    for case in cases:
        d=definitions(case)
        if args.stage=='check':print(json.dumps(dict(case=case,design=True,candidates=len(d['initial_candidates']))));continue
        if args.stage=='engineering':
            cfg=d['initial_candidates'][6]['config']
            rows=run_jobs(case,[dict(policy='case_b',config=cfg,candidate_id='engineering',seed=22604001,shift=120,stage='engineering')],'engineering',1)
            assert all(r['audit']['passed'] for r in rows);continue
        assert read(R/case/'engineering.json')['runs'][0]['audit']['passed']
        tune(case,args.workers)
    if args.stage=='all':
        if all(read(R/case/'selection.json')['formal_gate_passed'] for case in ['mixed','spoil']):formal(args.workers)
        else:print('Validation gate failed. Test seeds remain unopened. No further parameter expansion.',flush=True)


if __name__=='__main__':main()

"""New methods only. Fixed archives, bounded validation, then 40 paired runs."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import argparse,copy,hashlib,json,os,statistics as st,sys,time

ROOT=Path('D:/boonray_codex_worktrees/5931/boonray')
sys.path.insert(0,'D:/boonray_migration_20261021')
import resume_v20
W=ROOT/'mine_operations_v25_case_refine_20261023'
PARENT=ROOT/'mine_operations_v12_joint_20261021'
PROTO=ROOT/'experiment_protocol_20261023'
OLD=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/SSAMBCB分工况参数优化_20261022/实验归档')
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/SSAMBCB固定种子分工况优化_20261023')
R=DEST/'实验归档'
ENGINE=None;CASE=None;BASE=None
EXPLORE=list(range(20883001,20883004));VALID=list(range(20884001,20884006));TEST=list(range(20885001,20885021))

def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);q=p.with_suffix(p.suffix+'.writing')
    q.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8');q.replace(p)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
    return h.hexdigest()
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def unit_cost(r):return (r['kpi']['equivalent_energy_kwh_assumed']+45150+20*r['kpi']['swap_count'])/max(1,r['kpi']['total_tons'])

def init(case):
    global ENGINE,CASE,BASE
    for k in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[k]='1'
    CASE=case
    sys.path[:0]=[str(W),str(ROOT/'mine_operations_v21_production_20261022'),
      str(ROOT/'mine_operations_v20_consistent_20261021'),str(ROOT/'mine_operations_v19_intent_20261021'),
      str(ROOT/'mine_operations_v18_fair_chain_20261021'),str(ROOT/'mine_operations_v17_mixed_chain_20261021'),
      str(ROOT/'mine_operations_v16_six_20261021'),str(PARENT/case),str(PARENT)]
    from joint_engine import OperatingEngine
    ENGINE=OperatingEngine();BASE=read(PARENT/'results/selection.json')[case]['ss_d3qn_b']['config']

def candidates():
    previous=read(OLD/CASE/'selection.json')['config']
    mixed=read(PARENT/'results/selection.json')['mixed']['ss_d3qn_b']['config']
    short=dict(preview_cycles=0,cohort_bonus=0.,early_credit=1000.,coal_credit=0.)
    long=dict(preview_cycles=2,cohort_bonus=.5,early_credit=1000.,coal_credit=0.)
    entries=[('S0',previous,short),
      ('S1',dict(previous,force_swap_soc=min(40,previous['force_swap_soc']+3),
          preventive_swap_soc=min(65,previous['preventive_swap_soc']+5)),short),
      ('S2',dict(previous,top_k_transport=30,swap_service_cost=6.,payload_reward_weight=.15),short),
      ('L0',dict(mixed,batch_window_min=1.,alpha=0.,beta=0.),long),
      ('L1',dict(mixed,force_swap_soc=34.,preventive_swap_soc=60.,batch_window_min=.5,alpha=.25,beta=.25),dict(long,cohort_bonus=.25,coal_credit=25.)),
      ('L2',dict(mixed,force_swap_soc=31.,preventive_swap_soc=65.,batch_window_min=1.,alpha=.25,beta=.5),dict(long,early_credit=2000.))]
    return [dict(id=i,config=copy.deepcopy(c),method=dict(m)) for i,c,m in entries]

def freeze():
    from joint_fields import SPEC
    protocol=read(PROTO/'protocol.json');assert protocol['paired_seeds']==TEST
    references=[r for r in read(PROTO/'baseline_registry.json')['entries'] if r['case']==CASE]
    assert {r['parent_model_sha256'] for r in references}=={ENGINE.table_hash}
    assert SPEC==protocol['joint_noise_spec']
    parents=['mine_operations_v21_production_20261022','mine_operations_v20_consistent_20261021',
             'mine_operations_v19_intent_20261021','mine_operations_v18_fair_chain_20261021',
             'mine_operations_v17_mixed_chain_20261021']
    sources={str(p):sha(p) for folder in parents for p in (ROOT/folder).glob('*dispatch.py')}
    sources.update({str(W/n):sha(W/n) for n in ['study.py','tuned_dispatch.py']})
    d=dict(schema='ssambcb-fixed-case-refine.v1',case=CASE,resources=protocol['resources'],
      physical_model_sha256=ENGINE.table_hash,noise=SPEC,candidates=candidates(),sources=sources,
      explore_seeds=EXPLORE,validation_seeds=VALID,test_seeds=TEST,baseline_new_runs=0,
      parameter_search='six predefined settings x3 exploration; best two x5 validation; no extension',
      selection='audit pass fraction then mean total tons then coal tons then lower unit illustrative cost then candidate id',
      module_configuration='short preview or existing task-chain preview; same trigger MCF and frozen safety environment',
      cohort_bias='add frozen scalar to D3QN wait value only when public committed work or multiple observed requests exists',
      no_neural_training=True,no_test_guided_tuning=True,
      reused_test_inference='previously viewed paired-seed exploratory comparison, not new independent confirmation',
      no_material_quotas=True,all_outcomes_retained=True)
    p=R/CASE/'design.json'
    if p.exists():assert read(p)==d,'Frozen code/config changed; create new version'
    else:write(p,d)
    return d

def archived_candidate(j):
    if j['method']['preview_cycles']!=0 or j['method']['cohort_bonus']!=0 or j.get('shift',1260)!=1260:return None
    # Identical short B: instrumentation and zero Q bias do not change decisions.
    for stage in ['screen','validate','refine_screen','refine_validate']:
        p=OLD/CASE/f'{stage}.json'
        if not p.exists():continue
        for r in read(p)['runs']:
            if r['parameters']['seed']==j['seed'] and r.get('config')==j['config']:
                assert r['model_sha256']==ENGINE.table_hash
                assert sha(OLD/r['replay_file'])==r['replay_sha256']
                z=copy.deepcopy(r);z.update(job=j,reused_existing_newmethod_candidate=True,
                  original_replay_file=str(OLD/r['replay_file']),source_archive=str(p))
                return z
    return None

def run_job(j):
    p=R/CASE/j['stage']/f"{j['candidate_id']}_{j['seed']}.json"
    if p.exists():
        r=read(p);assert r['design_sha256']==sha(R/CASE/'design.json');return r
    cached=archived_candidate(j)
    if cached is not None:
        cached.update(case=CASE,design_sha256=sha(R/CASE/'design.json'))
        write(p,cached);print(json.dumps(dict(case=CASE,stage=j['stage'],candidate=j['candidate_id'],seed=j['seed'],reused=True,tons=cached['kpi']['total_tons'])),flush=True)
        return cached
    import frozen_engine,tuned_dispatch
    from replay_io import save,load
    from src.independent_audit import audit_serialized_log
    cls=tuned_dispatch.policy(j['method']);old=frozen_engine.EnhancedD3QN;frozen_engine.EnhancedD3QN=cls
    try:r=ENGINE.run('ss_d3qn_b',seed=j['seed'],truck_count=100,shovel_count=10,station_count=5,
      battery_packs_per_station=5,shift_min=j.get('shift',1260),config_override=j['config'],include_log=True)
    finally:frozen_engine.EnhancedD3QN=old
    log=r.pop('replay_log');audit=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==r['audit']
    from joint_fields import SPEC
    assert all(log['scenario'].get(k)==v for k,v in SPEC.items())
    assert log['scenario']['ideal_execution_guard'] is False
    if CASE=='spoil':assert r['kpi']['coal_tons']==0
    replay=R/CASE/'replays'/f"{j['stage']}_{j['candidate_id']}_{j['seed']}.json.gz";replay.parent.mkdir(parents=True,exist_ok=True)
    save(replay,log);assert load(replay)==log
    r['parent_model_sha256']=r['model_sha256']
    r['parameters'].update(policy='ssambcb_case_refined',method_parameters=j['method'])
    r['parameters_sha256']=digest(r['parameters'])
    r['model_sha256']=digest(dict(parent=ENGINE.table_hash,method=sha(W/'tuned_dispatch.py')))
    r.update(case=CASE,label='ssambcb_case_refined',job=j,config=j['config'],design_sha256=sha(R/CASE/'design.json'),
      replay_file=str(replay.relative_to(R)),replay_sha256=sha(replay),independent_rechecked=True,reused_existing_newmethod_candidate=False)
    write(p,r)
    print(json.dumps(dict(case=CASE,stage=j['stage'],candidate=j['candidate_id'],seed=j['seed'],tons=r['kpi']['total_tons'],
      coal=r['kpi']['coal_tons'],audit=audit['passed'],seconds=round(r['elapsed_seconds'],1))),flush=True)
    return r

def jobs(case,items,stage,workers):
    rows=[];start=time.time()
    with ProcessPoolExecutor(max_workers=workers,initializer=init,initargs=(case,)) as pool:
        for f in as_completed([pool.submit(run_job,j) for j in items]):
            rows.append(f.result());write(R/case/'progress.json',dict(stage=stage,done=len(rows),total=len(items),elapsed=time.time()-start))
    write(R/case/f'{stage}.json',dict(runs=sorted(rows,key=lambda r:(r['job']['candidate_id'],r['parameters']['seed']))))
    return rows

def rank(rows):
    return (sum(r['audit']['passed'] for r in rows)/len(rows),st.mean(r['kpi']['total_tons'] for r in rows),
      st.mean(r['kpi']['coal_tons'] for r in rows),-st.mean(unit_cost(r) for r in rows))

def definitions(case):
    with ProcessPoolExecutor(max_workers=1,initializer=init,initargs=(case,)) as pool:return pool.submit(freeze).result()

def run_case(case,workers):
    d=definitions(case)
    engineering=dict(candidate_id='engineering',config=d['candidates'][3]['config'],method=d['candidates'][3]['method'],seed=20880071,shift=120,stage='engineering')
    checks=jobs(case,[engineering],'engineering',1);assert checks[0]['audit']['passed']
    screen=jobs(case,[dict(cand, candidate_id=cand['id'],seed=seed,stage='screen') for cand in d['candidates'] for seed in EXPLORE],'screen',workers)
    groups={c['id']:[r for r in screen if r['job']['candidate_id']==c['id']] for c in d['candidates']}
    top=sorted(groups,key=lambda k:(rank(groups[k]),k),reverse=True)[:2]
    finalists=[c for c in d['candidates'] if c['id'] in top]
    write(R/case/'validation_definition.json',dict(top=top,candidates=finalists,seeds=VALID))
    valid=jobs(case,[dict(cand,candidate_id=cand['id'],seed=seed,stage='validation') for cand in finalists for seed in VALID],'validation',workers)
    vg={c['id']:[r for r in valid if r['job']['candidate_id']==c['id']] for c in finalists}
    winner=max(vg,key=lambda k:(rank(vg[k]),k));chosen=next(c for c in finalists if c['id']==winner)
    selection=dict(candidate=chosen,rank=rank(vg[winner]),validation_scores={k:rank(v) for k,v in vg.items()},
      screen_scores={k:rank(v) for k,v in groups.items()},design_sha256=sha(R/case/'design.json'),test_results_used=False)
    path=R/case/'selection.json'
    if path.exists():assert read(path)==selection
    else:write(path,selection)
    print(json.dumps(dict(case=case,selected=winner,validation_tons=selection['rank'][1],frozen=True)),flush=True)
    return selection

def formal(case,workers):
    s=read(R/case/'selection.json');c=s['candidate'];record=dict(selection_sha256=sha(R/case/'selection.json'),seeds=TEST)
    p=R/case/'formal_freeze.json'
    if p.exists():assert read(p)==record
    else:write(p,record)
    rows=jobs(case,[dict(c,candidate_id=c['id'],seed=seed,stage='formal') for seed in TEST],'formal',workers)
    sys.path.insert(0,str(PROTO))
    # Avoid Path.resolve aliasing in the protocol helper's HERE.
    from archived_comparison import validate_new
    assert validate_new(rows,case)

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['check','tune','formal','all']);p.add_argument('--workers',type=int,default=6);a=p.parse_args()
    for case in ['mixed','spoil']:
        if a.stage=='check':print(json.dumps(dict(case=case,candidates=len(definitions(case)['candidates']))));continue
        if a.stage in ['tune','all']:run_case(case,a.workers)
    if a.stage in ['formal','all']:
        for case in ['mixed','spoil']:formal(case,a.workers)

if __name__=='__main__':main()

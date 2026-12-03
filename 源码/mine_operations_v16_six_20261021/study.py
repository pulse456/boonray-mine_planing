"""Six strategies, common routine noise, validation-only tuning, new test seeds."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
from itertools import product
import argparse
import copy
import hashlib
import json
import os
import random
import statistics as st
import sys
import time

W=Path(__file__).resolve().parent
PARENT=W.parent/'mine_operations_v12_joint_20261021'
R=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/六策略独立元启发式比较_20261021/实验归档')
ALGORITHMS=['alns','ga','vns']
POLICIES=['basic','fixed_1min','ss_ambc_b',*ALGORITHMS]
EXPLORE=list(range(20883001,20883004))
VALID=list(range(20884001,20884006))
TEST=list(range(20885001,20885021))
ENGINE=None;CASE=None;NATIVE_FIXED=None


def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def write(p,obj):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(p.suffix+'.writing')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8');tmp.replace(p)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for chunk in iter(lambda:f.read(4*1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def cost(r):
    p,k=r['parameters'],r['kpi'];h=p['shift_min']/60
    return k['equivalent_energy_kwh_assumed']+h*(10*p['truck_count']+100*p['shovel_count']+20*p['station_count']+2*p['station_count']*p['battery_packs_per_station'])+20*k['swap_count']


def init(case):
    global ENGINE,CASE,NATIVE_FIXED
    CASE=case
    for key in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[key]='1'
    sys.path[:0]=[str(W),str(PARENT/case),str(PARENT)]
    from joint_engine import OperatingEngine
    import frozen_engine
    ENGINE=OperatingEngine();NATIVE_FIXED=frozen_engine.ClockedFixed


def invoke(policy,seed,config=None,shift=1260,log=False):
    import frozen_engine
    import meta_search
    from src.centralized_dispatcher import CentralizedMinCostFlowDispatcher,MinCostFlow
    calls=[0]
    original=CentralizedMinCostFlowDispatcher.clear_batch
    def counted(*args,**kwargs):
        calls[0]+=1
        if policy in ALGORITHMS:raise AssertionError('MCF entered independent heuristic')
        return original(*args,**kwargs)
    CentralizedMinCostFlowDispatcher.clear_batch=counted
    try:
        if policy in ALGORITHMS:
            meta_search.ACTIVE_CONFIG=dict(config)
            frozen_engine.ClockedFixed=meta_search.MetaDispatcher
            native='fixed_0p050';override={'batch_window_min':1.,'max_batch_size':20}
        elif policy=='fixed_1min':
            frozen_engine.ClockedFixed=NATIVE_FIXED
            native='fixed_0p050';override={'batch_window_min':1.,'max_batch_size':20}
        elif policy=='ss_ambc_b':
            frozen_engine.ClockedFixed=NATIVE_FIXED
            native='ss_d3qn_b';override=read(PARENT/'results/selection.json')[CASE]['ss_d3qn_b']['config']
        elif policy=='basic':native='basic';override=None
        else:raise ValueError(policy)
        r=ENGINE.run(native,seed=seed,truck_count=100,shovel_count=10,station_count=5,
                     battery_packs_per_station=5,shift_min=shift,config_override=override,include_log=log)
    finally:
        frozen_engine.ClockedFixed=NATIVE_FIXED
        CentralizedMinCostFlowDispatcher.clear_batch=original
    r['kpi']['mcf_solver_calls']=calls[0]
    if policy in ALGORITHMS:assert calls[0]==0
    r['parameters']['native_policy']=r['parameters']['policy']
    r['parameters']['policy']=policy
    r['parameters']['meta_config']=config
    r['parameters']['meta_config_sha256']=digest(config) if config else None
    r['parameters_sha256']=digest(r['parameters'])
    r['parent_model_sha256']=r['model_sha256']
    r['model_sha256']=digest({'parent':r['model_sha256'],'meta':sha(W/'meta_search.py'),'driver':sha(W/'study.py')})
    r['case']=CASE;r['label']=policy
    return r


def run_job(job):
    token=digest(dict(job,case=CASE,meta=sha(W/'meta_search.py'),driver=sha(W/'study.py')))
    path=R/'runs'/f'{token}.json'
    if path.exists():return read(path)
    from replay_io import save,load
    from src.independent_audit import audit_serialized_log
    r=invoke(job['policy'],job['seed'],job.get('config'),job.get('shift',1260),log=True)
    log=r.pop('replay_log')
    check=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert check==r['audit']
    replay=R/'replays'/f'{token}.json.gz';replay.parent.mkdir(parents=True,exist_ok=True)
    save(replay,log)
    assert load(replay)==log
    r.update(job=job,replay_file=str(replay.relative_to(R)),replay_sha256=sha(replay),independent_rechecked=True)
    write(path,r)
    return r


def candidates(algorithm):
    if algorithm=='alns':
        keys=['destroy_fraction','reaction','temperature','cooling']
        grid=product([.15,.3,.5],[.1,.25,.4],[.1,.5,1.],[.95,.99])
    elif algorithm=='ga':
        keys=['population','crossover','mutation','elite_fraction']
        grid=product([16,32,64],[.7,.9],[.05,.15,.3],[.05,.1])
    else:
        keys=['neighborhoods','shake_strength','restart_after']
        grid=product([[0,1,2,3],[3,0,2,1],[1,2,0,3]],[1,2,3],[5,10,20])
    options=[dict(zip(keys,v),algorithm=algorithm,evaluation_budget=128) for v in grid]
    random.Random(20882000+ALGORITHMS.index(algorithm)).shuffle(options)
    return options[:12]


def summarize(rows):
    return {'n':len(rows),'audit_passed':sum(r['audit']['passed'] for r in rows),
      'mean_tons':st.mean(r['kpi']['total_tons'] for r in rows),
      'mean_cost_per_t':st.mean(cost(r)/max(1,r['kpi']['total_tons']) for r in rows),
      'mean_evaluations':st.mean(r['kpi'].get('meta_evaluations',0) for r in rows),
      'seeds':[r['parameters']['seed'] for r in rows]}


def rank(summary):
    return (summary['audit_passed']/summary['n'],summary['mean_tons'],-summary['mean_cost_per_t'],-summary['mean_evaluations'])


def case_jobs(case,jobs,stage,workers):
    rows=[];began=time.time()
    with ProcessPoolExecutor(max_workers=workers,initializer=init,initargs=(case,)) as pool:
        for future in as_completed([pool.submit(run_job,j) for j in jobs]):
            rows.append(future.result())
            progress={'case':case,'stage':stage,'done':len(rows),'total':len(jobs),
                      'passed':sum(r['audit']['passed'] for r in rows),'elapsed_seconds':time.time()-began}
            write(R/'progress'/f'{case}_{stage}.json',progress)
            if len(rows)%3==0 or len(rows)==len(jobs):print(json.dumps(progress),flush=True)
    write(R/stage/f'{case}.json',{'runs':rows})
    return rows


def tune(case,workers):
    destination=R/'selection'/f'{case}.json'
    if destination.exists():return read(destination)
    history=[]
    jobs=[{'policy':a,'seed':s,'config':c,'stage':'screen','candidate':i}
          for a in ALGORITHMS for i,c in enumerate(candidates(a)) for s in EXPLORE]
    screening=case_jobs(case,jobs,'screen',workers)
    finalists={}
    for a in ALGORITHMS:
        groups=[]
        for i,c in enumerate(candidates(a)):
            rr=[r for r in screening if r['job']['policy']==a and r['job']['candidate']==i]
            groups.append({'config':c,'summary':summarize(rr),'candidate':i})
        finalists[a]=sorted(groups,key=lambda g:rank(g['summary']),reverse=True)[:3]
        history.extend(dict(algorithm=a,stage='screen',**g) for g in groups)
    jobs=[{'policy':a,'seed':s,'config':dict(g['config'],evaluation_budget=512),'candidate':g['candidate'],'stage':'validate'}
          for a in ALGORITHMS for g in finalists[a] for s in VALID]
    validation=case_jobs(case,jobs,'validate',workers)
    selected={}
    for a in ALGORITHMS:
        groups=[]
        for g in finalists[a]:
            rr=[r for r in validation if r['job']['policy']==a and r['job']['candidate']==g['candidate']]
            groups.append({'config':rr[0]['job']['config'],'summary':summarize(rr),'candidate':g['candidate']})
        best=max(groups,key=lambda g:rank(g['summary']));selected[a]=best
        history.extend(dict(algorithm=a,stage='validate',**g) for g in groups)
    # Common Basic reference uses validation seeds, not formal tests.
    refs=case_jobs(case,[{'policy':'basic','seed':s,'stage':'validation_basic'} for s in VALID],'validation_basic',workers)
    basic=summarize(refs)
    for budget in [2048,4096]:
        active=list(ALGORITHMS) if budget==2048 else [a for a in ALGORITHMS if selected[a].get('budget_gain_fraction',0)>.01]
        jobs=[{'policy':a,'seed':s,'config':dict(selected[a]['config'],evaluation_budget=budget),'stage':f'budget{budget}'} for a in active for s in VALID]
        if not jobs:continue
        results=case_jobs(case,jobs,f'budget{budget}',workers)
        for a in active:
            rr=[r for r in results if r['job']['policy']==a]
            g={'config':rr[0]['job']['config'],'summary':summarize(rr)}
            gain=g['summary']['mean_tons']/max(1,selected[a]['summary']['mean_tons'])-1
            history.append(dict(algorithm=a,stage=f'budget{budget}',budget_gain_fraction=gain,**g))
            if rank(g['summary'])>rank(selected[a]['summary']):selected[a]=g
            selected[a]['budget_gain_fraction']=gain
    # One bounded local parameter refinement if Basic remains ahead.
    weak=[a for a in ALGORITHMS if selected[a]['summary']['mean_tons']<=basic['mean_tons']]
    refined=[]
    for a in weak:
        c=selected[a]['config']
        if a=='alns':variants=[dict(c,destroy_fraction=min(.75,c['destroy_fraction']*f)) for f in [.7,1.4]]
        elif a=='ga':variants=[dict(c,mutation=min(.6,c['mutation']*f)) for f in [.5,2.]]
        else:variants=[dict(c,shake_strength=k) for k in sorted(set([1,max(2,c['shake_strength']+1)]))]
        refined.extend({'policy':a,'seed':s,'config':v,'candidate':i,'stage':'refinement'} for i,v in enumerate(variants) for s in VALID)
    if refined:
        results=case_jobs(case,refined,'refinement',workers)
        for a in weak:
            for i in sorted(set(r['job']['candidate'] for r in results if r['job']['policy']==a)):
                rr=[r for r in results if r['job']['policy']==a and r['job']['candidate']==i]
                g={'config':rr[0]['job']['config'],'summary':summarize(rr)}
                history.append(dict(algorithm=a,stage='refinement',**g))
                if rank(g['summary'])>rank(selected[a]['summary']):selected[a]=g
    out={'case':case,'basic_validation':basic,'selected':selected,'history':history,
         'validated_above_basic':{a:selected[a]['summary']['mean_tons']>basic['mean_tons'] for a in ALGORITHMS},
         'all_validation_audits_passed':{a:selected[a]['summary']['audit_passed']==len(VALID) for a in ALGORITHMS},
         'selection':'audit pass rate, validation production, illustrative cost, deterministic evaluations; no formal seeds used'}
    write(destination,out)
    return out


def freeze():
    from datetime import datetime,timezone
    sources={p.name:sha(p) for p in [W/'study.py',W/'meta_search.py']}
    data={'schema':'six-independent-meta.v1','configuration':[100,10,5,5],'shift_min':1260,
      'policies':POLICIES,'cases':['mixed','spoil'],'sources':sources,
      'parent_selection_sha256':sha(PARENT/'results/selection.json'),
      'parent_files':{str(p.relative_to(PARENT)):sha(p) for p in PARENT.rglob('*.py') if '__pycache__' not in p.parts},
      'parent_assets':{str(p.relative_to(PARENT)):sha(p) for case in ['mixed','spoil']
         for folder in ['model','inputs','configs','runtime/configs']
         for p in (PARENT/case/folder).glob('*.json')},
      'exploration_seeds':EXPLORE,'validation_seeds':VALID,'test_seeds':TEST,
      'candidate_seed_base':20882000,'candidates':{a:candidates(a) for a in ALGORITHMS},
      'budget_ladder':[128,512,2048,4096],'last_ladder_condition':'previous budget upgrade improves validation mean tonnes by more than1%',
      'noise':'unchanged V12 routine joint fields in every stage; no SOC observation error, charging noise, failures or closures',
      'baseline_scope':'well-tuned classical metaheuristics, not SOTA-paper reproductions',
      'protection':'unchanged public execution and return guard; no hidden future disturbances; all failures retained',
      'decoder':'120min, up to two production jobs/truck plus necessary swaps; first action only; no MCF bids/costs/teacher/solver',
      'formal_seed_use':'not opened until both case selections frozen'}
    target=R/'design.json'
    if target.exists():assert read(target)==data,'Frozen experiment changed'
    else:write(target,data)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['tune','formal','all']);parser.add_argument('--workers',type=int,default=6)
    args=parser.parse_args()
    assert read(R/'engineering.json')['passed'],'Engineering gate not complete'
    freeze()
    if args.stage in ['tune','all']:
        for case in ['mixed','spoil']:tune(case,args.workers)
    if args.stage in ['formal','all']:
        assert all((R/'selection'/f'{c}.json').exists() for c in ['mixed','spoil'])
        selection_hashes={c:sha(R/'selection'/f'{c}.json') for c in ['mixed','spoil']}
        write(R/'formal_freeze.json',selection_hashes)
        for case in ['mixed','spoil']:
            chosen=read(R/'selection'/f'{case}.json')['selected']
            jobs=[{'policy':a,'seed':s,'config':chosen[a]['config'] if a in ALGORITHMS else None,'stage':'formal'} for a in POLICIES for s in TEST]
            case_jobs(case,jobs,'formal',args.workers)
    print(json.dumps({'completed':args.stage,'root':str(R)},ensure_ascii=True),flush=True)


if __name__=='__main__':main()

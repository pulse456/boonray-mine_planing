"""Frozen staged SS-AMBC enhancement study; safe resumable artifacts."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
from collections import defaultdict
import argparse, hashlib, json, math, statistics, time
W=Path(__file__).resolve().parent
ENGINE=None
POLICIES=['fixed_0p050','ss_ambc','d3qn_mcf','d3qn_retrained','ss_d3qn_a','ss_d3qn_b']

def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def write(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def init():
    global ENGINE
    from operations_engine import OperatingEngine
    ENGINE=OperatingEngine()
def params(c):return dict(zip(['truck_count','shovel_count','station_count','battery_packs_per_station'],c))
def cid(p):return '/'.join(str(p[k]) for k in ['truck_count','shovel_count','station_count','battery_packs_per_station'])
def job(policy,c,seed,config=None,label=None):
    x={'policy':policy,'parameters':params(c),'seed':seed,'label':label or policy}
    if config is not None:x['config_override']=config
    return x
def cost(r):
    p=r['parameters'];k=r['kpi'];h=p['shift_min']/60
    return k['equivalent_energy_kwh_assumed']+h*(10*p['truck_count']+100*p['shovel_count']+20*p['station_count']+2*p['station_count']*p['battery_packs_per_station'])+20*k['swap_count']

def worker(j):
    from operations_engine import hash_payload
    from replay_io import save,compact,expand
    key=hash_payload({'model':ENGINE.table_hash,'job':j})
    out=W/'results/runs'/f'{key}.json';replay=W/'results/replays'/f'{key}.json.gz'
    if out.exists() and replay.exists():
        r=read(out)
        if sha(replay)==r['replay_sha256']:return r
    r=ENGINE.run(j['policy'],seed=j['seed'],include_log=True,
                 config_override=j.get('config_override'),**j['parameters'])
    log=r.pop('replay_log');assert expand(compact(log))==log
    from src.independent_audit import audit_serialized_log
    fresh=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert fresh==r['audit']
    replay.parent.mkdir(exist_ok=True,parents=True);save(replay,log)
    r.update(label=j['label'],replay_file=str(replay.relative_to(W)),replay_sha256=sha(replay),independent_rechecked=True)
    write(out,r)
    return r

def run_jobs(jobs,label,workers):
    global ENGINE
    if ENGINE is None:init()
    folder=W/'results'/label;folder.mkdir(parents=True,exist_ok=True)
    manifest={'model_sha256':ENGINE.table_hash,'design_sha256':sha(W/'inputs/design.json'),'jobs':jobs}
    old=folder/'manifest.json'
    if old.exists():assert read(old)==manifest,'Never reinterpret an existing manifest'
    else:write(old,manifest)
    start=time.time();rows=[]
    with ProcessPoolExecutor(max_workers=workers,initializer=init) as pool:
        for f in as_completed([pool.submit(worker,j) for j in jobs]):
            rows.append(f.result())
            progress={'stage':label,'done':len(rows),'total':len(jobs),
                      'audit_passed':sum(r['physical_audit']['passed'] for r in rows),'elapsed_sec':round(time.time()-start,1)}
            write(folder/'progress.json',progress)
            if len(rows)%5==0 or len(rows)==len(jobs):print(json.dumps(progress),flush=True)
    rows.sort(key=lambda r:(r['label'],cid(r['parameters']),r['parameters']['seed']))
    write(folder/'completed.json',{'manifest':manifest,'runs':rows})
    return rows

def preserve():
    old=W.parent/'mine_operations_v6_joint_20261020'
    files=[p for folder in ['model','runtime','inputs'] for p in (old/folder).rglob('*')
           if p.is_file() and '__pycache__' not in p.parts]
    files += [old/name for name in ['operations_engine.py','charging_simulator.py','charging.py','results/confirmation/completed.json','results/validation.json']]
    value={str(p.relative_to(old)):sha(p) for p in files}
    target=W/'inputs/parent_preservation.json'
    if target.exists():assert read(target)==value
    else:write(target,value)

def calibrate(workers):
    d=read(W/'inputs/design.json');seed=d['training_seeds'][0]
    jobs=[]
    for a in d['alpha_grid']:
        for b in d['beta_grid']:
            cfg=dict(ENGINE.d3qn,alpha=a,beta=b,enhancement=False)
            jobs += [job('ss_d3qn_b',c,seed,cfg,f'price_{a}_{b}') for c in d['configurations']]
    rows=run_jobs(jobs,'coefficient_calibration',workers)
    grouped=defaultdict(list)
    for r in rows:grouped[r['label']].append(r)
    ref={cid(r['parameters']):r['kpi']['total_tons'] for r in grouped['price_0.0_0.0']}
    choices=[]
    for label,rr in grouped.items():
        a,b=map(float,label.split('_')[1:])
        choices.append({'alpha':a,'beta':b,'passed':sum(r['physical_audit']['passed'] for r in rr),
                        'relative_q':statistics.mean(r['kpi']['total_tons']/ref[cid(r['parameters'])]-1 for r in rr),
                        'unit_cost':statistics.mean(cost(r)/r['kpi']['total_tons'] for r in rr)})
    eligible=[x for x in choices if x['passed']==6]
    if not eligible:raise RuntimeError('No complete coefficient calibration candidate; stop and diagnose')
    best=max(eligible,key=lambda x:x['relative_q'])
    tied=[x for x in eligible if best['relative_q']-x['relative_q']<=.001]
    best=min(tied,key=lambda x:(x['unit_cost'],x['alpha']+x['beta'],x['alpha'],x['beta']))
    write(W/'results/price_selection.json',{'candidates':choices,'selected':best,'training_only':True})
    return best

def train_worker(payload):
    import sys
    sys.path.insert(0,str(W))
    from operations_engine import OperatingEngine
    from training_agent_source import D3QNAgent
    from dataclasses import asdict
    class BudgetAgent(D3QNAgent):
        def __init__(self,**kwargs):super().__init__(**kwargs);self.update_calls=0
        def learn(self):
            self.update_calls+=1
            return super().learn() if self.update_calls%4==0 else None
    policy,model_seed,price=payload
    d=read(W/'inputs/design.json');e=OperatingEngine()
    enhanced=policy!='d3qn_retrained'
    cfg=dict(e.d3qn,enhancement=enhanced,alpha=price['alpha'] if policy=='ss_d3qn_b' else 0.,
             beta=price['beta'] if policy=='ss_d3qn_b' else 0.,
             d3qn_state_size=18 if enhanced else 12,adaptive_min_batch_size=1,
             d3qn_reschedule_cost=0.,d3qn_hold_cost_weight=0.)
    target=W/'results/training'/f'{policy}_{model_seed}.json'
    if target.exists():
        saved=read(target)
        assert saved['model_sha256']==e.table_hash and saved['design_sha256']==sha(W/'inputs/design.json')
        return saved
    agent=BudgetAgent(seed=model_seed,state_size=cfg['d3qn_state_size'],hidden_size=16,
                     gamma=.99,learning_rate=.001,target_ema_decay=.005,
                     epsilon_start=1.,epsilon_end=.01,epsilon_decay_steps=12000,replay_capacity=50000,batch_size=64)
    history=[];start=time.time()
    for p in range(d['training_passes']):
        order=list(range(6));agent.rng.shuffle(order)
        for i in order:
            seed=d['training_seeds'][(i+p)%6]
            r=e.run(policy,seed=seed,config_override=cfg,training_agent=agent,**params(d['configurations'][i]))
            history.append({'configuration':cid(r['parameters']),'seed':seed,'pass':p,
                            'tons':r['kpi']['total_tons'],'audit_passed':r['physical_audit']['passed'],
                            'violations':r['physical_audit']['violations'],'training_steps':agent.training_steps})
            progress={'stage':'training','policy':policy,'model_seed':model_seed,'episodes':len(history),
                      'total_episodes':12,'elapsed_sec':round(time.time()-start,1)}
            write(W/'results/training'/f'{policy}_{model_seed}_progress.json',progress)
            print(json.dumps(progress),flush=True)
    result={'policy':policy,'model_seed':model_seed,'config':agent.export_config(cfg),
            'history':history,'elapsed_sec':time.time()-start,'model_sha256':e.table_hash,
            'design_sha256':sha(W/'inputs/design.json')}
    write(target,result);return result

def train(workers):
    d=read(W/'inputs/design.json');price=read(W/'results/price_selection.json')['selected']
    tasks=[(p,s,price) for p in ['d3qn_retrained','ss_d3qn_a','ss_d3qn_b'] for s in d['model_seeds']]
    rows=[]
    with ProcessPoolExecutor(max_workers=min(3,workers)) as pool:
        for f in as_completed([pool.submit(train_worker,t) for t in tasks]):rows.append(f.result())
    write(W/'results/training/completed.json',rows)
    return rows

def select(workers):
    d=read(W/'inputs/design.json');models=read(W/'results/training/completed.json')
    jobs=[job(p,c,s) for p in ['fixed_0p050','ss_ambc','d3qn_mcf'] for c in d['configurations'] for s in d['validation_seeds']]
    for m in models:
        jobs += [job(m['policy'],c,s,m['config'],f"{m['policy']}_{m['model_seed']}")
                 for c in d['configurations'] for s in d['validation_seeds']]
    rows=run_jobs(jobs,'validation',workers)
    ref={tuple([cid(r['parameters']),r['parameters']['seed']]):r['kpi']['total_tons'] for r in rows if r['label']=='fixed_0p050'}
    diagnostics=[];selected={}
    for m in models:
        label=f"{m['policy']}_{m['model_seed']}";rr=[r for r in rows if r['label']==label]
        record={'policy':m['policy'],'model_seed':m['model_seed'],'passed':sum(r['physical_audit']['passed'] for r in rr),
                'mean_relative_q':statistics.mean(r['kpi']['total_tons']/ref[(cid(r['parameters']),r['parameters']['seed'])]-1 for r in rr),
                'mean_unit_cost':statistics.mean(cost(r)/r['kpi']['total_tons'] for r in rr),
                'configuration_q':{cid(params(c)):statistics.mean(r['kpi']['total_tons'] for r in rr if cid(r['parameters'])==cid(params(c))) for c in d['configurations']}}
        diagnostics.append(record)
    for policy in ['d3qn_retrained','ss_d3qn_a','ss_d3qn_b']:
        eligible=[x for x in diagnostics if x['policy']==policy and x['passed']==30]
        if not eligible:
            selected[policy]=None;continue
        best=max(eligible,key=lambda x:x['mean_relative_q'])
        tied=[x for x in eligible if best['mean_relative_q']-x['mean_relative_q']<=.001]
        chosen=min(tied,key=lambda x:(x['mean_unit_cost'],x['model_seed']))
        selected[policy]=chosen
        model=next(m for m in models if m['policy']==policy and m['model_seed']==chosen['model_seed'])
        write(W/'configs'/f'{policy}.json',model['config'])
    control=selected['d3qn_retrained'];gates={}
    for policy in ['ss_d3qn_a','ss_d3qn_b']:
        x=selected[policy]
        wins=sum(x['configuration_q'][k]>control['configuration_q'][k] for k in x['configuration_q']) if x and control else 0
        gates[policy]={'complete_candidate':x is not None,'wins_of_6':wins,
                       'passed':bool(x and control and x['mean_relative_q']>=control['mean_relative_q'] and wins>=2)}
    out={'diagnostics':diagnostics,'selected':selected,'gates':gates,
         'proceed_to_confirmation':any(x['passed'] for x in gates.values()) and all(selected.values()),
         'model_sha256':ENGINE.table_hash,'design_sha256':sha(W/'inputs/design.json'),
         'formal_seed_accessed':False}
    write(W/'results/selection.json',out)
    print(json.dumps({'stage':'selection','proceed':out['proceed_to_confirmation'],'gates':gates}),flush=True)
    return out

def confirm(workers):
    d=read(W/'inputs/design.json');selected=read(W/'results/selection.json')
    if not selected['proceed_to_confirmation']:
        print('Predeclared gate not passed: no confirmation runs.',flush=True);return
    jobs=[job(p,c,s) for p in POLICIES for c in d['configurations'] for s in d['confirmation_seeds']]
    assert len(jobs)==720
    run_jobs(jobs,'confirmation',workers)

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['calibrate','train','select','confirm','all']);p.add_argument('--workers',type=int,default=6);a=p.parse_args()
    init();preserve()
    eng=read(W/'results/engineering.json')
    if not eng['all_smokes_passed']:raise RuntimeError('Engineering gate not passed')
    if any(r['model_sha256']!=ENGINE.table_hash for r in eng['smokes']):raise RuntimeError('Rerun engineering after model changes')
    for stage in (['calibrate','train','select','confirm'] if a.stage=='all' else [a.stage]):
        if stage=='calibrate':calibrate(a.workers)
        elif stage=='train':train(a.workers)
        elif stage=='select':select(a.workers)
        else:confirm(a.workers)

if __name__=='__main__':main()

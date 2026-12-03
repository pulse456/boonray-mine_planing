"""Predeclared joint-noise adaptation and independent paired confirmation."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse
import hashlib
import json
import os
import random
import statistics
import sys
import time

W = Path(__file__).resolve().parent
ENGINE = None
CASE = None
POLICIES = ['basic','immediate_mcf','ss_ambc','d3qn_mcf','ss_d3qn_b']
KEYS = ['truck_count','shovel_count','station_count','battery_packs_per_station']
CASES = {'mixed': [[100,10,5,5],[210,15,6,10],[350,20,10,10]],
         'spoil': [[100,10,5,5],[180,10,5,5],[300,10,5,5]]}
FORMAL_SEEDS = list(range(20485001,20485021))
VALIDATION_SEEDS = [20484101,20484102]
MODEL_SEEDS = [20482001,20482002,20482003]

def read(p): return json.loads(Path(p).read_text(encoding='utf8'))
def write(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def params(c): return dict(zip(KEYS,c))
def init(case):
    global ENGINE, CASE
    CASE = case
    sys.path[:0] = [str(W/case),str(W)]
    from joint_engine import OperatingEngine
    ENGINE = OperatingEngine()
def cost(r):
    p,k=r['parameters'],r['kpi'];h=p['shift_min']/60
    return k['equivalent_energy_kwh_assumed']+h*(10*p['truck_count']+100*p['shovel_count']+20*p['station_count']+2*p['station_count']*p['battery_packs_per_station'])+20*k['swap_count']
def invoke(policy,seed,c,config=None,shift_min=1260,log=False,agent=None):
    actual='fixed_0p050' if policy=='immediate_mcf' else policy
    override={'batch_window_min':0.} if policy=='immediate_mcf' else config
    return ENGINE.run(actual,seed=seed,config_override=override,training_agent=agent,
                      shift_min=shift_min,include_log=log,**params(c))

def run_job(j):
    from frozen_engine import hash_payload
    from replay_io import save,compact,expand
    from src.independent_audit import audit_serialized_log
    token=hash_payload({'case':CASE,'model':ENGINE.table_hash,'job':j})
    out=W/'results/runs'/f'{token}.json';replay=W/'results/replays'/f'{token}.json.gz'
    if out.exists() and replay.exists():
        old=read(out)
        if old['replay_sha256']==sha(replay):return old
    r=invoke(j['policy'],j['seed'],j['configuration'],j.get('config'),j.get('shift_min',1260),True)
    log=r.pop('replay_log');assert expand(compact(log))==log
    check=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert check==r['audit']
    if CASE=='spoil':assert r['kpi']['coal_tons']==0
    done=[e for e in log['production_events'] if e['time']<=log['shift_min']]
    tkm={m:sum(ENGINE.network.shortest_route(e['shovel_id'],e['dump_id'],e['truck_type'],'loaded').distance_m/1000*e['payload_t'] for e in done if e['material']==m) for m in ['coal','spoil']}
    travel=[s for s in log['trace_segments'] if s['state'] in ['to_loader','loaded_haul','to_swap','returning'] and s['base_travel_time_min']>0]
    errs=[100*((s['end']-s['start'])-s['forecast_travel_time_min'])/s['base_travel_time_min'] for s in travel]
    r.update(case=CASE,label=j['policy'],group=j['group'],job=j,
             completed_ton_km=sum(tkm.values()),completed_ton_km_by_material=tkm,
             travel_error_mae_pct=statistics.mean(map(abs,errs)) if errs else None,
             travel_error_rmse_pct=(statistics.mean(x*x for x in errs)**.5) if errs else None,
             independent_rechecked=True,replay_file=str(replay.relative_to(W)))
    replay.parent.mkdir(parents=True,exist_ok=True);save(replay,log)
    r['replay_sha256']=sha(replay);write(out,r);return r

def jobs(case,items,stage,workers):
    rows=[];began=time.time()
    with ProcessPoolExecutor(max_workers=workers,initializer=init,initargs=(case,)) as pool:
        for f in as_completed([pool.submit(run_job,j) for j in items]):
            rows.append(f.result())
            progress={'case':case,'stage':stage,'done':len(rows),'total':len(items),
                      'passed':sum(r['audit']['passed'] for r in rows),'elapsed':round(time.time()-began,1)}
            write(W/'results'/stage/case/'progress.json',progress)
            if len(rows)%5==0 or len(rows)==len(items):print(json.dumps(progress),flush=True)
    write(W/'results'/stage/case/'completed.json',{'runs':rows})
    return rows

def brief(r):
    return {'tons':r['kpi']['total_tons'],'passed':r['audit']['passed'],
            'physical_passed':r['physical_audit']['passed'],'violations':r['audit']['violations'],
            'unit_example_cost':cost(r)/max(1,r['kpi']['total_tons'])}

def train_worker(payload):
    policy,model_seed=payload
    out=W/'results/training'/CASE/f'{policy}_{model_seed}.json'
    if out.exists():
        saved=read(out);assert saved['model_sha256']==ENGINE.table_hash;return saved
    rng=random.Random(model_seed);history=[];began=time.time()
    if policy=='ss_ambc':
        # Equal six episode evaluations per initialization; retain linear model.
        baseline=dict(ENGINE.learned)
        candidates=[baseline,dict(baseline,**{k:float(baseline[k])+rng.uniform(-.5,.5)
            for k in baseline if k.startswith('learned_') and isinstance(baseline[k],float)})]
        scores=[]
        for i,cfg in enumerate(candidates):
            outcomes=[]
            for q,c in enumerate(CASES[CASE]):
                r=invoke(policy,20483001+q,c,cfg);outcomes.append(brief(r))
                history.append(dict(candidate=i,configuration=c,seed=20483001+q,**brief(r)))
            scores.append((sum(x['passed'] for x in outcomes),sum(x['tons']/c[0] for x,c in zip(outcomes,CASES[CASE])),-statistics.mean(x['unit_example_cost'] for x in outcomes)))
        config=candidates[max(range(len(scores)),key=lambda i:scores[i])]
    else:
        from training_agent_source import D3QNAgent
        import torch
        class BudgetAgent(D3QNAgent):
            def __init__(self,**kwargs):super().__init__(**kwargs);self.updates=0
            def learn(self):
                self.updates+=1
                return super().learn() if self.updates%4==0 else None
        enhanced=policy=='ss_d3qn_b'
        config=dict(read(W/CASE/'configs/ss_d3qn_b.json') if enhanced else ENGINE.d3qn)
        config.update(enhancement=enhanced,alpha=.5 if enhanced else 0.,beta=.5 if enhanced else 0.,
                      d3qn_reschedule_cost=0.,d3qn_hold_cost_weight=0.)
        agent=BudgetAgent(seed=model_seed,state_size=18 if enhanced else 12,hidden_size=16,
            learning_rate=.0003,epsilon_start=.30,epsilon_end=.01,epsilon_decay_steps=12000,
            replay_capacity=50000,batch_size=64)
        # Warm start both neural methods from their own frozen source weights.
        mapping={'shared1.weight':'d3qn_w1','shared1.bias':'d3qn_b1','shared2.weight':'d3qn_w2',
                 'shared2.bias':'d3qn_b2','value.weight':'d3qn_value_w','value.bias':'d3qn_value_b',
                 'advantage.weight':'d3qn_advantage_w','advantage.bias':'d3qn_advantage_b'}
        state=agent.online.state_dict()
        for name,key in mapping.items():state[name]=torch.tensor(config[key],dtype=state[name].dtype).reshape(state[name].shape)
        agent.online.load_state_dict(state);agent.target.load_state_dict(state)
        for epoch in range(2):
            order=list(range(3));rng.shuffle(order)
            for q in order:
                seed=20483001+q+epoch*3
                r=invoke(policy,seed,CASES[CASE][q],config,agent=agent)
                history.append(dict(epoch=epoch,configuration=CASES[CASE][q],seed=seed,
                                    training_steps=agent.training_steps,**brief(r)))
                write(W/'results/training'/CASE/f'{policy}_{model_seed}_progress.json',
                      {'episodes':len(history),'total':6,'elapsed':round(time.time()-began,1)})
        config=agent.export_config(config)
    result={'case':CASE,'policy':policy,'model_seed':model_seed,'config':config,'history':history,
            'model_sha256':ENGINE.table_hash,'elapsed':time.time()-began,'budget_episodes':6}
    write(out,result);print(json.dumps({'stage':'trained','case':CASE,'policy':policy,'seed':model_seed,'seconds':round(result['elapsed'])}),flush=True)
    return result

def engineering_worker(_):
    from copy import deepcopy
    from src.independent_audit import audit_serialized_log
    import joint_simulator
    from joint_fields import route_factor,service_factor
    r=invoke('immediate_mcf',20480001,[100,10,5,5],shift_min=120,log=True)
    log=r['replay_log'];assert r['audit']['passed'],r['audit']['violations']
    repeat=invoke('immediate_mcf',20480001,[100,10,5,5],shift_min=120,log=True)
    assert log==repeat['replay_log'],'Non-deterministic replay'
    base=ENGINE.__class__
    from joint_engine import JointSimulator
    sim=JointSimulator('basic',ENGINE.summary,ENGINE.network,seed=20480001,
        scenario=dict(log['scenario']),truck_count=100,shift_min=120)
    # Poison all true random functions: planning must remain executable.
    original=joint_simulator.route_factor
    def forbid(seed,route,field,scenario,depart=0):
        if field=='execution_travel':raise AssertionError('Future actual travel leaked into planning')
        return original(seed,route,field,scenario,depart)
    joint_simulator.route_factor=forbid
    def service_forbid(*a,**k):raise AssertionError('Future service draw leaked into planning')
    sim.sample_loading_time=sim.sample_unloading_time=sim.sample_swap_time=service_forbid
    try:
        truck=next(iter(sim.trucks.values()))
        for s in sim.shovels:sim.estimate_cycle(truck.loc_id,truck.truck_type,truck.soc,s,0,home_parking_id=truck.home_parking_id)
        for s in sim.stations:sim.swap_action_feasible(truck,s,0,19.)
    finally:joint_simulator.route_factor=original
    # Regression for point-preview cache contamination of bounded admission.
    sim.seed=20484001
    sim.road_congestion_preview_cache.clear();sim._admission_cache.clear()
    point=sim.route('FAC_013','FAC_024','dn145','empty')
    sim.apply_road_congestion(point,267.57770452559186)
    with sim.bounded_planning():
        bounded=sim.apply_road_congestion(sim.route('FAC_013','FAC_024','dn145','empty'),267.57770452559186)
    assert abs(bounded.soc_delta_pct-point.soc_delta_pct/.9)<1e-10
    again=sim.apply_road_congestion(point,267.57770452559186)
    assert abs(again.soc_delta_pct-point.soc_delta_pct)<1e-10
    truck.loc_id='FAC_013';truck.soc=23.50969326835847
    station=next(s for s in sim.stations if s.station_id=='FAC_024')
    assert not sim.swap_action_feasible(truck,station,267.57770452559186,19.)
    bad=deepcopy(log);segment=next(s for s in bad['trace_segments'] if s['state']=='dumping')
    segment['end']+=.1
    tampered=audit_serialized_log(bad,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert any(v['kind']=='service_duration_reconstruction_mismatch' for v in tampered['violations'])
    return {'case':CASE,'passed':True,'deterministic_replay':True,'future_draw_poison':True,
            'service_tamper_detected':True,'point_bound_cache_isolation':True,'historical_unsafe_admission_blocked':True}

def freeze():
    from joint_fields import SPEC
    sources={str(p.relative_to(W)):sha(p) for p in W.rglob('*.py') if '__pycache__' not in p.parts
             and (p.parts[len(W.parts)] in ('mixed','spoil') or p.name.startswith('joint_') or p.name=='study.py')}
    # Inputs/source snapshots exclude bulky old replays but include old results.
    parent=W.parent/'mine_operations_v10_confirm_20261021'
    preservation={str(p.relative_to(parent)):sha(p) for p in parent.rglob('*') if p.is_file()
        and p.suffix in ['.py','.json'] and '__pycache__' not in p.parts and 'replays' not in p.parts}
    d={'schema':'joint-noise-study.v1','noise':SPEC,'main_policies':POLICIES,
       'training_configurations':CASES,'training_seeds':list(range(20483001,20483007)),
       'validation_seeds':VALIDATION_SEEDS,'model_seeds':MODEL_SEEDS,'formal_seeds':FORMAL_SEEDS,
       'adaptation':'case-specific warm-start neural adaptation, three initializations, six full episodes each; linear SS two-candidate search with six evaluation episodes per initialization',
       'selection':'validation passes first, production second, illustrative unit cost third; no formal tuning; B alpha=beta=.5 fixed',
       'main_cases':{'mixed':[100,10,5,5],'spoil':[100,10,5,5]},
       'pressure_cases':{'mixed':[[210,15,6,10],[350,20,10,10]],'spoil':[[300,10,5,5]]},
       'formal_count':320,'validation_count':36,'adaptation_episode_count':108,
       'costs':{'energy':1,'vehicle_hour':10,'shovel_hour':100,'station_hour':20,'pack_hour':2,'swap_excluding_energy':20},
       'analysis':'paired seed differences; 11 B comparisons, Holm adjustment separately for tonnes and unit illustrative cost; all failures retained',
       'source_hashes':sources,'parent_preservation':preservation,
       'boundaries':'No SOC observation error, no charge noise, no faults, no road capacity congestion. All noise amplitudes are scenario assumptions. Common support-based guards, no future truth. Old regime is not a causal noise ablation.'}
    path=W/'inputs/design.json'
    if path.exists():assert read(path)==d,'Frozen design/source changed'
    else:write(path,d)
    return d

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['engineering','train','select','confirm','all']);p.add_argument('--workers',type=int,default=6);a=p.parse_args()
    for n in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[n]='1'
    design=freeze()
    stages=['engineering','train','select','confirm'] if a.stage=='all' else [a.stage]
    for stage in stages:
        if stage=='engineering':
            checks=[];runs=[]
            for case in CASES:
                with ProcessPoolExecutor(max_workers=1,initializer=init,initargs=(case,)) as pool:
                    checks.append(pool.submit(engineering_worker,0).result())
                items=[dict(policy=p,configuration=[100,10,5,5],seed=20480003,group='smoke',shift_min=120) for p in POLICIES]
                items += [dict(policy=p,configuration=c,seed=20480004,group='full_engineering')
                          for p,c in [('basic',CASES[case][0]),('immediate_mcf',CASES[case][0]),('ss_d3qn_b',CASES[case][-1])]]
                runs+=jobs(case,items,stage,a.workers)
            result={'passed':all(r['audit']['passed'] for r in runs),'checks':checks,
                    'runs':len(runs),'failures':[r for r in runs if not r['audit']['passed']]}
            write(W/'results/engineering.json',result)
            assert result['passed'],'Engineering failure: diagnose before opening formal seeds'
        else:
            assert read(W/'results/engineering.json')['passed']
            if stage=='train':
                allmodels=[]
                for case in CASES:
                    with ProcessPoolExecutor(max_workers=min(6,a.workers),initializer=init,initargs=(case,)) as pool:
                        allmodels += [f.result() for f in as_completed([pool.submit(train_worker,(p,s)) for s in MODEL_SEEDS for p in ['ss_ambc','d3qn_mcf','ss_d3qn_b']])]
                write(W/'results/training/completed.json',allmodels)
            elif stage=='select':
                selected={}
                for case in CASES:
                    models=[m for m in read(W/'results/training/completed.json') if m['case']==case]
                    items=[dict(policy=m['policy'],configuration=[100,10,5,5],seed=s,group=f"candidate_{m['model_seed']}",config=m['config']) for m in models for s in VALIDATION_SEEDS]
                    rows=jobs(case,items,'validation',a.workers);selected[case]={}
                    for policy in ['ss_ambc','d3qn_mcf','ss_d3qn_b']:
                        scored=[]
                        for m in models:
                            if m['policy']!=policy:continue
                            rr=[r for r in rows if r['label']==policy and r['group']==f"candidate_{m['model_seed']}"]
                            scored.append((sum(r['audit']['passed'] for r in rr),statistics.mean(r['kpi']['total_tons'] for r in rr),-statistics.mean(cost(r)/r['kpi']['total_tons'] for r in rr),-m['model_seed'],m))
                        best=max(scored,key=lambda x:x[:4])[-1]
                        selected[case][policy]={'model_seed':best['model_seed'],'config':best['config']}
                write(W/'results/selection.json',selected)
            else:
                selected=read(W/'results/selection.json');allrows=[]
                for case in CASES:
                    items=[dict(policy=p,configuration=design['main_cases'][case],seed=s,group='main',
                                config=selected[case][p]['config'] if p in selected[case] else None)
                           for p in POLICIES for s in FORMAL_SEEDS]
                    items += [dict(policy=p,configuration=c,seed=s,group='resources_'+'/'.join(map(str,c)),
                                   config=selected[case][p]['config'] if p in selected[case] else None)
                              for c in design['pressure_cases'][case] for p in ['immediate_mcf','ss_d3qn_b'] for s in FORMAL_SEEDS]
                    allrows+=jobs(case,items,'confirmation',a.workers)
                assert len(allrows)==320
                write(W/'results/completed.json',{'runs':allrows,'design_sha256':sha(W/'inputs/design.json')})
                parent=W.parent/'mine_operations_v10_confirm_20261021'
                assert all(sha(parent/name)==digest for name,digest in design['parent_preservation'].items())
                write(W/'results/scientific_completion.json',{'runs':len(allrows),'full_passed':sum(r['audit']['passed'] for r in allrows),
                    'physical_passed':sum(r['physical_audit']['passed'] for r in allrows),'parents_unchanged':True,'all_failures_retained':True})
                print('All 320 independent joint-noise confirmations archived.',flush=True)

if __name__=='__main__':main()

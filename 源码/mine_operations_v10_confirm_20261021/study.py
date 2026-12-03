"""Predeclared reduced confirmation study, with separate regression fixtures."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse
import hashlib
import json
import os
import sys
import time

W = Path(__file__).resolve().parent
ENGINE = None
CASE = None
POLICIES = ['basic','immediate_mcf','ss_ambc','d3qn_mcf','ss_d3qn_b']
SEEDS = list(range(20473001,20473021))
PARAM_KEYS = ['truck_count','shovel_count','station_count','battery_packs_per_station']


def read(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def write(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8')
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def cid(p): return '/'.join(str(p[k]) for k in PARAM_KEYS)


def init(case):
    global ENGINE,CASE
    CASE=case
    sys.path.insert(0,str(W/case))
    from operations_engine import OperatingEngine
    ENGINE=OperatingEngine()


def call(job,log=True):
    actual='fixed_0p050' if job['policy']=='immediate_mcf' else job['policy']
    override={'batch_window_min':0.0} if job['policy']=='immediate_mcf' else None
    return ENGINE.run(actual,seed=job['seed'],config_override=override,
                      include_log=log,**job['parameters'])


def worker(job):
    from operations_engine import hash_payload
    from replay_io import save,compact,expand
    from src.independent_audit import audit_serialized_log
    token=hash_payload({'case':CASE,'model':ENGINE.table_hash,'job':job})
    out=W/'results/runs'/(token+'.json');replay=W/'results/replays'/(token+'.json.gz')
    if out.exists() and replay.exists():
        r=read(out)
        if sha(replay)==r['replay_sha256']:return r
    r=call(job);log=r.pop('replay_log')
    assert expand(compact(log))==log
    fresh=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert fresh==r['audit']
    if CASE=='spoil':
        assert r['kpi']['coal_tons']==0 and all(e['material']=='spoil' for e in log['production_events'])
    done=[e for e in log['production_events'] if e['time']<=log['shift_min']]
    tkm={material:sum(ENGINE.network.shortest_route(e['shovel_id'],e['dump_id'],e['truck_type'],'loaded').distance_m/1000*e['payload_t']
                      for e in done if e['material']==material) for material in ['coal','spoil']}
    replay.parent.mkdir(parents=True,exist_ok=True);save(replay,log)
    r.update(case=CASE,label=job['policy'],group=job['group'],
             replay_file=str(replay.relative_to(W)),replay_sha256=sha(replay),
             independent_rechecked=True,completed_ton_km=sum(tkm.values()),completed_ton_km_by_material=tkm)
    write(out,r)
    return r


def run_jobs(case,jobs,stage,workers):
    folder=W/'results'/stage/case
    rows=[];start=time.time()
    with ProcessPoolExecutor(max_workers=workers,initializer=init,initargs=(case,)) as pool:
        for f in as_completed([pool.submit(worker,j) for j in jobs]):
            rows.append(f.result())
            progress={'stage':stage,'case':case,'done':len(rows),'total':len(jobs),
                      'full_passed':sum(r['audit']['passed'] for r in rows),
                      'physical_passed':sum(r['physical_audit']['passed'] for r in rows),
                      'elapsed_sec':round(time.time()-start,1)}
            write(folder/'progress.json',progress)
            if len(rows)%10==0 or len(rows)==len(jobs):print(json.dumps(progress),flush=True)
    rows.sort(key=lambda r:(r['group'],r['label'],r['parameters']['seed']))
    write(folder/'completed.json',{'case':case,'runs':rows})
    return rows


def job(policy,config,seed,group,shift_min=1260):
    return {'policy':policy,'seed':seed,'group':group,
            'parameters':dict(zip(PARAM_KEYS,config),shift_min=shift_min)}


def guard_units():
    from types import SimpleNamespace
    from causal_dispatch import CausalClock
    class Base:
        return_required=True
        shift_min=1260.
        stations=[object()]
        trucks={'T':SimpleNamespace(loc_id='station',truck_type='dn145',soc=100.,home_parking_id='park')}
        direct=True
        route_min=6.948850854
        swap_possible=True
        def direct_return_feasible(self,loc,typ,soc,now,reserve,home_parking_id=None):
            return {'finish':now+self.route_min} if self.direct and now+self.route_min<=self.shift_min else None
        def swap_action_feasible(self,truck,station,now,reserve):
            return self.swap_possible and now<=1253.02
    guard=CausalClock();guard.base=Base()
    tests=[('historical_three_second_hold_blocked',not guard.waiting_preserves_return([(0,'T')],1253.005062,.05)),
           ('safe_short_hold_allowed',guard.waiting_preserves_return([(0,'T')],1252.,.05)),
           ('zero_hold_allowed',guard.waiting_preserves_return([(0,'T')],1253.005062,0.))]
    guard.base.direct=False
    tests += [('swap_tail_expires',not guard.waiting_preserves_return([(0,'T')],1253.,.05)),
              ('swap_tail_preserved',guard.waiting_preserves_return([(0,'T')],1252.,.05))]
    assert all(passed for _,passed in tests)
    return [{'test':name,'passed':passed} for name,passed in tests]


def prepare():
    # No new test seed is evaluated here.
    common=['causal_dispatch.py','causal_simulator.py','charging.py','charging_simulator.py',
            'runtime/src/centralized_dispatcher.py','runtime/src/independent_audit.py']
    assert all(sha(W/'mixed'/p)==sha(W/'spoil'/p) for p in common)
    parent=W.parent
    snapshots={}
    for name in ['mine_operations_v7_ssambc_20261020','mine_operations_v8_immediate_20261020','mine_operations_v9_spoil_causal_20261020']:
        for p in (parent/name).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix in ['.py','.json'] and 'replays' not in p.parts:
                snapshots[str(p.relative_to(parent))]=sha(p)
    known=set()
    for path in [parent/'mine_operations_v6_joint_20261020/results/confirmation/completed.json',
                 parent/'mine_operations_v7_ssambc_20261020/results/validation/completed.json',
                 parent/'mine_operations_v9_spoil_causal_20261020/results/completed.json']:
        known.update(r['parameters']['seed'] for r in read(path)['runs'])
    assert not known.intersection(SEEDS)
    design={'schema':'return-guard-confirmation-reduced.v1','date':'2026-10-21',
            'main_cases':{'mixed':[100,10,5,5],'spoil':[100,10,5,5]},
            'pressure_cases':{'mixed':[[210,15,6,10],[350,20,10,10]],'spoil':[[300,10,5,5]]},
            'main_policies':POLICIES,'pressure_policies':['immediate_mcf','ss_d3qn_b'],
            'seeds':SEEDS,'scientific_count':320,'main_count':200,'pressure_count':120,
            'reuse':'Old five-seed resource curves remain exploratory and are not pooled with confirmation. No old twenty-seed pre-causal results are reused as same-version confirmation.',
            'selection':'B weights and alpha=beta=0.5 frozen before new seeds; no retuning or method selection on confirmation.',
            'primary':'B vs immediate MCF total tonnes paired by seed, separately per case/configuration; mixed coal and spoil composition reported.',
            'multiplicity':'11 predeclared B comparisons: four main comparisons in each case plus three pressure comparisons; Holm across eleven tests separately for total tonnes and unit example cost.',
            'costs':{'energy':1,'vehicle_hour':10,'shovel_hour':100,'station_hour':20,'turnover_slot_hour':2,'swap_event_excluding_energy':20},
            'cost_sensitivity':{'energy':[0.5,1,2],'swap_service':[0,20,50],'fixed_resource_multiplier':[0.5,1,2]},
            'cost_boundary':'Illustrative normalized cost, not corporate actual prices; capacity-converted energy, not measured electricity. Coal and spoil value not equated to actual revenue.',
            'audits':'all runs retained; full/SOC/resource/inventory/fixed-home return replays independently audited; no relaxed tolerances.',
            'common_sources':{p:sha(W/'mixed'/p) for p in common},'old_seed_disjoint':True,
            'parent_preservation':snapshots}
    target=W/'inputs/design.json'
    if target.exists():assert read(target)==design
    else:write(target,design)
    return design


def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['regression','confirm']);p.add_argument('--workers',type=int,default=6);a=p.parse_args()
    for n in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[n]='1'
    design=prepare()
    if a.stage=='regression':
        # Child-only initialization prevents mixed/spoil module contamination.
        rows=[]
        for case in ['mixed','spoil']:
            jobs=[job(policy,[100,10,5,5],20462001,'smoke',120) for policy in POLICIES]
            if case=='spoil':jobs.append(job('fixed_0p050',[300,10,5,5],20462001,'historical_return_failure'))
            else:jobs.append(job('ss_ambc',[350,20,10,10],20462001,'large_mixed_return'))
            rows+=run_jobs(case,jobs,'regression',min(3,a.workers))
        assert all(r['audit']['passed'] for r in rows),'Stop and diagnose regression; do not open formal seeds'
        # Run unit fixtures in a disposable worker context with a chosen engine.
        with ProcessPoolExecutor(max_workers=1,initializer=init,initargs=('mixed',)) as pool:
            units=pool.submit(guard_units).result()
        write(W/'results/engineering.json',{'passed':True,'cases':len(rows),'units':units,
              'design_sha256':sha(W/'inputs/design.json'),'regression_keys':[(r['case'],r['group'],r['label']) for r in rows]})
    else:
        engineering=read(W/'results/engineering.json')
        assert engineering['passed'] and engineering['design_sha256']==sha(W/'inputs/design.json')
        rows=[]
        for case in ['mixed','spoil']:
            jobs=[job(policy,design['main_cases'][case],s,'main') for policy in POLICIES for s in SEEDS]
            jobs += [job(policy,c,s,'pressure_'+ '/'.join(map(str,c))) for c in design['pressure_cases'][case]
                     for policy in design['pressure_policies'] for s in SEEDS]
            rows+=run_jobs(case,jobs,'confirmation',a.workers)
        assert len(rows)==320
        write(W/'results/completed.json',{'design_sha256':sha(W/'inputs/design.json'),'runs':rows})
        assert all(sha(W.parent/path)==digest for path,digest in design['parent_preservation'].items())
        write(W/'results/scientific_completion.json',{'runs':320,'full_passed':sum(r['audit']['passed'] for r in rows),
              'physical_passed':sum(r['physical_audit']['passed'] for r in rows),'parents_unchanged':True,
              'new_model_selection':False,'all_failures_retained':True})
        print('320 confirmation runs archived',flush=True)


if __name__=='__main__':main()

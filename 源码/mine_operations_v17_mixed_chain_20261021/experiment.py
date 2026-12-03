"""New method only. Historical baselines are read, never executed."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import argparse
import hashlib
import json
import os
import statistics as st
import sys
import time

W=Path(__file__).resolve().parent
PARENT=W.parent/'mine_operations_v12_joint_20261021'
SIX=W.parent/'mine_operations_v16_six_20261021'
HIST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/六策略独立元启发式比较_20261021/实验归档')
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合任务链改进分析_20261021')
R=DEST/'实验归档'
TEST=list(range(20885001,20885021))
ENGINE=None

def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def write(p,d):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(p.suffix+'.writing');tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8');tmp.replace(p)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def digest(d):return hashlib.sha256(json.dumps(d,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def init():
    global ENGINE
    for key in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[key]='1'
    sys.path[:0]=[str(W),str(SIX),str(PARENT/'mixed'),str(PARENT)]
    from joint_engine import OperatingEngine
    ENGINE=OperatingEngine()

def freeze(allow_preflight_revision=False):
    from mixed_dispatch import SPEC
    baseline=HIST/'formal/mixed.json'
    immediate=PARENT/'results/confirmation/mixed/completed.json'
    selected=PARENT/'results/selection.json'
    roots=[PARENT/'joint_simulator.py',PARENT/'joint_fields.py',PARENT/'joint_engine.py',
           PARENT/'mixed/causal_dispatch.py',PARENT/'mixed/causal_simulator.py',PARENT/'mixed/frozen_engine.py',
           PARENT/'mixed/runtime/src/centralized_dispatcher.py',PARENT/'mixed/runtime/src/simulator.py',
           PARENT/'mixed/runtime/src/independent_audit.py',PARENT/'mixed/model/query_joint_shrinkage_100.json',
           PARENT/'mixed/model/mine.json',selected,SIX/'meta_search.py',baseline,immediate]
    d=dict(schema='mixed-chain-study.v1',method=SPEC,new_runs_only=True,resources=[100,10,5,5],
      shift_min=1260,test_seeds=TEST,paired_baselines=['ss_ambc_b','alns'],
      historical_unpaired_baseline='immediate_mcf',test_status='reused previously observed seeds; exploratory paired comparison, not fresh confirmatory testing',
      frozen_neural_config=digest(read(selected)['mixed']['ss_d3qn_b']['config']),
      sources={str(p):sha(p) for p in roots},new_sources={p.name:sha(p) for p in [W/'mixed_dispatch.py',W/'experiment.py']})
    path=R/'design.json'
    if path.exists():
        if read(path)!=d and allow_preflight_revision:
            assert not (R/'formal').exists(),'Formal outputs already exist'
            write(R/'design_revisions'/f'{sha(path)}.json',read(path))
            write(path,d)
        else:assert read(path)==d,'Frozen inputs or implementation changed'
    else:write(path,d)
    return d

def invoke(seed,shift=1260):
    import frozen_engine
    from mixed_dispatch import MixedChainD3QN,SPEC
    selected=read(PARENT/'results/selection.json')['mixed']['ss_d3qn_b']['config']
    original=frozen_engine.EnhancedD3QN
    frozen_engine.EnhancedD3QN=MixedChainD3QN
    try:
        r=ENGINE.run('ss_d3qn_b',seed=seed,truck_count=100,shovel_count=10,station_count=5,
             battery_packs_per_station=5,shift_min=shift,config_override=selected,include_log=True)
    finally:frozen_engine.EnhancedD3QN=original
    r['parameters'].update(native_policy='ss_d3qn_b',policy='ss_ambc_b_chain',chain_method_spec=SPEC)
    r['parameters_sha256']=digest(r['parameters'])
    r['parent_model_sha256']=r['model_sha256']
    r['model_sha256']=digest(dict(parent=r['model_sha256'],method=sha(W/'mixed_dispatch.py'),spec=SPEC))
    r.update(case='mixed',label='ss_ambc_b_chain')
    return r

def metrics(log):
    events=log['return_events']
    return dict(half_shift_return_count=sum(e['time']<630 for e in events),
       before_endgame_return_count=sum(e['time']<1170 for e in events),
       mean_return_clock_min=st.mean(e['time'] for e in events) if events else None,
       returned_trucks=len(events))

def run_job(seed,stage='formal',shift=1260):
    path=R/stage/f'{seed}.json'
    if path.exists():return read(path)
    from replay_io import save,load
    from src.independent_audit import audit_serialized_log
    r=invoke(seed,shift);log=r.pop('replay_log')
    checked=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert checked==r['audit']
    # Failures remain in the dataset, never removed to improve averages.
    r['kpi'].update(metrics(log))
    replay=R/'replays'/f'{stage}_{seed}.json.gz';replay.parent.mkdir(parents=True,exist_ok=True)
    save(replay,log);assert load(replay)==log
    r.update(stage=stage,replay_file=str(replay.relative_to(R)),replay_sha256=sha(replay),
             independently_rechecked=True,design_sha256=sha(R/'design.json'))
    write(path,r)
    print(json.dumps(dict(stage=stage,seed=seed,tons=r['kpi']['total_tons'],passed=r['audit']['passed'],
                         swaps=r['kpi']['swap_count'],half_returns=r['kpi']['half_shift_return_count'],seconds=r['elapsed_seconds'])),flush=True)
    return r

def engineering():
    from mixed_dispatch import MixedChainD3QN
    import joint_simulator
    calls=[0];original=MixedChainD3QN.clear_batch
    def guarded(self,trucks,now):
        calls[0]+=1
        before=(len(self.base.trace_segments),len(self.base.reservations),
          [(t.truck_id,t.loc_id,t.soc) for t in trucks],
          [(s.station_id,s.service_available_at,list(s.full_battery_ready)) for s in self.base.stations])
        old=joint_simulator.route_factor
        def poison(seed,route,field,scenario,depart=0):
            if field=='execution_travel':raise AssertionError('Future actual road draw accessed by planning')
            return old(seed,route,field,scenario,depart)
        services={name:getattr(self.base,name) for name in ['sample_loading_time','sample_unloading_time','sample_swap_time']}
        def no_service(*a,**kw):raise AssertionError('Future actual service draw accessed by planning')
        joint_simulator.route_factor=poison
        for name in services:setattr(self.base,name,no_service)
        try:actions=original(self,trucks,now)
        finally:
            joint_simulator.route_factor=old
            for name,v in services.items():setattr(self.base,name,v)
        after=(len(self.base.trace_segments),len(self.base.reservations),
          [(t.truck_id,t.loc_id,t.soc) for t in trucks],
          [(s.station_id,s.service_available_at,list(s.full_battery_ready)) for s in self.base.stations])
        assert before==after,'Planner mutated physical state'
        keys=[a['task_id'] for t,a in actions if a['kind']=='transport']
        assert len(set(keys))==len(keys),repr([(t.truck_id,a['kind'],a['task_id']) for t,a in actions])
        return actions
    MixedChainD3QN.clear_batch=guarded
    try:
        first=run_job(20980001,'engineering',120)
        repeat=invoke(20980001,120)
        from replay_io import load
        assert load(R/first['replay_file'])==repeat['replay_log'],'Non-deterministic replay'
    finally:MixedChainD3QN.clear_batch=original
    assert first['audit']['passed'],first['audit']['violations']
    full=run_job(20980002,'engineering_full',1260)
    # Full-shift safety failures are reported and block formal runs; no new
    # reward/candidate changes are chosen from formal outcomes.
    result=dict(passed=first['audit']['passed'] and full['audit']['passed'],
       no_future_execution_draws=True,no_physical_mutation=True,deterministic_short_replay=True,
       shared_service_slot_unique=True,planning_calls=calls[0],full_shift_audit=full['audit'],
       full_shift_tons=full['kpi']['total_tons'])
    write(R/'engineering.json',result)
    print(json.dumps(result,ensure_ascii=False),flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['engineering','formal']);p.add_argument('--workers',type=int,default=4);a=p.parse_args()
    init();freeze(allow_preflight_revision=a.stage=='engineering')
    if a.stage=='engineering':engineering();return
    assert read(R/'engineering.json')['passed'],'Engineering safety gate not passed'
    rows=[];began=time.time()
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init) as pool:
        for f in as_completed([pool.submit(run_job,seed) for seed in TEST]):
            rows.append(f.result());write(R/'progress.json',dict(done=len(rows),total=20,
              passed=sum(r['audit']['passed'] for r in rows),elapsed_seconds=time.time()-began))
    write(R/'completed.json',dict(runs=sorted(rows,key=lambda x:x['parameters']['seed'])))
    assert len(rows)==20
    freeze()

if __name__=='__main__':main()

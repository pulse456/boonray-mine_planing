"""New V18 only, reused V16 seeds; all prior methods read from archives."""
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
PREVIOUS=W.parent/'mine_operations_v17_mixed_chain_20261021'
HIST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/六策略独立元启发式比较_20261021/实验归档')
OLD=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合任务链改进分析_20261021/实验归档')
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合公平前瞻共同日历改进_20261021')
R=DEST/'实验归档';TEST=list(range(20885001,20885021));ENGINE=None

def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def write(p,d):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(p.suffix+'.writing');tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8');tmp.replace(p)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def digest(d):return hashlib.sha256(json.dumps(d,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def init():
    global ENGINE
    for k in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[k]='1'
    sys.path[:0]=[str(W),str(PREVIOUS),str(SIX),str(PARENT/'mixed'),str(PARENT)]
    from joint_engine import OperatingEngine
    ENGINE=OperatingEngine()

def freeze(preflight=False):
    from fair_dispatch import SPEC
    sources=[PARENT/'joint_simulator.py',PARENT/'joint_fields.py',PARENT/'joint_engine.py',
       PARENT/'mixed/causal_dispatch.py',PARENT/'mixed/causal_simulator.py',PARENT/'mixed/frozen_engine.py',
       PARENT/'mixed/runtime/src/centralized_dispatcher.py',PARENT/'mixed/runtime/src/simulator.py',
       PARENT/'mixed/runtime/src/independent_audit.py',PARENT/'mixed/model/query_joint_shrinkage_100.json',
       PARENT/'mixed/model/mine.json',PARENT/'results/selection.json',SIX/'meta_search.py',
       PREVIOUS/'mixed_dispatch.py',PREVIOUS/'experiment.py',OLD/'completed.json',OLD/'design.json',
       HIST/'formal/mixed.json',PARENT/'results/confirmation/mixed/completed.json']
    payload=dict(schema='fair-common-calendar.v1',spec=SPEC,resources=[100,10,5,5],shift_min=1260,
      test_seeds=TEST,new_method_runs=20,old_method_runs=0,neural_retraining=False,
      paired_baselines=['ss_ambc_b_chain','ss_ambc_b','alns'],unpaired_baseline='immediate_mcf',
      inference='exploratory reused-seed comparison; not fresh confirmatory evaluation',
      sources={str(p):sha(p) for p in sources},new_sources={p.name:sha(p) for p in [W/'fair_dispatch.py',W/'experiment.py']})
    path=R/'design.json'
    if path.exists() and read(path)!=payload:
        assert preflight and not (R/'formal').exists(),'Frozen formal implementation changed'
        write(R/'preflight_revisions'/f'{sha(path)}.json',read(path));write(path,payload)
    elif not path.exists():write(path,payload)
    return payload

def invoke(seed,shift=1260):
    import frozen_engine
    from fair_dispatch import FairChainD3QN,SPEC
    config=read(PARENT/'results/selection.json')['mixed']['ss_d3qn_b']['config']
    old=frozen_engine.EnhancedD3QN;frozen_engine.EnhancedD3QN=FairChainD3QN
    try:r=ENGINE.run('ss_d3qn_b',seed=seed,truck_count=100,shovel_count=10,station_count=5,
                   battery_packs_per_station=5,shift_min=shift,config_override=config,include_log=True)
    finally:frozen_engine.EnhancedD3QN=old
    r['parameters'].update(native_policy='ss_d3qn_b',policy='ss_ambc_b_fair',chain_method_spec=SPEC)
    r['parameters_sha256']=digest(r['parameters']);r['parent_model_sha256']=r['model_sha256']
    r['model_sha256']=digest(dict(parent=r['model_sha256'],method=sha(W/'fair_dispatch.py'),spec=SPEC))
    r.update(label='ss_ambc_b_fair',case='mixed')
    return r

def extra_metrics(log):
    events=log['return_events'];end=log['shift_min']
    return dict(half_shift_return_count=sum(x['time']<end/2 for x in events),
       before_endgame_return_count=sum(x['time']<end-90 for x in events),
       mean_return_clock_min=st.mean(x['time'] for x in events) if events else None,returned_trucks=len(events))

def run_job(seed,stage='formal',shift=1260):
    path=R/stage/f'{seed}.json'
    if path.exists():
        saved=read(path);assert saved['design_sha256']==sha(R/'design.json');return saved
    from replay_io import save,load
    from src.independent_audit import audit_serialized_log
    result=invoke(seed,shift);log=result.pop('replay_log')
    audit=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==result['audit'];result['kpi'].update(extra_metrics(log))
    replay=R/'replays'/f'{stage}_{seed}.json.gz';replay.parent.mkdir(parents=True,exist_ok=True)
    save(replay,log);assert load(replay)==log
    result.update(stage=stage,replay_file=str(replay.relative_to(R)),replay_sha256=sha(replay),
                  independently_rechecked=True,design_sha256=sha(R/'design.json'))
    write(path,result)
    print(json.dumps(dict(stage=stage,seed=seed,tons=result['kpi']['total_tons'],passed=audit['passed'],
       swaps=result['kpi']['swap_count'],early=result['kpi']['half_shift_return_count'],seconds=result['elapsed_seconds'])),flush=True)
    return result

def structural_tests():
    """Synthetic contract checks, not extra mining comparison experiments."""
    from fair_dispatch import FairChainD3QN
    from types import SimpleNamespace
    # A deterministic toy has one productive loop and a swap; both first-action
    # types must reach two production credits under the same horizon/depth cap.
    class Toy:
        s=SimpleNamespace(now=0.,shift_end=300.)
        def action(self,a,loc,soc,at,home,state,commit=False):
            if a[0]=='transport' and soc<31:return None
            if a[0]=='swap' and soc>=50:return None
            duration=10. if a[0]=='transport' else 6.
            return dict(loc='X',soc=soc-12 if a[0]=='transport' else 100.,finish=at+duration,
                        queue=0.,energy=12. if a[0]=='transport' else 0.,tons=100. if a[0]=='transport' else 0.,kind=a[0])
    method=FairChainD3QN.__new__(FairChainD3QN);method.base=SimpleNamespace(shift_min=300.)
    method.expansions=lambda dec,last,state,home:[(dict(v,action=a),state) for a in [('transport','S','D'),('swap','B')]
          if (v:=dec.action(a,last['loc'],last['soc'],last['finish'],home,state)) is not None]
    decoder=Toy();state=[{},{}]
    counts=[]
    for a in [('transport','S','D'),('swap','B')]:
        first=decoder.action(a,'X',45.,0.,'H',state)
        chain,_=method.extend(decoder,[dict(first,action=a)],state,'H')
        counts.append(sum(v['tons']>0 for v in chain))
    assert counts==[2,2],counts
    return dict(equal_production_cap=counts,same_horizon=True,passed=True)

def engineering():
    from fair_dispatch import FairChainD3QN
    import joint_simulator
    tests=structural_tests();calls=[0];original=FairChainD3QN.clear_batch
    def guarded(self,trucks,now):
        calls[0]+=1
        before=(len(self.base.trace_segments),len(self.base.reservations),
          [(t.truck_id,t.loc_id,t.soc) for t in trucks],
          [(s.station_id,s.service_available_at,list(s.full_battery_ready)) for s in self.base.stations])
        factor=joint_simulator.route_factor
        def poison(seed,route,field,scenario,depart=0):
            if field=='execution_travel':raise AssertionError('Future actual road draw in planning')
            return factor(seed,route,field,scenario,depart)
        services={k:getattr(self.base,k) for k in ['sample_loading_time','sample_unloading_time','sample_swap_time']}
        def forbidden(*a,**k):raise AssertionError('Future actual service draw in planning')
        joint_simulator.route_factor=poison
        for k in services:setattr(self.base,k,forbidden)
        try:actions=original(self,trucks,now)
        finally:
            joint_simulator.route_factor=factor
            for k,v in services.items():setattr(self.base,k,v)
        after=(len(self.base.trace_segments),len(self.base.reservations),
          [(t.truck_id,t.loc_id,t.soc) for t in trucks],
          [(s.station_id,s.service_available_at,list(s.full_battery_ready)) for s in self.base.stations])
        assert before==after,'Planning mutated real state'
        keys=[(a['kind'],a['task_id']) for t,a in actions if a['kind'] in ['transport','swap']]
        assert len(set(keys))==len(keys),'Shared slot duplicated'
        return actions
    FairChainD3QN.clear_batch=guarded
    try:
        short=run_job(20981001,'engineering',120)
        repeat=invoke(20981001,120)
        from replay_io import load
        assert load(R/short['replay_file'])==repeat['replay_log']
    finally:FairChainD3QN.clear_batch=original
    assert short['audit']['passed'],short['audit']
    full=run_job(20981002,'engineering_full')
    record=dict(passed=full['audit']['passed'],structural_tests=tests,short_deterministic=True,
       public_planning_only=True,physical_state_not_mutated=True,shared_slots_unique=True,
       poisoned_planning_calls=calls[0],full_audit=full['audit'],full_tons=full['kpi']['total_tons'])
    write(R/'engineering.json',record);print(json.dumps(record,ensure_ascii=False),flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['engineering','formal']);p.add_argument('--workers',type=int,default=4);a=p.parse_args()
    init();freeze(preflight=a.stage=='engineering')
    if a.stage=='engineering':engineering();return
    assert read(R/'engineering.json')['passed'],'Full safety engineering check failed'
    rows=[];began=time.time()
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init) as pool:
        for future in as_completed([pool.submit(run_job,seed) for seed in TEST]):
            rows.append(future.result());write(R/'progress.json',dict(done=len(rows),total=20,
              passed=sum(r['audit']['passed'] for r in rows),elapsed_seconds=time.time()-began))
    write(R/'completed.json',dict(runs=sorted(rows,key=lambda r:r['parameters']['seed'])));freeze()

if __name__=='__main__':main()

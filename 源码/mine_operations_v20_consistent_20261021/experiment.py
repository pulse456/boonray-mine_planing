"""Corrected V3 only. Frozen V2 and ALNS are read-only paired references."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import argparse,hashlib,json,os,sys,time,statistics as st

W=Path(__file__).resolve().parent;ROOT=W.parent
PARENT=ROOT/'mine_operations_v12_joint_20261021'
SIX=ROOT/'mine_operations_v16_six_20261021';PREVIOUS=ROOT/'mine_operations_v17_mixed_chain_20261021'
V2=ROOT/'mine_operations_v18_fair_chain_20261021'
INITIAL=ROOT/'mine_operations_v19_intent_20261021'
OLD=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合公平前瞻共同日历改进_20261021/实验归档')
HIST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/六策略独立元启发式比较_20261021/实验归档')
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合到达感知与持续意向修正版_20261021')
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
    sys.path[:0]=[str(W),str(INITIAL),str(V2),str(PREVIOUS),str(SIX),str(PARENT/'mixed'),str(PARENT)]
    from joint_engine import OperatingEngine
    ENGINE=OperatingEngine()

def freeze(preflight=False):
    from consistent_dispatch import SPEC
    sources=list(read(OLD/'design.json')['sources'])+[str(V2/'fair_dispatch.py'),str(OLD/'completed.json'),
       str(OLD/'analysis.json'),str(OLD/'design.json'),str(INITIAL/'intent_dispatch.py'),str(INITIAL/'experiment.py')]
    payload=dict(schema='arrival-persistent-intent-consistent.v1',spec=SPEC,resources=[100,10,5,5],shift_min=1260,
      test_seeds=TEST,new_method_runs=20,old_method_runs=0,neural_retraining=False,
      paired_baselines=['ss_ambc_b_fair','alns'],inference='exploratory reused-seed comparison',
      sources={str(p):sha(p) for p in sources},new_sources={p.name:sha(p) for p in [W/'consistent_dispatch.py',W/'experiment.py']})
    path=R/'design.json'
    if path.exists() and read(path)!=payload:
        assert preflight and not (R/'formal').exists(),'Frozen implementation changed'
        write(R/'preflight_revisions'/f'{sha(path)}.json',read(path));write(path,payload)
    elif not path.exists():write(path,payload)
    return payload

def invoke(seed,shift=1260):
    import frozen_engine
    from consistent_dispatch import IntentMCF,SPEC
    config=read(PARENT/'results/selection.json')['mixed']['ss_d3qn_b']['config']
    old=frozen_engine.EnhancedD3QN;frozen_engine.EnhancedD3QN=IntentMCF
    try:r=ENGINE.run('ss_d3qn_b',seed=seed,truck_count=100,shovel_count=10,station_count=5,
       battery_packs_per_station=5,shift_min=shift,config_override=config,include_log=True)
    finally:frozen_engine.EnhancedD3QN=old
    r['parameters'].update(native_policy='ss_d3qn_b',policy='ss_ambc_b_consistent',chain_method_spec=SPEC)
    r['parameters_sha256']=digest(r['parameters']);r['parent_model_sha256']=r['model_sha256']
    r['model_sha256']=digest(dict(parent=r['model_sha256'],method=sha(W/'consistent_dispatch.py'),spec=SPEC))
    r.update(label='ss_ambc_b_consistent',case='mixed');return r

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
      swaps=result['kpi']['swap_count'],batch=result['kpi']['mean_batch_size'],seconds=result['elapsed_seconds'])),flush=True)
    return result

def engineering():
    from consistent_dispatch import IntentMCF,gap,ArrivalDecoder
    assert gap(((10,20),(30,40)),0,5)==0
    assert gap(((10,20),(30,40)),15,5)==20
    assert gap(((10,20),(30,40)),8,5)==20
    original=IntentMCF.clear_batch;calls=[0]
    import joint_simulator
    def guarded(self,trucks,now):
        calls[0]+=1
        before=(len(self.base.trace_segments),len(self.base.reservations),
         [(t.truck_id,t.loc_id,t.soc) for t in trucks],
         [(s.station_id,s.service_available_at,list(s.full_battery_ready)) for s in self.base.stations])
        old=joint_simulator.route_factor
        def poison(seed,route,field,scenario,depart=0):
            if field=='execution_travel':raise AssertionError('Private actual road draw in planning')
            return old(seed,route,field,scenario,depart)
        services={k:getattr(self.base,k) for k in ['sample_loading_time','sample_unloading_time','sample_swap_time']}
        def no(*a,**k):raise AssertionError('Actual service draw in planning')
        joint_simulator.route_factor=poison
        for k in services:setattr(self.base,k,no)
        try:result=original(self,trucks,now)
        finally:
            joint_simulator.route_factor=old
            for k,v in services.items():setattr(self.base,k,v)
        after=(len(self.base.trace_segments),len(self.base.reservations),
         [(t.truck_id,t.loc_id,t.soc) for t in trucks],
         [(s.station_id,s.service_available_at,list(s.full_battery_ready)) for s in self.base.stations])
        assert before==after
        keys=[(a['kind'],a['task_id']) for t,a in result];assert len(keys)==len(set(keys))
        return result
    IntentMCF.clear_batch=guarded
    try:
        short=run_job(20991001,'engineering_checked',120)
        repeat=invoke(20991001,120)
        from replay_io import load
        assert load(R/short['replay_file'])==repeat['replay_log']
        assert short['kpi']['total_tons']==repeat['kpi']['total_tons']
    finally:IntentMCF.clear_batch=original
    assert short['audit']['passed'],short['audit']
    full=run_job(20991002,'engineering_full_checked')
    original_full=R/'engineering_full/20991002.json'
    if original_full.exists():
        old=read(original_full)
        from replay_io import load
        assert load(R/old['replay_file'])==load(R/full['replay_file']),'Equivalent optimization changed physical outcomes'
    write(R/'engineering.json',dict(passed=full['audit']['passed'],public_planning_only=True,
      no_live_physical_mutation=True,short_deterministic=True,append_calendar_contract=True,
      unique_first_action_slots=True,poisoned_planning_calls=calls[0],full_audit=full['audit'],
      full_tons=full['kpi']['total_tons'],old_method_runs=0))

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['engineering','formal']);p.add_argument('--workers',type=int,default=4);a=p.parse_args()
    init();freeze(preflight=a.stage=='engineering')
    if a.stage=='engineering':engineering();return
    assert read(R/'engineering.json')['passed']
    rows=[];began=time.time()
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init) as pool:
        for future in as_completed([pool.submit(run_job,s) for s in TEST]):
            rows.append(future.result());write(R/'progress.json',dict(done=len(rows),total=20,
               passed=sum(r['audit']['passed'] for r in rows),elapsed_seconds=time.time()-began))
    write(R/'completed.json',dict(runs=sorted(rows,key=lambda r:r['parameters']['seed'])));freeze()

if __name__=='__main__':main()



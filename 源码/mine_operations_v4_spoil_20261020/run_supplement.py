"""Frozen paired tests for the new spoil-only case and missing V3 Basic stress cases."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import argparse,hashlib,itertools,json,os,sys,time

W=Path(__file__).resolve().parent
POLICIES=['basic','fixed_0p050','ss_ambc','d3qn_mcf']
BASE={'truck_count':100,'shovel_count':10,'station_count':5,'battery_packs_per_station':5,'shift_min':1260,'energy_factor':1.,'executed_energy_factor':1.,'charge_reference_soc_pct':0.,'charge_reference_minutes':75.,'vehicle_mix_dn145':1.}
ENGINE=None

def plans(stage):
    jobs=[]
    def add(group,policies,seeds,**kwargs):
        for p,s in itertools.product(policies,seeds):jobs.append({'group':group,'policy':p,'seed':s,'parameters':{**BASE,**kwargs}})
    if stage=='old_basic':
        for factor in [.9,1.1]:add(f'energy_{factor}',['basic'],range(20271441,20271461),energy_factor=factor)
        for n in [40,60,80,100,120,140,160,180,200,220,260,300]:add(f'fleet_{n}',['basic'],range(20281001,20281006),truck_count=n)
    elif stage=='new_benchmark':
        for factor in [1.,.9,1.1]:add(f'energy_{factor}',POLICIES,range(20271441,20271461),energy_factor=factor)
    elif stage=='new_fleet':
        for n in [60,100,140,180,220,300]:add(f'fleet_{n}',POLICIES,range(20281001,20281006),truck_count=n)
    elif stage=='new_resources':
        for n,s,w,b in [(100,8,4,3),(160,10,5,10)]:add(f'T{n}_S{s}_W{w}_B{b}',POLICIES,range(20271441,20271461),truck_count=n,shovel_count=s,station_count=w,battery_packs_per_station=b)
    else:raise ValueError(stage)
    return jobs

def init_worker(root):
    global ENGINE
    # Never mix V3/V4 Python module identities in a worker.
    sys.path.insert(0,root)
    from operations_engine import OperatingEngine
    ENGINE=OperatingEngine()

def worker(stage,job):
    from operations_engine import hash_payload
    from replay_io import compact,expand,save
    from src.independent_audit import audit_serialized_log
    key=hash_payload({'model_sha256':ENGINE.table_hash,**job})
    directory=W/'results'/stage;out=directory/'runs'/f'{key}.json';replay=directory/'replays'/f'{key}.json.gz'
    if out.exists() and replay.exists():
        r=json.loads(out.read_text(encoding='utf-8'))
        if r['replay_sha256']==hashlib.sha256(replay.read_bytes()).hexdigest():return r
    r=ENGINE.run(job['policy'],seed=job['seed'],include_log=True,**job['parameters']);log=r.pop('replay_log')
    assert expand(compact(log))==log
    audit=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==r['audit']
    if stage!='old_basic':
        assert r['kpi']['coal_tons']==0 and all(x['material']=='spoil' for x in log['production_events'])
    save(replay,log)
    r.update(group=job['group'],stage=stage,replay_file=str(replay.relative_to(W)),replay_sha256=hashlib.sha256(replay.read_bytes()).hexdigest(),lossless_replay_verified=True,independent_replay_rechecked=True)
    out.write_text(json.dumps(r,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    return r

def main():
    p=argparse.ArgumentParser();p.add_argument('--stage',required=True,choices=['old_basic','new_benchmark','new_fleet','new_resources']);p.add_argument('--workers',type=int,default=6);p.add_argument('--limit',type=int);a=p.parse_args()
    root=str(W.parent/'mine_operations_v3_20261020') if a.stage=='old_basic' else str(W)
    for name in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[name]='1'
    init_worker(root);jobs=plans(a.stage)
    if a.limit:jobs=jobs[:a.limit]
    for folder in ['runs','replays']:(W/'results'/a.stage/folder).mkdir(parents=True,exist_ok=True)
    design={'schema':'spoil-only-supplement.v1','stage':a.stage,'model_sha256':ENGINE.table_hash,'jobs':jobs,'new_training':False,'new_calibration':False,'physical_and_margin_audits_separate':True,'prior_scenario_preserved':True,'fleet_seed_count':5,'benchmark_and_resource_seed_count':20}
    digest=hashlib.sha256(json.dumps(design,sort_keys=True).encode()).hexdigest();directory=W/'results'/a.stage
    (directory/'manifest.json').write_text(json.dumps(design,ensure_ascii=False,indent=2),encoding='utf-8')
    rows=[];start=time.time()
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init_worker,initargs=(root,)) as pool:
        for future in as_completed([pool.submit(worker,a.stage,j) for j in jobs]):
            rows.append(future.result());progress={'stage':a.stage,'done':len(rows),'total':len(jobs),'complete_execution_passed':sum(r['physical_audit']['passed'] for r in rows),'elapsed_seconds':round(time.time()-start,1)}
            (directory/'progress.json').write_text(json.dumps(progress),encoding='utf-8')
            if len(rows)%10==0 or len(rows)==len(jobs):print(json.dumps(progress),flush=True)
    rows.sort(key=lambda r:(r['group'],r['parameters']['policy'],r['parameters']['seed']))
    (directory/'completed.json').write_text(json.dumps({'design':design,'design_sha256':digest,'runs':rows,'elapsed_seconds':time.time()-start},ensure_ascii=False,separators=(',',':')),encoding='utf-8')

if __name__=='__main__':main()

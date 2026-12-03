"""Repeat the existing 820-case list on the expanded map, resumably and with replay archives."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import argparse,gzip,hashlib,json,os,sys,time
import numpy as np
from scipy.stats import t as student_t
from operations_engine import OperatingEngine,hash_payload
W=Path(__file__).resolve().parent;ENGINES={}

def configurations():
    base={'truck_count':100,'shovel_count':10,'station_count':5,'battery_packs_per_station':5};out={'base':base}
    for key,values in [('truck_count',[40,60,80,100,120]),('shovel_count',[6,8,10]),('station_count',[3,4,5]),('battery_packs_per_station',[3,5,7])]:
        for value in values:
            p={**base,key:value}
            if p!=base:out[f'{key}_{value}']=p
    assert len(out)==11;return out
def ci(a):
    a=np.array(a,dtype=float)
    if not len(a):return {'mean':None,'ci95':[None,None],'n':0}
    m=float(np.mean(a));h=float(student_t.ppf(.975,len(a)-1)*np.std(a,ddof=1)/math.sqrt(len(a))) if len(a)>1 else 0
    return {'mean':m,'ci95':[m-h,m+h],'n':len(a)}
import math
METRICS=['total_tons','coal_tons','spoil_tons','completed_trips','completed_coal_trips','completed_spoil_trips','swap_count','truck_queue_min','load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','batch_count','equivalent_energy_kwh_assumed','equivalent_kwh_per_t','empty_distance_ratio','minimum_soc_pct','unreturned_trucks','hard_constraint_violations','post_assignment_repairs']
def summarize(rows):
    out={}
    for name in sorted(set(r['scenario_id'] for r in rows)):
        out[name]={}
        for policy in ['basic','fixed_0p050','ss_ambc']:
            rr=[r for r in rows if r['scenario_id']==name and r['parameters']['policy']==policy]
            if rr:out[name][policy]={'runs':len(rr),'audit_passed_count':sum(r['audit']['passed'] for r in rr),'audit_violations':sum(r['audit']['violation_count'] for r in rr),'metrics':{k:ci([r['kpi'].get(k,0) for r in rr]) for k in METRICS}}
        a={r['parameters']['seed']:r for r in rows if r['scenario_id']==name and r['parameters']['policy']=='ss_ambc'};b={r['parameters']['seed']:r for r in rows if r['scenario_id']==name and r['parameters']['policy']=='fixed_0p050'};seeds=sorted(a.keys()&b.keys())
        if seeds:out[name]['paired_ss_ambc_minus_fixed']={k:ci([a[s]['kpi'].get(k,0)-b[s]['kpi'].get(k,0) for s in seeds]) for k in METRICS}
    return out
def worker(job):
    name,policy,seed,p,variant=job
    if variant not in ENGINES:ENGINES[variant]=OperatingEngine(W/f'model/query_{variant}.json')
    engine=ENGINES[variant]
    signature={'scenario_id':name,'policy':policy,'seed':seed,'params':p,'model_sha256':engine.table_hash,'engine_sha256':hashlib.sha256((W/'operations_engine.py').read_bytes()).hexdigest()}
    key=hash_payload(signature);target=W/'results/runs'/f'{key}.json';replay=W/'results/replays'/f'{key}.json.gz'
    if target.exists() and replay.exists():
        r=json.loads(target.read_text(encoding='utf-8'))
        if r.get('replay_sha256')==hashlib.sha256(replay.read_bytes()).hexdigest():return r
    r=engine.run(policy,seed=seed,include_log=True,**p);log=r.pop('replay_log')
    with gzip.open(replay,'wt',encoding='utf-8') as f:json.dump(log,f,ensure_ascii=False,separators=(',',':'))
    r.update(scenario_id=name,signature=signature,replay_file=str(replay.relative_to(W)),replay_sha256=hashlib.sha256(replay.read_bytes()).hexdigest())
    target.write_text(json.dumps(r,ensure_ascii=False,separators=(',',':')),encoding='utf-8');return r
def main():
    p=argparse.ArgumentParser();p.add_argument('--workers',type=int,default=6);p.add_argument('--smoke',action='store_true');a=p.parse_args()
    for d in ['runs','replays']:(W/'results'/d).mkdir(parents=True,exist_ok=True)
    configs=configurations();seeds=list(range(20271441,20271461));jobs=[]
    if a.smoke:configs={'base':{**configs['base'],'truck_count':20,'shift_min':360}};seeds=seeds[:3]
    for name,params in configs.items():
        for policy in ['basic','fixed_0p050','ss_ambc']:
            for seed in seeds:jobs.append((name,policy,seed,params,'joint_shrinkage_100'))
    if not a.smoke:
        for variant in ['legacy_type_mean','condition_pooled']:
            for policy in ['fixed_0p050','ss_ambc']:
                for seed in seeds:jobs.append(('energy_input_'+variant,policy,seed,configs['base'],variant))
        for factor in [.9,1.1]:
            for policy in ['fixed_0p050','ss_ambc']:
                for seed in seeds:jobs.append((f'planned_energy_factor_{factor}',policy,seed,{**configs['base'],'energy_factor':factor,'executed_energy_factor':1.},'joint_shrinkage_100'))
    assert len(jobs)==(9 if a.smoke else 820)
    write=lambda f,v:(W/'results'/f).write_text(json.dumps(v,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    write('experiment_manifest.json',{'scope':'existing_case_list_only','jobs':jobs,'new_calibration_experiments':0,'frozen_policies':True})
    rows=[];began=time.time()
    for name in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[name]='1'
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        futures={pool.submit(worker,j):j for j in jobs}
        for f in as_completed(futures):
            rows.append(f.result())
            if len(rows)%10==0 or len(rows)==len(jobs):
                status={'completed':len(rows),'total':len(jobs),'elapsed_seconds':round(time.time()-began,1),'audit_passed':sum(r['audit']['passed'] for r in rows)};write('operating_progress.json',status);print(json.dumps(status),flush=True)
    rows.sort(key=lambda r:(r['scenario_id'],r['parameters']['policy'],r['parameters']['seed']))
    d={'schema':'expanded-mine-operating-experiments.v2','run_count':len(rows),'formal_resource_run_count':0 if a.smoke else 660,'seeds':seeds,'configuration_grid':configurations(),'summaries':summarize(rows),'runs':rows,'elapsed_seconds':time.time()-began,'audit_all_passed':all(r['audit']['passed'] for r in rows),'new_calibration_experiments':0,'frozen_policy_transfer':True}
    write('operating_smoke.json' if a.smoke else 'operating_experiments.json',d)
    print(json.dumps({'completed':len(rows),'audit_passed':sum(r['audit']['passed'] for r in rows),'seconds':time.time()-began}),flush=True)
if __name__=='__main__':main()

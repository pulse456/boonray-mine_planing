"""Staged, resumable new-version operating experiments; no retraining."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import argparse,hashlib,json,os,time,itertools
import numpy as np
from scipy.stats import t
from operations_engine import OperatingEngine,hash_payload
from replay_io import compact,expand,save,load
from src.independent_audit import audit_serialized_log
W=Path(__file__).resolve().parent;ENGINE=None
BASE={'truck_count':100,'shovel_count':10,'station_count':5,'battery_packs_per_station':5,'shift_min':1260,'energy_factor':1.,'executed_energy_factor':1.,'vehicle_mix_dn145':1.}
METRICS=['total_tons','coal_tons','spoil_tons','completed_trips','swap_count','swap_arrival_count','swap_arrival_soc_mean_pct','swap_arrival_soc_min_pct','swap_arrival_soc_p05_pct','swap_arrival_soc_p01_pct','swap_arrival_below19_fraction','nonpositive_swap_arrivals','minimum_soc_pct','unreturned_trucks','hard_constraint_violations','batch_count','load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','equivalent_energy_kwh_assumed','equivalent_kwh_per_t','empty_distance_ratio','charging_minutes_mean','charging_slot_utilization_pct','post_assignment_repairs','avg_shovel_utilization_pct']

def ci(values):
    x=np.asarray([v for v in values if v is not None],dtype=float)
    if not len(x):return {'mean':None,'ci95':[None,None],'n':0}
    m=float(x.mean());h=float(t.ppf(.975,len(x)-1)*x.std(ddof=1)/np.sqrt(len(x))) if len(x)>1 else 0
    return {'mean':m,'ci95':[m-h,m+h],'n':len(x)}

def configuration_id(p):return 'T{truck_count}_S{shovel_count}_W{station_count}_B{battery_packs_per_station}'.format(**p)

def jobs_for(stage,reference_soc,reference_minutes):
    charge={'charge_reference_soc_pct':reference_soc,'charge_reference_minutes':reference_minutes}
    jobs=[]
    if stage=='benchmark':
        for factor,policies in [(1.,['basic','fixed_0p050','ss_ambc','d3qn_mcf']),(.9,['fixed_0p050','ss_ambc','d3qn_mcf']),(1.1,['fixed_0p050','ss_ambc','d3qn_mcf'])]:
            for policy,seed in itertools.product(policies,range(20271441,20271461)):
                p={**BASE,**charge,'energy_factor':factor};jobs.append({'group':f'energy_{factor}','policy':policy,'seed':seed,'parameters':p})
    elif stage in ['fleet','grid']:
        configs=[{**BASE,'truck_count':n} for n in [40,60,80,100,120,140,160,180,200,220,260,300]] if stage=='fleet' else [{**BASE,'truck_count':n,'shovel_count':s,'station_count':w,'battery_packs_per_station':b} for n,s,w,b in itertools.product([60,100,160,220],[6,8,10],[3,4,5],[3,5,10])]
        for p,policy,seed in itertools.product(configs,['fixed_0p050','ss_ambc'],range(20281001,20281006)):
            jobs.append({'group':configuration_id(p),'policy':policy,'seed':seed,'parameters':{**p,**charge}})
    elif stage in ['confirmation','crosscheck']:
        selection=json.loads((W/'results/selected_configurations.json').read_text(encoding='utf-8'))
        assert selection['charge_reference_soc_pct']==reference_soc and selection['charge_reference_minutes']==reference_minutes
        configs=selection['configurations'] if stage=='confirmation' else selection['configurations'][:3]
        policies=['fixed_0p050','ss_ambc'] if stage=='confirmation' else ['basic','d3qn_mcf']
        for p,policy,seed in itertools.product(configs,policies,range(20281101,20281121)):
            jobs.append({'group':configuration_id(p),'policy':policy,'seed':seed,'parameters':{**BASE,**p,**charge}})
    else:raise ValueError(stage)
    return jobs

def worker(job):
    global ENGINE
    if ENGINE is None:ENGINE=OperatingEngine()
    key=hash_payload({'policy':job['policy'],'seed':job['seed'],'parameters':job['parameters'],'model_sha256':ENGINE.table_hash})
    path=W/'results/runs'/f'{key}.json';replay=W/'results/replays'/f'{key}.json.gz'
    if path.exists() and replay.exists():
        r=json.loads(path.read_text(encoding='utf-8'))
        if r['replay_sha256']==hashlib.sha256(replay.read_bytes()).hexdigest():return {**r,'group':job['group']}
    r=ENGINE.run(job['policy'],seed=job['seed'],include_log=True,**job['parameters']);log=r.pop('replay_log')
    restored=expand(compact(log));assert restored==log
    audit=audit_serialized_log(restored,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==r['audit']
    save(replay,log)
    r.update(group=job['group'],replay_file=str(replay.relative_to(W)),replay_sha256=hashlib.sha256(replay.read_bytes()).hexdigest(),lossless_replay_verified=True,independent_replay_rechecked=True)
    path.write_text(json.dumps(r,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    return r

def summarize(rows):
    out={}
    for group in sorted({r['group'] for r in rows}):
        out[group]={}
        for policy in sorted({r['parameters']['policy'] for r in rows if r['group']==group}):
            rr=[r for r in rows if r['group']==group and r['parameters']['policy']==policy]
            out[group][policy]={'n':len(rr),'operating_margin_audit_passed':sum(r['audit']['passed'] for r in rr),'physical_complete_audit_passed':sum(r['physical_audit']['passed'] for r in rr),'metrics':{k:ci([r['kpi'].get(k) for r in rr]) for k in METRICS}}
    return out

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--stage',choices=['benchmark','fleet','grid','confirmation','crosscheck'],required=True);parser.add_argument('--reference-soc',type=float,required=True);parser.add_argument('--reference-minutes',type=float,required=True);parser.add_argument('--workers',type=int,default=6);parser.add_argument('--limit',type=int)
    a=parser.parse_args();jobs=jobs_for(a.stage,a.reference_soc,a.reference_minutes)
    if a.limit:jobs=jobs[:a.limit]
    for name in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[name]='1'
    e=OperatingEngine();design={'version':'operations-v3-20261020','stage':a.stage,'model_sha256':e.table_hash,'jobs':jobs,'new_energy_calibration':False,'new_policy_training':False,'operating_thresholds_preserved_except_explicit_return_reserve_separation':True,'road_capacity_model_enabled':False,'charge_reference_is_scenario_not_measured':True}
    digest=hash_payload(design);manifest=W/f'results/{a.stage}_manifest_{digest[:12]}.json';manifest.write_text(json.dumps(design,ensure_ascii=False,indent=2),encoding='utf-8')
    rows=[];began=time.time()
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        futures={pool.submit(worker,job):job for job in jobs}
        for f in as_completed(futures):
            rows.append(f.result())
            progress={'stage':a.stage,'design_sha256':digest,'done':len(rows),'total':len(jobs),'physical_complete_passed':sum(r['physical_audit']['passed'] for r in rows),'operating_margin_passed':sum(r['audit']['passed'] for r in rows),'elapsed_seconds':round(time.time()-began,1)}
            (W/f'results/{a.stage}_progress.json').write_text(json.dumps(progress),encoding='utf-8')
            if len(rows)%10==0 or len(rows)==len(jobs):print(json.dumps(progress),flush=True)
    rows.sort(key=lambda r:(r['group'],r['parameters']['policy'],r['parameters']['seed']))
    output={'design':design,'design_sha256':digest,'run_count':len(rows),'summaries':summarize(rows),'runs':rows,'elapsed_seconds':time.time()-began}
    target=W/f'results/{a.stage}_{digest[:12]}.json';target.write_text(json.dumps(output,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    (W/f'results/{a.stage}_latest.json').write_text(json.dumps({'path':target.name,'model_sha256':e.table_hash,'complete':True}),encoding='utf-8')
    print(json.dumps({'completed':len(rows),'result_file':str(target)}),flush=True)

if __name__=='__main__':main()

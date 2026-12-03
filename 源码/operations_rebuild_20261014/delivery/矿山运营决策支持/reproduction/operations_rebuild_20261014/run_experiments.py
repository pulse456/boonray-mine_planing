"""Resume-safe paired operating experiments using frozen policies and model hashes."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import argparse,json,time,hashlib,statistics,os
import numpy as np
from scipy.stats import t as student_t
from operations_engine import OperatingEngine,hash_payload

W=Path(__file__).resolve().parent;ENGINES={}

def configurations():
    base={'truck_count':100,'shovel_count':10,'station_count':5,'battery_packs_per_station':5}
    out={'base':base}
    for key,values in [('truck_count',[40,60,80,100,120]),('shovel_count',[6,8,10]),('station_count',[3,4,5]),('battery_packs_per_station',[3,5,7])]:
        for value in values:
            config={**base,key:value}
            if config!=base:out[f'{key}_{value}']=config
    assert len(out)==11
    return out

def worker(job):
    name,policy,seed,params,table=job
    path=Path(table)
    if table not in ENGINES:ENGINES[table]=OperatingEngine(path)
    engine=ENGINES[table]
    out=W/'results/runs';out.mkdir(exist_ok=True)
    signature={'scenario_id':name,'policy':policy,'seed':seed,'params':params,'model_sha256':engine.table_hash,
               'engine_sha256':hashlib.sha256((W/'operations_engine.py').read_bytes()).hexdigest()}
    target=out/(hash_payload(signature)+'.json')
    if target.exists():return json.loads(target.read_text(encoding='utf8'))
    result=engine.run(policy,seed=seed,**params);result['scenario_id']=name;result['signature']=signature
    target.write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')
    return result

def ci(values):
    a=np.array(values,dtype=float);n=len(a);m=float(a.mean());h=float(student_t.ppf(.975,n-1)*a.std(ddof=1)/np.sqrt(n)) if n>1 else 0
    return {'mean':m,'ci95':[m-h,m+h],'n':n}

def summarize(rows):
    groups={}
    metrics=['total_tons','completed_trips','swap_count','truck_queue_min','load_queue_min','swap_queue_min','dispatch_hold_min',
             'batch_count','equivalent_energy_kwh_assumed','equivalent_kwh_per_t','empty_distance_ratio','minimum_soc_pct',
             'unreturned_trucks','hard_constraint_violations']
    for name in sorted(set(r['scenario_id'] for r in rows)):
        groups[name]={}
        for policy in ['basic','fixed_0p050','ss_ambc']:
            subset=[r for r in rows if r['scenario_id']==name and r['parameters']['policy']==policy]
            if not subset:continue
            groups[name][policy]={'runs':len(subset),'audit_passed_count':sum(r['audit']['passed'] for r in subset),
                                 'audit_violations':sum(r['audit']['violation_count'] for r in subset),
                                 'metrics':{k:ci([r['kpi'].get(k,0) for r in subset if r['kpi'].get(k,0) is not None]) for k in metrics}}
        if 'ss_ambc' in groups[name] and 'fixed_0p050' in groups[name]:
            a={r['parameters']['seed']:r for r in rows if r['scenario_id']==name and r['parameters']['policy']=='ss_ambc'}
            b={r['parameters']['seed']:r for r in rows if r['scenario_id']==name and r['parameters']['policy']=='fixed_0p050'}
            seeds=sorted(a.keys()&b.keys())
            groups[name]['paired_ss_ambc_minus_fixed']={k:ci([a[s]['kpi'].get(k,0)-b[s]['kpi'].get(k,0) for s in seeds]) for k in metrics if all(a[s]['kpi'].get(k) is not None and b[s]['kpi'].get(k) is not None for s in seeds)}
    return groups

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--smoke',action='store_true');parser.add_argument('--workers',type=int,default=3);parser.add_argument('--extras',action='store_true');args=parser.parse_args()
    table=W/'results/query_table_30.json';seeds=list(range(20271441,20271461));jobs=[]
    configs={'base':configurations()['base']} if args.smoke else configurations()
    if args.smoke:seeds=seeds[:3]
    for name,params in configs.items():
        for policy in ['basic','fixed_0p050','ss_ambc']:
            for seed in seeds:jobs.append((name,policy,seed,params,str(table)))
    if args.extras and not args.smoke:
        model=json.loads((W/'results/model_30.json').read_text(encoding='utf8'))
        for model_name in ['legacy_type_mean','condition_pooled']:
            alt=W/f'results/query_{model_name}.json'
            data=json.loads(table.read_text(encoding='utf8'))
            cells=[tuple(c) for c in model['cells']];coef=model['all_model_coefficients'][model_name]
            for row in data['rows']:
                g=row['grade_pct'];gc='unknown' if g is None else 'down' if g< -2 else 'up' if g>2 else 'flat'
                rate=max(0,coef[cells.index((row['payload_state'],gc,row['direction']))])*(.92 if row['truck_type']=='dn105' else 1)
                row['soc_drop_pct_per_km']=rate;row['soc_delta_pct']=rate*row['distance_m']/1000
                row['energy_kwh_per_km']=rate*row['capacity_kwh_assumed']/100
            data['metadata']['selected']=model_name;alt.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
            for policy in ['fixed_0p050','ss_ambc']:
                for seed in seeds:jobs.append((f'energy_input_{model_name}',policy,seed,configurations()['base'],str(alt)))
        for factor in [.9,1.1]:
            params={**configurations()['base'],'energy_factor':factor,'executed_energy_factor':1.}
            for policy in ['fixed_0p050','ss_ambc']:
                for seed in seeds:jobs.append((f'planned_energy_factor_{factor}',policy,seed,params,str(table)))
    rows=[];began=time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        pending={executor.submit(worker,job):job for job in jobs}
        for future in as_completed(pending):
            rows.append(future.result())
            if len(rows)%10==0 or len(rows)==len(jobs):
                status={'completed':len(rows),'total':len(jobs),'elapsed_seconds':round(time.time()-began,1),'audit_passed':sum(r['audit']['passed'] for r in rows)}
                (W/'results/operating_progress.json').write_text(json.dumps(status,ensure_ascii=False),encoding='utf8');print(json.dumps(status),flush=True)
    rows.sort(key=lambda r:(r['scenario_id'],r['parameters']['policy'],r['parameters']['seed']))
    result={'schema':'operating-experiments.v1','smoke':args.smoke,'formal_resource_run_count':0 if args.smoke else 660,
            'run_count':len(rows),'seeds':seeds,'configuration_grid':configurations(),'summaries':summarize(rows),'runs':rows,
            'audit_all_passed':all(r['audit']['passed'] for r in rows),'elapsed_seconds':time.time()-began,
            'no_ideal_real_consumption_precheck':True,'fee_results_are_parameterized':True}
    name='operating_smoke.json' if args.smoke else 'operating_experiments.json'
    (W/'results'/name).write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')
    print(json.dumps({'saved':name,'runs':len(rows),'audit_all_passed':result['audit_all_passed']},ensure_ascii=False),flush=True)

if __name__=='__main__':main()

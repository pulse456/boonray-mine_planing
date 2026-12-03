"""Predeclared staged screening followed by independent five-policy confirmation."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
from collections import defaultdict
import argparse,json,hashlib,os,time,statistics,math
W=Path(__file__).resolve().parent;ENGINE=None
POLICIES=['basic','fixed_0p050','ss_ambc','d3qn_mcf','rh_alns']
BASE={'station_count':5,'battery_packs_per_station':5,'shift_min':1260,'energy_factor':1.,'executed_energy_factor':1.,'charge_reference_soc_pct':0.,'charge_reference_minutes':75.,'vehicle_mix_dn145':1.}
def read(p):return json.loads(p.read_text(encoding='utf8'))
def init():
    global ENGINE
    from operations_engine import OperatingEngine
    ENGINE=OperatingEngine()
def worker(job):
    from operations_engine import hash_payload
    from replay_io import compact,expand,save
    from src.independent_audit import audit_serialized_log
    key=hash_payload({'model':ENGINE.table_hash,**job});out=W/'results/runs'/f'{key}.json';replay=W/'results/replays'/f'{key}.json.gz'
    if out.exists() and replay.exists():
        r=read(out)
        if hashlib.sha256(replay.read_bytes()).hexdigest()==r['replay_sha256']:return r
    r=ENGINE.run(job['policy'],seed=job['seed'],include_log=True,**job['parameters']);log=r.pop('replay_log')
    assert expand(compact(log))==log
    assert audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)==r['audit']
    h=log['shift_min'];clip=lambda x:max(0,min(h,x['end'])-max(0,x['start']))
    bays=defaultdict(float);charge=defaultdict(float);load=defaultdict(float)
    for x in log['trace_segments']:
        if x['state']=='swapping':bays[x['target_id']]+=clip(x)
        if x['state']=='loading':load[x['target_id']]+=clip(x)
    for x in log['charging_events']:charge[x['station_id']]+=max(0,min(h,x['ready_at'])-x['charge_start'])
    previous_end={};pack_wait=0.;bay_wait=0.
    for x in log['charging_events']:
        arrival=x['arrival_time'];sid=x['station_id'];previous=previous_end.get(sid,0.)
        bay_wait+=max(0,previous-arrival);pack_wait+=max(0,x['previous_ready_at']-max(arrival,previous));previous_end[sid]=x['service_end']
    k=r['kpi'];k.update(peak_station_utilization_pct=100*max(bays.values(),default=0)/h,peak_charging_utilization_pct=100*max(charge.values(),default=0)/(h*job['parameters']['battery_packs_per_station']),peak_shovel_utilization_pct=100*max(load.values(),default=0)/h,pack_wait_min=pack_wait,bay_wait_min=bay_wait)
    active=read(W/'model/shovel_plans.json')['active_ids'][str(job['parameters']['shovel_count'])]
    k['shovel_utilization_pct_by_id']={sid:100*load.get(sid,0)/h for sid in active}
    k['shovels_below40_count']=sum(x<40 for x in k['shovel_utilization_pct_by_id'].values())
    save(replay,log);r.update(replay_file=str(replay.relative_to(W)),replay_sha256=hashlib.sha256(replay.read_bytes()).hexdigest(),lossless_replay_verified=True,independent_replay_rechecked=True)
    out.write_text(json.dumps(r,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    return r
def run_jobs(jobs,label,workers):
    target=W/'results'/label;target.mkdir(exist_ok=True)
    manifest={'model_sha256':ENGINE.table_hash,'input_design_sha256':hashlib.sha256((W/'inputs/design.json').read_bytes()).hexdigest(),'label':label,'jobs':jobs}
    if (target/'manifest.json').exists():assert read(target/'manifest.json')==manifest
    else:(target/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
    start=time.time();rows=[]
    with ProcessPoolExecutor(max_workers=workers,initializer=init) as pool:
        for fut in as_completed([pool.submit(worker,j) for j in jobs]):
            rows.append(fut.result());p={'label':label,'done':len(rows),'total':len(jobs),'complete_passed':sum(r['physical_audit']['passed'] for r in rows),'elapsed_seconds':round(time.time()-start,1)}
            (target/'progress.json').write_text(json.dumps(p),encoding='utf8')
            if len(rows)%5==0 or len(rows)==len(jobs):print(json.dumps(p),flush=True)
    rows.sort(key=lambda r:(rid(r['parameters']),r['parameters']['policy'],r['parameters']['seed']))
    (target/'completed.json').write_text(json.dumps({'design':manifest,'runs':rows,'elapsed_seconds':time.time()-start},ensure_ascii=False,separators=(',',':')),encoding='utf8')
    return rows
def rid(p):return tuple(p[k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station'])
def params(n,s,w=5,b=5):return {**BASE,'truck_count':n,'shovel_count':s,'station_count':w,'battery_packs_per_station':b}
def jobs(configs,policies,seeds):return [{'policy':p,'seed':seed,'parameters':c} for c in configs for p in policies for seed in seeds]
def metrics(rows):
    return {'n':len(rows),'u':statistics.mean(r['kpi']['avg_shovel_utilization_pct'] for r in rows),'q':statistics.mean(r['kpi']['total_tons'] for r in rows),'pass':sum(r['physical_audit']['passed'] for r in rows),'bay':statistics.mean(r['kpi']['peak_station_utilization_pct'] for r in rows),'charging':statistics.mean(r['kpi']['peak_charging_utilization_pct'] for r in rows),'wait_per_swap':statistics.mean(r['kpi']['swap_queue_min']/max(1,r['kpi']['swap_count']) for r in rows),'pack_wait_per_swap':statistics.mean(r['kpi']['pack_wait_min']/max(1,r['kpi']['swap_count']) for r in rows),'bay_wait_per_swap':statistics.mean(r['kpi']['bay_wait_min']/max(1,r['kpi']['swap_count']) for r in rows),'cost_per_t':statistics.mean(cost(r)/r['kpi']['total_tons'] for r in rows)}
def cost(r,prices=None):
    a=prices or {'energy':1,'vehicle_hour':10,'shovel_hour':100,'station_hour':20,'turnover_slot_hour':2,'swap_event':20};p=r['parameters'];k=r['kpi'];h=p['shift_min']/60
    return a['energy']*k['equivalent_energy_kwh_assumed']+h*(a['vehicle_hour']*p['truck_count']+a['shovel_hour']*p['shovel_count']+a['station_hour']*p['station_count']+a['turnover_slot_hour']*p['station_count']*p['battery_packs_per_station'])+a['swap_event']*k['swap_count']
def screen(workers):
    design=read(W/'inputs/design.json');seeds=design['screen_seeds'];configs=[params(n,int(s)) for s,ns in design['base_candidates'].items() for n in ns]
    rows=run_jobs(jobs(configs,['fixed_0p050'],seeds),'screen_initial',workers);reasons=[]
    def grouped():
        out=defaultdict(list)
        for r in rows:out[rid(r['parameters'])].append(r)
        return out
    # One resource bottleneck ladder: inventory first, additional bays only if
    # bay saturation is observed; never infer a bottleneck from return failures.
    extra=[]
    for key,rr in grouped().items():
        m=metrics(rr);n,s,w,b=key
        if m['charging']>=85 or (m['pack_wait_per_swap']>=2 and m['pack_wait_per_swap']>=.25*m['wait_per_swap']):
            extra.append(params(n,s,w,8));reasons.append({'from':key,'to':rid(extra[-1]),'reason':'charging utilization or swap waiting threshold','observed':m})
        elif m['bay']>=85 or (m['bay_wait_per_swap']>=5 and m['pack_wait_per_swap']<.25*m['wait_per_swap']):
            extra.append(params(n,s,6,b));reasons.append({'from':key,'to':rid(extra[-1]),'reason':'swap bay saturation','observed':m})
    if extra:rows+=run_jobs(jobs(extra,['fixed_0p050'],seeds),'screen_replenishment',workers)
    def missing():return [s for s in [10,15,20] if not any(k[1]==s and metrics(rr)['u']>=80 and metrics(rr)['pass']==5 for k,rr in grouped().items())]
    extension=[]
    for s in missing():
        candidates=[(k,metrics(rr)) for k,rr in grouped().items() if k[1]==s];key,m=max(candidates,key=lambda kv:kv[1]['u']);n,_,w,b=key
        if (m['charging']>=85 or m['pack_wait_per_swap']>=2) and b<10:extension.append(params(n,s,w,10))
        elif m['bay']>=85 and w<8:extension.append(params(n,s,8,b))
        else:extension.append(params(min(300,n+20),s,w,b))
        reasons.append({'from':key,'to':rid(extension[-1]),'reason':'80-percent target not reached with five complete runs','observed':m})
    if extension:rows+=run_jobs(jobs(extension,['fixed_0p050'],seeds),'screen_extension',workers)
    # A final narrow fleet bracket if a high target still lacks support.
    final=[]
    for s in missing():
        key,m=max([(k,metrics(rr)) for k,rr in grouped().items() if k[1]==s],key=lambda kv:kv[1]['u']);n,_,w,b=key
        if n<300:final.append(params(min(300,n+30),s,w,b))
    if final:rows+=run_jobs(jobs(final,['fixed_0p050'],seeds),'screen_final_bracket',workers)
    freeze_selection(rows,reasons)
def freeze_selection(rows,reasons):
    assert not (W/'results/confirmation/manifest.json').exists(), 'Confirmation already frozen; never overwrite selection'
    design=read(W/'inputs/design.json');groups=defaultdict(list)
    for r in rows:groups[rid(r['parameters'])].append(r)
    groups={key:list({r['parameters']['seed']:r for r in rr}.values()) for key,rr in groups.items()}
    selection=[];unmet=[]
    for s in [10,15,20]:
        for target in [70,80]:
            eligible=[(metrics(rr)['cost_per_t'],k,metrics(rr)) for k,rr in groups.items() if k[1]==s and metrics(rr)['u']>=target and metrics(rr)['pass']==5]
            if eligible:
                c,key,m=min(eligible);selection.append({'shovels':s,'target_pct':target,'configuration':params(*key[:2],w=key[2],b=key[3]),'screen':m,'selection_objective':'lowest mean illustrative unit cost among tested complete reference-policy cases meeting target'})
            else:unmet.append({'shovels':s,'target_pct':target})
    unique={rid(x['configuration']):x['configuration'] for x in selection}
    frozen={'model_sha256':ENGINE.table_hash,'reference_policy':'fixed_0p050','selection':selection,'unmet_targets':unmet,'configurations':list(unique.values()),'screen_summary':[{ 'resource':k,**metrics(rr)} for k,rr in sorted(groups.items())],'replenishment_reasons':reasons,'screen_seed_count':5,'confirmation_seeds':design['confirmation_seeds'],'confirmation_results_not_read':True}
    (W/'results/selection.json').write_text(json.dumps(frozen,indent=2),encoding='utf8');print(json.dumps({'selected':len(unique),'unmet':unmet}),flush=True)
def extend(workers):
    # Adaptive exploration only. The independent confirmation data are forbidden.
    assert not (W/'results/confirmation/manifest.json').exists()
    design=read(W/'inputs/design.json');rules=read(W/'inputs/adaptive_screen_extension.json');rows=[]
    for p in sorted((W/'results').glob('screen_*/completed.json')):rows+=read(p)['runs']
    prior=read(W/'results/selection.json');reasons=list(prior['replenishment_reasons'])
    existing=[int(p.name.rsplit('_',1)[1]) for p in (W/'results').glob('screen_adaptive_*') if p.is_dir()]
    stage_offset=max(existing,default=0)
    for iteration in range(rules['maximum_rounds']):
        groups=defaultdict(dict)
        for r in rows:groups[rid(r['parameters'])][r['parameters']['seed']]=r
        metrics_by_key={k:metrics(list(rr.values())) for k,rr in groups.items()}
        missing=[s for s in [10,15,20] if not any(k[1]==s and m['u']>=80 and m['pass']==5 for k,m in metrics_by_key.items())]
        if not missing:break
        extra=[]
        for s in missing:
            new=None
            ranked=sorted([(k,m) for k,m in metrics_by_key.items() if k[1]==s],key=lambda kv:kv[1]['u'],reverse=True)
            for key,m in ranked:
                n,_,w,b=key
                if (m['bay_wait_per_swap']>=5 or m['bay']>=85) and w<10:candidate=params(n,s,min(10,w+2),b);reason='large bay/calendar wait: compare more parallel stations at same fleet'
                elif (m['pack_wait_per_swap']>=2 or m['charging']>=85) and b<10:candidate=params(n,s,w,10);reason='pack-ready delay: compare turnover inventory and charging channels'
                elif n<rules['maximum_trucks']:candidate=params(min(rules['maximum_trucks'],n+20),s,w,b);reason='service capacity increments did not meet target: extend fleet bracket'
                else:continue
                if rid(candidate) not in metrics_by_key:new=candidate;break
            if new is None:continue
            extra.append(new);reasons.append({'from':key,'to':rid(new),'reason':reason,'observed':m,'adaptive_round':iteration+1,'confirmation_not_read':True})
        if not extra:break
        rows+=run_jobs(jobs(extra,['fixed_0p050'],design['screen_seeds']),f'screen_adaptive_{stage_offset+iteration+1}',workers)
    freeze_selection(rows,reasons)
def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['screen','extend','confirmation']);p.add_argument('--workers',type=int,default=6);a=p.parse_args()
    for n in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[n]='1'
    for d in ['runs','replays']:(W/'results'/d).mkdir(exist_ok=True)
    init()
    assert read(W/'results/engineering.json')['model_sha256']==ENGINE.table_hash
    if a.stage in ['screen','extend']:
        assert not (W/'results/confirmation/manifest.json').exists(), 'Use a separate new study directory for new exploration'
    if a.stage=='screen':screen(a.workers)
    elif a.stage=='extend':extend(a.workers)
    else:
        selected=read(W/'results/selection.json');assert selected['model_sha256']==ENGINE.table_hash
        run_jobs(jobs(selected['configurations'],POLICIES,selected['confirmation_seeds']),'confirmation',a.workers)
if __name__=='__main__':main()

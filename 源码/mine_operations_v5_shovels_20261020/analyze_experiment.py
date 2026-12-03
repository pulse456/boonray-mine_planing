"""Run-level paired inference, replay bottleneck measurements and conditional costs."""
from pathlib import Path
from collections import Counter,defaultdict
import json,hashlib,sys
import numpy as np
from scipy.stats import t
from operations_engine import OperatingEngine
from replay_io import load
from src.independent_audit import audit_serialized_log
from provenance import source_path
W=Path(__file__).resolve().parent;OLD=W.parent/'mine_operations_v3_20261020';OUT=W/'results/analysis'
POLICIES=['basic','fixed_0p050','ss_ambc','d3qn_mcf']
NAMES={'basic':'Basic','fixed_0p050':'固定MCF','ss_ambc':'SS-AMBC','d3qn_mcf':'D3QN-MCF'}
KEYS=['total_tons','coal_tons','spoil_tons','completed_trips','swap_count','swap_arrival_soc_mean_pct','swap_arrival_soc_min_pct','swap_arrival_soc_p05_pct','unreturned_trucks','load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','equivalent_energy_kwh_assumed','equivalent_kwh_per_t','batch_count','avg_shovel_utilization_pct','truck_productive_utilization_pct','charging_slot_utilization_pct','empty_distance_ratio','post_assignment_repairs']
def read(p):return json.loads(p.read_text(encoding='utf8'))
def stats(v):
    a=np.array([x for x in v if x is not None],float);n=len(a)
    if not n:return dict(n=0,mean=None,ci95=[None,None])
    h=float(t.ppf(.975,n-1)*a.std(ddof=1)/n**.5) if n>1 else 0.
    return dict(n=n,mean=float(a.mean()),ci95=[float(a.mean()-h),float(a.mean()+h)])
def cost(r,shovel_hourly=100):
    p=r['parameters'];k=r['kpi'];h=p['shift_min']/60
    return k['equivalent_energy_kwh_assumed']+h*(10*p['truck_count']+shovel_hourly*p['shovel_count']+20*p['station_count']+2*p['station_count']*p['battery_packs_per_station'])+20*k['swap_count']
def group(rows):
    return dict(n=len(rows),complete_passed=sum(r['physical_audit']['passed'] for r in rows),margin_passed=sum(r['audit']['passed'] for r in rows),min_tons=min(r['kpi']['total_tons'] for r in rows),metrics={k:stats([r['kpi'].get(k) for r in rows]) for k in KEYS},total_cost=stats([cost(r) for r in rows]),unit_cost=stats([cost(r)/r['kpi']['total_tons'] for r in rows]),global_min_arrival=min(r['kpi']['swap_arrival_soc_min_pct'] for r in rows),nonpositive_arrivals=sum(r['kpi']['nonpositive_swap_arrivals'] for r in rows),violation_kinds=dict(Counter(v['kind'] for r in rows for v in r['physical_audit']['violations'])))
def compare(a,b):
    aa={r['parameters']['seed']:r for r in a};bb={r['parameters']['seed']:r for r in b};seeds=sorted(aa)
    assert seeds==sorted(bb) and len(seeds)==20
    return dict(n=20,metrics={k:stats([aa[s]['kpi'][k]-bb[s]['kpi'][k] for s in seeds if aa[s]['kpi'].get(k) is not None and bb[s]['kpi'].get(k) is not None]) for k in KEYS},gain_pct=stats([100*(aa[s]['kpi']['total_tons']/bb[s]['kpi']['total_tons']-1) for s in seeds]),total_cost=stats([cost(aa[s])-cost(bb[s]) for s in seeds]),unit_cost=stats([cost(aa[s])/aa[s]['kpi']['total_tons']-cost(bb[s])/bb[s]['kpi']['total_tons'] for s in seeds]))
def diagnostics(rows,e):
    details=[];sources=Counter()
    for idx,r in enumerate(rows):
        root=OLD if r['parameters']['shovel_count']==10 else W
        path=root/r['replay_file'];assert hashlib.sha256(path.read_bytes()).hexdigest()==r['replay_sha256']
        log=load(path)
        audit=audit_serialized_log(log,e.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
        assert audit==r['audit']
        horizon=log['shift_min'];span=lambda x:max(0,min(horizon,x['end'])-max(0,x['start']))
        states=defaultdict(float);loadbusy=defaultdict(float);dumpbusy=defaultdict(float);swapbusy=defaultdict(float);front=Counter();material=Counter();station_charge=defaultdict(float)
        for x in log['trace_segments']:
            duration=span(x);states[x['state']]+=duration
            if x['state']=='loading':loadbusy[x['target_id']]+=duration
            if x['state']=='dumping':dumpbusy[x['target_id']]+=duration
            if x['state']=='swapping':swapbusy[x['target_id']]+=duration
        events=[x for x in log['production_events'] if x['time']<=horizon+1e-9]
        tonkm=0.
        for x in events:
            front[x['shovel_id'].split('_P2')[0]]+=x['payload_t'];material[x['material']]+=x['payload_t']
            tonkm+=x['payload_t']*e.network.shortest_route(x['shovel_id'],x['dump_id'],x['truck_type'],'loaded').distance_m/1000
        for x in log['charging_events']:station_charge[x['station_id']]+=max(0,min(horizon,x['ready_at'])-x['charge_start'])
        initials=json.dumps(log['initial_trucks'],sort_keys=True);sources[hashlib.sha256(initials.encode()).hexdigest()]+=1
        truck_horizon=horizon*r['parameters']['truck_count']
        resource=lambda d,den:{k:100*v/den for k,v in d.items()}
        details.append({'policy':r['parameters']['policy'],'shovels':r['parameters']['shovel_count'],'seed':r['parameters']['seed'],'initial_trucks_sha256':hashlib.sha256(initials.encode()).hexdigest(),'state_minutes':dict(states),'truck_time_pct':{k:100*v/truck_horizon for k,v in states.items()},'front_tons':dict(front),'completed_tonne_km':tonkm,'mean_loaded_km':tonkm/sum(material.values()),'coal_share_pct':100*material['coal']/sum(material.values()),'loader_util_pct':resource(loadbusy,horizon),'dump_util_pct':resource(dumpbusy,horizon),'station_util_pct':resource(swapbusy,horizon),'station_charge_util_pct':resource(station_charge,horizon*r['parameters']['battery_packs_per_station']),'peak_loader_util_pct':max(resource(loadbusy,horizon).values(),default=0),'peak_dump_util_pct':max(resource(dumpbusy,horizon).values(),default=0),'peak_station_util_pct':max(resource(swapbusy,horizon).values(),default=0),'peak_charge_util_pct':max(resource(station_charge,horizon*r['parameters']['battery_packs_per_station']).values(),default=0),'physical_violations':r['physical_audit']['violations'],'hard_reasons':dict(Counter(x.get('reason') for x in log['hard_constraint_events']))})
        if (idx+1)%20==0:print(f'Replay diagnostics {idx+1}/{len(rows)}',flush=True)
    assert len(sources)==1 and sum(sources.values())==240, sources
    return details
def main():
    OUT.mkdir(exist_ok=True)
    completed=read(W/'results/completed.json');new=completed['runs'];assert len(new)==160
    old=[r for r in read(OLD/'results/benchmark_5eaa8f7bc05c.json')['runs'] if r['parameters']['energy_factor']==1.]
    assert len(old)==80
    rows=old+new;e=OperatingEngine();assert completed['design']['model_sha256']==e.table_hash
    for r in rows:assert r['parameters']['seed'] in range(20271441,20271461)
    groups={str(n):{p:group([r for r in rows if r['parameters']['shovel_count']==n and r['parameters']['policy']==p]) for p in POLICIES} for n in [10,15,20]}
    select=lambda n,p:sorted([r for r in rows if r['parameters']['shovel_count']==n and r['parameters']['policy']==p],key=lambda r:r['parameters']['seed'])
    pairs={str(n):{p:compare(select(n,p),select(n,'basic')) for p in POLICIES[1:]} for n in [10,15,20]}
    increments={};interaction={}
    for lo,hi in [(10,15),(15,20),(10,20)]:
        key=f'{lo}_to_{hi}';increments[key]={};interaction[key]={}
        for p in POLICIES:
            a=select(hi,p);b=select(lo,p);d=compare(a,b)
            dq=d['metrics']['total_tons']['mean'];dc=d['total_cost']['mean'];d.update(incremental_cost_per_incremental_ton=dc/dq if dq>0 else None,incremental_tons_per_extra_shovel=dq/(hi-lo),unitcost_lower_seed_count=sum(cost(x)/x['kpi']['total_tons']<cost(y)/y['kpi']['total_tons'] for x,y in zip(a,b)))
            ca=np.mean([cost(r,0) for r in a]);cb=np.mean([cost(r,0) for r in b]);qa=groups[str(hi)][p]['metrics']['total_tons']['mean'];qb=groups[str(lo)][p]['metrics']['total_tons']['mean']
            numerator=cb*qa-ca*qb;denominator=21*(hi*qb-lo*qa)
            d['shovel_hourly_threshold_equal_ratio_of_mean_costs']=numerator/denominator if abs(denominator)>1e-8 else None
            d['shovel_hourly_threshold_denominator_positive']=bool(denominator>0)
            d['unitcost_sensitivity']={str(c):{'low':float(np.mean([cost(r,c)/r['kpi']['total_tons'] for r in b])),'high':float(np.mean([cost(r,c)/r['kpi']['total_tons'] for r in a]))} for c in [0,50,100,200,500]}
            increments[key][p]=d
        for p in POLICIES[1:]:
            lookup={(r['parameters']['shovel_count'],r['parameters']['policy'],r['parameters']['seed']):r for r in rows}
            interaction[key][p]=stats([(lookup[(hi,p,s)]['kpi']['total_tons']-lookup[(hi,'basic',s)]['kpi']['total_tons'])-(lookup[(lo,p,s)]['kpi']['total_tons']-lookup[(lo,'basic',s)]['kpi']['total_tons']) for s in range(20271441,20271461)])
    if '--reuse-replay-diagnostics' in sys.argv:
        previous=read(OUT/'analysis.json');assert previous['model_sha256']==e.table_hash and previous['all_replays_reaudited']
        diag=read(OUT/'replay_diagnostics.json')
        assert sorted((x['shovels'],x['policy'],x['seed']) for x in diag)==sorted((r['parameters']['shovel_count'],r['parameters']['policy'],r['parameters']['seed']) for r in rows)
    else:diag=diagnostics(rows,e)
    dg={}
    for n in [10,15,20]:
        dg[str(n)]={}
        for p in POLICIES:
            rr=[x for x in diag if x['shovels']==n and x['policy']==p]
            dg[str(n)][p]={'metrics':{k:stats([x[k] for x in rr]) for k in ['completed_tonne_km','mean_loaded_km','coal_share_pct','peak_loader_util_pct','peak_dump_util_pct','peak_station_util_pct','peak_charge_util_pct']},'mean_truck_time_pct':{k:float(np.mean([x['truck_time_pct'].get(k,0) for x in rr])) for k in sorted({k for x in rr for k in x['truck_time_pct']})},'mean_front_tons':{k:float(np.mean([x['front_tons'].get(k,0) for x in rr])) for k in sorted({k for x in rr for k in x['front_tons']})},'mean_station_util_pct':{k:float(np.mean([x['station_util_pct'].get(k,0) for x in rr])) for k in sorted({k for x in rr for k in x['station_util_pct']})},'hard_reasons':dict(Counter({k:sum(x['hard_reasons'].get(k,0) for x in rr) for k in {k for x in rr for k in x['hard_reasons']}}))}
    check={p:str(sum(select(n,p)[i]['physical_audit']['passed'] for n in [10,15,20] for i in range(20))) for p in POLICIES}
    preservation=read(W/'inputs/source_preservation.json');assert all(hashlib.sha256(source_path(p).read_bytes()).hexdigest()==h for p,h in preservation.items())
    d={'design':completed['design'],'groups':groups,'paired_vs_basic':pairs,'increments':increments,'gap_change_interactions':interaction,'diagnostics':dg,'cost_assumptions':{'energy':1,'vehicle_hour':10,'shovel_hour':100,'station_hour':20,'turnover_slot_hour':2,'swap_event':20,'maintenance':'not included','currency':'illustrative parameter units; not enterprise prices'},'new_runs':160,'reused_runs':80,'all_replays_reaudited':True,'old_source_preserved':True,'model_sha256':e.table_hash,'ci_method':'20 paired seeds Student t pointwise 95% intervals; no multiplicity adjustment; exploratory resource mechanism study','half_layout_sensitivity_not_tested':True}
    d['paired_vs_fixed']={str(n):{p:compare(select(n,p),select(n,'fixed_0p050')) for p in POLICIES[2:]} for n in [10,15,20]}
    d['cross_configuration_vs_basic10']={str(n):{p:compare(select(n,p),select(10,'basic')) for p in POLICIES} for n in [10,15,20]}
    (OUT/'analysis.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
    (OUT/'replay_diagnostics.json').write_text(json.dumps(diag,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    figures(d)
    print(json.dumps({'counts':check,'analysis':str(OUT/'analysis.json')}),flush=True)
def figures(d):
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.sans-serif':['Microsoft YaHei','SimHei','DejaVu Sans'],'font.size':11,'axes.unicode_minus':False,'savefig.bbox':'tight'})
    dest=OUT/'figures';dest.mkdir(exist_ok=True);colors=['#64748b','#27659d','#008783','#b27825'];ns=[10,15,20]
    def line(ax,key,scale=1):
        for p,c in zip(POLICIES,colors):
            ss=[d['groups'][str(n)][p]['metrics'][key] for n in ns]
            ax.errorbar(ns,[x['mean']/scale for x in ss],yerr=[[(x['mean']-x['ci95'][0])/scale for x in ss],[(x['ci95'][1]-x['mean'])/scale for x in ss]],label=NAMES[p],c=c,marker='o',capsize=3)
        ax.set_xticks(ns);ax.set_xlabel('电铲数量 / 台');ax.spines[['top','right']].set_visible(False)
    fig,ax=plt.subplots(figsize=(9,4.6));line(ax,'total_tons',10000);ax.set_ylabel('总运输量 / 万t');ax.legend(ncol=2);fig.tight_layout();fig.savefig(dest/'throughput.png',dpi=200);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(10,4.2))
    for p,c in zip(POLICIES[1:],colors[1:]):
        ss=[d['paired_vs_basic'][str(n)][p] for n in ns]
        for ax,key,label in [(axes[0],'total_tons','相对Basic运量差 / 万t'),(axes[1],None,'相对Basic平均提升 / %')]:
            v=[s['metrics'][key] if key else s['gain_pct'] for s in ss];scale=10000 if key else 1
            ax.errorbar(ns,[x['mean']/scale for x in v],yerr=[[(x['mean']-x['ci95'][0])/scale for x in v],[(x['ci95'][1]-x['mean'])/scale for x in v]],c=c,label=NAMES[p],marker='o',capsize=3);ax.set_ylabel(label);ax.set_xticks(ns);ax.set_xlabel('电铲数量 / 台');ax.axhline(0,c='gray',lw=.7);ax.spines[['top','right']].set_visible(False)
    axes[0].legend();fig.tight_layout();fig.savefig(dest/'basic_gap.png',dpi=200);plt.close(fig)
    fig,axes=plt.subplots(1,3,figsize=(11,3.7))
    for ax,key,label in zip(axes,['load_queue_min','swap_queue_min','dump_queue_min'],['装载等待 / 千truck-min','换电等待 / 千truck-min','卸载等待 / 千truck-min']):line(ax,key,1000);ax.set_ylabel(label)
    axes[0].legend(fontsize=8);fig.tight_layout();fig.savefig(dest/'queues.png',dpi=200);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(10,4))
    line(axes[0],'avg_shovel_utilization_pct');axes[0].set_ylabel('平均电铲利用率 / %')
    for p,c in zip(POLICIES,colors):axes[1].plot(ns,[d['diagnostics'][str(n)][p]['metrics']['peak_station_util_pct']['mean'] for n in ns],'-o',label=NAMES[p],c=c)
    axes[1].set_ylabel('最高单站换电工位利用率 / %');axes[1].set_xlabel('电铲数量 / 台');axes[1].set_xticks(ns);axes[0].legend(fontsize=9);fig.tight_layout();fig.savefig(dest/'utilization.png',dpi=200);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(10,4))
    line(axes[0],'swap_arrival_soc_min_pct');axes[0].set_ylabel('每次运行最低到站SOC均值 / %');axes[0].axhline(19,c='gray',ls='--')
    for p,c in zip(POLICIES,colors):axes[1].plot(ns,[d['groups'][str(n)][p]['unit_cost']['mean'] for n in ns],'-o',label=NAMES[p],c=c)
    axes[1].set_ylabel('单位运量示例费用 / 参数单位每t');axes[1].set_xlabel('电铲数量 / 台');axes[1].set_xticks(ns);axes[0].legend(fontsize=9);fig.tight_layout();fig.savefig(dest/'soc_cost.png',dpi=200);plt.close(fig)
if __name__=='__main__':main()

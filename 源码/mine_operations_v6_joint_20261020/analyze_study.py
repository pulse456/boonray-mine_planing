"""Held-out paired comparisons and target-constrained resource economics."""
from pathlib import Path
from collections import defaultdict,Counter
import json,hashlib,statistics,itertools
import numpy as np
from scipy.stats import t
from study import POLICIES,cost,rid,read
W=Path(__file__).resolve().parent;OUT=W/'results/analysis'
NAMES={'basic':'Basic','fixed_0p050':'固定MCF','ss_ambc':'SS-AMBC','d3qn_mcf':'D3QN-MCF','rh_alns':'RH-ALNS'}
KEYS=['total_tons','coal_tons','spoil_tons','completed_trips','avg_shovel_utilization_pct','peak_shovel_utilization_pct','shovels_below40_count','swap_count','swap_arrival_soc_mean_pct','swap_arrival_soc_min_pct','swap_arrival_soc_p05_pct','minimum_soc_pct','nonpositive_swap_arrivals','unreturned_trucks','load_queue_min','dump_queue_min','swap_queue_min','pack_wait_min','bay_wait_min','dispatch_hold_min','equivalent_energy_kwh_assumed','equivalent_kwh_per_t','batch_count','charging_slot_utilization_pct','peak_station_utilization_pct','peak_charging_utilization_pct','decision_time_total_ms','post_assignment_repairs']
def stats(values):
    a=np.asarray([x for x in values if x is not None],float);n=len(a)
    if not n:return dict(n=0,mean=None,ci95=[None,None])
    h=float(t.ppf(.975,n-1)*a.std(ddof=1)/n**.5) if n>1 else 0
    return dict(n=n,mean=float(a.mean()),ci95=[float(a.mean()-h),float(a.mean()+h)])
def cid(p):return f"T{p['truck_count']}_S{p['shovel_count']}_W{p['station_count']}_B{p['battery_packs_per_station']}"
def summary(rows):
    return {'n':len(rows),'parameters':rows[0]['parameters'],'complete_passed':sum(r['physical_audit']['passed'] for r in rows),'margin_passed':sum(r['audit']['passed'] for r in rows),'metrics':{k:stats([r['kpi'].get(k) for r in rows]) for k in KEYS},'cost':stats([cost(r) for r in rows]),'unit_cost':stats([cost(r)/r['kpi']['total_tons'] for r in rows]),'minimum_tons':min(r['kpi']['total_tons'] for r in rows),'minimum_coal_tons':min(r['kpi']['coal_tons'] for r in rows),'minimum_spoil_tons':min(r['kpi']['spoil_tons'] for r in rows),'arrival_global_min':min(r['kpi']['swap_arrival_soc_min_pct'] for r in rows),'violations':dict(Counter(x['kind'] for r in rows for x in r['physical_audit']['violations'])),'target_attainment':{str(target):{'seed_count':sum(r['kpi']['avg_shovel_utilization_pct']>=target for r in rows),'mean_qualified':statistics.mean(r['kpi']['avg_shovel_utilization_pct'] for r in rows)>=target,'lower_ci_qualified':stats([r['kpi']['avg_shovel_utilization_pct'] for r in rows])['ci95'][0]>=target} for target in [70,80]}}
def pair(a,b):
    aa={r['parameters']['seed']:r for r in a};bb={r['parameters']['seed']:r for r in b};assert set(aa)==set(bb) and len(aa)==20
    seeds=sorted(aa)
    return {'n':20,'metrics':{k:stats([aa[s]['kpi'][k]-bb[s]['kpi'][k] for s in seeds if aa[s]['kpi'].get(k) is not None and bb[s]['kpi'].get(k) is not None]) for k in KEYS},'unit_cost':stats([cost(aa[s])/aa[s]['kpi']['total_tons']-cost(bb[s])/bb[s]['kpi']['total_tons'] for s in seeds]),'total_cost':stats([cost(aa[s])-cost(bb[s]) for s in seeds]),'gain_pct':stats([100*(aa[s]['kpi']['total_tons']/bb[s]['kpi']['total_tons']-1) for s in seeds])}
def diagnostics(rows,engine):
    from replay_io import load
    from src.independent_audit import audit_serialized_log
    data=[]
    for i,r in enumerate(rows):
        path=W/r['replay_file'];assert hashlib.sha256(path.read_bytes()).hexdigest()==r['replay_sha256'];log=load(path)
        assert audit_serialized_log(log,engine.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)==r['audit']
        front=Counter();tonkm=0.;state=defaultdict(float);dumpbusy=defaultdict(float)
        for x in log['production_events']:
            if x['time']>log['shift_min']+1e-9:continue
            front[x['shovel_id'].split('_P2')[0]]+=x['payload_t'];tonkm+=x['payload_t']*engine.network.shortest_route(x['shovel_id'],x['dump_id'],x['truck_type'],'loaded').distance_m/1000
        for x in log['trace_segments']:
            duration=max(0,min(log['shift_min'],x['end'])-max(0,x['start']));state[x['state']]+=duration
            if x['state']=='dumping':dumpbusy[x['target_id']]+=duration
        data.append({'configuration':cid(r['parameters']),'policy':r['parameters']['policy'],'seed':r['parameters']['seed'],'completed_tonne_km':tonkm,'completed_loaded_km':tonkm/max(1,r['kpi']['total_tons']),'front_tons':dict(front),'dump_utilization_pct':{k:100*v/log['shift_min'] for k,v in dumpbusy.items()},'truck_state_pct':{k:100*v/(log['shift_min']*r['parameters']['truck_count']) for k,v in state.items()},'hard_reasons':dict(Counter(x.get('reason','unknown') for x in log['hard_constraint_events'])),'violations':r['physical_audit']['violations']})
        if (i+1)%25==0:print(json.dumps({'replays_reaudited':i+1,'total':len(rows)}),flush=True)
    return data
def economics(groups,raw):
    out={}
    scenarios={'reference':None}
    base={'energy':1,'vehicle_hour':10,'shovel_hour':100,'station_hour':20,'turnover_slot_hour':2,'swap_event':20}
    for k in ['energy','vehicle_hour','shovel_hour','turnover_slot_hour','station_hour']:
        for factor in [.5,2]:scenarios[f'{k}_{factor}']={**base,k:base[k]*factor}
    for target in [70,80]:
        out[str(target)]={}
        for strict in ['mean','lower_ci']:
            pool=[]
            for config,pp in groups.items():
                for p,g in pp.items():
                    qualified=g['target_attainment'][str(target)]['mean_qualified' if strict=='mean' else 'lower_ci_qualified']
                    if g['complete_passed']==20 and qualified:pool.append((config,p))
            entries=[]
            for cfg,p in pool:
                g=groups[cfg][p];entries.append({'configuration':cfg,'policy':p,'resource':{k:g['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']},'unit_cost':g['unit_cost']['mean'],'total_cost':g['cost']['mean'],'tons':g['metrics']['total_tons']['mean'],'coal':g['metrics']['coal_tons']['mean'],'spoil':g['metrics']['spoil_tons']['mean'],'utilization':g['metrics']['avg_shovel_utilization_pct']['mean']})
            cheapest=min(entries,key=lambda x:x['unit_cost']) if entries else None
            per_scale={str(s):min([x for x in entries if x['resource']['shovel_count']==s],key=lambda x:x['unit_cost'],default=None) for s in [10,15,20]}
            per_policy={p:min([x for x in entries if x['policy']==p],key=lambda x:x['unit_cost'],default=None) for p in POLICIES}
            sensitivity={}
            for name,prices in scenarios.items():
                candidate=[]
                for cfg,p in pool:
                    rr=raw[(cfg,p)];candidate.append((statistics.mean(cost(r,prices)/r['kpi']['total_tons'] for r in rr),cfg,p))
                win=min(candidate) if candidate else None;sensitivity[name]={'configuration':win[1],'policy':win[2],'unit_cost':win[0]} if win else None
            targets=[]
            for q in [180000,220000,260000,300000,350000,400000]:
                eligible=[x for x in entries if groups[x['configuration']][x['policy']]['minimum_tons']>=q]
                win=min(eligible,key=lambda x:x['total_cost'],default=None);targets.append({'required_total_tons_each_seed':q,'winner':win})
            thresholds=[]
            scale_entries=[x for x in per_scale.values() if x]
            def exposure(x,key):
                rr=raw[(x['configuration'],x['policy'])]
                return statistics.mean((r['parameters']['shift_min']/60)*({'vehicle_hour':r['parameters']['truck_count'],'shovel_hour':r['parameters']['shovel_count'],'station_hour':r['parameters']['station_count'],'turnover_slot_hour':r['parameters']['station_count']*r['parameters']['battery_packs_per_station']}[key])/r['kpi']['total_tons'] for r in rr)
            for a,b in itertools.combinations(scale_entries,2):
                for key in ['vehicle_hour','shovel_hour','station_hour','turnover_slot_hour']:
                    slope=exposure(a,key)-exposure(b,key)
                    if abs(slope)<1e-12:continue
                    crossing=base[key]-(a['unit_cost']-b['unit_cost'])/slope
                    if crossing>=0:thresholds.append({'plan_a':a,'plan_b':b,'price_key':key,'critical_price':crossing,'reference_price':base[key],'difference_slope_a_minus_b':slope,'interpretation':'other prices fixed; selected policies and outputs fixed; not reoptimized at crossing'})
            out[str(target)][strict]={'eligible':entries,'cheapest_unit_cost':cheapest,'best_by_shovel_scale':per_scale,'best_by_policy':per_policy,'price_sensitivity':sensitivity,'total_ton_targets':targets,'pairwise_price_break_even':thresholds}
    return out
def main():
    OUT.mkdir(exist_ok=True)
    from operations_engine import OperatingEngine
    e=OperatingEngine();selection=read(W/'results/selection.json');d=read(W/'results/confirmation/completed.json');rows=d['runs']
    assert d['design']['model_sha256']==selection['model_sha256']==e.table_hash
    seeds=set(read(W/'inputs/design.json')['confirmation_seeds']);assert len(seeds)==20
    raw=defaultdict(list)
    for r in rows:
        assert r['parameters']['seed'] in seeds
        raw[(cid(r['parameters']),r['parameters']['policy'])].append(r)
    assert all(len(rr)==20 and {r['parameters']['seed'] for r in rr}==seeds for rr in raw.values())
    groups={cfg:{p:summary(raw[(cfg,p)]) for p in POLICIES} for cfg in sorted({x[0] for x in raw})}
    for cfg,pp in groups.items():
        for policy,g in pp.items():
            rr=raw[(cfg,policy)]
            g['per_shovel_utilization']={sid:stats([r['kpi']['shovel_utilization_pct_by_id'][sid] for r in rr]) for sid in rr[0]['kpi']['shovel_utilization_pct_by_id']}
    pairs={cfg:{p:pair(raw[(cfg,p)],raw[(cfg,'basic')]) for p in POLICIES[1:]} for cfg in groups}
    fixedpairs={cfg:{p:pair(raw[(cfg,p)],raw[(cfg,'fixed_0p050')]) for p in ['ss_ambc','d3qn_mcf','rh_alns']} for cfg in groups}
    diag=diagnostics(rows,e);dg={}
    for cfg in groups:
        dg[cfg]={}
        for p in POLICIES:
            rr=[x for x in diag if x['configuration']==cfg and x['policy']==p]
            dg[cfg][p]={'tonne_km':stats([x['completed_tonne_km'] for x in rr]),'loaded_km':stats([x['completed_loaded_km'] for x in rr]),'mean_state_pct':{k:statistics.mean(x['truck_state_pct'].get(k,0) for x in rr) for k in sorted({k for x in rr for k in x['truck_state_pct']})},'mean_front_tons':{k:statistics.mean(x['front_tons'].get(k,0) for x in rr) for k in sorted({k for x in rr for k in x['front_tons']})},'hard_reasons':dict(Counter(k for x in rr for k,n in x['hard_reasons'].items() for _ in range(n)))}
            facilities=read(W/'model/mine.json')['facilities']
            dg[cfg][p]['unload_utilization']={material:{'mean_pct':stats([statistics.mean(x['dump_utilization_pct'].get(f['id'],0) for f in facilities if f['type']==kind) for x in rr]),'peak_pct':stats([max(x['dump_utilization_pct'].get(f['id'],0) for f in facilities if f['type']==kind) for x in rr])} for material,kind in [('coal','coal_unload'),('spoil','spoil_dump')]}
    screen=[]
    for p in sorted((W/'results').glob('screen_*/completed.json')):screen+=read(p)['runs']
    screen={ (rid(r['parameters']),r['parameters']['seed']):r for r in screen}
    analysis={'schema':'joint-utilization-analysis.v1','model_sha256':e.table_hash,'selection':selection,'confirmation_run_count':len(rows),'screen_unique_run_count':len(screen),'groups':groups,'paired_vs_basic':pairs,'paired_vs_fixed':fixedpairs,'diagnostics':dg,'economics':economics(groups,raw),'statistical_unit':'one run per seed; paired Student t 95% pointwise intervals; no multiplicity correction','all_confirmation_replays_reaudited':True,'no_confirmatory_results_used_in_configuration_selection':True,'fees':read(W/'inputs/design.json')['fees'],'limitations':['no face production quota','no traffic congestion','no station aggregate power limit','additional stations are co-located parallel independent bays and inventories','ALNS engineering adaptation not original-source reproduction','fixed MCF was the reference screening policy; target attainment of other policies assessed separately']}
    labels={}
    for x in selection['selection']:labels[(x['shovels'],x['target_pct'])]=cid(x['configuration'])
    marginals={}
    for target in [70,80]:
        marginals[str(target)]={}
        for lo,hi in [(10,15),(15,20),(10,20)]:
            if (lo,target) not in labels or (hi,target) not in labels:continue
            a,b=labels[(hi,target)],labels[(lo,target)]
            marginals[str(target)][f'{lo}_to_{hi}']={p:{'high_configuration':a,'low_configuration':b,**pair(raw[(a,p)],raw[(b,p)])} for p in POLICIES}
    analysis['coupled_scale_marginals']=marginals
    plans=read(W/'model/shovel_plans.json')
    analysis['nominal_service_capacity_check']=[{'shovels':s,'coal_shovels':sum(plans['profiles'][sid]['material']=='coal' for sid in plans['active_ids'][str(s)]),'coal_trips_per_min_if_each_at80':.8*sum(1/plans['profiles'][sid]['loading_min'] for sid in plans['active_ids'][str(s)] if plans['profiles'][sid]['material']=='coal'),'spoil_trips_per_min_if_each_at80':.8*sum(1/plans['profiles'][sid]['loading_min'] for sid in plans['active_ids'][str(s)] if plans['profiles'][sid]['material']=='spoil'),'coal_nominal_unload_trips_per_min':3/3.,'spoil_nominal_unload_trips_per_min':9/2.3,'scope':'nominal steady-state arithmetic; not a stochastic upper bound on overall mean utilization'} for s in [10,15,20]]
    (OUT/'analysis.json').write_text(json.dumps(analysis,ensure_ascii=False,indent=2),encoding='utf8')
    (OUT/'replay_diagnostics.json').write_text(json.dumps(diag,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    figures(analysis)
    (OUT/'completion.json').write_text(json.dumps({'model_sha256':e.table_hash,'formal_runs':len(rows),'screen_runs':len(screen),'analysis_sha256':hashlib.sha256((OUT/'analysis.json').read_bytes()).hexdigest(),'all_figures_written':True}),encoding='utf8')
    print(json.dumps({'formal_runs':len(rows),'screen_runs':len(screen),'configs':len(groups)}),flush=True)
def figures(d):
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.sans-serif':['Microsoft YaHei','SimHei','DejaVu Sans'],'font.size':12,'axes.unicode_minus':False,'savefig.bbox':'tight'})
    dest=OUT/'figures';dest.mkdir(exist_ok=True);colors=['#64748b','#27659d','#008783','#b27825','#8b5fa3'];configs=list(d['groups']);xs=np.arange(len(configs));labels=[c.replace('T','').replace('_S','/').replace('_W','/').replace('_B','/') for c in configs]
    for key,label,name,scale in [('total_tons','总运输量 / 万t','throughput',10000),('avg_shovel_utilization_pct','平均电铲利用率 / %','utilization',1),('swap_arrival_soc_min_pct','每次运行最低到站SOC均值 / %','arrival_soc',1)]:
        fig,ax=plt.subplots(figsize=(8.8,4.8))
        for index,(p,c) in enumerate(zip(POLICIES,colors)):
            ss=[d['groups'][cfg][p]['metrics'][key] for cfg in configs]
            error=[[(s['mean']-s['ci95'][0])/scale for s in ss],[(s['ci95'][1]-s['mean'])/scale for s in ss]]
            if key=='swap_arrival_soc_min_pct':ax.errorbar(xs+(index-2)*.15,[s['mean'] for s in ss],yerr=error,fmt='o',markersize=4,color=c,capsize=2,label=NAMES[p])
            else:ax.bar(xs+(index-2)*.15,[s['mean']/scale for s in ss],width=.145,yerr=error,color=c,capsize=2,label=NAMES[p])
        if key=='avg_shovel_utilization_pct':
            for target in [70,80]:ax.axhline(target,c='gray',ls='--',lw=.8)
        if key=='swap_arrival_soc_min_pct':
            limits=[d['groups'][cfg][p]['metrics'][key]['ci95'] for cfg in configs for p in POLICIES]
            ax.set_ylim(min(19.,min(x[0] for x in limits))-.02,max(19.,max(x[1] for x in limits))+.02);ax.axhline(19,c='gray',ls='--',lw=.8);ax.set_title('均值点及95%区间 纵轴局部放大',fontsize=11)
        ax.set_xticks(xs,labels,fontsize=10);ax.set_xlabel('配置 车 / 铲 / 站 / 每站名额');ax.set_ylabel(label);ax.legend(ncol=3,fontsize=10);ax.spines[['top','right']].set_visible(False);fig.tight_layout();fig.savefig(dest/f'{name}.png',dpi=200);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(8.8,4.8))
    for p,c in zip(POLICIES,colors):
        axes[0].plot(xs,[d['groups'][cfg][p]['unit_cost']['mean'] for cfg in configs],'o',c=c,label=NAMES[p]);axes[1].plot(xs,[d['groups'][cfg][p]['metrics']['swap_queue_min']['mean']/1000 for cfg in configs],'o',c=c,label=NAMES[p])
    for ax,y in [(axes[0],'单位运输示例费用 / 参数单位每t'),(axes[1],'累计换电等待 / 千truck-min')]:ax.set_ylabel(y);ax.set_xticks(xs,['/'.join(x.split('/')[:2])+'\n'+'/'.join(x.split('/')[2:]) for x in labels],fontsize=10);ax.set_xlabel('上行 车/铲  下行 站/每站名额');ax.spines[['top','right']].set_visible(False)
    axes[0].legend(ncol=2,fontsize=9);fig.tight_layout();fig.savefig(dest/'cost_wait.png',dpi=200);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(8.8,4.8))
    for ax,target in zip(axes,[70,80]):
        pool=d['economics'][str(target)]['mean']['eligible']
        for x in pool:
            i=POLICIES.index(x['policy']);ax.scatter(x['tons']/10000,x['unit_cost'],c=colors[i],s=40)
        ax.set_title(f'平均利用率至少{target}%且20次完整执行');ax.set_xlabel('平均总运输量 / 万t');ax.set_ylabel('示例单位运输费用');ax.spines[['top','right']].set_visible(False)
    from matplotlib.lines import Line2D
    fig.legend(handles=[Line2D([0],[0],marker='o',linestyle='',color=c,label=NAMES[p]) for p,c in zip(POLICIES,colors)],loc='lower center',ncol=5,fontsize=9)
    fig.tight_layout(rect=(0,.08,1,1));fig.savefig(dest/'economic_candidates.png',dpi=200);plt.close(fig)
    fig,ax=plt.subplots(figsize=(8.8,4.8))
    for s in [10,15,20]:
        rr=[x for x in d['selection']['screen_summary'] if x['resource'][1]==s and x['pass']==5]
        ns=sorted({x['resource'][0] for x in rr})
        pts=[max([x for x in rr if x['resource'][0]==n],key=lambda x:x['u']) for n in ns]
        ax.plot(ns,[x['u'] for x in pts],'-o',label=f'{s}台电铲',ms=4)
    for target in [70,80]:ax.axhline(target,c='gray',ls='--',lw=.7)
    ax.set_xlabel('矿车数量 / 辆');ax.set_ylabel('参考策略平均利用率 / %');ax.legend(fontsize=11);ax.spines[['top','right']].set_visible(False)
    fig.tight_layout();fig.savefig(dest/'screen_curves.png',dpi=200);plt.close(fig)
    cfg=max(configs,key=lambda c:d['groups'][c]['fixed_0p050']['parameters']['truck_count'])
    ids=list(d['groups'][cfg]['fixed_0p050']['per_shovel_utilization'])
    values=np.asarray([[d['groups'][cfg][p]['per_shovel_utilization'][sid]['mean'] for sid in ids] for p in POLICIES])
    fig,ax=plt.subplots(figsize=(8.8,4.8));im=ax.imshow(values,vmin=0,vmax=100,cmap='YlGnBu',aspect='auto')
    ax.set_xticks(range(len(ids)),ids,rotation=60,ha='right',fontsize=10);ax.set_yticks(range(5),[NAMES[p] for p in POLICIES]);ax.set_title('最大冻结车队配置下的逐铲平均利用率')
    for i in range(5):
        for j in range(len(ids)):ax.text(j,i,f'{values[i,j]:.0f}',ha='center',va='center',fontsize=11,color='white' if values[i,j]>65 else 'black')
    fig.colorbar(im,ax=ax,label='利用率 / %');fig.tight_layout();fig.savefig(dest/'per_shovel.png',dpi=200);plt.close(fig)
    categories={'行驶':['to_loader','loaded_haul','to_swap','returning'],'装卸':['loading','dumping'],'装载等待':['queue_load'],'卸载等待':['queue_dump'],'换电等待':['queue_swap'],'换电作业':['swapping'],'调度滞留':['dispatch_hold']}
    parts={name:np.asarray([sum(d['diagnostics'][cfg]['fixed_0p050']['mean_state_pct'].get(k,0) for k in states) for cfg in configs]) for name,states in categories.items()}
    parts['其余时间']=np.maximum(0,100-sum(parts.values()))
    fig,ax=plt.subplots(figsize=(8.8,4.8));left=np.zeros(len(configs));palette=['#6b93b1','#278e88','#c49b4a','#b56b53','#9b78ad','#63944b','#84889a','#d3d6da']
    for (name,values),color in zip(parts.items(),palette):ax.barh(xs,values,left=left,label=name,color=color);left+=values
    ax.set_yticks(xs,labels);ax.invert_yaxis();ax.set_xlim(0,100);ax.set_xlabel('车队班次时间占比 / %');ax.legend(ncol=4,loc='upper center',bbox_to_anchor=(.5,-.16),fontsize=10);ax.spines[['top','right']].set_visible(False)
    fig.tight_layout();fig.savefig(dest/'truck_time.png',dpi=200);plt.close(fig)
if __name__=='__main__':main()

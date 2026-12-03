"""Run-level paired analysis without pooling the mixed-material and spoil-only models."""
from pathlib import Path
from collections import Counter,defaultdict
import hashlib,itertools,json,sys
import numpy as np
from scipy.stats import t
W=Path(__file__).resolve().parent;OLD=W.parent/'mine_operations_v3_20261020';OUT=W/'results/analysis'
POLICIES=['basic','fixed_0p050','ss_ambc','d3qn_mcf']
NAMES={'basic':'Basic','fixed_0p050':'固定MCF','ss_ambc':'SS-AMBC','d3qn_mcf':'D3QN-MCF'}
KEYS=['total_tons','coal_tons','spoil_tons','completed_trips','swap_count','swap_arrival_count','swap_arrival_soc_mean_pct','swap_arrival_soc_min_pct','swap_arrival_soc_p05_pct','nonpositive_swap_arrivals','minimum_soc_pct','unreturned_trucks','load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','equivalent_energy_kwh_assumed','equivalent_kwh_per_t','empty_distance_ratio','batch_count','charging_minutes_mean','avg_shovel_utilization_pct','post_assignment_repairs']

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def stats(values):
    v=np.array([x for x in values if x is not None],float);n=len(v)
    if not n:return {'n':0,'mean':None,'ci95':[None,None]}
    h=float(t.ppf(.975,n-1)*v.std(ddof=1)/np.sqrt(n)) if n>1 else 0
    return {'n':n,'mean':float(v.mean()),'ci95':[float(v.mean()-h),float(v.mean()+h)]}
def cost(r):
    p=r['parameters'];k=r['kpi'];h=p['shift_min']/60
    return k['equivalent_energy_kwh_assumed']+h*(10*p['truck_count']+100*p['shovel_count']+20*p['station_count']+2*p['station_count']*p['battery_packs_per_station'])+20*k['swap_count']
def group(rows):
    return {'n':len(rows),'complete_passed':sum(r['physical_audit']['passed'] for r in rows),'operating_margin_passed':sum(r['audit']['passed'] for r in rows),'arrival_nonexhaustion_passed':sum(r['kpi']['swap_arrival_count']>0 and r['kpi']['nonpositive_swap_arrivals']==0 for r in rows),'metrics':{k:stats([r['kpi'].get(k) for r in rows]) for k in KEYS},'mean_illustrative_total_cost':stats([cost(r) for r in rows]),'mean_illustrative_unit_cost':stats([cost(r)/r['kpi']['total_tons'] for r in rows if r['kpi']['total_tons']>0])}
def pair(rows,a,b):
    aa={r['parameters']['seed']:r for r in rows if r['parameters']['policy']==a};bb={r['parameters']['seed']:r for r in rows if r['parameters']['policy']==b};seeds=sorted(aa.keys()&bb.keys())
    return {'a':a,'b':b,'n':len(seeds),'metrics':{k:stats([aa[s]['kpi'][k]-bb[s]['kpi'][k] for s in seeds if aa[s]['kpi'].get(k) is not None and bb[s]['kpi'].get(k) is not None]) for k in KEYS},'total_cost_difference':stats([cost(aa[s])-cost(bb[s]) for s in seeds])}
def summarize(rows,key):
    out={}
    for k in sorted({key(r) for r in rows}):
        rr=[r for r in rows if key(r)==k]
        out[str(k)]={'policies':{p:group([r for r in rr if r['parameters']['policy']==p]) for p in POLICIES if any(r['parameters']['policy']==p for r in rr)},'paired':[pair(rr,a,b) for a,b in [('fixed_0p050','basic'),('ss_ambc','basic'),('d3qn_mcf','basic'),('ss_ambc','fixed_0p050'),('d3qn_mcf','fixed_0p050'),('ss_ambc','d3qn_mcf')] if any(r['parameters']['policy']==a for r in rr) and any(r['parameters']['policy']==b for r in rr)]}
    return out
def stage(name):return read(W/'results'/name/'completed.json')['runs']

def diagnostics(rows,network):
    from replay_io import load
    result={};cache={}
    for g in sorted({(r['stage'],r['group'],r['parameters']['policy']) for r in rows}):
        rr=[r for r in rows if (r['stage'],r['group'],r['parameters']['policy'])==g];arr=[];kinds=Counter();reasons=Counter();stopped=[];tonkm=[];haul_distance=[];front_tons=Counter()
        for r in rr:
            p=W/r['replay_file'];assert hashlib.sha256(p.read_bytes()).hexdigest()==r['replay_sha256'];log=load(p)
            kinds.update(x['kind'] for x in r['physical_audit']['violations']);reasons.update(x.get('reason','unknown') for x in log['hard_constraint_events']);arr.extend(x['soc_pct'] for x in log['swap_arrival_events'])
            net=network[g[0]=='old_basic'];events=[x for x in log['production_events'] if x['time']<=log['shift_min']+1e-9]
            completed_tonkm=sum(x['payload_t']*net.shortest_route(x['shovel_id'],x['dump_id'],x['truck_type'],'loaded').distance_m/1000 for x in events)
            tons=sum(x['payload_t'] for x in events);tonkm.append(completed_tonkm);haul_distance.append(completed_tonkm/tons if tons else None)
            for x in events:front_tons[x['shovel_id']]+=x['payload_t']
            for tid,truck in log['final_trucks'].items():
                home=log['initial_trucks'][tid]['home_parking_id']
                if truck['location_id']==home:continue
                traces=[x for x in log['trace_segments'] if x['truck_id']==tid]
                stop_events=[x for x in log['hard_constraint_events'] if x.get('truck_id')==tid and x.get('reason')=='no_safe_action']
                eligible=bool(stop_events) and not any(x['end']>log['shift_min']+1e-9 for x in traces)
                now=max([x['time'] for x in stop_events]+[x['end'] for x in traces if x['end']<=log['shift_min']+1e-9]+[0.]);net=network[g[0]=='old_basic'];route=net.shortest_route(truck['location_id'],home,truck['truck_type'],'empty')
                final_soc=truck['soc_pct']-route.soc_delta_pct*r['parameters']['executed_energy_factor'];finish=now+route.travel_time_min
                stopped.append({'seed':r['parameters']['seed'],'truck_id':tid,'eligible_stopped_state_counterfactual':eligible,'positive_soc_direct_home_within_shift':eligible and final_soc>0 and finish<=log['shift_min']+1e-9,'reserve19_direct_home_within_shift':eligible and final_soc>=19-1e-9 and finish<=log['shift_min']+1e-9,'posthoc_direct_home_soc':final_soc if eligible else None,'stopped_at':now if eligible else None})
        result['|'.join(g)]={'physical_violation_counts':dict(kinds),'hard_reason_counts':dict(reasons),'arrivals':len(arr),'global_min_arrival_soc':min(arr) if arr else None,'nonpositive_arrival_events':sum(x<=0 for x in arr),'unreturned_truck_records':len(stopped),'positive_direct_return_posthoc_count':sum(x['positive_soc_direct_home_within_shift'] for x in stopped),'reserve19_direct_return_posthoc_count':sum(x['reserve19_direct_home_within_shift'] for x in stopped),'completed_tonne_km':stats(tonkm),'completed_loaded_distance_tonnage_weighted_km':stats(haul_distance),'completed_tons_by_shovel_all_runs':dict(front_tons),'posthoc_not_executed_return':True,'stopped_details':stopped}
    return result

def figures(d):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.sans-serif':['Microsoft YaHei','SimHei','DejaVu Sans'],'font.size':12,'axes.unicode_minus':False,'figure.dpi':160,'savefig.bbox':'tight'})
    dest=OUT/'figures';dest.mkdir(parents=True,exist_ok=True);colors=['#64748b','#27659d','#008783','#b27825']
    mine=read(W/'model/mine.json');fig,ax=plt.subplots(figsize=(10,6))
    for r in mine['roads']:
        pts=np.array(r['points_m']);ax.plot(pts[:,0],pts[:,1],color='#cbd0d5',lw=.6,zorder=1)
    for typ,label,mark,color in [('overburden_shovel','剥离电铲','^','#d77c23'),('spoil_dump','排土点','s','#27659d'),('swap_station','换电站','P','#008783'),('parking','停车点','o','#555555')]:
        ff=[f for f in mine['facilities'] if f['type']==typ];ax.scatter([f['xy'][0] for f in ff],[f['xy'][1] for f in ff],label=label,marker=mark,c=color,s=40,zorder=3)
        for f in ff:
            if typ=='overburden_shovel':ax.annotate(f['id'].replace('FAC_',''),f['xy'],xytext=(5,4),textcoords='offset points',fontsize=9)
    ax.set_aspect('equal');ax.set_xlabel('局部东向坐标 / m');ax.set_ylabel('局部北向坐标 / m');ax.legend(loc='upper left');fig.tight_layout();fig.savefig(dest/'spoil_facilities.png');plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(11,4))
    for j,(key,label,scale) in enumerate([('total_tons','剥离运输量 / 万t',10000),('swap_arrival_soc_min_pct','最低到站SOC宏平均 / %',1)]):
        for i,p in enumerate(POLICIES):
            x=d['new_benchmark']['1.0']['policies'][p]['metrics'][key];lo,hi=x['ci95'];axes[j].bar(i,x['mean']/scale,color=colors[i]);axes[j].errorbar(i,x['mean']/scale,yerr=[[max(0,x['mean']-lo)/scale],[max(0,hi-x['mean'])/scale]],fmt='none',ecolor='black',capsize=3)
        axes[j].set_xticks(range(4),[NAMES[p] for p in POLICIES],rotation=12);axes[j].set_ylabel(label);axes[j].spines[['top','right']].set_visible(False)
    fig.tight_layout();fig.savefig(dest/'new_normal.png');plt.close(fig)
    for version,key in [('new','new_fleet'),('old','old_fleet')]:
        fig,axes=plt.subplots(1,2,figsize=(11,4));groups=d[key]
        for i,p in enumerate(POLICIES):
            pts=[(int(k),x['policies'][p]) for k,x in groups.items() if p in x['policies']];pts.sort()
            if not pts:continue
            for ax,metric,scale in [(axes[0],'total_tons',10000),(axes[1],'swap_queue_min',1000)]:
                ax.plot([n for n,x in pts],[x['metrics'][metric]['mean']/scale for n,x in pts],'-o',label=NAMES[p],color=colors[i],ms=4)
                for n,x in pts:
                    if x['complete_passed']<x['n']:ax.scatter(n,x['metrics'][metric]['mean']/scale,marker='x',c='red',s=55,zorder=5)
        axes[0].set_ylabel('总运输量 / 万t');axes[1].set_ylabel('累计换电等待 / 千truck-min')
        for ax in axes:ax.set_xlabel('矿卡数');ax.spines[['top','right']].set_visible(False)
        axes[0].legend(fontsize=10);fig.text(.12,-.015,'红叉表示该配置并非所有种子均完成执行',fontsize=10);fig.tight_layout();fig.savefig(dest/f'{version}_fleet.png');plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(11,4))
    for i,p in enumerate(POLICIES):
        for ax,metric in [(axes[0],'swap_arrival_soc_min_pct'),(axes[1],'unreturned_trucks')]:
            ax.plot([.9,1,1.1],[d['new_benchmark'][str(x)]['policies'][p]['metrics'][metric]['mean'] for x in [.9,1.,1.1]],'-o',label=NAMES[p],color=colors[i])
    axes[0].axhline(19,ls='--',c='gray');axes[0].set_ylabel('最低到站SOC宏平均 / %');axes[1].set_ylabel('未返场车辆宏平均');axes[0].legend(fontsize=10)
    for ax in axes:ax.set_xlabel('预计路线消耗倍率');ax.set_xticks([.9,1,1.1]);ax.spines[['top','right']].set_visible(False)
    fig.tight_layout();fig.savefig(dest/'new_bias.png');plt.close(fig)

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    stages={name:stage(name) for name in ['old_basic','new_benchmark','new_fleet','new_resources']}
    oldbench=read(OLD/'results'/read(OLD/'results/benchmark_latest.json')['path'])['runs'];oldfleet=read(OLD/'results'/read(OLD/'results/fleet_latest.json')['path'])['runs']
    out={'schema':'spoil-only-supplement-analysis.v1','statistical_unit':'paired seed runs; t intervals unadjusted for multiple comparisons','stage_counts':{k:len(v) for k,v in stages.items()},'new_model_sha256':stages['new_benchmark'][0]['model_sha256'],'old_model_sha256':stages['old_basic'][0]['model_sha256'],'old_benchmark':summarize(oldbench+[r for r in stages['old_basic'] if r['group'].startswith('energy_')],lambda r:r['parameters']['energy_factor']),'old_fleet':summarize(oldfleet+[r for r in stages['old_basic'] if r['group'].startswith('fleet_')],lambda r:r['parameters']['truck_count']),'new_benchmark':summarize(stages['new_benchmark'],lambda r:r['parameters']['energy_factor']),'new_fleet':summarize(stages['new_fleet'],lambda r:r['parameters']['truck_count']),'new_resources':summarize(stages['new_resources'],lambda r:r['group'])}
    sys.path.insert(0,str(W));from operations_engine import OperatingEngine
    e=OperatingEngine();nets={False:e.network,True:e.network.__class__(OLD/'runtime',table=OLD/'model/query_joint_shrinkage_100.json')}
    allrows=[r for rows in stages.values() for r in rows];out['diagnostics']=diagnostics(allrows,nets)
    out['unique_newly_archived_runs']=len({(r['model_sha256'],r['parameters_sha256']) for r in allrows})
    pool=stages['new_benchmark'][:]
    pool=[r for r in pool if r['parameters']['energy_factor']==1]+stages['new_resources'];economic=[]
    for gid,x in summarize(pool,lambda r:(r['parameters']['truck_count'],r['parameters']['shovel_count'],r['parameters']['station_count'],r['parameters']['battery_packs_per_station'])).items():
        for p,g in x['policies'].items():
            rr=[r for r in pool if str(tuple(r['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']))==gid and r['parameters']['policy']==p]
            economic.append({'configuration':gid,'policy':p,'complete_passed':g['complete_passed'],'n':g['n'],'mean_total_cost':g['mean_illustrative_total_cost']['mean'],'mean_unit_cost':g['mean_illustrative_unit_cost']['mean'],'mean_tons':g['metrics']['total_tons']['mean'],'minimum_run_tons':min(r['kpi']['total_tons'] for r in rr),'qualified':g['complete_passed']==g['n']})
    out['illustrative_economics']={'energy_price':1,'vehicle_hour':10,'shovel_hour':100,'station_hour':20,'slot_hour':2,'swap_event':20,'not_enterprise_tariff':True,'candidates':economic,'goals':[]}
    for goal in [100000,150000,180000,200000,210000,240000,260000]:
        candidates=[x for x in economic if x['qualified'] and x['minimum_run_tons']>=goal]
        out['illustrative_economics']['goals'].append({'target_tons':goal,'selected':min(candidates,key=lambda x:x['mean_total_cost']) if candidates else None})
    out['archive_integrity_verified']=True
    (OUT/'supplement_analysis.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8');figures(out)
    print(json.dumps({'stages':out['stage_counts'],'unique_runs':out['unique_newly_archived_runs'],'output':str(OUT)},ensure_ascii=False))

if __name__=='__main__':main()

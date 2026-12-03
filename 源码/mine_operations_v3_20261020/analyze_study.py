"""Reproducible, seed-level inference and exploratory resource response analysis."""
from pathlib import Path
from collections import defaultdict,Counter
import json,itertools,statistics,hashlib
import numpy as np
from scipy.stats import t
W=Path(__file__).resolve().parent
R=W/'results';OUT=R/'analysis';OUT.mkdir(exist_ok=True)
POLICIES=['basic','fixed_0p050','ss_ambc','d3qn_mcf']
NAMES={'basic':'Basic','fixed_0p050':'固定0.050 min MCF','ss_ambc':'SS-AMBC','d3qn_mcf':'D3QN-MCF'}
KEYS=['total_tons','coal_tons','spoil_tons','completed_trips','batch_count','swap_count','swap_arrival_soc_mean_pct','swap_arrival_soc_min_pct','swap_arrival_soc_p05_pct','swap_arrival_below19_fraction','minimum_soc_pct','unreturned_trucks','load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','charging_minutes_mean','charging_slot_utilization_pct','equivalent_kwh_per_t','decision_time_total_ms','avg_shovel_utilization_pct','truck_queue_pct','truck_productive_utilization_pct','avg_swap_wait_min','p95_swap_wait_min','tons_per_truck','return_count','forced_swap_count','preventive_swap_count','post_assignment_repairs','hard_constraint_violations']

def stats(x):
    x=np.asarray([v for v in x if v is not None],float);n=len(x)
    if not n:return {'n':0,'mean':None,'ci95':[None,None]}
    h=float(t.ppf(.975,n-1)*x.std(ddof=1)/np.sqrt(n)) if n>1 else 0.
    return {'n':n,'mean':float(x.mean()),'ci95':[float(x.mean()-h),float(x.mean()+h)]}

def read(stage):
    path=R/f'{stage}_latest.json'
    if not path.exists():return None
    p=json.loads(path.read_text(encoding='utf-8'))
    if not p.get('complete'):return None
    return json.loads((R/p['path']).read_text(encoding='utf-8'))

def identity(r):
    p=r['parameters']
    return tuple(p[k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station'])

def resource_tuple(x):return dict(zip(['truck_count','shovel_count','station_count','battery_packs_per_station'],x))

def paired(rows,a,b):
    aa={r['parameters']['seed']:r for r in rows if r['parameters']['policy']==a}
    bb={r['parameters']['seed']:r for r in rows if r['parameters']['policy']==b}
    seeds=sorted(aa.keys()&bb.keys())
    result={'a':a,'b':b,'difference':'a minus b','paired_seeds':seeds,'metrics':{}}
    for k in KEYS:
        result['metrics'][k]=stats([aa[s]['kpi'][k]-bb[s]['kpi'][k] for s in seeds if aa[s]['kpi'].get(k) is not None and bb[s]['kpi'].get(k) is not None])
    return result

def group_stats(rows):
    return {'n':len(rows),'physical_complete_passed':sum(r['physical_audit']['passed'] for r in rows),'operating_margin_passed':sum(r['audit']['passed'] for r in rows),'nonpositive_arrivals':sum(r['kpi']['nonpositive_swap_arrivals'] for r in rows),'arrivals':sum(r['kpi']['swap_arrival_count'] for r in rows),'metrics':{k:stats([r['kpi'].get(k) for r in rows]) for k in KEYS}}

def benchmark(data):
    result={};lines=['# 四策略与能耗偏差结果分析','', '本文件由已归档运行结果生成。统计以一次随机种子运行为单位；到站均值、分位数和最低值先在每次运行内计算，再对20次运行取宏平均。到站事件不作为相互独立的重复试验。','', '规划能耗倍率0.9与1.1分别表示相对执行参考的低估10%与高估10%，不是SOC传感器观测值乘以1.1。所有运行使用电牛145、800 kWh、6 min换电和线性75 min满充参考；冻结策略不重新训练。','']
    for g in ['energy_1.0','energy_0.9','energy_1.1']:
        rows=[r for r in data['runs'] if r['group']==g]
        result[g]={'policies':{p:group_stats([r for r in rows if r['parameters']['policy']==p]) for p in POLICIES if any(r['parameters']['policy']==p for r in rows)},'paired':[paired(rows,a,b) for a,b in [('ss_ambc','fixed_0p050'),('d3qn_mcf','fixed_0p050'),('ss_ambc','d3qn_mcf')] + ([('fixed_0p050','basic')] if g=='energy_1.0' else [])]}
        lines += [f'## {g}', '', '|策略|总运输量 t|到站平均SOC %|每次最低到站SOC宏平均 %|平均充电 min|未返场车均值|完整通过|操作裕度通过|','|---|---:|---:|---:|---:|---:|---:|---:|']
        for p,x in result[g]['policies'].items():
            m=x['metrics'];v=lambda k:f"{m[k]['mean']:.3f}" if m[k]['mean'] is not None else '无'
            lines.append(f"|{NAMES[p]}|{v('total_tons')}|{v('swap_arrival_soc_mean_pct')}|{v('swap_arrival_soc_min_pct')}|{v('charging_minutes_mean')}|{v('unreturned_trucks')}|{x['physical_complete_passed']}/{x['n']}|{x['operating_margin_passed']}/{x['n']}|")
        lines+=['','配对差值均为前一策略减去后一策略，区间为种子级配对t区间，未作多重比较校正。','']
        for pair in result[g]['paired']:
            for k in ['total_tons','batch_count','swap_arrival_soc_mean_pct','swap_arrival_soc_min_pct','unreturned_trucks']:
                x=pair['metrics'][k]
                if x['mean'] is not None:lines.append(f"- {NAMES[pair['a']]} − {NAMES[pair['b']]}，{k}：{x['mean']:.3f}，95% CI [{x['ci95'][0]:.3f}, {x['ci95'][1]:.3f}]。")
        lines.append('')
    (OUT/'benchmark_analysis.md').write_text('\n'.join(lines),encoding='utf-8')
    return result

def diagnostics(data):
    from replay_io import load
    result={}
    for g in ['energy_1.0','energy_0.9','energy_1.1']:
        rows=[r for r in data['runs'] if r['group']==g];by=defaultdict(list)
        for r in rows:by[r['parameters']['policy']].append(r)
        result[g]={}
        for policy,rr in by.items():
            kinds=Counter();hard=Counter();examples=[];arr=[];perstation=defaultdict(list)
            for r in rr:
                kinds.update(v['kind'] for v in r['physical_audit']['violations'])
                log=load(W/r['replay_file'])
                for e in log.get('hard_constraint_events',[]):hard[e.get('reason',e.get('kind','unknown'))]+=1
                for e in log.get('swap_arrival_events',[]):arr.append(e['soc_pct']);perstation[e['station_id']].append(e['soc_pct'])
                if not r['physical_audit']['passed'] and len(examples)<3:
                    ids={v['truck_id'] for v in r['physical_audit']['violations'] if 'truck_id' in v}
                    examples.append({'seed':r['parameters']['seed'],'violations':r['physical_audit']['violations'],'hard_constraint_events':log['hard_constraint_events'],'trucks':{tid:{'final':log['final_trucks'][tid],'last_traces':[t for t in log['trace_segments'] if t['truck_id']==tid][-5:]} for tid in sorted(ids)}})
            result[g][policy]={'physical_violation_counts':dict(kinds),'hard_reason_counts':dict(hard),'arrival_global_min_pct':min(arr) if arr else None,'pooled_event_mean_descriptive_only':float(np.mean(arr)) if arr else None,'pooled_event_p05_descriptive_only':float(np.quantile(arr,.05)) if arr else None,'nonpositive_arrivals':sum(v<=0 for v in arr),'station_event_statistics_descriptive':{s:{'n':len(v),'mean':float(np.mean(v)),'min':min(v),'p05':float(np.quantile(v,.05))} for s,v in perstation.items()},'examples':examples}
    return result

def compare_previous(data):
    oldpath=W.parent/'mine_map_v2_20261019/results/operating_experiments.json'
    if not oldpath.exists():return None
    old=json.loads(oldpath.read_text(encoding='utf-8'));out=[]
    for policy in ['basic','fixed_0p050','ss_ambc']:
        before=old['summaries']['base'][policy]['metrics']
        after=group_stats([r for r in data['runs'] if r['group']=='energy_1.0' and r['parameters']['policy']==policy])['metrics']
        out.append({'policy':policy,'metrics':{k:{'previous_mean':before[k]['mean'],'current_mean':after[k]['mean'],'change_pct':100*(after[k]['mean']/before[k]['mean']-1) if before[k]['mean'] else None} for k in ['total_tons','completed_trips','coal_tons','spoil_tons','swap_count']}})
    return {'previous_source_sha256':hashlib.sha256(oldpath.read_bytes()).hexdigest(),'previous_source':str(oldpath),'previous':{'fleet':'60% nominal 100t plus 40% nominal 60t','battery_kwh_assumed':{'dn145':850,'dn105':620},'swap_service_min':9,'slot_recovery_reference':'fixed 60 min'},'current':{'fleet':'100% nominal 100t DN145','battery_kwh_assumed':800,'swap_service_min':6,'slot_recovery_reference':'swap completion + 75*(1-arrival_SOC/100)'},'causal_comparison':False,'interpretation':'Payload composition, nominal energy conversion, swap duration, charging timing and return logic changed jointly. Total-tonnage difference cannot be assigned to charging or dispatch algorithm alone. Compare completed trips and within-version paired strategy differences.','comparisons':out}

def fleet(data):
    lines=['# 车队规模与边际运量','', '每个规模5个探索种子，装载设备10台、换电站5座、每站5个周转名额。车辆均为100 t名义载荷情景的电牛145；道路交通拥堵容量关闭。','']
    out={}
    for policy in ['fixed_0p050','ss_ambc']:
        pp=[]
        for n in sorted({r['parameters']['truck_count'] for r in data['runs']}):
            rr=[r for r in data['runs'] if r['parameters']['policy']==policy and r['parameters']['truck_count']==n]
            pp.append({'truck_count':n,**group_stats(rr),'loading_wait_min_per_truck':stats([r['kpi']['load_queue_min']/n for r in rr]),'swap_wait_min_per_completed_trip':stats([r['kpi']['swap_queue_min']/max(1,r['kpi']['completed_trips']) for r in rr])})
        for prev,now in zip(pp,pp[1:]):now['marginal_tons_per_added_truck']=(now['metrics']['total_tons']['mean']-prev['metrics']['total_tons']['mean'])/(now['truck_count']-prev['truck_count'])
        feasible=[p for p in pp if p['physical_complete_passed']==p['n']]
        maxq=max((p['metrics']['total_tons']['mean'] for p in feasible),default=None)
        first=next((p['truck_count'] for p in feasible if p['metrics']['total_tons']['mean']>=.95*maxq),None) if maxq else None
        out[policy]={'points':pp,'qualified_observed_max_mean_tons':maxq,'first_95pct_of_qualified_observed_max_trucks':first,'threshold_definition':'descriptive finite-scan threshold, not a validated unique mathematical knee or road capacity'}
        lines += [f'## {NAMES[policy]}','','|车辆|运输量均值 t|每车运输量 t|边际增量 t/增车|装载等待 truck-min|换电等待 truck-min|完整通过|','|---:|---:|---:|---:|---:|---:|---:|']
        for p in pp:
            m=p['metrics'];q=m['total_tons']['mean'];delta=p.get('marginal_tons_per_added_truck')
            lines.append(f"|{p['truck_count']}|{q:.1f}|{q/p['truck_count']:.1f}|{delta:.1f}".replace('None','—')+f"|{m['load_queue_min']['mean']:.1f}|{m['swap_queue_min']['mean']:.1f}|{p['physical_complete_passed']}/{p['n']}|") if delta is not None else lines.append(f"|{p['truck_count']}|{q:.1f}|{q/p['truck_count']:.1f}|—|{m['load_queue_min']['mean']:.1f}|{m['swap_queue_min']['mean']:.1f}|{p['physical_complete_passed']}/{p['n']}|")
        lines+=['',f'以全部5次执行通过的配置作为候选，达到已观察到最大平均运量95%的首个扫描规模为{first}辆。该数值依赖固定资源、班次、地理布置及策略，不是现场经济最优点。','']
    (OUT/'fleet_analysis.md').write_text('\n'.join(lines),encoding='utf-8')
    return out

def resource_analysis(data):
    from select_configurations import PROFILES,GOALS,cost
    groups=defaultdict(list)
    for r in data['runs']:groups[(identity(r),r['parameters']['policy'])].append(r)
    summaries=[]
    for (res,policy),rr in sorted(groups.items()):
        item={'configuration':resource_tuple(res),'policy':policy,**group_stats(rr),'cost_profiles':{name:stats([cost(r,prices)/r['kpi']['total_tons'] for r in rr]) for name,prices in PROFILES.items()}}
        item['qualified']=item['n']>0 and item['physical_complete_passed']==item['n'];summaries.append(item)
    pareto=[]
    for x in summaries:
        if not x['qualified']:continue
        r=x['configuration'];q=x['metrics']['total_tons']['mean']
        dominated=False
        for y in summaries:
            if y is x or y['policy']!=x['policy'] or not y['qualified']:continue
            s=y['configuration'];p=y['metrics']['total_tons']['mean']
            if p>=q and all(s[k]<=r[k] for k in r) and (p>q or any(s[k]<r[k] for k in r)):dominated=True;break
        x['exploratory_resource_pareto_nondominated']=not dominated
        if not dominated:pareto.append({'configuration':r,'policy':x['policy'],'mean_total_tons':q})
    winners=[]
    for name,prices in PROFILES.items():
        for goal in GOALS:
            candidates=[]
            for (res,policy),rr in groups.items():
                if not all(r['physical_audit']['passed'] and all(r['kpi'][k]>=v for k,v in goal.items()) for r in rr):continue
                candidates.append((statistics.mean(cost(r,prices) for r in rr),res,policy))
            v=min(candidates) if candidates else None
            winners.append({'price_profile':name,'goal':goal,'selected':{'configuration':resource_tuple(v[1]),'policy':v[2],'mean_total_cost':v[0]} if v else None})
    differences=[]
    keys=['truck_count','shovel_count','station_count','battery_packs_per_station']
    lookup={(tuple(x['configuration'].values()),x['policy']):x for x in summaries}
    for key in keys:
        other=[k for k in keys if k!=key]
        by=defaultdict(list)
        for x in summaries:by[(x['policy'],tuple(x['configuration'][k] for k in other))].append(x)
        for (policy,fixed),xx in by.items():
            xx.sort(key=lambda x:x['configuration'][key])
            for a,b in zip(xx,xx[1:]):
                ra=groups[(tuple(a['configuration'].values()),policy)];rb=groups[(tuple(b['configuration'].values()),policy)]
                aa={r['parameters']['seed']:r for r in ra};bb={r['parameters']['seed']:r for r in rb}
                deltas=[bb[s]['kpi']['total_tons']-aa[s]['kpi']['total_tons'] for s in aa.keys()&bb.keys()]
                differences.append({'axis':key,'policy':policy,'from':a['configuration'],'to':b['configuration'],'paired_tons_delta':stats(deltas),'both_all_runs_qualified':a['qualified'] and b['qualified']})
    return {'groups':summaries,'resource_pareto':pareto,'conditional_cost_winners':winners,'axis_paired_differences':differences,'physical_violation_kind_counts':dict(Counter(v['kind'] for r in data['runs'] for v in r['physical_audit']['violations'])),'nonpositive_swap_arrivals':sum(r['kpi']['nonpositive_swap_arrivals'] for r in data['runs']),'cost_unit':'illustrative normalized units, not enterprise money','scope':'finite, specified-location resource configurations; not global siting or a universal resource ratio'}

def economic_boundaries(data):
    from select_configurations import PROFILE_BASE,cost
    groups=defaultdict(list)
    for r in data['runs']:groups[(identity(r),r['parameters']['policy'])].append(r)
    qualified={k:rr for k,rr in groups.items() if all(r['physical_audit']['passed'] for r in rr)}
    def units(r):
        p=r['parameters'];k=r['kpi'];h=p['shift_min']/60;q=k['total_tons']
        return {key:v/q for key,v in {'energy':k['equivalent_energy_kwh_assumed'],'vehicle_hour':h*p['truck_count'],'shovel_hour':h*p['shovel_count'],'station_hour':h*p['station_count'],'turnover_slot_hour':h*p['station_count']*p['battery_packs_per_station'],'swap_event':k['swap_count']}.items()}
    means={key:{c:statistics.mean(units(r)[c] for r in rr) for c in PROFILE_BASE} for key,rr in qualified.items()}
    out=[]
    for a,b in itertools.combinations(sorted(qualified),2):
        if a[1]!=b[1] and a[0]!=b[0]:continue
        delta={c:means[a][c]-means[b][c] for c in PROFILE_BASE}
        for varied in ['energy','vehicle_hour','turnover_slot_hour','swap_event']:
            slope=delta[varied]
            if abs(slope)<1e-12:continue
            other=sum(v*PROFILE_BASE[c] for c,v in delta.items() if c!=varied)
            threshold=-other/slope
            if threshold<=0 or not np.isfinite(threshold):continue
            out.append({'configuration_a':resource_tuple(a[0]),'configuration_b':resource_tuple(b[0]),'policy_a':a[1],'policy_b':b[1],'varied_price':varied,'break_even_value':threshold,'a_lower_unit_cost_when':f'{varied} '+('<' if slope>0 else '>')+f' {threshold:.12g}','unit_cost_difference_coefficients':delta,'other_prices':{c:v for c,v in PROFILE_BASE.items() if c!=varied}})
    return {'basis':'mean run-wise cost per total transported ton; not same coal/spoil output composition or enterprise tariff','qualified_policy_configurations':len(qualified),'reference_prices':PROFILE_BASE,'positive_single_price_crossings':out}

def figures(report):
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.sans-serif':['Microsoft YaHei','SimHei','DejaVu Sans'],'font.size':14,'axes.unicode_minus':False,'figure.dpi':160,'savefig.bbox':'tight'})
    figdir=OUT/'figures';figdir.mkdir(exist_ok=True)
    colors={'basic':'#667085','fixed_0p050':'#2b6ca3','ss_ambc':'#0b7e75','d3qn_mcf':'#a36c24'}
    if 'benchmark' in report:
        fig,axes=plt.subplots(1,2,figsize=(10,3.7));p=report['benchmark']['energy_1.0']['policies'];xx=np.arange(len(p))
        for ax,k,label in zip(axes,['total_tons','batch_count'],['总运输量 / 万t','MCF清空次数']):
            for i,(name,v) in enumerate(p.items()):
                x=v['metrics'][k]
                if x['mean'] is None:continue
                scale=10000 if k=='total_tons' else 1
                ax.bar(i,x['mean']/scale,color=colors[name],width=.6);ax.errorbar(i,x['mean']/scale,yerr=(x['ci95'][1]-x['mean'])/scale,color='black',capsize=4)
            ax.set_xticks(xx,[NAMES[k].replace('固定0.050 min MCF','固定MCF') for k in p],rotation=12);ax.set_ylabel(label);ax.spines[['right','top']].set_visible(False)
        axes[1].set_title('Basic不调用MCF\n留空不表示零开销',fontsize=13,pad=12)
        fig.tight_layout();fig.savefig(figdir/'normal_four_policies.png');plt.close(fig)
        fig,axes=plt.subplots(1,2,figsize=(10,3.7))
        for name in ['fixed_0p050','ss_ambc','d3qn_mcf']:
            xx=[.9,1.,1.1];yy=[report['benchmark'][f'energy_{v}']['policies'][name] for v in xx]
            for ax,k in zip(axes,['swap_arrival_soc_min_pct','unreturned_trucks']):
                ax.errorbar(xx,[p['metrics'][k]['mean'] for p in yy],yerr=[p['metrics'][k]['ci95'][1]-p['metrics'][k]['mean'] for p in yy],marker='o',capsize=3,label=NAMES[name],color=colors[name]);ax.set_xticks(xx);ax.set_xlabel('规划能耗 / 执行参考');ax.spines[['right','top']].set_visible(False)
        axes[0].axhline(19,color='gray',ls='--',lw=1);axes[0].set_ylabel('每次最低到站SOC宏平均 / %');axes[1].set_ylabel('未返场车辆宏平均');axes[1].legend(fontsize=12);fig.tight_layout();fig.savefig(figdir/'energy_bias_soc_return.png');plt.close(fig)
        data=read('benchmark');fig,ax=plt.subplots(figsize=(6.6,3.8))
        for name in ['fixed_0p050','ss_ambc','d3qn_mcf']:
            x=sorted(r['kpi']['swap_arrival_soc_min_pct'] for r in data['runs'] if r['group']=='energy_0.9' and r['parameters']['policy']==name)
            ax.step(x,np.arange(1,len(x)+1)/len(x),where='post',label=NAMES[name],color=colors[name])
        ax.axvline(19,color='gray',ls='--',lw=1);ax.set_xlabel('单次运行最低到站SOC / %');ax.set_ylabel('20次运行经验累计比例');ax.legend(fontsize=11);ax.spines[['right','top']].set_visible(False);fig.tight_layout();fig.savefig(figdir/'underestimate_minimum_soc_ecdf.png');plt.close(fig)
    if 'fleet' in report:
        fig,axes=plt.subplots(1,2,figsize=(10,4))
        for policy,res in report['fleet'].items():
            pts=res['points'];xx=[p['truck_count'] for p in pts]
            for ax,k,scale in [(axes[0],'total_tons',10000),(axes[1],'swap_queue_min',1000)]:
                ax.plot(xx,[p['metrics'][k]['mean']/scale for p in pts],'-o',label=NAMES[policy],color=colors[policy])
                ax.fill_between(xx,[p['metrics'][k]['ci95'][0]/scale for p in pts],[p['metrics'][k]['ci95'][1]/scale for p in pts],alpha=.12,color=colors[policy])
                for n,p in zip(xx,pts):
                    if p['physical_complete_passed']!=p['n']:ax.scatter(n,p['metrics'][k]['mean']/scale,marker='x',s=85,color='red',zorder=4)
                ax.set_xlabel('车辆数');ax.spines[['right','top']].set_visible(False)
        axes[0].plot([],[],ls='none',marker='x',color='red',label='存在未完成运行')
        axes[0].set_ylabel('总运输量 / 万t');axes[1].set_ylabel('换电等待 / 千truck-min');axes[0].legend(fontsize=12);fig.tight_layout();fig.savefig(figdir/'fleet_response.png');plt.close(fig)
    if 'grid' in report:
        gg=report['grid']['groups'];fig,axes=plt.subplots(2,3,figsize=(11,6.5),sharex=True,sharey=True)
        heatq=[x['metrics']['total_tons']['mean']/10000 for x in gg if x['configuration']['shovel_count']==10]
        vmin=float(np.floor(min(heatq)));vmax=float(np.ceil(max(heatq)))
        for row,policy in enumerate(['fixed_0p050','ss_ambc']):
            for col,b in enumerate([3,5,10]):
                ax=axes[row,col];points=[x for x in gg if x['policy']==policy and x['configuration']['battery_packs_per_station']==b and x['configuration']['shovel_count']==10]
                data=np.array([[next(x['metrics']['total_tons']['mean']/10000 for x in points if x['configuration']['truck_count']==n and x['configuration']['station_count']==s) for n in [60,100,160,220]] for s in [3,4,5]])
                im=ax.imshow(data,origin='lower',aspect='auto',cmap='Blues',vmin=vmin,vmax=vmax)
                for i,s in enumerate([3,4,5]):
                    for j,n in enumerate([60,100,160,220]):
                        x=next(x for x in points if x['configuration']['truck_count']==n and x['configuration']['station_count']==s)
                        ax.text(j,i,f'{data[i,j]:.2f}'+(' *' if not x['qualified'] else ''),ha='center',va='center',color='white' if data[i,j]>(vmin+vmax)/2 else 'black',fontsize=13)
                short='固定MCF' if policy=='fixed_0p050' else 'SS-AMBC'
                ax.set_xticks(range(4),[60,100,160,220]);ax.set_yticks(range(3),[3,4,5]);ax.set_title(f'{short}  每站{b}名额',fontsize=13)
                if row==1:ax.set_xlabel('车辆数')
                if col==0:ax.set_ylabel('换电站数')
        fig.subplots_adjust(right=.88,hspace=.4,wspace=.2);cax=fig.add_axes([.91,.16,.018,.65]);fig.colorbar(im,cax=cax,label='总运输量 / 万t');fig.text(.1,-.01,'10台电铲切面；*表示并非所有探索种子均通过完整执行检查。',fontsize=12);fig.savefig(figdir/'resource_surface.png');plt.close(fig)

def main():
    result={'schema':'operations-analysis.v3','statistical_unit':'paired random-seed runs; event distributions descriptive only','model_sha256':None}
    stages={s:read(s) for s in ['benchmark','fleet','grid','confirmation','crosscheck']}
    hashes={d['design']['model_sha256'] for d in stages.values() if d}
    assert len(hashes)<=1,'Different frozen versions must not be pooled'
    result['model_sha256']=next(iter(hashes),None)
    allruns={}
    for stage,d in stages.items():
        if not d:continue
        for r in d['runs']:allruns[(r['parameters_sha256'],r['model_sha256'])]=r
        if stage=='benchmark':result['benchmark']=benchmark(d);result['previous_version_comparison']=compare_previous(d)
        elif stage=='fleet':result['fleet']=fleet(d)
        else:result[stage]=resource_analysis(d)
    result['stage_counts']={s:d['run_count'] for s,d in stages.items() if d};result['unique_runs']=len(allruns)
    result['unique_physical_passes']=sum(r['physical_audit']['passed'] for r in allruns.values())
    result['unique_margin_passes']=sum(r['audit']['passed'] for r in allruns.values())
    # Distinguish a replay count-tolerance edge from physical depletion or collision.
    from replay_io import load
    boundary=[]
    for r in allruns.values():
        if not any(v['kind']=='swap_event_count_mismatch' for v in r['audit']['violations']):continue
        log=load(W/r['replay_file']);end=log['shift_min']
        boundary.append({'parameters':r['parameters'],'replay_file':r['replay_file'],'violations':r['physical_audit']['violations'],'strictly_completed_swap_events':len(log['swap_events']),'swapping_traces_within_auditor_0p01_min_tolerance':sum(t['state']=='swapping' and t['end']<=end+.01 for t in log['trace_segments']),'near_shift_boundary_swaps':[{k:t[k] for k in ['truck_id','start','end','state']} for t in log['trace_segments'] if t['state']=='swapping' and abs(t['end']-end)<.02],'has_independent_not_returned_violation':any(v['kind']=='not_returned' for v in r['physical_audit']['violations']),'note':'Engine counts strictly completed swaps; replay checker uses 0.01-min tolerance. Report separately, never as an additional depletion or resource collision; original audit unchanged.'})
    result['swap_count_boundary_diagnostics']=boundary
    if stages['confirmation']:
        combined=stages['confirmation']['runs']+(stages['crosscheck']['runs'] if stages['crosscheck'] else [])
        result['confirmation_paired_by_configuration']={str(res):[paired([r for r in combined if identity(r)==res],a,b) for a,b in [('ss_ambc','fixed_0p050'),('d3qn_mcf','fixed_0p050'),('ss_ambc','d3qn_mcf')]] for res in sorted({identity(r) for r in combined})}
        result['confirmed_economic_pool']=resource_analysis({'runs':combined})
        result['economic_break_even']=economic_boundaries({'runs':combined})
    if stages['benchmark']:
        diagnostic=OUT/'benchmark_diagnostics.json'
        if not diagnostic.exists():diagnostic.write_text(json.dumps(diagnostics(stages['benchmark']),ensure_ascii=False,indent=2),encoding='utf-8')
    (OUT/'study_analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    figures(result)
    print(json.dumps({'stages':result['stage_counts'],'unique_runs':len(allruns),'output':str(OUT)},ensure_ascii=False))

if __name__=='__main__':main()

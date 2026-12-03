"""Read-only seven-policy comparison of the frozen spoil transfer."""
from collections import defaultdict
from pathlib import Path
import json,statistics as st,math
import study as s

KEYS=['total_tons','spoil_tons','coal_tons','completed_trips','avg_shovel_utilization_pct',
 'swap_count','preventive_swap_count','forced_swap_count','swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct',
 'load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','empty_distance_km','equivalent_kwh_per_t',
 'unit_example_cost','decision_time_mean_ms','decision_time_p95_ms','decision_time_total_ms','batch_count',
 'mean_batch_size','mean_batch_window_min','mean_return_clock_min','returns_before1200','last_production_clock',
 'unreturned_trucks','low_soc_events','post_assignment_repairs','late_swaps','late_zero_job_swaps','post_swap_jobs_1050_1170']

def enrich(row,replay,policy):
    from replay_io import load
    from joint_fields import SPEC
    from src.independent_audit import audit_serialized_log
    import frozen_engine
    assert s.sha(replay)==row['replay_sha256']
    assert row['parent_model_sha256']==s.ENGINE.table_hash
    p=row['parameters'];assert [p[k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']]==[100,10,5,5]
    assert p['seed'] in s.TEST and p['shift_min']==1260
    z=load(replay);assert all(z['scenario'][k]==v for k,v in SPEC.items())
    assert z['scenario']['material_scope']=='spoil_only' and z['scenario']['nominal_battery_capacity_kwh']==800
    assert z['scenario']['ideal_execution_guard'] is False
    assert all(x['material']=='spoil' for x in z['production_events'])
    legal_dumps={x['id']:x['material'] for x in frozen_engine.legacy.RESOURCE_LAYOUT['dumps']}
    assert all(legal_dumps.get(x['dump_id'])=='spoil' for x in z['production_events'])
    audit=audit_serialized_log(z,s.ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==row['audit']
    k=dict(row['kpi']);assert k['coal_tons']==0 and k['total_tons']==k['spoil_tons']
    assert k['total_tons']==sum(x['payload_t'] for x in z['production_events'] if x['time']<=1260)
    soc=[v['soc_pct'] for v in z['swap_arrival_events']]
    assert abs(min(soc)-k['swap_arrival_soc_min_pct'])<1e-9
    assert abs(st.mean(soc)-k['swap_arrival_soc_mean_pct'])<1e-9
    for v in z['charging_events']:assert abs(v['charge_minutes']-75*(1-max(0,min(100,v['arrival_soc_pct']))/100))<1e-8
    k['unit_example_cost']=(k['equivalent_energy_kwh_assumed']+45150+20*k['swap_count'])/k['total_tons']
    k['mean_return_clock_min']=st.mean(v['time'] for v in z['return_events'])
    k['returns_before1200']=sum(v['time']<1200 for v in z['return_events'])
    jobs=defaultdict(list);traces=defaultdict(list)
    for v in z['production_events']:jobs[v['truck_id']].append(v['time'])
    for v in z['trace_segments']:traces[v['truck_id']].append(v)
    k['last_production_clock']=st.mean(max(jobs[v['truck_id']],default=0) for v in z['return_events'])
    k['late_swaps']=0;k['late_zero_job_swaps']=0;k['post_swap_jobs_1050_1170']=0
    for tid,values in traces.items():
        swaps=sorted((v for v in values if v['state']=='swapping'),key=lambda v:v['end'])
        for i,v in enumerate(swaps):
            until=swaps[i+1]['start'] if i+1<len(swaps) else 1260.001
            n=sum(v['end']-.002<t<until for t in jobs[tid])
            if 1050<=v['end']<1170:k['post_swap_jobs_1050_1170']+=n
            if v['end']>=1170:k['late_swaps']+=1;k['late_zero_job_swaps']+=n==0
    k.setdefault('post_assignment_repairs',0)
    return dict(policy=policy,seed=p['seed'],kpi={key:k.get(key) for key in KEYS},
      audit_passed=audit['passed'],audit=audit,elapsed_seconds=row['elapsed_seconds'],
      shovel_jobs=k['shovel_jobs'],chain_diagnostics=k.get('chain_diagnostics',{}),
      cumulative_tons={str(t):sum(v['payload_t'] for v in z['production_events'] if v['time']<=t) for t in [0,210,420,630,840,1050,1170,1260]},
      source_replay=str(replay),replay_sha256=row['replay_sha256'])

def paired(new,old,key):
    from scipy.stats import t,ttest_rel
    index={r['seed']:r for r in old};values=[r['kpi'][key]-index[r['seed']]['kpi'][key] for r in new]
    mu=st.mean(values);sd=st.stdev(values);half=float(t.ppf(.975,19))*sd/math.sqrt(20)
    p=float(ttest_rel([r['kpi'][key] for r in new],[index[r['seed']]['kpi'][key] for r in new]).pvalue) if sd else 1. if mu==0 else 0.
    return dict(mean_difference=mu,ci95=[mu-half,mu+half],positive=sum(v>0 for v in values),
      equal=sum(v==0 for v in values),negative=sum(v<0 for v in values),p_two_sided=p)

def main():
    s.init();d=s.freeze()
    paths=sorted((s.R/'formal').glob('*.json'));assert len(paths)==20,'Wait for all 20 frozen runs'
    rows=[]
    for p in paths:
        r=s.read(p);assert r['design_sha256']==s.sha(s.R/'design.json')
        assert r['parameters']['chain_method_spec']==d['spec']
        assert r['parameters']['policy_config_sha256']==d['mixed_config_sha256']
        assert r['parameters_sha256']==s.digest(r['parameters'])
        assert sum(r['kpi']['accepted_material_commitments'].values())==r['kpi']['transport_assignments']
        rows.append(enrich(r,s.R/r['replay_file'],'r14'))
    assert sorted(r['seed'] for r in rows)==s.TEST
    groups={'r14':rows}
    cache=s.R/'baseline_replay_checks.json'
    cached=s.read(cache) if cache.exists() else {}
    if (cached.get('analysis_sha256')==s.sha(Path(__file__))
        and cached.get('physical_model_sha256')==s.ENGINE.table_hash
        and cached.get('baseline_archive_sha256')==d['baseline_archive_sha256']):
        for policy,items in cached['rows'].items():
            for r in items:assert s.sha(r['source_replay'])==r['replay_sha256']
            groups[policy]=items
    else:
        for r in s.read(s.HIST/'formal/spoil.json')['runs']:
            groups.setdefault(r['label'],[]).append(enrich(r,s.HIST/r['replay_file'],r['label']))
    summary={}
    for name,items in groups.items():
        assert len(items)==20 and sorted(x['seed'] for x in items)==s.TEST
        summary[name]=dict(n=20,audit_passed=sum(x['audit_passed'] for x in items),
          means={key:st.mean(r['kpi'][key] for r in items if r['kpi'][key] is not None)
            if any(r['kpi'][key] is not None for r in items) else None for key in KEYS},
          worst_arrival_soc_pct=min(r['kpi']['swap_arrival_soc_min_pct'] for r in items),
          elapsed_seconds_mean=st.mean(r['elapsed_seconds'] for r in items),
          cumulative_tons={t:st.mean(r['cumulative_tons'][t] for r in items) for t in items[0]['cumulative_tons']},
          shovel_jobs={sid:st.mean(r['shovel_jobs'].get(sid,0) for r in items) for sid in items[0]['shovel_jobs']})
    comparison={name:{key:paired(rows,items,key) for key in ['total_tons','unit_example_cost','swap_arrival_soc_min_pct','swap_count','empty_distance_km']}
      for name,items in groups.items() if name!='r14'}
    ordered=sorted(d['primary_comparisons'],key=lambda x:comparison[x]['total_tons']['p_two_sided'])
    previous=0.
    for i,name in enumerate(ordered):
        previous=max(previous,min(1.,(len(ordered)-i)*comparison[name]['total_tons']['p_two_sided']))
        comparison[name]['total_tons']['holm_adjusted_p_primary']=previous
    result=dict(schema='r14-spoil-transfer-analysis.v1',complete_20=True,summary=summary,paired=comparison,
      rows=groups,baseline_new_runs=0,no_retraining=True,no_parameter_selection=True,
      design_sha256=s.sha(s.R/'design.json'),analysis_sha256=s.sha(Path(__file__)),
      baseline_archive_unchanged=s.sha(s.HIST/'formal/spoil.json')==d['baseline_archive_sha256'])
    assert result['baseline_archive_unchanged']
    s.write(s.R/'analysis.json',result)
    report(result)
    print(json.dumps(dict(complete_20=True,summary=summary,paired=comparison),ensure_ascii=False))

def report(a):
    g={p:v['means'] for p,v in a['summary'].items()};n=g['r14'];alns=g['alns']
    out=['# R14冻结参数全剥离直接验证','',
      '## 主要结果','',
      '本轮只运行冻结R14的20个既有配对种子；六种参照方法全部读取同口径归档。资源为100辆电牛145、10台剥离电铲、5座换电站、每站5个电池周转名额，班次1260分钟。没有重新训练、筛选参数或根据剥离结果修改算法。','',
      '| 方法 | 平均剥离量 t | 电铲利用率 % | 每运行最低到站SOC均值 % | 全部运行最差到站SOC % | 示例费用 元/t | 审计 |',
      '|---|---:|---:|---:|---:|---:|---:|']
    for p in s.NAMES:
        k=g[p];v=a['summary'][p]
        out.append(f"| {s.NAMES[p]} | {k['total_tons']:,.0f} | {k['avg_shovel_utilization_pct']:.2f} | {k['swap_arrival_soc_min_pct']:.3f} | {v['worst_arrival_soc_pct']:.3f} | {k['unit_example_cost']:.4f} | {v['audit_passed']}/20 |")
    out+=['','结果判断：']
    for p in ['alns','ss_ambc_b','fixed_1min','basic']:
        out.append(f"- 相对{s.NAMES[p]}，平均运输量变化{100*(n['total_tons']/g[p]['total_tons']-1):+.2f}%，单位示例费用变化{100*(n['unit_example_cost']/g[p]['unit_example_cost']-1):+.2f}%。")
    strongest=max((p for p in g if p!='r14'),key=lambda p:g[p]['total_tons'])
    out+=['',('新版平均运量超过本轮全部参照方法，但优势仍限于当前冻结配置和种子。' if n['total_tons']>g[strongest]['total_tons'] else f"新版没有超过平均运量最高的参照方法{s.NAMES[strongest]}，因此不能称其在全剥离工况下全面更优。"),
      '单位费用下降与运输量下降若同时发生，代表生产与费用之间的取舍，不是已经证明企业利润提高。缺少收入和最低作业量约束时，不推荐仅按单位费用选择唯一最经济方案。']
    out+=['','## 配对差值','', '| 参照 | 新版运量变化 % | 平均差 t | 描述性95%区间 t | 高于/相同/低于 | 主比较Holm校正p |','|---|---:|---:|---:|---:|---:|']
    for p,v in a['paired'].items():
        x=v['total_tons'];ci=x['ci95'];hp=x.get('holm_adjusted_p_primary')
        out.append(f"| {s.NAMES[p]} | {100*(n['total_tons']/g[p]['total_tons']-1):+.2f} | {x['mean_difference']:,.0f} | [{ci[0]:,.0f}, {ci[1]:,.0f}] | {x['positive']}/{x['equal']}/{x['negative']} | {hp:.6g} |" if hp is not None else f"| {s.NAMES[p]} | {100*(n['total_tons']/g[p]['total_tons']-1):+.2f} | {x['mean_difference']:,.0f} | [{ci[0]:,.0f}, {ci[1]:,.0f}] | {x['positive']}/{x['equal']}/{x['negative']} | 补充比较 |")
    out+=['','区间和检验以运行种子为单位。主要运量比较为ALNS、固定1分钟MCF、原SS-AMBC-B及Basic，四项采用Holm控制；GA和VNS为补充比较。沿用既有种子，结果不等于全新独立确认性试验；区间包含零不能证明等效。','',
      '## 等待 补能和计算开销','', '| 指标 | R14 | ALNS | 固定1分钟MCF | 原SS-AMBC-B | Basic |','|---|---:|---:|---:|---:|---:|']
    for key,label in [('swap_count','换电次数'),('load_queue_min','装载排队 车min'),('dump_queue_min','卸载排队 车min'),('swap_queue_min','换电排队 车min'),('dispatch_hold_min','调度待命 车min'),('empty_distance_km','空驶距离 km'),('mean_return_clock_min','平均返场时刻 min'),('last_production_clock','车辆末次运输完成平均时刻 min'),('late_zero_job_swaps','1170分钟后完成换电但无后续生产的次数'),('decision_time_mean_ms','平均单次决策 ms'),('decision_time_p95_ms','运行P95决策时长均值 ms'),('decision_time_total_ms','累计决策时长 ms')]:
        out.append('| '+label+' | '+' | '.join(f'{g[p][key]:,.2f}' for p in ['r14','alns','fixed_1min','ss_ambc_b','basic'])+' |')
    out+=['','费用口径为容量换算电量按1元/kWh、换电服务20元/次及每班45150元固定示例费用，服务费不含电费。不是实测电表费用或企业真实利润。计算耗时受并发负载影响，且未扣减仿真生产时间，不作为严格同机延迟基准。','',
      '## 运行过程与工作面分布','',
      '| 指标 | R14 | ALNS | 原SS-AMBC-B |','|---|---:|---:|---:|']
    for key,label in [('mean_batch_size','平均批量 辆'),('mean_batch_window_min','平均聚合时长 min'),('post_swap_jobs_1050_1170','1050至1170分钟完成换电后的生产趟次'),('late_swaps','1170分钟后换电次数')]:
        out.append('| '+label+' | '+' | '.join(f'{g[p][key]:,.3f}' for p in ['r14','alns','ss_ambc_b'])+' |')
    out+=['','| 时间段 | R14运输量 t | ALNS t | 原SS-AMBC-B t |','|---|---:|---:|---:|']
    def period(p,lo,hi):return a['summary'][p]['cumulative_tons'][str(hi)]-a['summary'][p]['cumulative_tons'][str(lo)]
    for lo,hi in [(0,1050),(1050,1170),(1170,1260)]:
        out.append(f'| {lo}至{hi} min | '+' | '.join(f'{period(p,lo,hi):,.0f}' for p in ['r14','alns','ss_ambc_b'])+' |')
    out+=['','| 电铲 | R14趟次 | ALNS趟次 | 原SS-AMBC-B趟次 |','|---|---:|---:|---:|']
    for sid in a['summary']['r14']['shovel_jobs']:
        out.append('| '+sid+' | '+' | '.join(f"{a['summary'][p]['shovel_jobs'][sid]:,.2f}" for p in ['r14','alns','ss_ambc_b'])+' |')
    out+=['',f"相对原B，新版在1050分钟前累计运输量差为{period('r14',0,1050)-period('ss_ambc_b',0,1050):+,.0f} t，最后210分钟的运输量差为{period('r14',1050,1260)-period('ss_ambc_b',1050,1260):+,.0f} t。应据此区分前中期任务组织与班末退出，不能把全部差异都归到返场。",'',
      f"新版卸载排队累计为{n['dump_queue_min']:,.1f}车min，原B为{g['ss_ambc_b']['dump_queue_min']:,.1f}车min；空驶距离分别为{n['empty_distance_km']:,.1f}和{g['ss_ambc_b']['empty_distance_km']:,.1f} km。更短的空驶并不必然带来更高产量，应检查卸载竞争和不同工作面的供车分布。以上为过程关联，未做单模块消融，不能证明某一算子单独造成差异。",'',
      '## 冻结迁移与解释边界','',
      '方法源码、120分钟前瞻、最多两次生产/四个动作、四分支候选、完整任务奖励、最多32次共同日历交换、换电后软承接和班末最多连续30分钟待命均保持混合工况最终R14设置。使用的配置也是混合工况原配置，而非换成剥离工况重新调优的配置。当前触发器是规则，不调用D3QN推断。','',
      '参照方法使用各自在旧验证阶段选定并冻结的配置，其中原SS-AMBC-B包含此前针对剥离情景选定的配置。本轮检验的是R14不经场景内调参的直接迁移，不是所有方法具有相同训练或调参成本的比较。','',
      '采用既有全剥离矿区模型，不是仅将混合场景的煤标签改为土。新旧方法的全剥离环境散列完全一致。常态波动为道路实际时间±10%、独立道路点预测±5%、能耗点预测±10%，装卸和换电服务各±10%；无SOC观测误差、充电噪声、故障或封路。充电按0到100%参考75分钟确定性线性计算。','',
      '本轮只能评价最终方法整体的冻结迁移表现，不能单独识别每个模块的因果贡献，也不能从固定资源配置推断全局经济最优或系统运力上限。若未超过某一基线，保留该结果，不追加针对本测试集的调参。','',
      '全剥离工程回放还进行了未来真实道路及服务采样注毒检查，检查规划期间是否改写真实车辆和资源状态，并与原工程回放逐项核对确定性。该检查用于验证信息边界，不作为额外的生产比较样本。','',
      '## 可用于论文的表述','',
      f"在既有全剥离运输情景下，将煤剥混合工况确定的R14方法及参数保持冻结，开展100辆矿车、10台电铲、5座换电站和每站5个电池周转名额的20种子配对比较。新方法平均完成剥离运输{n['total_tons']:,.0f} t，ALNS为{alns['total_tons']:,.0f} t，差异为{100*(n['total_tons']/alns['total_tons']-1):+.2f}%。新方法独立回放审计通过{a['summary']['r14']['audit_passed']}/20次，逐运行最低到站SOC均值为{n['swap_arrival_soc_min_pct']:.3f}%，20次运行中的最低值为{a['summary']['r14']['worst_arrival_soc_pct']:.3f}%。该比较保持原有运行波动及安全约束，不进行场景内重新训练或参数选择。",'',
      '## 二十个种子的运量','', '| 种子 | R14 t | ALNS t | 固定1分钟MCF t | 原SS-AMBC-B t | R14审计 |','|---|---:|---:|---:|---:|---:|']
    index={p:{r['seed']:r for r in rows} for p,rows in a['rows'].items()}
    for seed in s.TEST:
        out.append('| '+str(seed)+' | '+' | '.join(f"{index[p][seed]['kpi']['total_tons']:,.0f}" for p in ['r14','alns','fixed_1min','ss_ambc_b'])+' | '+('通过' if index['r14'][seed]['audit_passed'] else '未通过')+' |')
    (s.DEST/'全剥离直接验证分析.md').write_text('\n'.join(out)+'\n',encoding='utf8')

if __name__=='__main__':main()

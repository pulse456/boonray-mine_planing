"""Read completed diagnostic records; never execute simulation or training."""
from pathlib import Path
import json, math, statistics as st, hashlib
from collections import defaultdict
from scipy.stats import t, ttest_1samp
import study as s

LABELS={'S_S':'轻量分配＋原释放','F_S':'完整协调＋原释放',
        'S_M':'轻量分配＋既有混合释放','F_M':'完整协调＋既有混合释放'}
KEYS=['total_tons','avg_shovel_utilization_pct','swap_count','swap_arrival_soc_min_pct',
      'swap_arrival_soc_mean_pct','load_queue_min','dump_queue_min','swap_queue_min',
      'dispatch_hold_min','empty_distance_km','decision_time_total_ms','mean_batch_size',
      'mean_batch_window_min','unit_example_cost','gate_wait_share','return_before1170',
      'late_zero_job_swaps','engine_elapsed_seconds']

def paired(a,b,key):
    aa={r['parameters']['seed']:r['metrics'][key] for r in a}
    bb={r['parameters']['seed']:r['metrics'][key] for r in b}
    assert sorted(aa)==sorted(bb)==s.SEEDS
    values=[aa[i]-bb[i] for i in s.SEEDS]
    return contrast(values)

def contrast(values):
    n=len(values);m=st.mean(values);sd=st.stdev(values)
    half=float(t.ppf(.975,n-1))*sd/math.sqrt(n)
    if sd==0:p=1. if m==0 else 0.
    else:p=float(ttest_1samp(values,0).pvalue)
    return dict(n=n,mean=m,ci95=[m-half,m+half],p=p,
                positive=sum(x>0 for x in values),negative=sum(x<0 for x in values))

def enrich(row,root):
    import sys
    sys.path[:0]=[str(s.PARENT/'spoil'),str(s.PARENT)]
    from replay_io import load
    replay=Path(row.get('original_replay_file') or root/row['replay_file'])
    assert s.sha(replay)==row['replay_sha256']
    log=load(replay)
    metrics={k:row['kpi'].get(k) for k in KEYS}
    metrics['engine_elapsed_seconds']=row['elapsed_seconds']
    k=row['kpi'];metrics['unit_example_cost']=(k['equivalent_energy_kwh_assumed']+45150+20*k['swap_count'])/k['total_tons']
    gate=k['trigger_observations'];q=gate['d3qn_q_count']
    metrics['gate_wait_share']=gate['d3qn_wait_count']/q if q else 0.
    metrics['return_before1170']=sum(e['time']<1170 for e in log['return_events'])
    production=defaultdict(list);swaps=defaultdict(list)
    for e in log['production_events']:production[e['truck_id']].append(e['time'])
    for e in log['trace_segments']:
        if e['state']=='swapping':swaps[e['truck_id']].append(e['end'])
    zero=0
    for tid,ends in swaps.items():
        ends.sort()
        for i,at in enumerate(ends):
            if at<1170:continue
            until=ends[i+1] if i+1<len(ends) else 1260.001
            zero+=not any(at-.002<x<until for x in production[tid])
    metrics['late_zero_job_swaps']=zero
    assert all(metrics[key] is not None for key in KEYS)
    return dict(parameters=row['parameters'],metrics=metrics,audit=row['audit'],
                gate=gate,q_diagnostic=k.get('simplification_diagnostic'),
                components=k.get('chain_diagnostics'),source_replay=str(replay),
                source_replay_sha256=row['replay_sha256'])

def main():
    design=s.read(s.R/'design.json');new=s.read(s.R/'completed.json')['runs']
    assert len(new)==60
    groups={'S_S':[enrich(r,s.OLD) for r in s.read(s.R/'archive_S_S.json')['runs']]}
    for name in s.METHODS:
        rows=[r for r in new if r['label']==name]
        assert sorted(r['parameters']['seed'] for r in rows)==s.SEEDS
        assert all(r['design_sha256']==s.sha(s.R/'design.json') for r in rows)
        groups[name]=[enrich(r,s.R) for r in rows]
    summary={name:dict(n=len(rows),audits=sum(r['audit']['passed'] for r in rows),
        mean={key:st.mean(r['metrics'][key] for r in rows) for key in KEYS},
        worst_min_arrival_soc=min(r['metrics']['swap_arrival_soc_min_pct'] for r in rows),
        gate_totals={key:sum(r['gate'][key] for r in rows) for key in rows[0]['gate']}) for name,rows in groups.items()}
    for name,rows in groups.items():
        component_keys=sorted({k for r in rows for k in (r['components'] or {})})
        summary[name]['component_means']={k:st.mean((r['components'] or {}).get(k,0) for r in rows) for k in component_keys}
        qs=[r['q_diagnostic']['q_summary'] for r in rows if r['q_diagnostic']]
        summary[name]['q_diagnostic_totals']={k:sum(q.get(k,0) for q in qs) for k in sorted({k for q in qs for k in q})}
    # Five predeclared factorial contrasts form one Holm family. These tests
    # are diagnostic on previously viewed seeds, not selection-adjusted claims.
    pairs={'full_at_original_release':('F_S','S_S'),
           'full_at_mixed_release':('F_M','S_M'),
           'release_at_short':('S_M','S_S'),
           'release_at_full':('F_M','F_S')}
    contrasts={name:paired(groups[a],groups[b],'total_tons') for name,(a,b) in pairs.items()}
    by={name:{r['parameters']['seed']:r['metrics']['total_tons'] for r in rows} for name,rows in groups.items()}
    interaction=[(by['F_M'][i]-by['F_S'][i])-(by['S_M'][i]-by['S_S'][i]) for i in s.SEEDS]
    contrasts['interaction']=contrast(interaction)
    prev=0.
    for name in sorted(contrasts,key=lambda n:contrasts[n]['p']):
        rank=sum(contrasts[n]['p']<contrasts[name]['p'] for n in contrasts)
        adjusted=min(1.,(len(contrasts)-rank)*contrasts[name]['p'])
        prev=max(prev,adjusted);contrasts[name]['p_holm']=prev
    metric_differences={name:{key:paired(groups[name],groups['S_S'],key) for key in KEYS}
                        for name in s.METHODS}
    # Baseline means are reused from the existing archived evidence. They are
    # contextual comparisons, not additional runs or additional primary tests.
    evidence=s.read(s.ROOT/'paper_reconstruct_20261023/evidence.json')['spoil']['summary']
    baseline={name:evidence[name]['mean'] for name in ['basic','fixed_1min','alns','ga']}
    result=dict(design=design,new_formal_runs=60,archived_S1_runs=20,baseline_new_runs=0,
        training_runs=0,summary=summary,factorial_contrasts=contrasts,
        differences_to_archived_S1=metric_differences,archived_baseline_means=baseline,
        groups=groups,no_manuscript_modifications=True,
        inference='Previously viewed fixed20 frozen diagnostic; release factor includes a deterministic WAIT bias and window rule, not neural retraining')
    s.write(s.R/'analysis.json',result)
    md=['# 纯剥离简化机制诊断结果','','## 研究范围','',
        '全剥离100/10/5/5、1260 min、固定种子20885001—20885020。保留完整joint-routine.v1波动、原安全约束和充电模型。原S1的20次运行复用，只新增三种机制组合各20次；没有重新训练或重跑Basic、固定1分钟MCF、ALNS、GA。所有结果均保留，论文文件未修改。','',
        '本试验不是对所有参数重新寻优，也不是新的独立确认。所有格子统一使用原纯剥离S1的冻结网络权重；归档煤剥混合和纯剥离实际保存的权重不同。本轮只控制纯剥离这一套权重，排除网络切换造成的混淆。','',
        '完整协调包开启既有120 min/两循环前瞻、到达时刻共同日历、持续意向与最多32次任务交换，前瞻提早系数取既有混合L2的2000；原释放参数保留原有效窗口函数、0.430226 min上限和零WAIT偏置；混合释放参数使用既有1 min上限、线性班末收缩和公共工况WAIT偏置0.5。其他S1参数保持相同。','',
        '释放因素包含人为设定的偏置和等待上限，因此WAIT增加本身不能作为学习贡献证据。完整协调因素也包含其依赖机制，不能把其效果分别归因于每个子模块。','',
        '## 四格主要结果','',
        '|配置|平均运量 t|电铲利用率 %|换电次数|平均运行最低到站SOC %|最差到站SOC %|WAIT比例 %|批量|等待窗口 min|单位条件费用|审计|',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
    for name in ['S_S','F_S','S_M','F_M']:
        v=summary[name];m=v['mean']
        md.append(f'|{LABELS[name]}|{m["total_tons"]:,.0f}|{m["avg_shovel_utilization_pct"]:.2f}|{m["swap_count"]:.2f}|{m["swap_arrival_soc_min_pct"]:.3f}|{v["worst_min_arrival_soc"]:.3f}|{100*m["gate_wait_share"]:.3f}|{m["mean_batch_size"]:.3f}|{m["mean_batch_window_min"]:.4f}|{m["unit_example_cost"]:.4f}|{v["audits"]}/20|')
    md+=['','WAIT比例是各次运行中D3QN评分决策的WAIT比例的平均；不包括确定性覆盖，不能等同于全部事件的等待比例。SOC统计以每次班次最低换电到站SOC为单位，费用沿用既有条件口径。','',
        '## 配对机制差异','',
        '|预先定义的对照|运量配对差 t|95%区间 t|Holm p（五项）|','|---|---:|---|---:|']
    for name,v in contrasts.items():md.append(f'|{name}|{v["mean"]:,.0f}|[{v["ci95"][0]:,.1f}, {v["ci95"][1]:,.1f}]|{v["p_holm"]:.4g}|')
    md+=['','统计单位为种子运行。固定集合曾在开发中被查看，区间和p值仅用于本次机制诊断，不修正过去的模型选择影响。','',
        '交互项是差中之差，不是完整组合相对原S1的增益。如果交互项为正而完整组合仍低于原S1，只能说明两因素的影响不是简单相加，不能将其写成新组合实现增产或学习协同收益已经成立。','',
        '## 等待、空驶与计算诊断','',
        '|配置|装载等待 车·min|卸载等待 车·min|换电等待 车·min|调度滞留 车·min|空驶 km|提前1170 min前返场 车|班末无后续生产换电 次|累计清批计时 s|内核运行 wall s|',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for name in ['S_S','F_S','S_M','F_M']:
        m=summary[name]['mean'];values=[m[k] for k in ['load_queue_min','dump_queue_min','swap_queue_min','dispatch_hold_min','empty_distance_km','return_before1170','late_zero_job_swaps']]+[m['decision_time_total_ms']/1000,m['engine_elapsed_seconds']]
        md.append('|'+LABELS[name]+'|'+'|'.join(f'{v:,.2f}' for v in values)+'|')
    md+=['','原S1来自归档，三个新格子以统一并行设置运行，累计机器耗时只作计算诊断，不据此主张严格实时速度排名。既有decision_time_total_ms的计时段围绕clear_batch，不包括门控Q值与特征的全部计算；故这里称为清批计时，并另列包含环境推进、门控与分配的仿真内核运行wall时间，两者都不是现场通信条件下的响应延迟。','',
        '调度滞留与微批等待并非同一指标。完整协调包可生成任务层短时等待和事件复核，因此即使门控全选CLEAR、实际清空窗口为零，仍可能记录车辆等待。','',
        '## 原有基线参照','', '|方法|平均运量 t|单位条件费用|','|---|---:|---:|']
    for name,m in baseline.items():md.append(f'|{name}|{m["total_tons"]:,.0f}|{m["unit_example_cost"]:.4f}|')
    md+=['','## 网络原始判断与释放偏置','',
        '|新版本|评分次数|原始网络CLEAR次数|加偏置后WAIT次数|原CLEAR被偏置改为WAIT次数|',
        '|---|---:|---:|---:|---:|']
    for name in s.METHODS:
        q=summary[name]['q_diagnostic_totals']
        md.append(f'|{LABELS[name]}|{q.get("evaluated",0):,.0f}|{q.get("raw_clear",0):,.0f}|{q.get("biased_wait_or_tie",0):,.0f}|{q.get("raw_clear_changed_to_wait_by_bias",0):,.0f}|')
    md+=['','该表是各版本实际访问状态上的Q值诊断。不同版本的访问状态本身不同，不能把原始网络在这些状态的动作比例当成另一条策略完整运行的反事实产量。','',
        '## 完整协调包实际参与情况','',
        '|版本|使用其他车辆意向的批次|接受的交换|任务候选数|事件复核次数|',
        '|---|---:|---:|---:|---:|']
    for name in ['F_S','F_M']:
        c=summary[name]['component_means']
        md.append('|'+LABELS[name]+'|'+'|'.join(f'{c.get(k,0):,.2f}' for k in ['batches_with_other_vehicle_intents','exchange_accepted','candidate_options','event_rechecks_scheduled'])+'|')
    md+=['','## 保存与边界','',
        '每次新运行保存参数、冻结设计散列、完整联合波动声明、事件回放及独立审计；来源均在analysis.json。初次文档运行时的短程依赖失败记录与同源正式运行分开保留，不混入结果。',
        '归档两工况网络权重不同，以及简化/释放配置对门控行为的影响，应在后续文字修订时分别说明；本轮不更改任何论文。',
        '正文建议以方法机制和主要证据为中心；完整训练参数、字段和复现记录进入补充材料。正文仍保留资源规模、扰动范围、分工况启用机制、比较协议、关键约束与费用口径。']
    base_tons=summary['S_S']['mean']['total_tons']
    leading=['','## 主要判断','',
        '本轮将已有完整协调包和释放配置分开控制，所有格子使用相同纯剥离冻结权重。直接启用更多分配机制，并不意味着门控会改变动作：门控仍先根据相同18维观测评分，前瞻协调主要在其后执行，只通过后续运行状态间接影响下一次门控。','']
    for name in ['F_S','S_M','F_M']:
        m=summary[name]['mean'];delta=m['total_tons']-base_tons
        leading.append(f'- {LABELS[name]}：平均运量{m["total_tons"]:,.0f} t，相对原S1差{delta:+,.0f} t（{100*delta/base_tons:+.2f}%）；运行平均WAIT比例{100*m["gate_wait_share"]:.3f}%，单位条件费用{m["unit_example_cost"]:.4f}。')
    leading+=['',
        'WAIT动作增加需要结合原始Q值与配置偏置解释，不能直接称为学习增强。原始Q值诊断仅针对该版本实际访问的观测状态；本轮没有重新训练，也不代表重新训练完整版本后的最优性能。','',
        '完整协调包同时改变候选组织、前瞻评价、意向和交换，其整体效果不能分摊成各子模块独立贡献。单位条件费用和运量的变化也不等同于企业利润变化。','',
        '写作上可以把这组诊断的主要解释留在正文，将完整数值、参数和逐次记录放补充材料。本轮没有修改任何论文文件。']
    fs=summary['F_S']['mean'];ss=summary['S_S']['mean']
    leading+=['',
        '## 对完整版结果的解释','',
        f'完整协调＋原释放的卸载等待由原S1的{ss["dump_queue_min"]:,.0f}增加到{fs["dump_queue_min"]:,.0f}车·min，空驶由{ss["empty_distance_km"]:,.0f}降至{fs["empty_distance_km"]:,.0f} km，换电由{ss["swap_count"]:.2f}降至{fs["swap_count"]:.2f}次。这些结果表明本轮完整包改变了资源使用和路线选择，呈现更少空驶及补能、更多卸载排队的权衡，不能解释为完整机制没有执行。究竟由候选选择、目标权重还是意向安排造成，仍需更细的组件分析，不能仅凭汇总量指定单一原因。','',
        f'该格平均批量为{fs["mean_batch_size"]:.3f}，原S1为{ss["mean_batch_size"]:.3f}，但两者门控WAIT比例和清空窗口都为零。批量增加也可以由事件复核或任务层等待形成的同时可观测请求产生，不能只凭批量大小认定学习聚批有效。','',
        '## 正文与补充材料的建议分工','',
        '正文以研究问题、目标和约束、模块信息流、关键机制、主结果与机制解释为中心。对训练至少交代学习目标、权重来源和冻结/分工况配置方式；完整特征定义、归一化、超参数、种子编号、训练日志与检查点散列放补充材料。资源规模、必要不确定性条件、统一物理约束和费用范围仍用简洁段落保留。','',
        '释放偏置属于能改变动作的方法组成，正文应说明它与神经网络输出的分工，不必逐项列出全部数值。本次诊断也说明，把每个参数都留在正文没有必要，但不能把关键配置的作用一并省略。']
    md[1:1]=leading
    (s.DEST/'纯剥离简化机制诊断分析.md').write_text('\n'.join(md)+'\n',encoding='utf8')
    concise={name:dict(n=v['n'],audits=v['audits'],
        mean={k:v['mean'][k] for k in ['total_tons','swap_count','gate_wait_share','unit_example_cost','swap_arrival_soc_min_pct']}) for name,v in summary.items()}
    print(json.dumps(dict(summary=concise,contrasts=contrasts,report=str(s.DEST/'纯剥离简化机制诊断分析.md')),ensure_ascii=False))

if __name__=='__main__':main()

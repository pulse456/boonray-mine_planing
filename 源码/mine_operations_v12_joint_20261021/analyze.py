"""Seed-level statistics; failed runs remain in all reported averages."""
from pathlib import Path
from collections import Counter
import json
import math
import statistics as st
from scipy.stats import t, ttest_1samp

W=Path(__file__).resolve().parent
NAMES={'basic':'Basic','immediate_mcf':'立即MCF','ss_ambc':'SS-AMBC',
       'd3qn_mcf':'D3QN-MCF','ss_d3qn_b':'B'}
CASES={'mixed':'煤剥混合','spoil':'全剥离'}
KEYS=['truck_count','shovel_count','station_count','battery_packs_per_station']

def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def write(p,x):Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def cost(r):
    p,k=r['parameters'],r['kpi'];h=p['shift_min']/60
    return k['equivalent_energy_kwh_assumed']+h*(10*p['truck_count']+100*p['shovel_count']+20*p['station_count']+2*p['station_count']*p['battery_packs_per_station'])+20*k['swap_count']
def ci(xs):
    mean=st.mean(xs)
    half=float(t.ppf(.975,len(xs)-1))*st.stdev(xs)/math.sqrt(len(xs)) if len(xs)>1 else 0.
    return {'mean':mean,'ci95':[mean-half,mean+half]}
def cfg(r):return tuple(r['parameters'][k] for k in KEYS)
def metric(r,name):
    if name=='unit_example_cost':return cost(r)/r['kpi']['total_tons']
    if name in ('completed_ton_km','travel_error_mae_pct','travel_error_rmse_pct'):return r[name]
    if name=='mean_loaded_haul_km':return r['completed_ton_km']/r['kpi']['total_tons']
    if name=='queue_min_per_trip':return r['kpi']['truck_queue_min']/r['kpi']['completed_trips']
    return r['kpi'].get(name)

def main():
    data=read(W/'results/completed.json');rows=data['runs']
    assert len(rows)==320
    metrics=['total_tons','coal_tons','spoil_tons','avg_shovel_utilization_pct','truck_queue_min',
             'load_queue_min','dump_queue_min','swap_queue_min','queue_min_per_trip',
             'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','swap_arrival_soc_p05_pct',
             'swap_arrival_below19_fraction','nonpositive_swap_arrivals','swap_arrival_count',
             'minimum_soc_pct','unreturned_trucks',
             'charging_slot_utilization_pct','swap_count','dispatch_hold_min','batch_count',
             'mean_batch_size','mean_batch_window_min','post_assignment_repairs','return_deadline_forced_clears',
             'equivalent_kwh_per_t','unit_example_cost','completed_ton_km','mean_loaded_haul_km',
             'travel_error_mae_pct','travel_error_rmse_pct','decision_time_mean_ms']
    groups=[];tests=[]
    for case in CASES:
        for c in sorted({cfg(r) for r in rows if r['case']==case}):
            group={'case':case,'configuration':list(c),'methods':{}}
            subset=[r for r in rows if r['case']==case and cfg(r)==c]
            for p in NAMES:
                rr=[r for r in subset if r['label']==p]
                if not rr:continue
                method={name:ci([metric(r,name) for r in rr if metric(r,name) is not None]) for name in metrics if any(metric(r,name) is not None for r in rr)}
                method.update(n=len(rr),full_passed=sum(r['audit']['passed'] for r in rr),
                              physical_passed=sum(r['physical_audit']['passed'] for r in rr),
                              worst_arrival_soc_pct=min(r['kpi']['swap_arrival_soc_min_pct'] for r in rr if r['kpi']['swap_arrival_soc_min_pct'] is not None),
                              failed_seeds=[r['parameters']['seed'] for r in rr if not r['audit']['passed']],
                              violation_kinds=dict(Counter(v['kind'] for r in rr for v in r['audit']['violations'])),
                              d3qn_wait_count_mean=None)
                group['methods'][p]=method
            left={r['parameters']['seed']:r for r in subset if r['label']=='ss_d3qn_b'}
            for p in NAMES:
                if p=='ss_d3qn_b' or p not in group['methods']:continue
                right={r['parameters']['seed']:r for r in subset if r['label']==p}
                assert set(left)==set(right) and len(left)==20
                test={'case':case,'configuration':list(c),'B_vs':p}
                for name in ('total_tons','unit_example_cost'):
                    ds=[metric(left[s],name)-metric(right[s],name) for s in sorted(left)]
                    gains=[100*(metric(left[s],name)/metric(right[s],name)-1) for s in sorted(left)]
                    pv=float(ttest_1samp(ds,0.).pvalue) if st.stdev(ds)>0 else (1. if ds[0]==0 else 0.)
                    test[name]={'difference':ci(ds),'relative_pct':ci(gains),'p':pv,
                                'wins':sum(d>0 for d in ds),'ties':sum(d==0 for d in ds)}
                tests.append(test)
            groups.append(group)
    assert len(tests)==11
    for name in ('total_tons','unit_example_cost'):
        last=0.
        for rank,test in enumerate(sorted(tests,key=lambda x:x[name]['p'])):
            last=max(last,min(1.,(len(tests)-rank)*test[name]['p']))
            test[name]['holm_p']=last
    old=read(W.parent/'mine_operations_v10_confirm_20261021/results/completed.json')['runs']
    regime=[]
    for g in groups:
        for p,m in g['methods'].items():
            rr=[r for r in old if r['case']==g['case'] and cfg(r)==tuple(g['configuration']) and r['label']==p]
            if rr:
                before=st.mean(r['kpi']['total_tons'] for r in rr);after=m['total_tons']['mean']
                regime.append({'case':g['case'],'configuration':g['configuration'],'policy':p,
                               'old_mean_t':before,'new_mean_t':after,'difference_pct':100*(after/before-1),
                               'causal_noise_ablation':False})
    result={'runs':320,'groups':groups,'paired_comparisons':tests,'regime_comparison':regime,
            'all_failures_retained':True,'selection':read(W/'results/selection.json'),
            'completion':read(W/'results/scientific_completion.json')}
    models=read(W/'results/training/completed.json')
    history=[dict(case=m['case'],policy=m['policy'],model_seed=m['model_seed'],**h)
             for m in models for h in m['history']]
    validation=[r for case in CASES for r in read(W/'results/validation'/case/'completed.json')['runs']]
    result['adaptation_summary']={'episodes':len(history),'full_passed':sum(h['passed'] for h in history),
        'physical_passed':sum(h['physical_passed'] for h in history),'failed_records':[h for h in history if not h['passed']],
        'validation_runs':len(validation),'validation_full_passed':sum(r['audit']['passed'] for r in validation)}
    write(W/'results/analysis.json',result)
    core=[x for x in tests if x['B_vs']=='immediate_mcf']
    wins=sum(x['total_tons']['relative_pct']['mean']>0 for x in core)
    supported=sum(x['total_tons']['difference']['mean']>0 and x['total_tons']['holm_p']<.05 for x in core)
    conclusions=[f"在5组已测资源场景中，B相对立即MCF的运输量均值在{wins}组较高，其中{supported}组在预先定义的多重检验控制后支持正向差异。其余场景应依据配对区间判断，不以均值领先或区间跨零分别替代显著优势或等效证明。"]
    for case in CASES:
        g=next(g for g in groups if g['case']==case and g['configuration']==[100,10,5,5])
        top=max(g['methods'],key=lambda p:g['methods'][p]['total_tons']['mean'])
        lowest=min(g['methods'],key=lambda p:g['methods'][p]['unit_example_cost']['mean'])
        b=g['methods']['ss_d3qn_b']
        test=next(x for x in tests if x['case']==case and x['configuration']==[100,10,5,5] and x['B_vs']=='d3qn_mcf')
        q=test['total_tons'];interval=q['difference']['ci95']
        conclusions.append(f"{CASES[case]}100车主配置的运输量均值最高方法为{NAMES[top]}，示例单位费用最低方法为{NAMES[lowest]}；B的平均运输量为{b['total_tons']['mean']:.0f} t，相对D3QN-MCF的配对变化为{q['relative_pct']['mean']:+.3f}%，平均配对吨位差的95%区间为[{interval[0]:+.1f}, {interval[1]:+.1f}] t，Holm调整p值为{q['holm_p']:.4g}。")
        available=[x for x in groups if x['case']==case and x['methods']['ss_d3qn_b']['full_passed']==20]
        if available:
            cheap=min(available,key=lambda x:x['methods']['ss_d3qn_b']['unit_example_cost']['mean'])
            high=max(available,key=lambda x:x['methods']['ss_d3qn_b']['total_tons']['mean'])
            cm=cheap['methods']['ss_d3qn_b']
            conclusions.append(f"在{CASES[case]}采用B的已测合格资源候选中，示例单位费用最低配置为{'／'.join(map(str,cheap['configuration']))}，平均运输量{cm['total_tons']['mean']:.0f} t，示例单位费用{cm['unit_example_cost']['mean']:.4f}；运输量最高配置为{'／'.join(map(str,high['configuration']))}。这只是已测候选的均值排序，费用系数与业务目标改变后需重新评价。")
    lines=['# 常态联合扰动下的矿用运输调度实验分析','',
       '## 实验范围与主要结论','',
       f"已完成320次正式运行，采用20个未参与训练和选择的种子进行配对比较。其中完整审计通过{result['completion']['full_passed']}次，物理执行审计通过{result['completion']['physical_passed']}次。所有运行均保留在统计中，各配置比较的统计样本量为20，而不是把320次运行当作320个独立样本。",'',
       '五种策略分别为固定归属规则Basic、立即清空MCF、线性触发SS-AMBC、D3QN触发MCF，以及在D3QN增强触发基础上加入瓶颈资源代价的B版本。各MCF策略共用任务链候选、确定性分配求解与执行保护；Basic也接受同一能量及返场检查，但不进行联合分配。B仍采用既定的α=β=0.5，不是另行训练的到达感知前瞻MCF。','',
       *conclusions,'',
       '两类工况的100车、10铲、5站、每站5电池周转名额配置各比较五种策略，每种20次。混合工况210车15铲6站每站10名额、350车20铲10站每站10名额，以及全剥离300车10铲5站每站5名额，只比较B与立即MCF，每组各20次。正式种子20485001—20485020不参与训练、模型选择或参数调整。','',
       '## 联合扰动与信息边界','',
       '道路实际通行时长相对查询值在±10%内均匀波动，路线点预测在独立±5%范围变化。因此预测与执行之差不是固定±10%，其最大绝对差可接近查询值的15%。道路随机场按路线、车型、载荷和5分钟出发时间桶确定，不等同于道路容量拥堵。所报告道路误差为每段实际出发时刻条件下的点预测与实际通行时长之差，不等同于任务下达时的全任务到达时间误差。',
       '路线SOC消耗预测相对原查询消耗作±10%路线级持续偏差，实际消耗仍使用原查询值。这里的执行真值是冻结查询库给定的仿真参照，不是扩展矿区的实测真值。相同种子与路线类别的预测偏差固定，避免每次独立正负扰动完全抵消。这里扰动的是需求预测，不是当前SOC读数；实际能耗也不因行驶时间波动而自动变化。',
       '装载、卸载和换电实际作业时长均采用基准值上下10%的对称三角分布；换电基准为6分钟。充电不增加噪声，仍按到站实际SOC执行0—100%充电75分钟的线性关系。无SOC观测噪声、故障、换电站停运或封路。上述幅度均为情景假设，并非现场误差标定。',
       '所有方法使用相同的哈希随机场和资源服务序列，不通过随机数调用顺序人为改变环境。不同策略导致路线、到达时段和服务序号不同，实际遇到的扰动不要求逐事件相同。调度使用预测值和公开扰动支持上界构建完整任务链与返场保护，执行端使用真实抽样值；保护不是提前读取真实扰动。',
       '运输候选的时间和能量参照采用公开支持上界进行保守构造，路线点预测与安全准入上界分别保留。所报告的点预测误差不等于准入上界的误差，最终无违规也不能反推点预测准确。装卸及换电的±10%是分布支持范围，不是标准差。',
       '联合扰动接入同时扩展了公共保护与预约日历，因此与旧版结果的变化不能全部归因于噪声。所有方法均使用这一共同执行版本，不把工程保护改进单独计为B的算法收益。','',
       '正式统计采用V12修正版本。路线点预测与上界需求在共享预览缓存中保持隔离，已检查两种调用顺序及已知不足裕度任务的准入。V11首次接口核验的训练和验证记录单独保留为工程诊断，不计入本报告的正式或适应样本。','',
       '## 模型适应与验证','',
       '两类矿区分别进行模型适应。D3QN-MCF和B均从各自冻结权重开始微调，使用3个训练随机种子、每个6个完整班次，场景覆盖各自的3档资源配置；学习率0.0003、探索率从0.30向0.01衰减，每4个学习调用更新一次。三个种子控制探索、回放采样和训练顺序，不代表三套不同的起始神经网络权重。B保留α=β=0.5，不利用正式结果选系数。SS-AMBC每个搜索种子使用2组线性参数候选，在3档训练配置上评价，共6次班次评价。',
       '每类方法在各矿区的3个候选模型使用2个独立验证种子比较，验证配置均为100车、10铲、5站、每站5个周转名额，按完整审计、平均运输量及示例单位费用依次选择。扩容配置不参与本轮验证选择，正式扩容比较反映这一冻结选择下的表现，不是分别为各车数调出的最优模型。两类工况合计108个适应班次和36个验证班次，均不计入320次正式均值。神经微调与线性候选搜索采用相同班次预算，但不是同一种优化算法，也不宣称训练已达到最优。',
       f"实际适应阶段完整通过{result['adaptation_summary']['full_passed']}/108次、物理执行通过{result['adaptation_summary']['physical_passed']}/108次；独立验证完整通过{result['adaptation_summary']['validation_full_passed']}/36次。各适应班次的审计记录保留于analysis.json的adaptation_summary，不以最终模型表现替代训练阶段记录。",'']
    for g in groups:
        lines += [f"## {CASES[g['case']]}配置 {'／'.join(map(str,g['configuration']))}",'',
                  '配置顺序为矿车数、电铲数、换电站数、每站电池周转名额。每项均以20次种子运行作为统计单位。','',
                  '|方法|平均运输量 t|电铲利用率 %|每趟等待 min|平均到站SOC %|运行最低到站SOC均值 %|最差到站SOC %|示例单位费用|完整通过|',
                  '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
        for p,m in g['methods'].items():
            v=lambda k:m[k]['mean']
            lines.append(f"|{NAMES[p]}|{v('total_tons'):.0f}|{v('avg_shovel_utilization_pct'):.2f}|{v('queue_min_per_trip'):.2f}|{v('swap_arrival_soc_mean_pct'):.2f}|{v('swap_arrival_soc_min_pct'):.2f}|{m['worst_arrival_soc_pct']:.2f}|{v('unit_example_cost'):.4f}|{m['full_passed']}/20|")
        lines += ['', '运行最低到站SOC均值是先求每次运行的最低值，再对20次运行求平均；最差到站SOC是20次运行中的最低值，不能与全部到站事件的平均SOC混为一谈。较高到站SOC也不自动等于更优，应同时看补能频次、等待和单位运输费用。','',
                  '|比较|配对吨位差 t|95%置信区间 t|配对运量变化 %|Holm调整p值|单位费用变化 %|',
                  '|---|---:|---|---:|---:|---:|']
        for test in tests:
            if test['case']!=g['case'] or test['configuration']!=g['configuration']:continue
            q=test['total_tons'];c=test['unit_example_cost'];interval=q['difference']['ci95']
            lines.append(f"|B 对 {NAMES[test['B_vs']]}|{q['difference']['mean']:+.1f}|[{interval[0]:+.1f}, {interval[1]:+.1f}]|{q['relative_pct']['mean']:+.3f}|{q['holm_p']:.4g}|{c['relative_pct']['mean']:+.3f}|")
        lines += ['', '95%区间为未作多重校正的种子配对吨位差区间，正式显著性判断使用Holm调整p值；单位费用的配对检验结果另存analysis.json。', '', '|方法|装载等待 min|卸载等待 min|换电等待 min|换电次数|补能名额利用率 %|完成吨公里|平均重载运距 km|',
                  '|---|---:|---:|---:|---:|---:|---:|---:|']
        for p,m in g['methods'].items():
            v=lambda k:m[k]['mean']
            lines.append(f"|{NAMES[p]}|{v('load_queue_min'):.0f}|{v('dump_queue_min'):.0f}|{v('swap_queue_min'):.0f}|{v('swap_count'):.1f}|{v('charging_slot_utilization_pct'):.2f}|{v('completed_ton_km'):.0f}|{v('mean_loaded_haul_km'):.3f}|")
        lines += ['', '|方法|到站SOC第5百分位均值 %|运行最低SOC均值的95%区间 %|到站次数均值|低于19%的到站比例 %|非正SOC到站次数均值|',
                  '|---|---:|---|---:|---:|---:|']
        for p,m in g['methods'].items():
            lo,hi=m['swap_arrival_soc_min_pct']['ci95']
            lines.append(f"|{NAMES[p]}|{m['swap_arrival_soc_p05_pct']['mean']:.2f}|[{lo:.2f}, {hi:.2f}]|{m['swap_arrival_count']['mean']:.1f}|{100*m['swap_arrival_below19_fraction']['mean']:.3f}|{m['nonpositive_swap_arrivals']['mean']:.2f}|")
        lines += ['', '本表最低值指到站SOC。运行最低值会受到到站事件数量影响，需结合分位数、阈值比例及补能频次解释；不能仅因一个方法换电更多、遇到的极小值更低，就认定其整体电量管理更差。']
        if g['case']=='mixed':
            lines += ['', '|方法|采煤运输量 t|剥离运输量 t|','|---|---:|---:|']
            for p,m in g['methods'].items():lines.append(f"|{NAMES[p]}|{m['coal_tons']['mean']:.0f}|{m['spoil_tons']['mean']:.0f}|")
            lines += ['', '本轮未设置工作面最低运量或固定煤剥比例，方法可以选择不同的运输组合。总吨位增加需结合采煤量、剥离量、完成吨公里和平均重载运距解释，不能直接等同于同一生产计划下的效率提升。']
        failures=[(NAMES[p],m['failed_seeds'],m['violation_kinds']) for p,m in g['methods'].items() if m['failed_seeds']]
        if failures:
            labels={'soc_safety_margin_shortfall':'操作SOC裕度不足','not_returned':'未完成固定归属停车点返场',
                    'resource_overlap':'资源占用重叠','pack_inventory_shortfall':'满电电池库存不足',
                    'trace_beyond_shift':'执行时间超出班次','simulator_hard_constraint_events':'仿真硬约束事件'}
            for policy,seeds,kinds in failures:
                reasons='、'.join(f"{labels.get(k,k)}{n}项" for k,n in kinds.items())
                lines += ['', f"{policy}未通过的种子为{'、'.join(map(str,seeds))}；审计记录包括{reasons}。详细事件、裕度值及物理执行状态保留在归档结果中，未通过样本仍计入以上全部均值。"]
        else:lines += ['', '本配置全部运行通过完整执行审计。']
        qualified={p:m for p,m in g['methods'].items() if m['full_passed']==20}
        if qualified:
            best_q=max(qualified,key=lambda p:qualified[p]['total_tons']['mean'])
            best_cost=min(qualified,key=lambda p:qualified[p]['unit_example_cost']['mean'])
            lines += ['', f"在本配置完整通过审计的候选中，平均运输量最高的是{NAMES[best_q]}，示例单位费用最低的是{NAMES[best_cost]}。这是本配置的均值排序，不代表两者与其余方法均存在统计显著差异。"]
        b=g['methods']['ss_d3qn_b'];im=g['methods']['immediate_mcf']
        change=100*(b['total_tons']['mean']/im['total_tons']['mean']-1)
        lines += ['', f"B相对立即MCF的均值运输量变化为{change:+.3f}%。是否形成稳定优势，应结合上述配对区间与多重检验，而不能仅凭均值排序判断。B每次运行平均累计调度滞留{b['dispatch_hold_min']['mean']:.2f} min，平均批量{b['mean_batch_size']['mean']:.3f}，平均清空{b['batch_count']['mean']:.1f}次；若滞留近零，不能把分配代价的收益描述成自适应聚批的收益。当前统一时钟的输出未单独保存神经网络的等待动作计数，不把缺失值解释为零次等待。",'']
    lines += ['## 资源配置与费用解释','',
       '示例费用包含容量换算电量、车辆时费、电铲时费、换电站时费、电池周转名额时费及不含电费的换电服务费，系数依次为1、10、100、20、2、20。该费用仅用于一致口径的条件性比较，不是企业真实报价或利润。',
       '本轮只重跑既定的5个矿区资源场景，不能从中识别车辆、电铲、换电站和电池数量的全空间经济最优点。跨资源配置可比较已测候选的产出、等待及示例单位费用，但应同时考虑是否满足目标运量和煤剥组成。后续扩容只需在这一冻结的联合波动环境下改变资源，不必重新铺开全部单因素压力矩阵。','',
       '混合工况扩容时，矿车、电铲、换电站和电池名额同时变化，因此本轮结果不能分解出各类资源的独立边际贡献。全剥离100车至300车保持10铲、5站、每站5名额，更适合描述固定设施条件下继续加车的产出与等待变化，但两档车数不能精确定位拐点。','',
       '路网未施加显式道路容量、交会或跟驰约束；电池周转名额按独立参考充电通道计算，未施加换电站总功率上限。因此，运输能力与经济性结论限于当前离散事件资源模型及计费范围，不外推为实际矿区的绝对运力上限。','',
       '## 与旧实验的变化','',
       '|工况|配置|方法|旧均值 t|新均值 t|变化 %|','|---|---|---|---:|---:|---:|']
    for r in regime:lines.append(f"|{CASES[r['case']]}|{'／'.join(map(str,r['configuration']))}|{NAMES[r['policy']]}|{r['old_mean_t']:.0f}|{r['new_mean_t']:.0f}|{r['difference_pct']:+.2f}|")
    lines += ['', '新旧实验的随机种子、扰动环境、公共保护及学习模型均不完全相同，因此本表仅作为运行环境变化的背景对照，不是噪声效应的配对因果试验。策略优劣以新版本同环境下的正式配对比较为准。','',
       '## 可用于论文的实验设置表述','',
       '为考察运输组织方法在常态运行波动下的适用性，构建道路通行、装卸作业、换电服务与路线能耗预测共同变化的仿真环境。各策略采用一致的扰动分布和可复现的外生随机机制，调度器仅使用当前观测、路线预测及公开的波动范围进行任务准入与资源预约，实际执行时长不作为提前可知信息。充电周转根据车辆到站SOC确定，当前SOC观测误差、设施故障及封路不纳入本轮比较。学习型策略在独立训练与验证样本上完成参数适应，正式评价采用独立配对种子，并结合运输量、煤剥组成、等待、到站SOC及独立回放结果分析生产表现。','',
       '结果段应逐配置引用本报告的配对差和区间。若B只在部分配置优于立即MCF，应表述为资源条件相关的改善，不写成所有工况均最优。所有模型均有共同保护，若最终无违规，应解释为该扰动支持范围和保护条件下的执行结果，不外推为已抵抗SOC观测误差或偶发故障。','',
       '## 复现与归档','',
       'study.py负责工程核验、适应、验证选择与320次正式比较；inputs/design.json记录事先固定的设计、源文件散列和旧版快照。results/completed.json保存正式指标，results/replays保存无损压缩事件回放，results/analysis.json保存种子级统计与全部失败记录。旧版模型与结果不覆盖。']
    paper=['## 可用于论文的结果表述','']
    resource_text=['## 资源扩容的运输收益与等待变化','']
    for case in CASES:
        ordered=sorted([x for x in groups if x['case']==case],key=lambda x:x['configuration'][0])
        for policy in ['immediate_mcf','ss_d3qn_b']:
            for low,high in zip(ordered,ordered[1:]):
                a,b=low['methods'][policy],high['methods'][policy]
                qgain=100*(b['total_tons']['mean']/a['total_tons']['mean']-1)
                cgain=100*(b['unit_example_cost']['mean']/a['unit_example_cost']['mean']-1)
                wgain=b['queue_min_per_trip']['mean']-a['queue_min_per_trip']['mean']
                ugain=b['avg_shovel_utilization_pct']['mean']-a['avg_shovel_utilization_pct']['mean']
                resource_text += [f"{CASES[case]}采用{NAMES[policy]}时，配置由{'／'.join(map(str,low['configuration']))}调整为{'／'.join(map(str,high['configuration']))}，平均运输量变化{qgain:+.2f}%，电铲平均利用率变化{ugain:+.2f}个百分点，每趟等待变化{wgain:+.2f} min，示例单位费用变化{cgain:+.2f}%。这些数值用于描述已测配置的联合变化，不用于分离每类设施的独立作用。",'']
            last=ordered[-1];m=last['methods'][policy]
            names={'load_queue_min':'装载等待','dump_queue_min':'卸载等待','swap_queue_min':'换电等待'}
            largest=max(names,key=lambda k:m[k]['mean'])
            fraction=100*m[largest]['mean']/max(1e-12,m['truck_queue_min']['mean'])
            resource_text += [f"在{CASES[case]}最大已测车队下，{NAMES[policy]}的累计等待以{names[largest]}为主，占三类服务等待总量约{fraction:.1f}%。该结果提示应优先检查这一环节的局部负载、任务分配与预约关系；不能仅凭平均利用率或总设施数量认定全部资源已经饱和。",'']
    resource_text += ['若扩容后的运输量增幅小于资源投入增幅，同时每趟等待和示例单位费用上升，则该区间表现出当前组织方式下的收益递减。是否继续扩容仍取决于目标运量、工作面进度及费用参数；平均电铲利用率未达到80%不构成单独增加车辆或电铲的充分理由。当前仅有少量联合配置，不能据此精确定位高维最优拐点。','']
    where=lines.index('## 资源配置与费用解释');lines[where:where]=resource_text
    for case in CASES:
        g=next(x for x in groups if x['case']==case and x['configuration']==[100,10,5,5])
        mm=g['methods'];b=mm['ss_d3qn_b'];im=mm['immediate_mcf']
        test=next(x for x in core if x['case']==case and x['configuration']==[100,10,5,5])
        q=test['total_tons'];lo,hi=q['difference']['ci95']
        if q['holm_p']<.05:
            interpretation='配对比较支持B在该配置下的正向运输量差异。' if q['difference']['mean']>0 else '配对比较显示立即MCF在该配置下具有更高运输量。'
        else:interpretation='经多重检验控制后，未观察到B与立即MCF之间明确的运输量差异；该结果不用于证明两者等效。'
        paper += [f"在{CASES[case]}100辆矿车、10台电铲、5座换电站且每站5个电池周转名额的配置下，B的平均运输量为{b['total_tons']['mean']:.0f} t，Basic、SS-AMBC、D3QN-MCF与立即MCF分别为{mm['basic']['total_tons']['mean']:.0f}、{mm['ss_ambc']['total_tons']['mean']:.0f}、{mm['d3qn_mcf']['total_tons']['mean']:.0f}和{im['total_tons']['mean']:.0f} t。B相对立即MCF的平均配对吨位差为{q['difference']['mean']:+.1f} t，95%置信区间为[{lo:+.1f}, {hi:+.1f}] t。{interpretation}B的运行最低到站SOC均值为{b['swap_arrival_soc_min_pct']['mean']:.2f}%，20次运行中的最差到站SOC为{b['worst_arrival_soc_pct']:.2f}%，完整执行审计通过{b['full_passed']}次。",'']
    paper += ['各扩容配置采用相同的联合扰动机制、冻结参数和配对种子，运输量变化需结合电铲利用率、装卸等待与补能占用共同分析。资源方案的示例单位费用反映既定计费系数下的条件性排序，并不代表企业实际利润或全部资源组合的经济最优。混合工况还应同时比较采煤量、剥离量和完成吨公里，避免将任务组成变化直接归结为同一生产目标下的效率收益。','']
    at=lines.index('## 复现与归档');lines[at:at]=paper
    (W/'联合扰动实验分析报告.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    print(json.dumps(result['completion']),flush=True)

if __name__=='__main__':main()

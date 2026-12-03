"""Create the supplemental Word analysis using the established report layout."""
from pathlib import Path
import json,sys
W=Path(__file__).resolve().parent;A=W/'results/analysis'
sys.path.insert(0,str(W.parent/'mine_operations_v3_20261020'))
import build_report as layout
layout.A=A
NAMES=layout.NAMES;fmt=layout.f;interval=layout.interval
POLICIES=['basic','fixed_0p050','ss_ambc','d3qn_mcf']
class Report(layout.Report):
    def heading(self,text,newpage=False):
        p=self.doc.add_heading(text,1)
        if newpage:p.paragraph_format.page_break_before=True
        self.lines+=['## '+text,'']

def main():
    d=json.loads((A/'supplement_analysis.json').read_text(encoding='utf-8'));integration=json.loads((W/'results/facility_integration.json').read_text(encoding='utf-8'));r=Report()
    r.doc.core_properties.title='纯剥离工况与Basic压力测试补充分析'
    r.title('纯剥离工况与Basic压力测试补充分析')
    r.p('纯剥离正常基准下，三种MCF相对Basic平均增产约15.12%—16.74%，且20次均完成执行；固定MCF平均运输量最高。MCF也改变了工作面份额与重载运距，装载等待并非同步下降，因此优势应结合任务组成与费用解释。本报告进一步比较能耗偏差、车队增压和资源瓶颈，并补齐原混合场景的Basic压力对照；不同场景不混合估计算法增益。')
    r.heading('一 新设施与场景边界')
    r.table(['设施或模型','原混合场景','新纯剥离场景'],[['电铲','4台采煤 6台剥离','10台剥离'],['卸载点','3处原煤 9处排土','9处排土'],['换电站与停车点','5座站 2处停车','保留5座站 2处停车'],['道路与切片',f"{integration['roads_before']}条道路 {integration['segments_before']}段",f"{integration['roads_after']}条道路 {integration['segments_after']}段"],['道路参数','冻结V3能耗与时间','仅按长度分割 不重新标定']],[4,6.5,6.5])
    moved=next(x for x in integration['mapping'] if x['facility_id']=='FAC_010')
    r.p(f"新增剥离电铲为FAC_030—FAC_033，FAC_010移动约{fmt(moved['position_changed_m'],0)} m。设施按文件中指定道路投影接入，未增加跨道路捷径。279条是原始导出道路计数，计算仍使用已经清理的273条道路。新增接入点把原3852段划分为3857段，未移动公共设施之间的最短路线时间与SOC消耗保持一致。")
    r.image('spoil_facilities.png','图1 纯剥离场景设施及冻结路网',12.5)
    r.p('原6台剥离电铲保留对应设施的服务参数；4台新电铲采用文件中的5 min服务时间及中性配置因子。设施显示高程不覆盖已冻结的道路高程。所有新增参数属于仿真情景，不是新增实测标定。')

    r.heading('二 试验清单与评价口径',True)
    r.table(['组别','设计','新增次数'],[['旧场景Basic能耗偏差','0.9及1.1倍率 各20种子',40],['旧场景Basic车队扫描','40—300辆 12级 各5种子',60],['纯剥离基准与能耗偏差','4策略×3倍率×20种子',240],['纯剥离车队增压','60/100/140/180/220/300辆 4策略 各5种子',120],['纯剥离资源对照','100/8/4/3与160/10/5/10 4策略 各20种子',160]],[4.1,10.7,2.2])
    r.p(f"新增归档共{d['unique_newly_archived_runs']}次。20种子组沿用20271441—20271460，车队扫描沿用20281001—20281005；资源配置在运行前指定，不根据测试结果反向调参。旧MCF结果与新补充Basic结果按种子配对，新场景全部四种策略重新运行，不把旧场景运输量并入新结果。")
    r.p('车队统一采用800 kWh容量、名义100 t载荷和21 h班次；100 t沿用研究假设，不是车型核定载荷结论。换电6 min，充电在换电完成后按75 min满充参考和实际到站SOC线性恢复。每站周转名额包括满电备用包与等效独立充电能力，不施加全站共享功率上限。冻结能耗查询仍以SOC百分点表达，kWh仅为容量换算而非电表计量。')
    r.p('能耗倍率仅改变调度器预计的路线消耗，执行参考保持1.0，当前SOC不人为乘以1.1。到站非耗尽要求存在实际到站事件且SOC均为正；操作裕度包括19%到站与返场底线；完整执行另检查资源、库存、时间线及固定停车点返场。到站SOC为正不能自动替代完整执行通过。最低到站SOC宏平均是先取每次运行最低值，再对种子等权平均。')
    r.p('全部比较报告种子级配对t区间，未进行多重比较校正。运输量等均值包含全部预定运行，不因检查未通过而剔除；推荐配置则要求20次均通过。大车队扫描每点仅5次，用于探索趋势，不作精确可靠性承诺。本次未增加设备故障或道路拥堵模型，不将车队增压等同于交通容量验证。')

    r.heading('三 纯剥离正常工况比较',True)
    normal=d['new_benchmark']['1.0'];rows=[]
    for p,x in normal['policies'].items():
        m=x['metrics'];rows.append([NAMES[p],fmt(m['total_tons']['mean'],0),fmt(m['swap_arrival_soc_mean_pct']['mean'],3),interval(m['swap_arrival_soc_min_pct'],3),fmt(m['equivalent_kwh_per_t']['mean'],3),f"{x['complete_passed']}/{x['n']}"])
    r.table(['策略','剥离量 t','平均到站 %','最低到站及95%区间 %','换算kWh/t','完整通过'],rows,[2.5,2.6,2.5,5,2.1,2.3])
    r.image('new_normal.png','图2 纯剥离正常基准的运输量与最低到站SOC',16)
    for p in ['fixed_0p050','ss_ambc','d3qn_mcf']:
        pair=next(x for x in normal['paired'] if x['a']==p and x['b']=='basic');base=normal['policies']['basic']['metrics']['total_tons']['mean'];gain=pair['metrics']['total_tons']['mean']/base*100
        r.p(f"{NAMES[p]}相对Basic的平均剥离量变化为{gain:+.2f}%，配对差为{interval(pair['metrics']['total_tons'],0)} t；最低到站SOC差为{interval(pair['metrics']['swap_arrival_soc_min_pct'],3)}个百分点。")
    for p in ['ss_ambc','d3qn_mcf']:
        pair=next(x for x in normal['paired'] if x['a']==p and x['b']=='fixed_0p050');reduction=-pair['metrics']['batch_count']['mean']/normal['policies']['fixed_0p050']['metrics']['batch_count']['mean']*100
        r.p(f"{NAMES[p]}相对固定MCF的运输量差为{interval(pair['metrics']['total_tons'],0)} t，清空次数减少{reduction:.2f}%。正常工况中学习型清空没有超过固定MCF的平均运输量，减少调用与提高产量应分别评价。")

    r.heading('正常工况的生产组织与费用',True)
    rows=[]
    for p,x in normal['policies'].items():
        m=x['metrics'];rows.append([NAMES[p],fmt(m['load_queue_min']['mean'],0),fmt(m['swap_queue_min']['mean'],0),fmt(m['empty_distance_ratio']['mean']*100),fmt(m['batch_count']['mean'],1),fmt(x['mean_illustrative_total_cost']['mean'],0),fmt(x['mean_illustrative_unit_cost']['mean'],3)])
    r.table(['策略','装载等待 min','换电等待 min','空驶里程 %','清空次数','示例总费用','示例费用/t'],rows,[2.5,2.7,2.7,2.4,2.3,2.5,1.9])
    r.p('等待为全车队累计truck-min。Basic固定车辆与电铲、归属换电站的规则关系，MCF联合协调车辆任务，学习组件只决定等待或清空。换电频率、任务距离和服务占用共同影响运输量，不能只用清空次数解释全部生产差异。空驶比例、能耗与物料运距需要联合解释，单位吨位电耗不是等任务吨公里能效。')
    r.p('纯剥离正常组中，MCF的装载累计等待高于Basic，而不是所有等待指标同步降低。这与更多车辆集中服务高周转工作面有关。以固定MCF为例，其运输量提高的同时，换算单位吨位电耗均值下降约7.08%，说明生产组织变化能够改变产出与能量需求的组合，但不能据此宣称相同逐工作面任务的整体耗时下降。')
    r.p('费用采用与上一轮一致的归一化系数：电量1、车辆小时10、电铲小时100、站小时20、周转名额小时2、换电次20。换电沿用内核安排计数，完整通过组与完成事件一致；未完成组费用只作情景参考，不进入推荐。费用不代表企业真实报价或实际利润。正常配置内成本差包含完成工作量差，不能只按总费用较低判定方案更经济。')
    old=d['old_benchmark']['1.0']['policies'];rows=[]
    for p,x in normal['policies'].items():
        rows.append([NAMES[p],fmt(old[p]['metrics']['total_tons']['mean'],0),fmt(x['metrics']['total_tons']['mean'],0),fmt(old[p]['metrics']['equivalent_kwh_per_t']['mean'],3),fmt(x['metrics']['equivalent_kwh_per_t']['mean'],3)])
    r.table(['策略','混合场景总量 t','纯剥离量 t','混合换算kWh/t','纯剥离换算kWh/t'],rows,[2.7,3.7,3.7,3.45,3.45])
    r.p('原混合场景同时包含坑内原煤受料与排土运输，新场景只有剥离。新增与移动装载点改变任务距离和补能需求，故上表用于识别工况差异，不作为策略改进的因果证据。两场景的策略优劣分别由各自的同种子比较确定。')
    rows=[]
    for p in NAMES:
        z=d['diagnostics'][f'new_benchmark|energy_1.0|{p}'];front=z['completed_tons_by_shovel_all_runs'];share=100*(front.get('FAC_008',0)+front.get('FAC_030',0))/sum(front.values());rows.append([NAMES[p],fmt(z['completed_tonne_km']['mean'],0),fmt(z['completed_loaded_distance_tonnage_weighted_km']['mean'],3),fmt(share,2)])
    r.table(['策略','完成周转量 t·km','吨位加权重载运距 km','008与030合计份额 %'],rows,[3,4.7,4.7,4.6])
    r.p('当前不要求每台电铲完成相同的最低剥离量。Basic固定分车，MCF可以改变各工作面的任务份额，因此运量优势可能同时来自排队协调和较短运输循环。上表补充完成任务的吨公里与运距，避免把不同工作面组合的吨位差全部解释为同任务效率提高。若实际生产要求各工作面按计划完成，需另加工作面配额并重跑，不能直接沿用本轮无配额结论。Basic为本研究定义的固定分配规则，也不代表现场所有规则调度的最优水平。')

    r.heading('四 新工况能耗偏差与到站电量',True)
    rows=[]
    for factor in [.9,1.,1.1]:
        for p,x in d['new_benchmark'][str(factor)]['policies'].items():
            m=x['metrics'];z=d['diagnostics'][f'new_benchmark|energy_{factor}|{p}'];rows.append([factor,NAMES[p],fmt(m['total_tons']['mean'],0),fmt(m['swap_arrival_soc_min_pct']['mean'],3),fmt(z['global_min_arrival_soc'],3),fmt(m['unreturned_trucks']['mean']),f"{x['complete_passed']}/20"])
    r.table(['倍率','策略','运输量 t','最低宏均 %','全局最低 %','未返场均数','完整通过'],rows,[1.2,2.7,2.7,2.6,2.6,2.7,2.5])
    r.p('全局最低是该组所有到站事件的最小值，不附独立样本推断；最低宏平均才是种子级比较指标。倍率偏低可能提高任务准入并降低实际到站裕度，不能将伴随未完成返场的运量增加解释为有效增效。倍率偏高的较高SOC也可能伴随保守任务损失。')
    r.image('new_bias.png','图3 新工况能耗偏差下最低到站SOC与未返场',15.7)

    r.heading('新工况保护与执行检查',True)
    rows=[]
    for factor in [.9,1.,1.1]:
        for p,x in d['new_benchmark'][str(factor)]['policies'].items():
            z=d['diagnostics'][f'new_benchmark|energy_{factor}|{p}'];labels={'no_safe_action':'无满足约束的后续行动','no_safe_transport_swap_or_return':'无可行运输补能返场链'};rows.append([factor,NAMES[p],f"{x['arrival_nonexhaustion_passed']}/20",f"{x['operating_margin_passed']}/20",z['nonpositive_arrival_events'],'；'.join(f'{labels.get(k,k)} {v}' for k,v in z['hard_reason_counts'].items()) or '无'])
    r.table(['倍率','策略','到站非耗尽','完整及裕度通过','到站≤0事件','保护事件原因及次数'],rows,[1.2,2.5,2.5,2.8,2.5,3.5])
    r.p('完整及裕度通过要求资源、返场与操作裕度检查全部满足；该列未通过不能单独解释为SOC不足。上述原因计数为车辆事件，不是运行次数。完整执行失败、裕度不足与实际耗尽分别保留，不把保护停留改写成成功返场。对出现no_safe_action且没有跨班未完成行驶的停留状态，归档另作直接返场可达性核查；这一事后计算不向调度器提供未来真实消耗，也不改变原执行时间线。')
    details=[]
    for factor in [.9,1.1]:
        for p in POLICIES:
            z=d['diagnostics'][f'new_benchmark|energy_{factor}|{p}']
            labels={'not_returned':'未返场','simulator_hard_constraint_events':'保护事件记录','trace_beyond_shift':'执行越班','swap_event_count_mismatch':'换电计数边界差异'}
            if z['physical_violation_counts']:details.append(f"倍率{factor}的{NAMES[p]}："+'、'.join(f'{labels.get(k,k)}{v}项' for k,v in z['physical_violation_counts'].items()))
    r.p('独立回放明细包括：'+'；'.join(details)+'。同一车辆可触发多个检查项，不能相加当作独立失败运行数。')

    r.heading('五 旧场景Basic压力对照',True)
    rows=[]
    for factor in [.9,1.1]:
        for p,x in d['old_benchmark'][str(factor)]['policies'].items():
            m=x['metrics'];rows.append([factor,NAMES[p],fmt(m['total_tons']['mean'],0),fmt(m['swap_arrival_soc_min_pct']['mean'],3),fmt(m['unreturned_trucks']['mean']),f"{x['complete_passed']}/20"])
    r.table(['倍率','策略','运输量 t','最低到站宏均 %','未返场均数','完整通过'],rows,[1.4,3,3.4,3.6,2.9,2.7])
    for p in ['fixed_0p050','ss_ambc','d3qn_mcf']:
        pair=next(x for x in d['old_benchmark']['0.9']['paired'] if x['a']==p and x['b']=='basic')
        r.p(f"旧场景低估10%时，{NAMES[p]}相对Basic的运输量配对差为{interval(pair['metrics']['total_tons'],0)} t，未返场车数差为{interval(pair['metrics']['unreturned_trucks'])}辆，最低到站SOC差为{interval(pair['metrics']['swap_arrival_soc_min_pct'],3)}个百分点。")
    r.p('Basic低估组20次均有实际到站且未发生到站耗尽，但平均13辆未返场；三种MCF约4.25—4.50辆。Basic的最低到站SOC可能略高，却不能因此判定其全流程风险更小。该对照支持联合任务协调对收尾影响的分析，但也不把三种MCF尚未完成的返场包装为全流程成功。')
    r.p('高估组Basic与固定MCF均20/20次完整通过，SS-AMBC为19/20，D3QN-MCF为18/20。可见输入偏差下的表现并非所有指标都由复杂策略占优，必须按工况和评价目标解释。')

    r.heading('旧场景车队增压对照',True)
    rows=[]
    for n,x in sorted(d['old_fleet'].items(),key=lambda z:int(z[0])):
        vals=[]
        for p in ['basic','fixed_0p050','ss_ambc']:
            g=x['policies'][p];vals.append(fmt(g['metrics']['total_tons']['mean']/10000,2)+f" ({g['complete_passed']}/5)")
        rows.append([n,*vals])
    r.table(['车辆','Basic 万t','固定MCF 万t','SS-AMBC 万t'],rows,[2,5,5,5])
    r.image('old_fleet.png','图4 旧场景补齐Basic后的车队扫描',16)
    r.p('括号表示5次中的完整执行通过数。旧场景车队扫描没有新增D3QN对应全曲线，不用其他配置的数据补齐它。所有方法固定10台电铲、5座站、每站5名额；峰值未全部通过的配置不进入稳健推荐。')

    r.heading('六 纯剥离车队增压',True)
    rows=[]
    for n,x in sorted(d['new_fleet'].items(),key=lambda z:int(z[0])):
        vals=[]
        for p in POLICIES:
            g=x['policies'][p];vals.append(fmt(g['metrics']['total_tons']['mean']/10000,2)+f" ({g['complete_passed']}/5)")
        rows.append([n,*vals])
    r.table(['车辆','Basic 万t','固定MCF 万t','SS 万t','D3QN 万t'],rows,[1.8,3.8,3.8,3.8,3.8])
    r.image('new_fleet.png','图5 纯剥离工况四策略车队响应',16)
    r.p('6个车队水平为有限离散扫描，不以相邻均值形成唯一数学拐点。当前未启用道路交通容量，曲线趋缓体现给定空间位置下装载、卸载、补能及收尾组织的共同约束。继续加车可能增加等待，也可能使未完成比例上升；需要同时检查产出和执行条件。')
    r.p('在300辆探索组，Basic平均23.336万t且5/5次完整通过，三种MCF平均约24.77—24.83万t，但均0/5次完整通过，每班平均仍有1.8—2.2辆未返场，并非全部车辆不能作业。该结果说明Basic在高车数场景具有更保守的实际收尾表现；不能以MCF已完成的较高吨位掩盖其未完成返场。当前MCF实现的班末队列预测和退出组织仍存在边界，超负荷均值不构成可执行方案的优势证据。')
    rows=[]
    for n,x in sorted(d['new_fleet'].items(),key=lambda z:int(z[0])):
        rows.append([n,*[fmt(x['policies'][p]['metrics']['swap_arrival_soc_min_pct']['mean'],3) for p in POLICIES]])
    r.table(['车辆','Basic最低 %','固定最低 %','SS最低 %','D3QN最低 %'],rows,[1.8,3.8,3.8,3.8,3.8])

    r.heading('七 资源瓶颈与条件性费用',True)
    rows=[]
    for config,x in d['new_resources'].items():
        for p,g in x['policies'].items():
            m=g['metrics'];rows.append([config.replace('T','').replace('_S','/').replace('_W','/').replace('_B','/'),NAMES[p],fmt(m['total_tons']['mean'],0),fmt(m['swap_arrival_soc_min_pct']['mean'],3),fmt(m['unreturned_trucks']['mean']),f"{g['complete_passed']}/20"])
    r.table(['车辆/铲/站/名额','策略','运输量 t','最低宏均 %','未返场均数','完整通过'],rows,[3.7,2.6,3,2.8,2.8,2.1])
    r.p('资源较充足的160/10/5/10组中，固定MCF、SS-AMBC、D3QN-MCF平均剥离量分别为24.804、24.552、24.764万t，均20/20次完整通过；Basic为23.121万t、18/20次通过。这表明补能资源与车队匹配后，可以获得较高且完成收尾的产出，而不是一味增加车辆。该配置同时改变车数与周转能力，不能单独把收益归因于某一资源。')
    r.p('100/8/4/3同时减少装载与补能资源，160/10/5/10同时增加车辆与周转资源，不用于单独识别某一资源的因果效应。8台电铲按文件顺序选择FAC_005—FAC_010及FAC_030—FAC_031，所有策略相同，不另作选址优化。每站名额数乘站数为初始备用包数，全场电池另加车载电池N，即N+WB，三组20种子配置分别为112、125、210块。')
    rows=[]
    for x in d['illustrative_economics']['candidates']:
        rows.append([x['configuration'],NAMES[x['policy']],fmt(x['mean_tons'],0),fmt(x['mean_unit_cost'],3),f"{x['complete_passed']}/{x['n']}"])
    r.table(['配置 N S W B','策略','平均运输量 t','示例费用/t','完整通过'],rows,[4,2.8,4,3.2,3])
    r.p('费用比较只覆盖3组预设配置，不能替代完整四维资源网格。费用/吨较低的配置仍可能不满足运量目标或完整执行，因此按20次均达标且均通过执行筛选后，再比较总费用。未列入费用候选的5种子车队扫描不用于声称可靠的经济最优。')

    r.heading('费用目标与论文表述',True)
    rows=[]
    for x in d['illustrative_economics']['goals']:
        s=x['selected'];rows.append([fmt(x['target_tons']/10000,0)+'万t',s['configuration'] if s else '无合格候选',NAMES[s['policy']] if s else '—',fmt(s['mean_total_cost'],0) if s else '—'])
    r.table(['班次剥离目标','配置 N S W B','策略','示例总费用'],rows,[3,6,3.5,4.5])
    r.p('表中最低费用只在本次候选集与统一示例费用系数下成立。运量目标仅用于班末筛选，策略不会达到目标立即停机，费用仍按完整21 h班次计算。没有合格候选不表示物理上不可能，而是现有已验证组合不能同时满足该目标与完整执行条件。若要获得企业可采购的最经济方案，还需实际租赁、装载服务、站点和电池充电费用，并核实整站功率分配。')
    qs=[normal['policies'][p]['metrics']['total_tons']['mean']/10000 for p in POLICIES];soc=[normal['policies'][p]['metrics']['swap_arrival_soc_min_pct']['mean'] for p in POLICIES]
    r.p('可用于论文的场景说明：为检验调度方法对生产任务组成变化的适应性，本文在冻结路网和切片需求参数的基础上，设置由10台剥离电铲、9个排土点、5座换电站及2处停车点构成的纯剥离情景。新增设施通过既有道路的精确分段接入，按长度比例继承原通行时间和SOC需求，不重新训练能耗或调度模型。')
    r.p('可用于论文的正常结果：在纯剥离正常基准中，Basic、固定窗口MCF、SS-AMBC与D3QN-MCF平均剥离运输量依次为'+ '、'.join(fmt(x,3) for x in qs)+'万t，最低到站SOC宏平均依次为'+'、'.join(fmt(x,3)+'%' for x in soc)+'。策略表现通过同种子配对差及置信区间评价，并结合单位运量能耗、装载等待和班末返场解释，避免由单一运输量或SOC指标推断综合优越性。')
    r.p('可用于论文的Basic补充对照：原混合场景中，能耗低估10%时Basic与三种MCF均未观察到换电到站SOC耗尽，但Basic平均未返场车辆数为13辆，三种MCF为4.25—4.50辆。该结果表明，到站电量仍为正与完整生产循环完成属于不同评价层次，联合任务协调可改变偏差下的收尾表现。高估情景则并非复杂策略在完整执行上均占优，方法收益具有工况依赖性。')
    r.p('旧场景和新场景属于不同运营情景，不将纯剥离吨位称为煤炭产量，不以扩大设施或改变任务组成后的结果替代原场景算法增益。对未通过运行保留回放记录，正文突出有证据的协调与运营规律，不作全工况安全或企业实际降本承诺。')
    r.p(f"V3模型标识：{d['old_model_sha256']}。纯剥离V4模型标识：{d['new_model_sha256']}。全部新增运行的压缩回放均完成无损还原与独立复检，输入设施、参数映射和旧版本文件保持检查另存归档。")
    target=W/'delivery';target.mkdir(exist_ok=True)
    r.doc.save(target/'纯剥离工况与Basic压力测试补充报告.docx')
    (target/'纯剥离工况与Basic压力测试补充报告.md').write_text('\n'.join(r.lines),encoding='utf-8')
    print(json.dumps({'output':str(target),'tables':len(r.doc.tables),'paragraphs':len(r.doc.paragraphs)},ensure_ascii=False))

if __name__=='__main__':main()

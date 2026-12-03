"""Create the final Chinese report only from completed and validated experiments."""
from pathlib import Path
import importlib.util,json,sys
from docx.shared import Inches,Pt
W=Path(__file__).resolve().parent;A=W/'results/analysis'
spec=importlib.util.spec_from_file_location('report_layout',W.parent/'mine_operations_v3_20261020/build_report.py');layout=importlib.util.module_from_spec(spec);spec.loader.exec_module(layout);layout.A=A
NAMES={'basic':'Basic','fixed_0p050':'固定MCF','ss_ambc':'SS-AMBC','d3qn_mcf':'D3QN-MCF'};POLICIES=list(NAMES)
def f(x,d=1):return '不适用' if x is None else f'{x:,.{d}f}'
def ci(x,d=0):return f"{f(x['mean'],d)} [{f(x['ci95'][0],d)}, {f(x['ci95'][1],d)}]"
def main():
    d=json.loads((A/'analysis.json').read_text(encoding='utf8'));v=json.loads((W/'results/validation.json').read_text());assert d['new_runs']==160 and v['run_count']==160
    r=layout.Report();doc=r.doc;sec=doc.sections[0];sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    base_table=r.table
    def table(*args,**kwargs):
        base_table(*args,**kwargs)
        tab=doc.tables[-1]
        # Keep the header with two body rows, and the final two records together.
        for index in {0,1,len(tab.rows)-2}:
            if index>=0:
                for cell in tab.rows[index].cells:
                    for paragraph in cell.paragraphs:paragraph.paragraph_format.keep_with_next=True
    r.table=table
    sec.top_margin=Inches(.67);sec.bottom_margin=Inches(.67)
    doc.styles['Normal'].font.size=Pt(11);doc.core_properties.title='混合工况电铲扩容与调度策略比较分析报告'
    def heading(s):
        p=doc.add_heading(s,1);p.paragraph_format.page_break_before=s.startswith('一 ');r.lines.extend(['## '+s,''])
    def group(n,p):return d['groups'][str(n)][p]
    def m(n,p,k):return group(n,p)['metrics'][k]['mean']
    def dm(n,p,k):return d['diagnostics'][str(n)][p]['metrics'][k]['mean']
    def gap(n,p):return d['paired_vs_basic'][str(n)][p]
    def inc(a,b,p):return d['increments'][f'{a}_to_{b}'][p]
    best={n:max(POLICIES,key=lambda p:m(n,p,'total_tons')) for n in [10,15,20]}
    fail=[(n,p,group(n,p)['complete_passed']) for n in [10,15,20] for p in POLICIES if group(n,p)['complete_passed']<20]
    qualified=[(n,p) for n in [10,15,20] for p in POLICIES if group(n,p)['complete_passed']==20]
    cheapest=min(qualified,key=lambda np:group(*np)['unit_cost']['mean']) if qualified else None
    r.title('混合工况电铲扩容与调度策略比较分析报告')
    r.p('本轮在原采煤与剥离混合工况下，将电铲由10台扩展至15台和20台，保持100辆车、5个换电站及每站5个电池周转名额不变。四种冻结策略各使用20个配对种子，完成160次新增正式运行，并与原10台电铲的80次正常基准共同分析。新增电铲位于原工作面并采用相同道路接入点，未新增能耗标定、策略训练或其他资源扩容实验。')
    r.p('结果显示，电铲扩容对不同策略的作用并不相同。固定MCF相对Basic的平均配对运量差，在10、15、20台电铲下分别为'+ '、'.join(f(gap(n,'fixed_0p050')['metrics']['total_tons']['mean'],0)+' t' for n in [10,15,20])+'。这一对照将任务类型和道路位置保持不变，说明联合分配对新增装载能力的利用方式，是策略差距变化的重要来源；它不支持把两种地图工况的差异全部归因于电铲总数。')
    r.p('增益并非两类任务同步增长。20台电铲下，固定MCF比Basic少完成'+f(-gap(20,'fixed_0p050')['metrics']['coal_tons']['mean'],0)+' t采煤运输、多完成'+f(gap(20,'fixed_0p050')['metrics']['spoil_tons']['mean'],0)+' t剥离运输。当前结果适用于综合运输吨位目标；若煤炭产量必须达标，不能直接用总吨位优势替代这一约束。')
    r.p('经济性需要同时考虑新增设备费用、实际运量增量和完整执行。在沿用前轮示例费用参数且只纳入20次全部通过完整执行审计的候选中，单位运量费用最低的是'+(f'{cheapest[0]}台电铲的{NAMES[cheapest[1]]}，均值为{f(group(*cheapest)["unit_cost"]["mean"],3)} 参数单位/t。' if cheapest else '本轮没有可直接推荐的候选。')+'这些费用用于条件比较，不代表企业报价或已实现利润。')
    r.table(['电铲配置','采煤与剥离','新增正式运行','其余主要资源'],[['10台','4台与6台','复用80次','100车 5站 每站5名额'],['15台','6台与9台','80次','同上'],['20台','8台与12台','80次','同上']],[2.7,3.5,3.7,7.1])
    r.p('报告依次解释试验可比性、运量差距、排队与资源瓶颈、到站SOC和执行完整性、条件性费用以及论文写法。所有均值均保留预定种子，不因审计未通过而删除样本；完整执行未全部通过的配置不进入稳健方案推荐。')

    heading('一 试验设计与比较边界')
    r.p('本轮比较的是同一矿区、同一车队和同一组工作面上的装载能力扩容。原10台电铲继续使用已有位置、物料类型和服务参数。15台版本在FAC_001、003、005、007、009处分别增设一台；20台版本在每个原工作面增设一台。新增电铲与父电铲共用道路接入点，形成独立装载服务队列，保留原道路长度、通行时间和SOC消耗。其工程含义是现有作业区增加并行装载能力，而非开辟新采区。')
    r.table(['设置项','固定内容'],[['配对种子','20271441至20271460 每组20个'],['车辆与班次','100辆同类型车辆 1260 min 名义载荷100 t'],['补能配置','5站 每站1个换电工位及5个独立周转名额'],['电池与换电','800 kWh 换电6 min 0至100%线性充电75 min'],['路线与能耗','原3852切片及原冻结查询表 不重新标定'],['调度策略','Basic 固定0.050 min MCF SS-AMBC D3QN-MCF'],['策略冻结内容','权重 候选限制 清空参数 防护与返场规则不变'],['不另建的机制','道路拥堵 作业面互扰 全站总充电功率约束']],[4.2,12.8])
    r.p('Basic保留原车辆与工作面的固定归属：车辆仍按原10个工作面分配，每个工作面10辆；增设第二台电铲后，将这10辆车交替分给两台电铲。采煤与剥离车辆总数仍为40辆、60辆。这样避免单纯按新列表取模导致车辆被重新分配到其他道路或物料任务。MCF策略仍可在全部候选电铲之间联合匹配，不增加工作面最低运量配额。')
    r.p('15台方案的增设位置在结果产生前按原编号交替选定，保持新增2台采煤、3台剥离，但没有穷举所有增设布局。因此，15台结论适用于本轮布局；20台方案对全部工作面均匀扩容，空间选择的影响更小。并行电铲不互相干扰是本轮情景假设，现场应用还应核查作业面宽度与组织条件。')
    plans=json.loads((W/'model/shovel_plans.json').read_text(encoding='utf8'))
    rates={n:sum(1/plans['profiles'][sid]['loading_min'] for sid in plans['active_ids'][str(n)]) for n in [10,15,20]}
    r.p('扩容百分比指电铲数量，而不是预先保证装载服务能力同比增加。由于不同原电铲服务时长有所差异，按服务时长倒数求和，15台方案的名义服务率合计约为原来的'+f(rates[15]/rates[10],3)+'倍，20台为'+f(rates[20]/rates[10],3)+'倍；实际完成量还受车辆循环、排队和补能条件约束。')

    heading('二 运量及物料构成的变化')
    r.table(['电铲','策略','总运输量 t','采煤运输 t','剥离运输 t'],[[n,NAMES[p],f(m(n,p,'total_tons'),0),f(m(n,p,'coal_tons'),0),f(m(n,p,'spoil_tons'),0)] for n in [10,15,20] for p in POLICIES],[1.5,3.3,4.1,4.05,4.05])
    r.image('throughput.png','图1 电铲数量变化下的平均总运输量及95%置信区间',15)
    r.p('上表的总运输量为采煤与剥离吨位之和，不等同于煤炭产量。三个配置中的平均运量最高策略依次为'+ '、'.join(f'{n}台下的{NAMES[best[n]]}' for n in [10,15,20])+'。策略排序及配置选择应同时检查物料构成和执行条件，不仅比较一个总吨位。')

    heading('三 Basic与MCF策略的差距如何变化')
    r.p('相对Basic的比较均在相同电铲配置和相同种子内作差，再计算20个配对差值的均值和95%置信区间。提升百分比采用每个种子的相对提升再取均值，并非简单将两组均值相除。表中区间为点置信区间，未作多重比较校正。')
    r.table(['电铲','MCF策略','配对运量差 t及95%区间','平均提升 %'],[[n,NAMES[p],ci(gap(n,p)['metrics']['total_tons']),f(gap(n,p)['gain_pct']['mean'],2)] for n in [10,15,20] for p in POLICIES[1:]],[1.5,3.0,9.1,3.4])
    r.image('basic_gap.png','图2 各MCF策略相对Basic的绝对运量差和相对提升',16)
    r.p('为判断差距扩大是否超过种子波动，进一步计算“扩容后MCF与Basic之差”减去“原配置MCF与Basic之差”。10台扩展至20台时，固定MCF、SS-AMBC和D3QN-MCF的差距变化分别为'+ '；'.join(NAMES[p]+' '+ci(d['gap_change_interactions']['10_to_20'][p])+' t' for p in POLICIES[1:])+'。这是本轮资源配置与策略之间交互作用的直接统计证据。')
    r.p('Basic只能在原固定工作面内分流，MCF可以跨工作面联合匹配。差距扩大反映本轮新增装载能力与集中协调的互补，不构成电铲数量越多任何MCF算法都必然更优的普遍结论。')
    r.p('MCF策略内部的均值排序不等于稳定优劣。在15台电铲下，SS-AMBC和D3QN-MCF相对固定MCF的配对运量差分别为'+ci(d['paired_vs_fixed']['15']['ss_ambc']['metrics']['total_tons'])+' t、'+ci(d['paired_vs_fixed']['15']['d3qn_mcf']['metrics']['total_tons'])+' t；20台下分别为'+ci(d['paired_vs_fixed']['20']['ss_ambc']['metrics']['total_tons'])+' t、'+ci(d['paired_vs_fixed']['20']['d3qn_mcf']['metrics']['total_tons'])+' t。区间跨零时不能据均值宣称显著优越；清空调用和完整执行仍需并列考虑。')

    heading('四 排队变化与瓶颈转移')
    r.table(['电铲','策略','装载等待','卸载等待','换电等待'],[[n,NAMES[p],f(m(n,p,'load_queue_min'),0),f(m(n,p,'dump_queue_min'),0),f(m(n,p,'swap_queue_min'),0)] for n in [10,15,20] for p in POLICIES],[1.5,3.3,4.1,4.05,4.05])
    r.p('等待单位为全车队累计truck-min。累计等待同时受完成任务数影响，不能仅凭总等待更高判断策略更差；应结合运输量及车队时间占比。')
    r.image('queues.png','图3 装载卸载及换电累计等待随电铲扩容的变化',16)
    r.p('10台扩展至20台时，固定MCF的装载等待由'+f(m(10,'fixed_0p050','load_queue_min'),0)+'降至'+f(m(20,'fixed_0p050','load_queue_min'),0)+' truck-min，换电等待由'+f(m(10,'fixed_0p050','swap_queue_min'),0)+'变为'+f(m(20,'fixed_0p050','swap_queue_min'),0)+' truck-min，卸载等待由'+f(m(10,'fixed_0p050','dump_queue_min'),0)+'变为'+f(m(20,'fixed_0p050','dump_queue_min'),0)+' truck-min。装载能力扩大后，后续环节是否形成瓶颈必须结合下节的单设施利用率与车辆时间分配判断。')
    r.p('本轮没有同时增加车辆、换电资源或卸载工位，因此能识别装载约束缓解后哪些环节更紧张，但不能仅凭相关指标断言某个资源扩容必然带来多少新增运量。道路没有交通容量模型，路线行驶时间属于固定循环需求；不能将运量增幅放缓写成已证实的道路拥堵。')

    heading('五 资源利用与工作面组合')
    r.table(['电铲','策略','平均电铲利用 %','最高电铲利用 %','最高换电工位 %','最高充电名额 %'],[[n,NAMES[p],f(m(n,p,'avg_shovel_utilization_pct'),1),f(dm(n,p,'peak_loader_util_pct'),1),f(dm(n,p,'peak_station_util_pct'),1),f(dm(n,p,'peak_charge_util_pct'),1)] for n in [10,15,20] for p in POLICIES],[1.2,2.6,3.3,3.3,3.3,3.3])
    r.image('utilization.png','图4 电铲平均利用率与最高单站换电工位利用率',15)
    r.p('平均电铲利用率下降并不等于运输能力下降。增加电铲扩大了可用服务时间分母，车辆仍只有100辆，若运输量增幅小于电铲数量增幅，就会出现新增能力部分闲置。对补能环节采用最高单站利用率，避免以五站平均值掩盖车辆在局部站点集中到达的情况。充电名额利用率按每站5个等效独立通道累计，不代表已模拟全站电力容量。')
    r.table(['电铲','策略','完成重载运距 km','采煤吨位占比 %','车队行驶时间占比 %'],[[n,NAMES[p],f(dm(n,p,'mean_loaded_km'),3),f(dm(n,p,'coal_share_pct'),2),f(sum(d['diagnostics'][str(n)][p]['mean_truck_time_pct'].get(k,0) for k in ['to_loader','loaded_haul','to_swap','returning']),2)] for n in [10,15,20] for p in POLICIES],[1.5,3.3,4.1,4.05,4.05])
    r.p('平均重载运距按完成任务吨位加权，不包含未完成的运输循环。由于当前不要求各工作面完成相同配额，MCF可能改变任务距离与物料份额；因此，综合吨位增益体现本轮生产组织目标下的表现，不是完全相同任务集合上的纯算法加速。报告同时保留吨公里和各原工作面的完成量，可追溯任务组合变化。')
    r.p('需要特别区分“总装载能力不足”与“局部工作面繁忙”。若最高电铲利用率仍接近满负荷而平均值已明显下降，说明车辆向部分高周转工作面集中，其他电铲仍存在闲置，不能写成全部装载瓶颈均已解除。若换电和充电最高利用率也未接近饱和，则没有充分证据认定瓶颈已整体转移至补能端。')
    travel=sum(d['diagnostics']['20']['fixed_0p050']['mean_truck_time_pct'].get(k,0) for k in ['to_loader','loaded_haul','to_swap','returning'])
    fronts=d['diagnostics']['20']['fixed_0p050']['mean_front_tons'];top=sorted(fronts,key=fronts.get,reverse=True)[:3]
    r.p('在20台电铲的固定MCF组中，平均电铲利用率为'+f(m(20,'fixed_0p050','avg_shovel_utilization_pct'),1)+'%，每次运行最高电铲利用率的均值为'+f(dm(20,'fixed_0p050','peak_loader_util_pct'),1)+'%；最高换电工位、最高充电名额和最高卸载工位利用率均值分别为'+f(dm(20,'fixed_0p050','peak_station_util_pct'),1)+'%、'+f(dm(20,'fixed_0p050','peak_charge_util_pct'),1)+'%和'+f(dm(20,'fixed_0p050','peak_dump_util_pct'),1)+'%。行驶占全车队班次时间的'+f(travel,1)+'%，完成量最高的三个原工作面'+ '、'.join(top)+'合计承担'+f(100*sum(fronts[x] for x in top)/sum(fronts.values()),1)+'%的吨位。这些指标可用于区分局部装载热点、固定运输循环和补能压力，不能用平均电铲闲置直接推断新增电铲完全没有作用。')
    r.p('因此，本轮更支持“装载压力向少数高周转工作面集中，并受到运输循环和可用班次时间共同限制”的解释，而不是“瓶颈整体转移至换电站”。Basic则有不同表现：10至20台扩容时，其装载等待显著减少，但卸载等待由'+f(m(10,'basic','dump_queue_min'),0)+'增至'+f(m(20,'basic','dump_queue_min'),0)+' truck-min，说明仅扩充固定工作面的装载能力，会使更多车辆在后续卸载环节汇集。两类策略的约束位置并不相同。')

    heading('六 到站SOC与完整执行审计')
    r.table(['电铲','策略','平均到站SOC %','最低到站SOC均值 %','完整执行'],[[n,NAMES[p],f(m(n,p,'swap_arrival_soc_mean_pct'),2),f(m(n,p,'swap_arrival_soc_min_pct'),3),f"{group(n,p)['complete_passed']}/20"] for n in [10,15,20] for p in POLICIES],[1.5,3.3,4.1,4.05,4.05])
    r.p('“最低到站SOC均值”先取每次运行内所有换电到站事件的最小SOC，再对20次运行求平均，不是全部到站事件的普通均值。所有运行中的最低事件SOC、各次运行最低值及95%区间均已归档。到站SOC保持正值只说明未在该到站过程中耗尽电量，不能代替资源无重叠、换电库存、时间线以及班末固定停车点返场检查。')
    r.p('运输量提高没有伴随最低到站SOC同步提高。固定MCF的运行内最低到站SOC均值由10台电铲时的'+f(m(10,'fixed_0p050','swap_arrival_soc_min_pct'),3)+'%变化至20台时的'+f(m(20,'fixed_0p050','swap_arrival_soc_min_pct'),3)+'%，更接近19%的操作边界。因此，本轮不能宣称MCF同时扩大了最低SOC裕度；其生产增益、到站电量和执行完整性应分别评价。')
    r.p('全体240次对照中的非正到站SOC事件共'+str(sum(group(n,p)['nonpositive_arrivals'] for n in [10,15,20] for p in POLICIES))+'次。'+('以下组别未全部通过完整执行检查：'+ '；'.join(f'{n}台 {NAMES[p]} {cnt}/20通过' for n,p,cnt in fail)+'。这些运行仍计入运量、等待及费用均值，但不据此推荐为完整执行已验证的配置。' if fail else '各配置均通过完整执行检查。'))
    if fail:
        violations={'not_returned':'未返场','simulator_hard_constraint_events':'内核硬约束事件','trace_beyond_shift':'轨迹超出班次'}
        r.table(['电铲','策略','完整执行通过','未通过类型及记录次数'],[[n,NAMES[p],f'{cnt}/20','；'.join(violations.get(k,k)+' '+str(v) for k,v in group(n,p)['violation_kinds'].items())] for n,p,cnt in fail],[1.5,3.1,3.1,9.3])
    r.p('当未通过项集中于未返场或班末时间线，而到站SOC仍为正时，应将问题表述为当前冻结调度规则在该资源配置下的班末执行边界，不应写成电池能量耗尽，也不能通过放宽到站SOC标准将其改判为全部通过。本轮不为追求通过率修改退出逻辑或重新调参。')
    r.image('soc_cost.png','图5 最低到站SOC与单位运量示例费用',15)

    heading('七 增加电铲的费用比较')
    r.p('费用沿用上一轮归一化参数：容量换算电量单价1，车辆小时10，电铲小时100，换电站小时20，周转名额小时2，换电作业每次20。班次为21 h，未增加电铲时车辆、站点与周转名额的固定费用相同。每增加5台电铲增加示例固定费用10500参数单位，增加10台则增加21000参数单位。电量由SOC及800 kWh容量换算，非现场电表计量。')
    r.table(['电铲','策略','班次示例总费用','单位运量费用','完整执行'],[[n,NAMES[p],f(group(n,p)['total_cost']['mean'],0),f(group(n,p)['unit_cost']['mean'],3),f"{group(n,p)['complete_passed']}/20"] for n in [10,15,20] for p in POLICIES],[1.5,3.3,4.1,4.05,4.05])
    r.p('单位费用为各次运行费用除以该次完成吨位后求均值。总费用较高可能伴随更多产出，不能单独视为较差；单位费用较低也不能自动弥补未完成返场。维修、人工、融资、增设电铲供电以及作业面改造等未取得价格的项目未计入，而非免费。')
    rows=[]
    for lo,hi in [(10,15),(15,20),(10,20)]:
        for p in POLICIES:
            x=inc(lo,hi,p);rows.append([f'{lo}至{hi}',NAMES[p],f(x['metrics']['total_tons']['mean'],0),f(x['total_cost']['mean'],0),f(x['incremental_cost_per_incremental_ton'],3)])
    r.table(['扩容','策略','增量运量 t','增量费用','增量费用每t'],rows,[2.1,3.1,3.7,3.8,4.3])
    r.p('增量费用每吨等于平均增量费用除以平均增量运量，用于判断新增作业的边际价值是否能够覆盖扩容费用，不等于企业利润。若采煤与剥离的价值不同，应分别以采煤增量与剥离增量乘对应边际价值，再与费用增量比较，不能为二者默认相同收入。')
    r.table(['电铲','策略相对Basic','采煤变化 t','剥离变化 t','费用变化'],[[n,NAMES[p],f(gap(n,p)['metrics']['coal_tons']['mean'],0),f(gap(n,p)['metrics']['spoil_tons']['mean'],0),f(gap(n,p)['total_cost']['mean'],0)] for n in [15,20] for p in POLICIES[1:]],[1.5,4.0,3.8,3.8,3.9])
    r.p('上表是经营解释的必要补充。若MCF增加综合吨位的同时减少了采煤完成量，其对以煤炭产量为硬目标的企业未必更优。设采煤和剥离每吨的边际贡献分别为a与b，则只有“a乘采煤变化量加b乘剥离变化量”能够覆盖费用增量时，才构成相对Basic的条件性经济改善。不能仅因综合吨位更高就宣称煤炭产量或企业收益更高。')

    heading('八 经济边界与配置选择')
    rows=[]
    for p in POLICIES:
        for lo,hi in [(10,15),(10,20)]:
            x=inc(lo,hi,p);rows.append([NAMES[p],f'{lo}至{hi}',f(x['shovel_hourly_threshold_equal_ratio_of_mean_costs'],2),str(x['unitcost_lower_seed_count'])+'/20',ci(x['unit_cost'],3)])
    r.table(['策略','扩容','电铲小时费临界值','单位费用更低种子','单位费用配对差'],rows,[3.0,1.9,4.1,3.2,4.8])
    r.p('临界值以“平均班次总费用/平均运量”相等为条件计算，其余示例费率保持不变；它与上节“逐次单位费用再取均值”的统计口径略有区别。分母为正时，小时费低于正临界值有利于扩容；若临界值为负，则在其他费率不变且电铲小时费非负时，扩容不能降低这一平均费用比。归档结果同时给出0、50、100、200、500等小时费下的敏感性结果。')
    r.p('本轮完整执行全部通过的方案中，最低单位费用为'+(f'{cheapest[0]}台电铲的{NAMES[cheapest[1]]}。' if cheapest else '无可推荐方案。')+'这只是100车、5站、每站5名额及所选三档电铲数量中的条件性选择，不是车辆、电铲、换电站、电池数量组成的高维空间全局最优。费用参数或目标运量改变时，推荐也可能改变。')
    x=inc(15,20,'fixed_0p050')
    r.p('在当前示例费率下，固定MCF由15台增至20台，平均再增加'+f(x['metrics']['total_tons']['mean'],0)+' t运输量，但新增费用为'+f(x['total_cost']['mean'],0)+'参数单位，增量费用约为'+f(x['incremental_cost_per_incremental_ton'],3)+'参数单位/t，单位运输费用由'+f(group(15,'fixed_0p050')['unit_cost']['mean'],3)+'升至'+f(group(20,'fixed_0p050')['unit_cost']['mean'],3)+'。电铲小时费的相应临界值约为'+f(x['shovel_hourly_threshold_equal_ratio_of_mean_costs'],2)+'，低于当前采用的100。因此，若目标运量15台已能满足，不宜仅为提高总吨位继续增加到20台；若更高目标必须由20台才能覆盖，则应核算额外作业贡献是否足以支付扩容费用。')
    if cheapest:
        c=d['cross_configuration_vs_basic10'][str(cheapest[0])][cheapest[1]]['unit_cost']
        interpretation='区间位于零以下，表明在本轮示例费率和共同种子条件下单位费用较低，但不代表实际企业利润已经提高。' if c['ci95'][1]<0 else '区间跨零或未支持费用降低时，只能表述为当前候选中的费用点估计，不能宣称已统计确认更低。'
        r.p('该候选相对10台电铲Basic的单位费用配对差为'+ci(c,4)+' 参数单位/t。'+interpretation+'更换总吨位目标为分物料目标后，还需要重新筛选候选。')
    targets=[180000,190000,200000,220000,230000]
    rows=[]
    for target in targets:
        pool=[x for x in qualified if group(*x)['min_tons']>=target]
        win=min(pool,key=lambda x:group(*x)['total_cost']['mean']) if pool else None
        rows.append([f(target,0),f'{win[0]}台 {NAMES[win[1]]}' if win else '无合格候选',f(group(*win)['total_cost']['mean'],0) if win else '—'])
    r.table(['班次目标运量 t','20次均达标且完整执行的最低总费用候选','示例总费用'],rows,[3.7,9.1,4.2])
    r.p('目标筛选是对已完成的整班结果进行事后比较，没有达到目标即停工的控制，也没有补充运行。它说明同一费用口径下哪些已测方案能够覆盖目标，不能解释为缩短班次后的真实预算。现场若要求煤炭与剥离分别达标，还需用两个目标同时筛选。')

    heading('九 可直接用于论文的结果表述')
    r.p('为分析装载资源配置对调度策略表现的影响，在采煤与剥离混合工况下设置10、15和20台电铲三个水平，采煤与剥离电铲数量比例保持为2∶3。车辆规模、换电资源、班次、路线需求及策略参数保持一致，新增电铲设置于原工作面，继承其道路接入关系和服务参数。各配置采用20个共同随机种子，对Basic、固定窗口MCF、SS-AMBC及D3QN-MCF进行配对比较。')
    r.p('电铲扩容增强了联合分配策略对装载资源的协调利用。在10、15和20台电铲配置下，固定窗口MCF的平均总运输量分别为'+ '、'.join(f(m(n,'fixed_0p050','total_tons'),0) for n in [10,15,20])+' t，对应Basic为'+ '、'.join(f(m(n,'basic','total_tons'),0) for n in [10,15,20])+' t；同种子配对运量差分别为'+ '、'.join(f(gap(n,'fixed_0p050')['metrics']['total_tons']['mean'],0) for n in [10,15,20])+' t。该结果表明，装载资源增加并不对各类策略产生相同收益，固定工作面分配与集中联合匹配在新增能力利用方面存在差异。')
    r.p('上述增益同时伴随任务构成调整。在20台电铲下，固定窗口MCF相对Basic的采煤运输量变化为'+f(gap(20,'fixed_0p050')['metrics']['coal_tons']['mean'],0)+' t，剥离运输量变化为'+f(gap(20,'fixed_0p050')['metrics']['spoil_tons']['mean'],0)+' t。由于研究场景未设置逐工作面最低配额，策略可以将车辆转移至周转更有利的工作面。因此，本试验支持的是当前综合运输目标下的资源协调收益，而非两类生产任务均获得同比改善。')
    r.p('资源扩容后的系统表现需要结合队列和服务占用解释。固定窗口MCF的装载累计等待由10台电铲时的'+f(m(10,'fixed_0p050','load_queue_min'),0)+' truck-min变化至20台时的'+f(m(20,'fixed_0p050','load_queue_min'),0)+' truck-min，平均电铲利用率由'+f(m(10,'fixed_0p050','avg_shovel_utilization_pct'),1)+'%变化至'+f(m(20,'fixed_0p050','avg_shovel_utilization_pct'),1)+'%。由于车辆与补能资源未同步扩容，装载环节的能力增加将受到运输循环和后续服务条件的共同限制，不能据电铲数量比例直接推算运输量增长比例。')
    r.p('经济评价采用统一的参数化计费范围，同时检查产量目标与执行完整性。在示例费率下，新增电铲带来的运量收益与设备费用增量共同决定单位运输费用，因而运输量最高的配置不必然对应所有经营条件下的最优方案。对于采煤与剥离价值不同的生产系统，应分别核算两类作业的增量贡献，并依据目标工作量、设备小时费及配套资源条件选择扩容方案。')
    r.p('执行结果应与生产指标并列报告。到站SOC采用运行内最低值和多种子分布评价，资源占用、换电库存、执行时间线及班末返场由独立回放核查。未全部通过完整执行检查的配置保留用于分析策略边界，但不作为已满足完整运营条件的推荐方案。')
    r.p('上述表述适用于当前无逐工作面最低配额、无道路拥堵和无全站总充电功率约束的模型。不得改写为实际矿山已经实现相同比例增产、设备数量的普遍最优关系，或新增工作面能耗已获得现场验证。')

    heading('十 复现记录与结果使用说明')
    r.p('本轮新增正式运行160次，对照复用80次，共240次。新增运行均保存无损压缩事件回放、结果摘要与审计；分析阶段重新读取并审计全部240次回放，校验文件哈希。10台电铲的四种策略均通过原归档非计时指标回归检查；扩容后的Basic与SS-AMBC另作确定性复跑，结果一致。机器耗时与随机运行标识不作为确定性指标。')
    r.table(['验证项目','完成情况'],[['原始模型与结果保留','V3源文件及基准结果哈希保持一致'],['路线参数复用','新旧查询表不变 父子电铲路线需求完全一致'],['Basic分配','保持十个原工作面归属和40比60车辆构成'],['正式设计','2个新增配置 4种策略 20配对种子 共160次'],['回放检查','240次回放重新审计 与已归档审计一致'],['重复运行','15台Basic和20台SS-AMBC非计时指标及审计一致'],['MCF实现核查','扩容短班次中三种MCF均实际调用OR-Tools求解路径'],['版本一致性','模型 配置 策略与结果哈希固定 不覆盖历史版本']],[4.2,12.8])
    r.p('冻结模型标识为 '+d['model_sha256']+'。结果依据为results/completed.json及results/analysis/analysis.json；逐运行排队、工作面份额、最高单站利用率与审计细节见replay_diagnostics.json。model/shovel_plans.json记录增设位置、继承关系及Basic分车规则。实验复现说明提供运行顺序，费用敏感性不要求重新仿真。')
    r.p('本报告对“瓶颈转移”的判断是基于固定车队和补能条件下的观测证据。若后续要给出车辆、电铲、站点与电池的完整联合最优，还需对相应候选资源组合进行比较。本轮不将单一维度扩容结论扩大为已经取得高维资源全局拐点。')
    out=W/'delivery/混合工况电铲扩容与调度策略分析报告.docx';doc.save(out)
    (W/'delivery/混合工况电铲扩容与调度策略分析报告.md').write_text('\n'.join(r.lines),encoding='utf8')
    print(str(out))
if __name__=='__main__':main()

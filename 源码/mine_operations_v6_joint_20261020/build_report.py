"""Chinese engineering report from frozen held-out results, with editable tables."""
from pathlib import Path
import importlib.util,json
from docx.shared import Inches,Pt,Cm
W=Path(__file__).resolve().parent;A=W/'results/analysis'
spec=importlib.util.spec_from_file_location('layout',W.parent/'mine_operations_v3_20261020/build_report.py');layout=importlib.util.module_from_spec(spec);spec.loader.exec_module(layout);layout.A=A
POLICIES=['basic','fixed_0p050','ss_ambc','d3qn_mcf','rh_alns'];NAMES={'basic':'Basic','fixed_0p050':'固定MCF','ss_ambc':'SS-AMBC','d3qn_mcf':'D3QN-MCF','rh_alns':'RH-ALNS'}
def f(x,n=1):return '—' if x is None else f'{x:,.{n}f}'
def ci(x,n=1):return f"{f(x['mean'],n)} [{f(x['ci95'][0],n)}, {f(x['ci95'][1],n)}]"
def short(cfg):return cfg.replace('T','').replace('_S','/').replace('_W','/').replace('_B','/')
def main():
    d=json.loads((A/'analysis.json').read_text(encoding='utf8'));validation=json.loads((W/'results/validation.json').read_text());assert validation['formal_run_count']==d['confirmation_run_count']
    r=layout.Report();doc=r.doc;sec=doc.sections[0];sec.page_width=Inches(8.5);sec.page_height=Inches(11);sec.top_margin=Cm(1.8);sec.bottom_margin=Cm(1.8)
    doc.core_properties.title='平均电铲利用率目标下的联合扩容与调度策略分析报告';doc.styles['Normal'].font.size=Pt(11)
    base_table=r.table
    def table(*args,**kwargs):
        base_table(*args,**kwargs);tab=doc.tables[-1]
        for i in {0,1,len(tab.rows)-2}:
            if i>=0:
                for cell in tab.rows[i].cells:
                    for p in cell.paragraphs:p.paragraph_format.keep_with_next=True
    r.table=table
    def heading(text,breakpage=False):
        p=doc.add_heading(text,1);p.paragraph_format.page_break_before=breakpage;r.lines.extend(['## '+text,''])
    groups=d['groups'];configs=list(groups)
    def g(c,p):return groups[c][p]
    def m(c,p,k):return g(c,p)['metrics'][k]['mean']
    def winner(target,strict='mean'):return d['economics'][str(target)][strict]['cheapest_unit_cost']
    def describe(x):return '没有合格候选' if x is None else short(x['configuration'])+'配置下的'+NAMES[x['policy']]
    total=d['confirmation_run_count'];passed=validation['scientific_execution_audit_passed'];w70=winner(70);w80=winner(80)
    r.title('平均电铲利用率目标下的联合扩容与调度策略分析报告')
    r.p('本研究在采煤与剥离混合工况下，以70%和80%作为整班平均电铲利用率下限，联合调整矿车、电铲与补能资源。先用5个探索种子筛选，再冻结'+str(len(configs))+'个共同配置，采用另一组20个独立配对种子比较Basic、固定MCF、SS-AMBC、D3QN-MCF与RH-ALNS，共完成'+str(total)+'次正式运行。道路、切片需求和原四种策略参数保持冻结；RH-ALNS为近期文献方法的工程迁移版。')
    r.p('在当前示例计费范围内，按20次平均利用率达到70%且20次均通过完整执行审计筛选，最低单位费用候选为'+describe(w70)+'；80%目标下为'+describe(w80)+'。这是已测候选中的条件选择，不是全资源空间的全局最优，也不代表企业实际利润。经济推荐同时要求目标达成和执行完整。')
    r.table(['平均利用率目标','最低示例平均单位费用方案','单位费用','综合运量 t','采煤运量 t','剥离运量 t'],[[f'{target}%',describe(winner(target)),f(winner(target)['unit_cost'],3) if winner(target) else '—',f(winner(target)['tons'],0) if winner(target) else '—',f(winner(target)['coal'],0) if winner(target) else '—',f(winner(target)['spoil'],0) if winner(target) else '—'] for target in [70,80]],[1.6,6.1,2.1,2.4,2.4,2.4])
    r.p('全文配置统一按“矿车数/电铲数/换电站数/每站周转名额”表示。利用率是所有启用电铲装载服务时间的平均值，不剔除闲置电铲；资源数量增长后是否仍然经济，需要同时检查运输量、物料构成、排队和执行条件。')
    r.p('正式运行中'+str(passed)+'/'+str(total)+'次通过完整执行审计。未通过运行全部保留在均值与配对分析中，但相关策略配置不进入稳健经济推荐。到站SOC为正与完成班末返场属于不同检查，报告分别评价。')
    r.p('若进一步要求平均利用率的95%下置信限也达到目标，70%组的最低费用候选改为'+describe(winner(70,'lower_ci'))+'；80%组仍为'+describe(winner(80,'lower_ci'))+'。该口径反映均值估计的不确定性，不保证未来每班或每台电铲均达标。')
    bigc,bigp=max(((c,p) for c in configs for p in POLICIES if g(c,p)['parameters']['shovel_count']==20 and g(c,p)['complete_passed']==20),key=lambda cp:m(cp[0],cp[1],'avg_shovel_utilization_pct'))
    r.p('20铲组中20次均完整执行候选的最高平均利用率出现在'+short(bigc)+'配置的'+NAMES[bigp]+'，为'+f(m(bigc,bigp,'avg_shovel_utilization_pct'),2)+'%。'+('其均值仍未达到80%，不能把更大车队等同于目标必然达成。' if m(bigc,bigp,'avg_shovel_utilization_pct')<80 else '其目标合格性还需结合置信区间判断。')+'资源决策应结合上下游服务匹配和费用，不只追求设备数量增长。')

    heading('一 研究设计与利用率目标',True)
    r.p('电铲利用率采用整班口径：各启用电铲在1260 min内的实际装载服务时间求和，再除以电铲数量与班次时长的乘积。70%和80%是最低平均目标，而非强制恰好取值；同一配置可以同时满足两个目标。若费用最低候选利用率高于70%，并不应为了凑成70%而人为增加电铲或删除任务。')
    r.p('平均达标不保证每台电铲达标，也不保证每个种子达标。因此同时报告逐铲利用率、低于40%的电铲数、种子达标次数、平均值的95%置信区间，以及下置信限达标的更严格经济筛选。当前场景没有逐工作面最低产量要求，不能将利用率平均值解释为各工作面均衡完成计划。')
    r.table(['项目','设置'],[['研究场景','采煤与剥离混合工况 电铲10 15 20台'],['空间与需求','沿用扩展矿区273条道路及3852个切片 查询表和路线需求冻结'],['车辆与班次','同类型车辆 800 kWh 名义载荷100 t 1260 min'],['补能过程','换电6 min 换下电池按剩余SOC线性充电 0至100%参考75 min'],['探索种子','20291001至20291005 共5个'],['独立正式种子','20301001至20301020 共20个 与探索不重叠'],['筛选参照','固定MCF 合格候选按费用筛选 未达标目标另列边界比较'],['正式比较','五种策略在相同冻结配置和相同随机种子下运行'],['保留与限制','不覆盖V3至V5 不重新标定能耗 不重新训练学习策略']],[4,13])
    r.p('探索阶段以单位运输示例费用筛选资源，正式阶段重新评价目标达成和执行完整性，而不是默认初筛结果必然复现。参考策略筛选也可能使某些配置更适合固定MCF，因此所有方法的利用率与合格性均单独判断，并不要求其他方法在同一资源下自动达到相同水平。')
    r.p('学习型策略沿用原100车正常配置下形成的权重，不在本轮更大车队和新增设施下重新训练。因此本研究检验冻结策略的扩展适应表现，不是为每个资源规模分别训练后的能力上限。RH-ALNS也采用探索前固定的有界搜索预算；其结果不能代表任意搜索预算或原文完整算法的最优表现。')

    heading('二 资源初筛与补能扩容依据')
    r.p('初筛先比较10铲配100、120、140车，15铲配130、150、180车，20铲配160、200、240车，初始均为5站、每站5个周转名额。每个候选使用5个探索种子。随后依据充电占用、换电工位占用和队列等待作窄范围扩展，而不是将所有设施按相同比例增加。')
    r.image('screen_curves.png','图1 探索阶段不同车铲与补能配置的平均电铲利用率',16)
    r.p('图1在每个车队规模下取5次均完整执行候选中的最高平均利用率；各点的补能配置可能不同，完整配置见下表。因此曲线表示已测资源组合的表现上界，不是保持补能资源不变的车辆数量单因素效应。')
    r.p('换电等待按到站时刻、前一换电服务结束时刻和所选周转名额就绪时刻顺序分解。此分解是时间线归因，并不能单独识别因果：前车等待电池也可能推迟后车工位可用时间。故扩容判断同时参考充电利用率与保持其他资源不变的比较，不能把所有换电等待都解释为站点数量不足。')
    r.table(['探索配置','平均利用率 %','平均运量 t','完整执行','换电等待每次 min'],[[ '/'.join(map(str,x['resource'])),f(x['u'],2),f(x['q'],0),str(x['pass'])+'/5',f(x['wait_per_swap'],2)] for x in d['selection']['screen_summary']],[3.8,3.2,3.6,2.7,3.7])
    r.p('在20台电铲与270辆车的探索中，增加并行站点并不必然带来利用率提升。探索规则因而在正式种子启用前作了有记录的扩展：若补能服务增量未提高目标指标，就继续检查车铲匹配与工作面分配，而不是持续堆加同类资源。原规则及扩展规则均归档，未读取正式比较结果反向选择配置。')
    r.p('新增站点在原站点附近共用既有道路节点，具有独立换电工位、库存和周转名额，反映并行服务能力扩充，不代表空间覆盖范围扩大。新增站按预设顺序启用，并未求解站址组合最优。增加周转名额同时增加等效独立充电通道，本轮没有全站总充电功率约束；现场建设需要另行核查供电条件。')

    heading('三 冻结配置与两档目标的关系')
    r.table(['参考目标','电铲规模','冻结配置','探索利用率 %','参考目标状态'],[[str(x['target_pct'])+'%',x['shovels'],'/'.join(str(x['configuration'][k]) for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']),f(x['screen']['u'],2),'达到' if x['reference_target_met'] else '未达到 边界比较'] for x in d['selection']['selection']],[2.1,1.9,5.5,3.5,4.0])
    r.p('20铲80%目标在探索范围内未达到。350车、20铲、10站、每站10名额是探索中5次均完整执行且平均利用率最高的边界比较配置，不是80%达标方案。保留该配置用于检验不同策略能否改善资源利用，并观察继续扩容的效率代价。该组仍以80%为目标，沿用全部启用电铲的统计口径。')
    r.p('其他配置的目标标签由固定MCF的探索表现确定。正式比较使用同一组资源，不针对不同策略重新更换车队或补能数量。若同一配置被两个目标同时选中，其20次正式运行仅执行一次并用于两组目标筛选，避免把重复使用的数据当作新增独立样本。')
    r.p('每个站点的名额数不是车队全部电池数。按当前一车一包与站点独立周转假设，车队运行电池和站点周转电池的名义总数为矿车数加站数乘每站名额；其中名额还关联等效充电通道。缺少真实租赁计费时，不将该数量直接换算为实际采购投资。')
    r.table(['配置','车铲比','每站矿车数','站内周转包总数','含车载名义总包数'],[[short(c),f(g(c,'fixed_0p050')['parameters']['truck_count']/g(c,'fixed_0p050')['parameters']['shovel_count'],1),f(g(c,'fixed_0p050')['parameters']['truck_count']/g(c,'fixed_0p050')['parameters']['station_count'],1),g(c,'fixed_0p050')['parameters']['station_count']*g(c,'fixed_0p050')['parameters']['battery_packs_per_station'],g(c,'fixed_0p050')['parameters']['truck_count']+g(c,'fixed_0p050')['parameters']['station_count']*g(c,'fixed_0p050')['parameters']['battery_packs_per_station']] for c in configs],[3.8,2.5,3.0,3.8,3.9])

    heading('四 RH ALNS基线的实现与文献边界')
    r.p('新增基线参考Xin、Qu、D’Ariano与Xin于2026年发表于International Journal of Production Research的研究，DOI为10.1080/00207543.2026.2644566。该文以电动矿车运输、装卸与换电的一体化调度为对象，采用三阶段自适应大邻域搜索。作者公开全文提供算法结构，本文实现据此迁移搜索思想，而非完整复现其模型和实验。')
    r.p('原文针对给定任务集合优化工期，本研究的任务由在线生产过程生成，评价整班运输表现，因此目标函数、编码和适用规模不同。这里的电量感知指SOC与换电安排，不涉及电池健康状态或寿命预测。方法名称统一使用“RH-ALNS工程迁移基线”，不能写成完整复现或击败原文SOTA。')
    r.table(['环节','本轮实现'],[['决策入口','与固定MCF相同的0.050 min微批窗口及最大批量限制'],['短期预测','120 min 每车最多2个动作 只承诺当前首个动作'],['破坏算子','随机任务 高代价任务 同原工作面任务'],['修复算子','贪心与后悔值优先的有界重插入'],['搜索控制','每批8次扰动 自适应算子权重 模拟退火接受'],['状态解码','复制资源日历 预测装载卸载换电及后续退出条件'],['信息边界','仅当前SOC与计划消耗 装载时长上界 不读取未来实际随机时长'],['执行与回退','使用共享的执行前重检 顺序资源预约和独立回放审计']],[3.6,13.4])
    r.p('RH-ALNS搜索短期任务安排及补能后的后续选择，不只是重新求解与MCF完全相同的单步线性分配问题。它改变了分配与序列搜索机制，故与MCF的差异属于系统级方法比较。原三种MCF之间仍可在共享分配器下解释清空时机作用；不能将RH-ALNS的所有变化也归因于清空机制。')
    r.p('文献题名为Battery-aware integrated scheduling of open-pit electric mining trucks: MIP model and three-stage adaptive large neighbourhood search。出版社入口：https://doi.org/10.1080/00207543.2026.2644566 。作者机构题录：https://iris.uniroma3.it/handle/11590/547317 。算法核查采用作者公开全文，来源及本地实现差异保留在方法说明中。')

    heading('五 平均电铲利用率与逐铲差异')
    r.table(['配置']+[NAMES[p] for p in POLICIES],[[short(c)]+[f(m(c,p,'avg_shovel_utilization_pct'),2) for p in POLICIES] for c in configs],[3.4,2.72,2.72,2.72,2.72,2.72])
    r.image('utilization.png','图2 正式20种子平均电铲利用率及95%置信区间',16)
    r.p('表中利用率单位为%。虚线分别为70%和80%目标。配置在参考策略初筛中达标，不代表五种策略均达标；正式达标判断采用本表及其置信区间。统计在固定启用设备集合上进行，包含空闲和低利用率电铲。')
    r.table(['配置','策略','70%达标种子','80%达标种子','低于40%的电铲均数'],[[short(c),NAMES[p],str(g(c,p)['target_attainment']['70']['seed_count'])+'/20',str(g(c,p)['target_attainment']['80']['seed_count'])+'/20',f(m(c,p,'shovels_below40_count'),1)] for c in configs for p in POLICIES],[3.5,3.1,3.3,3.3,3.8])
    r.p('逐铲差异用于区分整体资源不足和工作面分配不均。最高电铲利用率接近饱和但仍有较多电铲低于40%时，主要问题不一定是电铲总数不足。当前无工作面配额，较短或更易执行的任务会改变车辆去向；平均利用率与各工作面计划完成情况不能互相替代。')
    r.image('per_shovel.png','图3 最大冻结车队配置下五种策略的逐铲平均利用率',16)

    heading('六 运量与同配置策略差距')
    r.table(['配置']+[NAMES[p] for p in POLICIES],[[short(c)]+[f(m(c,p,'total_tons'),0) for p in POLICIES] for c in configs],[3.4,2.72,2.72,2.72,2.72,2.72])
    r.image('throughput.png','图4 正式20种子平均综合运输量及95%置信区间',16)
    r.p('综合运输量为采煤与剥离完成吨位之和。它是本轮统一生产指标，不应称为煤炭产量。以下给出固定MCF及RH-ALNS相对Basic的同种子差值；置信区间以20个配对差计算，未作多重比较校正。其余配对结果完整归档。')
    r.table(['配置','策略','运量配对差 t及95%区间','平均提升 %'],[[short(c),NAMES[p],ci(d['paired_vs_basic'][c][p]['metrics']['total_tons'],0),f(d['paired_vs_basic'][c][p]['gain_pct']['mean'],2)] for c in configs for p in ['fixed_0p050','rh_alns']],[3.5,2.6,8.3,2.6])
    r.p('三种MCF与RH-ALNS之间的均值排序应结合配对区间，不把少量吨位差自动解释为稳定优势。RH-ALNS的搜索次数和计算耗时另行记录，较多计算并不自动代表生产表现更好；实测机器耗时也不属于随机种子确定性复现指标。')
    r.table(['配置','RH相对固定MCF运量差 t','SS相对固定MCF运量差 t','D3QN相对固定MCF运量差 t'],[[short(c)]+[ci(d['paired_vs_fixed'][c][p]['metrics']['total_tons'],0) for p in ['rh_alns','ss_ambc','d3qn_mcf']] for c in configs],[3.4,4.53,4.53,4.54])
    for c in configs:
        leader=max(POLICIES,key=lambda p:m(c,p,'total_tons'))
        sentence=short(c)+'配置中，运量均值最高的是'+NAMES[leader]+'，为'+f(m(c,leader,'total_tons'),0)+' t，平均电铲利用率为'+f(m(c,leader,'avg_shovel_utilization_pct'),2)+'%，完整执行'+str(g(c,leader)['complete_passed'])+'/20。'
        z=d['paired_vs_basic'][c]['fixed_0p050'];sentence+='固定MCF相对Basic的配对运量差为'+ci(z['metrics']['total_tons'],0)+' t，平均相对变化'+f(z['gain_pct']['mean'],2)+'%。'
        sentence+='运量排序仅描述当前资源条件，不替代利用率目标和执行条件筛选。'
        r.p(sentence)
    r.table(['配置','固定MCF清空均数','SS-AMBC清空均数','D3QN清空均数','RH搜索批次数'],[[short(c),f(m(c,'fixed_0p050','batch_count'),0),f(m(c,'ss_ambc','batch_count'),0),f(m(c,'d3qn_mcf','batch_count'),0),f(m(c,'rh_alns','batch_count'),0)] for c in configs],[3.4,3.4,3.4,3.4,3.4])
    r.p('RH列是搜索触发批次而非MCF求解次数。三种MCF的清空次数可比较，但批次较少不自动保证累计计算耗时更低。单次运行耗时受并行执行及机器负载影响，归档的毫秒记录只作本机运行开销参考，不作为严格的跨算法速度基准。')
    method_pass={p:sum(g(c,p)['complete_passed'] for c in configs) for p in POLICIES}
    r.p('六组资源配置合计，'+ '，'.join(NAMES[p]+'完整执行'+str(method_pass[p])+'/'+str(20*len(configs)) for p in POLICIES)+'。这一汇总描述本轮样本表现；各资源组条件不同，不把跨组通过比例解释为统一的未来可靠性概率。运量、执行完整性及清空开销仍按共同配置分别判断。')
    r.p('RH-ALNS在最大配置下的运输量均值与较高运量方法接近，但执行完整性不足，因而不进入该配置的经济推荐。该结果提示当前有界滚动实现的终端服务日历与退出衔接仍需改进和检验，不构成原文ALNS算法能力较弱的证据。若论文需要将其作为强可行基线，应先完善这部分实现并开展新的独立验证，而非仅比较本轮运输量均值。')

    heading('七 任务构成与资源瓶颈')
    r.table(['配置','策略','采煤运输 t','剥离运输 t','重载平均运距 km'],[[short(c),NAMES[p],f(m(c,p,'coal_tons'),0),f(m(c,p,'spoil_tons'),0),f(d['diagnostics'][c][p]['loaded_km']['mean'],3)] for c in configs for p in POLICIES],[3.5,3.1,3.5,3.5,3.4])
    r.p('若某策略增加总吨位的同时减少采煤量，就不能宣称其煤炭生产表现也更好。资源扩容还可能使原先较少执行的长距离工作面得到服务，改变单位吨位电耗与运输时间。为此同时归档各原工作面份额和完成吨公里，避免把不同任务组合的差异全部解释为同任务效率提升。')
    r.p('下游卸载设施本轮保持不变：3个原煤受料点各单工位、服务3 min，9个排土点各单工位、服务2.3 min。对应名义连续服务能力为1.000和3.913车次/min。以下仅按各电铲名义装载时长换算“每台均为80%”时的产出频率，用于检查上下游服务匹配，不计启动、行驶、随机服务波动或班末退出。')
    r.table(['电铲总数','采煤电铲数','每台80%时采煤车次/min','每台80%时剥离车次/min'],[[x['shovels'],x['coal_shovels'],f(x['coal_trips_per_min_if_each_at80'],3),f(x['spoil_trips_per_min_if_each_at80'],3)] for x in d['nominal_service_capacity_check']],[2.5,3.1,5.7,5.7])
    r.p('20铲包含8台采煤电铲，其全部达到80%时的名义供给频率高于现有原煤受料服务能力。因此，装载资源翻倍后不能假定下游受料能力仍有同比余量。本文目标是全体平均80%，并不要求各铲均为80%；上述核算不能证明全体80%绝对不可达，却表明继续增加矿车或补能资源并不能消除所有上下游不平衡。当前仅模拟受料卸载服务，不能把这一边界等同于实际破碎机或输送带能力。')
    r.table(['配置','原煤受料平均 %','原煤最高单点 %','排土平均 %','排土最高单点 %'],[[short(c)]+[f(d['diagnostics'][c]['fixed_0p050']['unload_utilization'][mat][key]['mean'],2) for mat,key in [('coal','mean_pct'),('coal','peak_pct'),('spoil','mean_pct'),('spoil','peak_pct')]] for c in configs],[3.8,3.3,3.3,3.3,3.3])
    r.p('上表为固定MCF的实际卸载占用，平均值包含同物料的全部卸载点，最高值先逐运行取最高单点，再对20次求均值。全局服务能力与空间分配不均需要分开：若平均占用不高而某单点接近饱和，应先检查任务去向与接入条件；不能只根据名义总能力或某个高占用点就认定应新建全部卸载设施。')
    r.table(['配置','策略','装载等待','卸载等待','换电等待','最高工位利用 %'],[[short(c),NAMES[p],f(m(c,p,'load_queue_min'),0),f(m(c,p,'dump_queue_min'),0),f(m(c,p,'swap_queue_min'),0),f(m(c,p,'peak_station_utilization_pct'),1)] for c in configs for p in ['basic','fixed_0p050','rh_alns']],[3.2,2.6,2.8,2.8,2.8,2.8])
    r.p('等待单位为全车队累计truck-min，既受单任务等待影响，也受完成任务数影响。最高单站占用、充电名额占用和车辆时间分配用于补充判断。资源增量后等待缩短但运量不增加，说明该资源不是当时的主要增产约束；不能因为出现等待就认定继续增设同类设施必然经济。')
    r.image('cost_wait.png','图5 不同冻结配置的单位费用及换电等待',16)
    r.image('truck_time.png','图6 固定MCF在六组配置下的车队班次时间构成',16)
    r.p('图6以全部车辆乘班次时长为分母。其余时间包含停放、未记录的空闲区间及其他少量状态，不单独解释为故障或调度损失；行驶包括空载、重载、补能接驳及返场。该图用于区分车辆规模增加后时间主要消耗在运输、装载等待还是补能等待，不能替代道路拥堵测量。')
    for c in [configs[2],configs[-1]]:
        state=d['diagnostics'][c]['fixed_0p050']['mean_state_pct'];travel=sum(state.get(k,0) for k in ['to_loader','loaded_haul','to_swap','returning'])
        r.p(short(c)+'配置的固定MCF车队时间中，行驶占'+f(travel,2)+'%，装载等待占'+f(state.get('queue_load',0),2)+'%，卸载等待占'+f(state.get('queue_dump',0),2)+'%，换电等待占'+f(state.get('queue_swap',0),2)+'%。结合逐铲利用率与采煤、剥离任务比例，可判断扩容后主要时间负担的变化，但这些比例不能单独证明各约束的独立因果作用。')

    heading('八 到站SOC与执行完整性')
    r.table(['配置']+[NAMES[p] for p in POLICIES],[[short(c)]+[f(m(c,p,'swap_arrival_soc_min_pct'),3)+' / '+str(g(c,p)['complete_passed'])+'/20' for p in POLICIES] for c in configs],[3.4,2.72,2.72,2.72,2.72,2.72])
    r.p('单元格依次表示“运行内最低到站SOC均值 / 完整执行通过次数”，SOC单位为%。先取每次运行的最低到站值，再对20次运行求平均。完整执行同时要求SOC保持正值、资源与换电库存一致、车辆时间线合规及班末固定停车点返场，不能仅以最低SOC大于零判定全部通过。')
    r.image('arrival_soc.png','图7 正式运行最低到站SOC均值及95%置信区间',16)
    r.p('图7采用均值点和区间，纵轴未从零开始。相同资源内的差异应结合配对区间判断；跨资源变化还可能与路线组合、补能余量和换电时机有关。较高的最低到站SOC并不自动代表更经济或整体执行更优，应与运量、等待和返场完整性共同解释。')
    recommendation_configs=sorted({winner(t)['configuration'] for t in [70,80] if winner(t)})
    if recommendation_configs:
        r.table(['推荐涉及的共同配置','策略','平均到站 %','最低宏均 %','P5宏均 %','全局最低 %'],[[short(c),NAMES[p],f(m(c,p,'swap_arrival_soc_mean_pct'),3),f(m(c,p,'swap_arrival_soc_min_pct'),3),f(m(c,p,'swap_arrival_soc_p05_pct'),3),f(g(c,p)['arrival_global_min'],3)] for c in recommendation_configs for p in POLICIES],[3.6,2.8,2.7,2.7,2.7,2.5])
        r.p('上表对费用推荐涉及的共同资源配置补充到站分布指标，五种策略仍使用同一组资源。平均到站、最低宏均和P5宏均均先在运行内计算，再对20次等权平均；全局最低是20次全部到站事件中的最小值，不是额外独立样本。')
    failures=[(c,p,g(c,p)) for c in configs for p in POLICIES if g(c,p)['complete_passed']<20]
    translations={'not_returned':'未返场','simulator_hard_constraint_events':'内核硬约束事件','trace_beyond_shift':'轨迹超出班次','soc_safety_margin_shortfall':'SOC裕度不足','location_discontinuity':'位置衔接不一致'}
    if failures:r.table(['配置','策略','完整执行通过','未通过类型与记录次数'],[[short(c),NAMES[p],str(x['complete_passed'])+'/20','；'.join(translations.get(k,k)+' '+str(n) for k,n in x['violations'].items())] for c,p,x in failures],[3.2,2.7,3.0,8.1])
    else:r.p('本轮所有正式运行均通过完整执行检查。该结果只适用于已测资源与信息条件，不构成其他配置的保证。')
    r.p('全部统计保留未通过运行，执行检查沿用同一电量准入、退出配置与信息边界。未返场、超时和电量不足分别标识；其中班末返场或超时反映当前冻结规则的执行边界，与电池耗尽不同。具体事件与原因可由独立回放追溯。')
    r.p('位置衔接不一致是回放中相邻状态的终点与起点未能对齐，属于执行或记录一致性问题，不能解释为合理的物理风险，也不能据此认定对应方法的理论调度能力较差。本轮按同一规则将其保留为未通过；涉及这些事件的方法比较需与工程实现边界一并说明，后续修复应另建版本并重新验证，不对冻结结果事后改判。')
    r.p('回放中的一个例子是100/10/5/5配置下RH-ALNS的20301019号种子：车辆T68在1256.004 min换电后SOC为100%，但班次仅剩约4 min，记录了无安全动作并未完成返场。该例说明到站电量充足与班末任务链完整并非同一条件，不能把这类未通过解释为电池耗尽，也不能仅凭SOC为正将其改判为完整执行。')
    r.p('20次全部通过仅描述样本内执行完整性，并不等于未来班次通过概率为100%，也不是现场安全认证。方法之间的执行差异同时反映分配结果、预测日历和共享退出机制的相互作用，不宜仅按到站SOC高低推断其原因。')

    heading('九 满足利用率目标的经济配置')
    r.p('费用沿用统一示例系数：容量换算电量单价1，矿车小时10，电铲小时100，站小时20，周转名额小时2，每次换电的不含电量服务费20。班次21 h，单位费用为各次运行费用除以完成吨位后求均值。没有企业真实报价，不能将参数单位写为企业实际成本或利润。')
    r.equation('C=',r'C=p_E E+H(c_N N+c_S S+c_W W+c_B W B)+c_X X')
    r.p('其中N、S、W、B分别为车辆数、电铲数、站点数和每站周转名额，E为容量换算电量，X为换电次数。周转名额费用代表电池与等效充电能力的合并情景项；未取得价格的维修、人员、融资和供电改造费用未计入，而非免费。')
    r.p('运营费用由运行结果统一重算，与MCF的内部综合代价、RH-ALNS的搜索得分相互独立，不能将算法目标值直接当作货币成本。软件维护、学习策略训练与部署费用也未取得企业计价，本轮没有据此比较全生命周期经济性。')
    r.p('真实租赁测算应明确车载包与站内周转包的收费范围。若按全部电池数量计租，不能只给WB个站内包收费而遗漏N个车载包；车辆小时项可统一纳入车载包费用，周转项再核算额外库存与充电能力。若换电服务价已包含电量，则不应重复计入电量项。本轮示例系数不代表这些租赁条款已获得企业确认。')
    r.table(['配置']+[NAMES[p] for p in POLICIES],[[short(c)]+[f(g(c,p)['unit_cost']['mean'],3) for p in POLICIES] for c in configs],[3.4,2.72,2.72,2.72,2.72,2.72])
    r.p('费用低但没有达到利用率目标，或存在未通过完整执行的种子，都不能进入相应目标组的推荐。以下在每种电铲规模内筛选已测五种策略，避免只给出跨规模的一个最优点而无法解释扩容关系。')
    rr=[]
    for target in [70,80]:
        for s in [10,15,20]:
            x=d['economics'][str(target)]['mean']['best_by_shovel_scale'][str(s)]
            rr.append([str(target)+'%',s,describe(x),f(x['utilization'],2) if x else '—',f(x['unit_cost'],3) if x else '—',f(x['tons'],0) if x else '—'])
    r.table(['目标','电铲','本规模合格候选最优方案','实际利用率 %','单位费用','运输量 t'],rr,[1.5,1.3,6.2,2.7,2.3,3.0])
    r.image('economic_candidates.png','图8 利用率达标且20次完整执行的费用与运量候选',16)
    r.p('图中仅展示合格候选，颜色表示策略，具体资源数见表。单位费用较低与总费用较低是不同目标；面对必须完成的工作量，应在达标候选中比较班次总费用。当前未设置采煤与剥离的收入权重，综合吨位费用不能替代分物料经营收益。')
    r.table(['目标','按均值达标的费用最优方案','按95%下置信限达标的费用最优方案'],[[str(target)+'%',describe(winner(target)),describe(winner(target,'lower_ci'))] for target in [70,80]],[2.4,7.3,7.3])
    r.p('下置信限筛选反映对平均利用率估计的不确定性，不等于保证未来所有班次或每台电铲均达标。若两种口径选出的方案不同，应报告这一差异，而不能只保留更有利的达标方式。')
    r.p('电池与充电通道在本轮同时扩容，因此不能据此单独估计“只增加备用电池”的效果。按每条等效通道640 kW换算，5站各5通道和10站各10通道分别对应16 MW与64 MW的名义并行功率。该数值仅解释仿真配置，不代表官网所列设备具有该整站功率。投用前必须核实640 kW究竟为整站总功率还是单通道功率；若为整站上限，增加库存并不同比提高充电速度，本轮费用排序不能直接作为现场建设结论。')

    heading('十 扩容的边际收益与费用敏感性')
    rr=[]
    for target,steps in d['coupled_scale_marginals'].items():
        for step,pp in steps.items():
            for p in ['basic','fixed_0p050','rh_alns']:
                x=pp[p];dq=x['metrics']['total_tons']['mean'];dc=x['total_cost']['mean']
                rr.append([target+'%',step.replace('_to_','至'),NAMES[p],f(dq,0),f(dc,0),f(dc/dq,3) if dq>0 else '不适用'])
    r.table(['目标','电铲规模变化','策略','增量运量 t','增量费用','增量费用每t'],rr,[1.5,2.7,2.6,3.3,3.3,3.6])
    r.p('上述为面向相应目标选取的联合配置之间作差，矿车、站点和库存可能同时变化，不能将增量全部归因于电铲数量。80%组涉及20铲的比较使用初筛参考策略未达标的边界配置，各策略的正式达标情况另行判断，不将该组直接解释为相同利用率下的扩容效果。增量费用每吨仅在增量运量为正时计算。若两类物料价值不同，应将采煤和剥离增量分别乘其边际贡献，再与新增费用比较，不能默认所有吨位产生相同收入。')
    screen_lookup={tuple(x['resource']):x for x in d['selection']['screen_summary']}
    if (310,20,10,10) in screen_lookup and (350,20,10,10) in screen_lookup:
        a=screen_lookup[(310,20,10,10)];b=screen_lookup[(350,20,10,10)]
        r.p('在5种子探索中，保持20铲、10站和每站10名额不变，将车队从310增至350辆，平均运量仅变化'+f(100*(b['q']/a['q']-1),2)+'%，平均利用率提高'+f(b['u']-a['u'],2)+'个百分点，而示例单位费用变化'+f(100*(b['cost_per_t']/a['cost_per_t']-1),2)+'%。这为该扩容序列存在收益递减区域提供了探索性依据，但310车未进入独立20种子正式比较，不能据此断言精确经济拐点就在310辆。')
    r.p('本研究能够识别已测扩容序列上的局部转折与费用取舍，不能从有限配置推断车辆、电铲、站址、库存及供电能力构成的高维空间存在唯一全局最优拐点。论文宜使用“已测候选中的经济配置”或“局部收益递减区域”，不使用已经求得全资源空间最优解的表述。')
    sens=[]
    label={'reference':'参考费率','energy_0.5':'电量单价减半','energy_2':'电量单价加倍','vehicle_hour_0.5':'车辆小时费减半','vehicle_hour_2':'车辆小时费加倍','shovel_hour_0.5':'电铲小时费减半','shovel_hour_2':'电铲小时费加倍','turnover_slot_hour_0.5':'周转名额费减半','turnover_slot_hour_2':'周转名额费加倍','station_hour_0.5':'站小时费减半','station_hour_2':'站小时费加倍'}
    for target in [70,80]:
        for name,x in d['economics'][str(target)]['mean']['price_sensitivity'].items():
            sens.append([str(target)+'%',label.get(name,name),short(x['configuration'])+' '+NAMES[x['policy']] if x else '无合格候选',f(x['unit_cost'],3) if x else '—'])
    r.table(['目标','费用条件','相应最低单位费用方案','单位费用'],sens,[1.7,4.0,8.0,3.3])
    r.p('以上只重算计费，不重新运行仿真。改变费用并没有让原策略自动重新优化调度，因此这些结果反映固定策略输出的费用排序敏感性，不是各费率下重新求得的最优调度。它也不能覆盖未知的电池租赁、线路改造或供电容量费用。')
    thresholds=[]
    for target in [70,80]:
        for x in d['economics'][str(target)]['mean']['pairwise_price_break_even']:
            low=x['plan_a'] if x['difference_slope_a_minus_b']>0 else x['plan_b']
            thresholds.append([str(target)+'%',str(x['plan_a']['resource']['shovel_count'])+'铲 与 '+str(x['plan_b']['resource']['shovel_count'])+'铲',label.get(x['price_key'],{'vehicle_hour':'车辆小时费','shovel_hour':'电铲小时费','station_hour':'站小时费','turnover_slot_hour':'周转名额小时费'}[x['price_key']]),f(x['reference_price'],2),f(x['critical_price'],3),str(low['resource']['shovel_count'])+'铲候选'])
    if thresholds:
        r.table(['目标','本规模最优候选比较','变化费率','参考值','相等临界值','低于临界值时较优'],thresholds,[1.3,3.7,3.6,1.8,3.1,3.5])
        r.p('临界值按样本平均单位费用对单项费率的线性关系求解，其他费率保持参考值，未估计临界值本身的置信区间。比较对象是前述各电铲规模内的合格候选，具体资源和策略见对应表。临界值两侧的完整排序仍可能受到其他候选影响，因此它是两方案的费用交点，不是全局配置切换边界。')
    selected={ (x['shovels'],x['target_pct']):x for x in d['selection']['selection']}
    for s in [10,15,20]:
        lo=selected[(s,70)];hi=selected[(s,80)]
        def key(x):
            p=x['configuration'];return f"T{p['truck_count']}_S{p['shovel_count']}_W{p['station_count']}_B{p['battery_packs_per_station']}"
        a,b=key(lo),key(hi);pa,pb=g(a,'fixed_0p050'),g(b,'fixed_0p050')
        r.p(str(s)+'铲规模下，由'+short(a)+'扩至'+short(b)+'，固定MCF平均利用率由'+f(m(a,'fixed_0p050','avg_shovel_utilization_pct'),2)+'%变为'+f(m(b,'fixed_0p050','avg_shovel_utilization_pct'),2)+'%，综合运输量变化'+f(100*(m(b,'fixed_0p050','total_tons')/m(a,'fixed_0p050','total_tons')-1),2)+'%，示例单位费用变化'+f(100*(pb['unit_cost']['mean']/pa['unit_cost']['mean']-1),2)+'%。'+('后一配置属于未达到80%参考目标的边界比较，不能解释为成功保持80%利用率。' if not hi['reference_target_met'] else '是否采用更高资源档位，还取决于目标运量和单位费用的取舍。'))

    heading('十一 生产目标下的方案选择')
    rr=[]
    for target in [70,80]:
        for x in d['economics'][str(target)]['mean']['total_ton_targets']:
            win=x['winner'];rr.append([str(target)+'%',f(x['required_total_tons_each_seed'],0),describe(win),f(win['total_cost'],0) if win else '—'])
    r.table(['利用率目标','每次运行目标运量 t','完整达标候选中最低总费用方案','班次示例总费用'],rr,[2.0,3.7,7.6,3.7])
    r.p('此表对完整21 h结果作事后目标筛选，并不包含达到目标后立即停工的策略。若企业同时要求煤炭产量、剥离量和各工作面进度，需要增加相应条件后筛选，不能仅按综合吨位选方案。超出已测候选能力时应报告无合格方案，不外推一个未经仿真的最优配置。')
    r.p('资源配置的实用结论应分两层表达：同一资源下比较算法的运行表现；满足利用率和生产要求时，再比较不同资源与算法组合的费用。两层不能混写成“某策略在更多车辆和更多补能资源下优于另一策略，所以算法本身更好”。')

    heading('十二 可用于论文的方法与结果表述')
    r.p('为分析装载能力扩容后的资源匹配关系，以整班平均电铲利用率70%和80%为两档下限，开展车铲与补能资源联合配置研究。探索阶段采用5个共同随机种子，在固定道路和需求参数下比较车队规模，并根据换电等待构成及资源占用逐步调整补能能力。配置筛选以固定窗口MCF为参照，在探索结果冻结后采用另外20个独立随机种子，对五种调度方法进行同配置配对评价。')
    r.p('电铲利用率采用全部启用设备的整班装载服务时间计算，并辅以逐铲分布和运行间置信区间评价。平均利用率达标并不意味着每个工作面均达到同等作业强度，因而将利用率、生产构成及执行完整性联合分析，避免仅通过车辆或电铲数量变化推断运输能力。')
    for target in [70,80]:
        x=winner(target)
        if x:
            c=x['configuration'];p=x['policy'];u=g(c,p)['metrics']['avg_shovel_utilization_pct'];soc=g(c,p)['metrics']['swap_arrival_soc_min_pct']
            r.p('在平均利用率不低于'+str(target)+'%且20次均通过完整执行检查的已测候选中，'+describe(x)+'取得最低的示例单位运输费用。其平均电铲利用率为'+ci(u,2)+'%，平均综合运输量为'+f(x['tons'],0)+' t，运行内最低到站SOC均值为'+f(soc['mean'],3)+'%，示例单位费用为'+f(x['unit_cost'],3)+'参数单位/t。该结论以当前计费范围、无逐工作面配额及现有资源模型为条件，不解释为企业实际利润或全配置空间的全局最优。')
        else:r.p('在平均利用率不低于'+str(target)+'%的目标下，本轮独立正式比较没有得到同时满足完整执行条件的费用推荐方案。这表明探索阶段的可行表现不能直接作为正式运营保证，相关配置仍可用于分析资源匹配与执行边界。')
    r.p('为补充不同方法路线的比较，引入参考近期电动矿车装卸与换电联合调度研究的RH-ALNS工程迁移基线。该方法通过有界的自适应破坏修复搜索，在当前资源日历和计划能量需求下预测短期任务安排，并仅执行首个动作。由于其改变了任务分配与序列搜索机制，相关结果属于系统级方法比较，不与三种MCF之间的清空时机比较混同。')
    mid=next(x for x in d['selection']['selection'] if x['shovels']==15 and x['target_pct']==70)['configuration']
    c=f"T{mid['truck_count']}_S{mid['shovel_count']}_W{mid['station_count']}_B{mid['battery_packs_per_station']}"
    z=d['paired_vs_fixed'][c]['ss_ambc']['metrics']['total_tons'];batchchange=100*(m(c,'ss_ambc','batch_count')/m(c,'fixed_0p050','batch_count')-1)
    relation='配对区间跨零，当前证据不足以认定两者运量存在稳定差异。' if z['ci95'][0]<=0<=z['ci95'][1] else ('配对区间位于零以上，表明该配置下SS-AMBC取得较高运量。' if z['ci95'][0]>0 else '配对区间位于零以下，表明该配置下清空开销与生产表现之间存在取舍。')
    r.p('在'+short(c)+'共同配置下，SS-AMBC相对固定MCF的配对运量差为'+ci(z,0)+' t，平均清空次数相对变化为'+f(batchchange,2)+'%。'+relation+'清空次数与生产运量分别评价，不以调用次数的改善替代生产效果，也不以少量吨位差掩盖计算组织方面的作用。')
    if configs:
        c=configs[-1];x=d['paired_vs_fixed'][c]['rh_alns']['metrics']['total_tons'];r.p('以'+short(c)+'这一共同配置为例，RH-ALNS相对固定MCF的配对运量差为'+ci(x,0)+' t。若区间跨零，则不能仅按平均值宣称稳定优越；方法评价还应结合资源利用、计算开销、最低到站SOC与完整执行。')
    r.p('经济分析采用统一参数化费用，并对车辆、电铲、补能资源及电量价格进行敏感性测算。结果用于识别在给定生产目标下可执行且费用较低的组合，不把更高利用率或更大综合吨位直接等同于更高经济收益。对煤炭与剥离价值不同的经营任务，应分别核算其产出贡献。')
    if method_pass['d3qn_mcf']==20*len(configs):r.p('在本轮六组冻结资源配置中，D3QN-MCF均完成20次运行的完整执行检查，表现出较一致的样本内执行完整性。其相对其他MCF方法的运输收益仍需结合各配置的配对置信区间判断，不能由该执行计数推导所有工况下均具有最高运输量或最低费用。')

    heading('十三 验证记录与适用范围')
    r.table(['验证项','记录'],[['探索与正式样本','探索'+str(d['screen_unique_run_count'])+'次 正式'+str(total)+'次 种子集合不重叠'],['旧版本回归','原四种策略非计时指标与已归档基准一致'],['RH-ALNS状态隔离','搜索不改变真实车辆 队列和预约记录'],['确定性复跑','最大冻结车队配置下五种策略的非计时结果及审计一致'],['回放检查','正式回放逐个校验哈希并重新独立审计'],['利用率口径','启用电铲全部进入分母 包括低利用率与空闲设备'],['完整执行','正式运行通过'+str(passed)+'/'+str(total)+' 未通过样本保留'],['模型一致性','固定模型与策略版本 不覆盖历史结果']],[4.0,13.0])
    r.p('模型标识为 '+d['model_sha256']+'。实验设计、筛选记录、冻结配置、正式结果与逐运行回放均归档。统计单位为一次种子运行，配对区间采用Student t方法；大量相关切片或到站事件不作为额外独立样本。')
    r.p('适用边界包括：没有道路交通容量模型、没有作业面并行互扰、没有全站总充电功率约束、没有逐工作面最低产量配额；新增站点代表原服务区域内的并行能力。现场应用应补充这些约束及企业费用。特别是大车队结果属于该仿真假设下的资源配置测算，不能作为现有道路能够承载相同规模车队的实证结论。')
    out=W/'delivery/平均电铲利用率目标下的联合扩容与五策略分析报告.docx';doc.save(out)
    (W/'delivery/平均电铲利用率目标下的联合扩容与五策略分析报告.md').write_text('\n'.join(r.lines),encoding='utf8')
    print(str(out))
if __name__=='__main__':main()

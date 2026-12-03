"""Use frozen analysis and the retained report design; no invented outcomes."""
from pathlib import Path
import importlib.util,json,hashlib,zipfile
import statistics
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt
W=Path(__file__).resolve().parent
REFERENCE=W.parent/'mine_operations_v6_joint_20261020/delivery/平均电铲利用率目标下的联合扩容与五策略分析报告.docx'
REFHASH='3441ce866f9c4740fc0f455a2951f1c94458d706a41596baa50195187c89c69b'
spec=importlib.util.spec_from_file_location('report_layout',W.parent/'mine_operations_v3_20261020/build_report.py')
layout=importlib.util.module_from_spec(spec);spec.loader.exec_module(layout)
layout.A=W/'results'
NAMES={'fixed_0p050':'固定MCF','ss_ambc':'原SS-AMBC','d3qn_mcf':'冻结D3QN-MCF','d3qn_retrained':'同预算重训D3QN','ss_d3qn_a':'增强A','ss_d3qn_b':'增强B'}

def read(p):return json.loads(p.read_text(encoding='utf8'))
def f(x,n=2):return f'{x:,.{n}f}'
def main():
    assert hashlib.sha256(REFERENCE.read_bytes()).hexdigest()==REFHASH
    a=read(W/'results/analysis.json');verification=read(W/'results/release_verification.json')
    r=layout.Report.__new__(layout.Report);r.doc=Document(REFERENCE);r.lines=[]
    body=r.doc._element.body
    for node in list(body):
        if node.tag!=qn('w:sectPr'):body.remove(node)
    r.doc.core_properties.title='SS AMBC增强调度方法实现与验证'
    formal=a['stage']=='confirmation';groups=a['groups'];selection=a['selection']
    r.title('SS AMBC增强调度方法实现与验证')
    if formal:
        r.p('本轮已完成共享执行机制修正、两级增强方法实现、同预算训练、独立筛选及20种子正式配对比较。A以D3QN替代原线性清空评分，B进一步加入供车机会和下游承诺压力的解析代价。以下结论均来自同一新版内的比较，不将公共日历和日志修正带来的变化归功于新增算法。')
    else:
        r.p('本轮已完成共享执行机制修正、两级增强方法实现、同预算训练和独立筛选。筛选未满足预先规定的正式比较启动条件，因此没有继续运行720次正式试验。本报告记录实现与筛选证据，不能据此宣布A或B已经优于强基线，也不能把有限预算下未获支持解释为该方法理论上无效。')
    gates=selection['gates']
    r.table(['方法','完整合格候选','超过重训D3QN的配置数','启动闸门'],[
        [NAMES[p],'有' if gates[p]['complete_candidate'] else '无',str(gates[p]['wins_of_6'])+'/6','通过' if gates[p]['passed'] else '未通过']
        for p in ['ss_d3qn_a','ss_d3qn_b']],[3.3,3.6,6.0,4.1])
    if not formal:
        def macro(left,right):
            return statistics.mean(x['relative_gain_pct']['mean'] for x in a['paired_comparisons'] if x['left']==left and x['right']==right)
        r.p(f"六配置等权汇总的筛选配对运量变化中，A相对同预算重训D3QN为{macro('ss_d3qn_a','d3qn_retrained'):.2f}%，B为{macro('ss_d3qn_b','d3qn_retrained'):.2f}%。这说明本轮增强没有形成跨配置平均优势。局部配置仍有正向结果，后文同时列出其运量与费用，不将局部收益扩大成普遍结论。")
    r.p('资源配置依次按矿车数、电铲数、换电站数和每站周转名额表示。企业生产指标采用采煤和剥离完成吨位之和，同时分别保留两类物料；综合吨位更高不等于煤炭生产更好。单位费用是统一示例费率下的条件测算，不是企业真实成本。')

    r.heading('一 共享执行机制与信息条件')
    r.p('旧回放中一部分位置衔接不一致发生在同一道路节点的原站与扩建站之间。原日志忽略零时长的转移，导致上一条记录停留在一个站点，而下一条换电记录直接出现在另一个逻辑站点。新版显式记录这种转移，审计仍检查资源身份、路径、SOC和时间线。旧回放未补造记录，也未事后改判。')
    r.p('新增换电准入检查同时核验已经接受请求的返场尾段，防止后续请求改变服务顺序后挤占其班末时间。班末满电车辆在资源不可行时优先采用可行返场路径；没有在班次前段新增统一提前退场规则。以上修正对所有比较方法共同生效，不作为A或B的独有创新。')
    r.p('公共装卸日历采用已承诺任务和装载时长上界。实际装载抽样只进入执行过程，策略不能读取事件队列中尚未发生的真实完成时间。新的等待动作推进一个已定义的0.05 min决策步，而不是提前知道下一请求将在何时到达。生产进度与队列成本按观察时刻结算，不把已经排程但尚未完成的吨位作为当前产量。')
    r.p('这些共同条件与V6不同，因此本轮不能直接复用旧运量、费用或策略排序。旧权重在新版中的结果属于冻结策略迁移表现；新机制的收益须在同一新版、相同资源和配对种子下判断。')
    r.p('六组资源沿用此前筛选出的配置，但不沿用旧版70%或80%的达标标签；新版利用率以本轮实际结果为准。若将增强方法用于下一轮资源规划，需要重新核对相应目标，而不能直接沿用旧版经济配置结论。回放采用0.001 min日志分辨率，低于这一量级的时间差异不作为算法优势。')

    r.heading('二 两级增强方法的具体实现')
    r.p('A保留微批组织、MCF分配器及确定性安全防护，用两动作D3QN选择等待或清空。单车也可以立即清空，不再因未凑足两辆而先行等待。原12维状态之外补充六维信息，覆盖到达后供车空档风险、可行任务重叠、可替代工作面及任务链时间裕度。生产进度按车队规模与班次归一化，不继续固定沿用一个车队的产量常数。')
    r.p('供车信息来自公共任务承诺，属于预测代理，不是对实际减少闲置的直接测量。当前可行工作面集合的重叠用于描述联合分配机会；完整任务链的返场裕度用于区分普通聚批与班末敏感请求。学习组件仍不能放松SOC、资源、库存和返场约束。')
    r.p('B在A之上修正MCF候选任务代价。到达后供车信用以一个装载服务时长为上限，并对同一电铲的重复候选递减，不把驶向远工作面途中已经无法避免的闲置累计为奖励。下游压力采用未来30 min内公共承诺的服务占用比例，折算为服务时间等价值，不重复叠加原目标已有的队列等待。')
    p=r.doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    math=OxmlElement('m:oMath')
    for text,index in [('c′','v,a'),(' = ',None),('c','v,a'),(' − α ',None),('G','v,a'),(' + β ',None),('P','v,a')]:
        def term(t):
            run=OxmlElement('m:r');node=OxmlElement('m:t');node.text=t;run.append(node);return run
        if index is None:math.append(term(text))
        else:
            sub=OxmlElement('m:sSub');base=OxmlElement('m:e');base.append(term(text));ind=OxmlElement('m:sub');ind.append(term(index));sub.extend([base,ind]);math.append(sub)
    p._p.append(math)
    r.p('上述信用和压力均为与原MCF代价匹配的时间等价值，α和β为无量纲系数。它们不等于企业货币费用。参数化运营费用在仿真结果上另行计算；不因某个MCF代价值降低就宣称企业成本下降。')
    price=read(W/'results/price_selection.json')['selected']
    r.p(f"训练资料内系数校准从0、0.5和1.0组成的九组候选中选择，本轮冻结α={price['alpha']:.1f}、β={price['beta']:.1f}。该过程额外使用54次校准运行，单独计入开销，不声称所有方法的超参数搜索总开销完全相同。没有设置工作面最低运量配额，也没有为了提高平均利用率删除闲置电铲。")

    r.heading('三 训练筛选与统计协议')
    counts=verification['stage_counts']
    r.table(['阶段','运行或模型数量','用途'],[
        ['工程检查','9组运行与9项单元测试','时间线 信息隔离 状态兼容与确定性'],
        ['系数校准',str(counts.get('coefficient_calibration',0))+'次','仅使用训练资料 冻结解析代价强度'],
        ['学习训练','9个候选 共108个整班回合','三类方法各3初始化 每候选12回合'],
        ['独立筛选',str(counts.get('validation',0))+'次','旧方法与全部训练候选 六配置各5种子'],
        ['正式比较',str(counts.get('confirmation',0))+'次','仅通过闸门后启用新的20个配对种子']],[3.2,5.2,8.6])
    r.p('普通重训D3QN、A和B使用相同的六类资源场景、训练回合数、初始化数量、隐藏宽度和更新频率。每个候选以两轮平衡次序覆盖六个资源配置；训练、筛选、正式比较和模型初始化的种子集合不重叠。A和B的输入维度较高，因此不声称三类模型参数总量完全相同。')
    r.table(['候选方法','初始化种子','完整筛选运行','相对固定MCF运量 %','平均示例单位费用'],[
        [NAMES[x['policy']],x['model_seed'],str(x['passed'])+'/30',f(100*x['mean_relative_q']),f(x['mean_unit_cost'],4)]
        for x in selection['diagnostics']],[3.5,3.2,3.2,3.8,3.3])
    r.p('训练目标采用观察到的完成吨位、已发生排队及硬约束事件，不用机器毫秒耗时奖励策略，也不要求固定的等待比例或清空次数降幅。候选先满足完整执行，再按六配置等权的相对运量评价；表现接近时优先单位示例费用较低者。筛选过程未访问正式种子结果。')
    r.p('正式启动闸门要求A或B存在30次均完整执行的候选，平均相对运量不低于同预算重训D3QN，并至少在六配置中的两组取得更高均值。正式结果按运行种子计算配对差与95%区间，五组预声明比较跨六配置构成Holm校正检验族。筛选区间仅描述探索性不确定性，不能作为模型选择后的独立显著性证据。')

    r.heading('四 同资源配置下的生产表现')
    r.p('下表保留三种旧策略及每类学习方法筛选后候选的全部种子运行，不剔除失败运行。未选中的初始化仍保留完整筛选记录，不把多个候选的结果拼接成一个模型，也不当作额外的独立正式样本。')
    for c,g in groups.items():
        r.doc.add_heading('资源配置 '+c.replace('/',' '),2)
        rows=[]
        for policy in NAMES:
            if policy not in g:continue
            x=g[policy];m=x['metrics']
            rows.append([NAMES[policy],f(m['total_tons']['mean'],0),f(m['coal_tons']['mean'],0),f(m['spoil_tons']['mean'],0),
                         f(m['avg_shovel_utilization_pct']['mean']),str(x['passed'])+'/'+str(x['n'])])
        r.table(['方法','综合运量 t','采煤 t','剥离 t','平均铲利用率 %','完整执行'],rows,[3.7,2.6,2.5,2.5,3.0,2.7])
    r.p('所有运行均进入均值，未删除失败样本。相同资源内的方法差异用于评价调度；跨配置比较同时改变车辆、电铲或补能能力，不能全部归因于算法。当前没有工作面进度配额，综合吨位的变化还需结合煤剥构成解释。')

    r.heading('五 新增机制的配对差与费用表现')
    r.image('paired_gains.png','图1 新增机制的配对运量变化及95%区间' if formal else '图1 筛选阶段新增机制的探索性配对区间',16.5)
    rows=[]
    for x in a['paired_comparisons']:
        s=x['difference_t'];lo,hi=s['ci95']
        rows.append([x['configuration'],NAMES[x['left']]+' − '+NAMES[x['right']],f(s['mean'],0),f'[{f(lo,0)}, {f(hi,0)}]',f(x['relative_gain_pct']['mean'])])
    r.table(['配置','比较','运量差 t','95%区间 t','变化 %'],rows,[3.5,4.8,2.5,4.3,1.9])
    r.p('差值为前者减后者，运量变化百分比先在同一种子内计算，再对种子等权平均，因而不必与两个运输量均值直接相除完全一致。区间跨零不证明等效；正式检验还需结合Holm调整结果，本轮筛选区间不作独立显著性证据。A与普通重训D3QN的比较评价状态和触发机制的增量，B与A的比较评价解析代价的增量；冻结D3QN和重训D3QN的差异反映重新训练及其适应性，三类作用不能混写。')
    rows=[]
    for c,g in groups.items():
        for policy in NAMES:
            if policy not in g:continue
            x=g[policy];m=x['metrics']
            rows.append([c,NAMES[policy],f(m['unit_cost']['mean'],4),f(m['swap_arrival_soc_min_pct']['mean'],3),f(m['batch_count']['mean'],0)])
    r.table(['配置','方法','示例单位费用','最低到站SOC %','清空次数'],rows,[3.5,4.0,3.5,3.4,2.6])
    r.p('最低到站SOC先在每次运行内取最小值，再对种子等权平均，不是所有到站事件的混合均值。到站SOC为正不替代资源、库存、时间线及固定停车点返场审计。清空次数减少与累计计算时间下降分别评价，本轮不以并行运行下的毫秒值判断严格速度优劣。')
    r.p('两种增强方法在六组配置下的平均清空次数均高于固定MCF，未保留原SS-AMBC少调用的特点。因此，本轮也不能表述为以更低的清空开销实现增产；增加调用是否值得，应由实际生产表现和部署条件共同判断。')
    r.p('费用沿用电量1、矿车小时10、电铲小时100、站小时20、周转名额小时2和不含电量换电服务次20的示例系数。电量来自800 kWh容量换算而非电表计量；未取得的租赁、人工、维修及供电改造价格未计入，不能把未计入项目解释为免费。')

    r.heading('六 方法选择与论文使用建议')
    if not formal:
        r.p('当前不建议仅凭这次筛选把增强A或增强B写成最终最优方法，也不建议为了保留SS-AMBC名称继续围绕同一组验证结果反复调参。实现可保留为可复现的增强候选，论文主结论仍应依托已有独立证据；如需继续训练，须另行声明预算与新的验证协议。')
        control='d3qn_retrained'
        for policy,c in [('ss_d3qn_a','210/15/6/10'),('ss_d3qn_b','350/20/10/10')]:
            if policy not in groups[c]:continue
            x=groups[c][policy]['metrics'];y=groups[c][control]['metrics']
            gain=next(z['relative_gain_pct']['mean'] for z in a['paired_comparisons'] if z['configuration']==c and z['left']==policy and z['right']==control)
            fee=100*(x['unit_cost']['mean']/y['unit_cost']['mean']-1)
            r.p(f"以{c}配置为例，{NAMES[policy]}的筛选平均运量为{f(x['total_tons']['mean'],0)} t，相对同预算重训D3QN的种子内运量变化平均为{gain:.2f}%，平均示例单位费用之比变化{fee:.2f}%。这是5种子筛选中的局部表现，不是20种子确认结果。运量提高而单位费用同时提高时，是否值得采用仍取决于生产目标，不能直接写成降本。")
        r.p('B相对A在最大车队上有正向变化，但在部分中等规模配置中明显下降，提示统一的供车信用和拥挤惩罚可能具有工况依赖性。此处是根据结果提出的解释假设，并非已完成独立机制归因。若继续研究，更值得检验的是何时启用代价修正，而不是继续无条件增加网络或只扩大同一组参数搜索。')
    else:
        r.p('方法选择应以每组资源下的执行合格和配对结果为依据。若A有效而B没有额外收益，保留A即可；若B只有局部配置受益，应限定适用条件。不能因某一资源组获得最高均值，就写成所有工况均优于固定MCF或普通D3QN。')
    r.p('可以在方法章节说明微批与MCF职责分离、公共承诺日历、18维瓶颈状态及解析任务代价；其中D3QN属于采用的成熟学习器，日志修正与共同防护属于工程基础。只有在同预算重训基线之上得到独立支持的部分，才能进一步凝练为新增方法贡献。')
    r.p('当前模型没有道路拥堵、作业面并行互扰、整站总充电功率及逐工作面最低产量约束。本轮结果不证明真实矿区已达到运力上限，也不提供全资源空间的全局经济最优。对生产需求与费用的解释仍须保留这些条件。')

    r.heading('七 复现接口与验证记录')
    r.p('代码入口沿用OperatingEngine.run，新增config_override与training_agent参数，以及d3qn_retrained、ss_d3qn_a、ss_d3qn_b策略标识。输入仍为车队、装载与换电资源、班次和种子；输出包含策略配置哈希、生产与SOC指标、完整回放及独立审计。正式计算从冻结配置加载，不在运行时重新选择权重。')
    r.table(['验证项','记录'],[
        ['原版保留','V6归档文件哈希复核通过'],['单元测试','9项通过 包含终止状态维度及真实不连续拒绝'],
        ['工程整班','短班次 100车和350车共同方法检查通过'],['随机协议','训练 验证 正式与初始化种子集合互不重叠'],
        ['训练回合','9候选各12整班回合'],['回放追溯',str(verification['replay_hashes_checked'])+'份哈希核验 所有结果均由工作进程重新独立审计'],
        ['额外复审',str(len(verification['additional_fresh_reaudits']))+'份分方法分配置回放再复核'],
        ['阶段条件','正式比较仅在预声明筛选闸门通过后启动']],[4.3,12.7])
    r.p('模型标识为'+verification['model_sha256']+'。完整设计、训练记录、系数选择、筛选诊断、结果及回放分别归档；源码说明保留共同机制变化及适用边界。')
    out=W/'delivery/SS-AMBC融合D3QN与瓶颈感知机制实现验证报告.docx';out.parent.mkdir(exist_ok=True)
    r.doc.save(out)
    with zipfile.ZipFile(REFERENCE) as old,zipfile.ZipFile(out) as new:
        preserve=[n for n in old.namelist() if n.startswith(('word/styles','word/theme/','word/numbering','word/footer','word/header','word/media/'))]
        differences=[n for n in preserve if n not in new.namelist() or old.read(n)!=new.read(n)]
        if differences:raise RuntimeError('Unexpected template part changes: '+str(differences))
    assert hashlib.sha256(REFERENCE.read_bytes()).hexdigest()==REFHASH
    print(str(out))

if __name__=='__main__':main()

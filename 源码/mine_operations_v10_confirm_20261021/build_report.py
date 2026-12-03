"""Create the final report from completed frozen analysis and retained design."""
from pathlib import Path
import hashlib
import importlib.util
import json
import re
import statistics
import zipfile
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

W=Path(__file__).resolve().parent
REFERENCE=W.parent/'mine_operations_v7_ssambc_20261020/delivery/SS-AMBC融合D3QN与瓶颈感知机制实现验证报告.docx'
REFHASH='4b21f2ca78448cddea70c03171c8624c81bec8e6e563c0e0a3ce297edcffdecb'
spec=importlib.util.spec_from_file_location('layout',W.parent/'mine_operations_v3_20261020/build_report.py')
layout=importlib.util.module_from_spec(spec);spec.loader.exec_module(layout)
layout.A=W/'results'
NAMES={'basic':'Basic','immediate_mcf':'立即MCF','ss_ambc':'原SS-AMBC','d3qn_mcf':'D3QN-MCF','ss_d3qn_b':'B'}
CASES={'mixed':'混合物料','spoil':'全剥离'}

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def f(x,n=2):return f'{x:,.{n}f}'
def signed(x,n=2):return f'{x:+,.{n}f}'
def pv(x):return '<0.001' if x<.001 else f'{x:.3f}'
def label(g):return CASES[g['case']]+' '+g['config']
def m(g,p,k):return g['methods'][p][k]['mean']


def equation(doc,terms):
    p=doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    o=OxmlElement('m:oMath')
    for text in terms:
        for token in re.split(r'(p_E|c_X)',text):
            if not token:continue
            if token in ['p_E','c_X']:
                s=OxmlElement('m:sSub');e=OxmlElement('m:e');sub=OxmlElement('m:sub')
                for parent,value in [(e,token[0]),(sub,token[2])]:
                    mr=OxmlElement('m:r');mt=OxmlElement('m:t');mt.text=value;mr.append(mt);parent.append(mr)
                s.extend([e,sub]);o.append(s)
            else:
                mr=OxmlElement('m:r');mt=OxmlElement('m:t');mt.text=token;mr.append(mt);o.append(mr)
    p._p.append(o)


def main():
    assert hashlib.sha256(REFERENCE.read_bytes()).hexdigest()==REFHASH
    a=read(W/'results/analysis.json');v=read(W/'results/release_verification.json');d=read(W/'inputs/design.json')
    raw=read(W/'results/completed.json')['runs']
    groups=a['groups'];tests=a['comparisons'];core=[x for x in tests if x['right']=='immediate_mcf']
    r=layout.Report.__new__(layout.Report);r.doc=Document(REFERENCE);r.lines=[]
    for node in list(r.doc._element.body):
        if node.tag!=qn('w:sectPr'):r.doc._element.body.remove(node)
    r.doc.core_properties.title='矿用运输瓶颈感知调度的两工况验证与经济性分析'
    def table(heads,rows,widths=None):
        layout.Report.table(r,heads,rows,widths)
        if len(rows)<=2:
            small=r.doc.tables[-1]
            for row in small.rows[:-1]:
                for cell in row.cells:
                    for p in cell.paragraphs:p.paragraph_format.keep_with_next=True
    r.table=table
    r.title(r.doc.core_properties.title)
    r.p(f"本轮在统一班末返场保护下完成320次独立配对运行。两种工况均以100辆矿车、10台电铲、5座换电站及每站5个电池周转名额比较五种方法，并在三组压力配置中进一步比较B与立即MCF。完整审计通过{v['full_passed']}/320次。报告重点判断B是否在简单强基线之上形成可重复的生产收益、这些收益是否抵消费用变化，以及论文应如何界定方法贡献。")
    positives=sum(x['tonnage']['mean']>0 for x in core)
    significant=sum(x['tonnage']['mean']>0 and x['tonnage']['p_holm']<.05 for x in core)
    cheaper=sum(x['unit_cost']['mean']<0 for x in core)
    r.p(f"相对立即MCF，B在五组预声明配置中的{positives}组取得更高平均运输量，其中{significant}组在11项运量比较的Holm控制后得到正向差异支持；平均示例单位费用在{cheaper}组较低。配置间差异应分别解释，不以跨配置平均值代替适用条件。费用为参数化情景值，不能据此宣称企业实际利润或实际降本比例。")
    joint=sum(x['tonnage']['mean']>0 and x['tonnage']['p_holm']<.05 and x['unit_cost']['mean']<0 and x['unit_cost']['p_holm']<.05 for x in core)
    r.p(f"按本轮预声明的多重检验控制，同时获得增产和降低示例单位费用支持的B对立即MCF配置数为{joint}。增产、节费或维持相近表现是不同结论，不能混写成全面降本增效。")
    if significant<5:
        r.p('独立结果不支持将B表述为跨工况统一最优策略。较稳妥的论文定位是保留瓶颈感知代价设计与系统评价贡献，限定其得到支持的应用条件，并将立即MCF保留为工程部署的简单强基线。不能只保留收益较大的配置而删去其受损情景。')
    elif cheaper<5:
        r.p('在所测配置中，B的运输量增益得到独立支持，但尚不能概括为所有配置均降低单位费用。是否采用B仍取决于目标运量、物料价值和费用参数，论文应分别表述增产与经济性。')
    else:
        r.p('所测配置为B提供了正向生产与示例费用证据，适用范围仍限于当前地图、资源、任务份额与执行条件，不能外推为跨矿区或企业真实利润的普遍改善。')
    r.table(['工况配置','B相对立即MCF运量 %','95%区间 %','单位费用变化 %'],[
        [CASES[x['case']]+' '+x['config'],signed(x['tonnage_relative_pct']['mean']),
         '['+f(x['tonnage_relative_pct']['ci95'][0])+', '+f(x['tonnage_relative_pct']['ci95'][1])+']',signed(x['unit_cost_relative_pct']['mean'])] for x in core],
        [5.1,4.0,4.4,3.5])

    r.heading('一 试验范围与既有材料复用')
    r.p('本轮将全资源网格的重复计算压缩为主要比较与压力复核两部分。主要比较保证两种工况在一致资源规模下具有完整的五方法证据；压力复核保留B此前明显受损和获益的混合工况，以及全剥离大车队场景。配置在正式种子启用前确定，未根据新结果增删。')
    r.table(['用途','工况与配置','方法数','种子数','运行数'],[
        ['主要比较','混合物料 100/10/5/5',5,20,100],['主要比较','全剥离 100/10/5/5',5,20,100],
        ['压力复核','混合物料 210/15/6/10',2,20,40],['压力复核','混合物料 350/20/10/10',2,20,40],
        ['压力复核','全剥离 300/10/5/5',2,20,40]],[2.5,7.3,2.4,2.4,2.4])
    r.p('配置顺序为矿车数、电铲数、换电站数和每站电池周转名额。五种方法分别为Basic、立即MCF、原SS-AMBC、冻结D3QN-MCF和B。压力配置只包含立即MCF和B，不据此给未运行的方法补写20种子结果。')
    r.p('共同仿真参数为同质电牛145、800 kWh标称容量、100 t名义研究载荷、1260 min班次、6 min换电，以及0至100%参考75 min的线性充电。各站库存与参考充电名额独立，不限制全站总功率。SOC操作裕度沿用原设置，名义载荷与线性充电是研究情景，不解释为车辆核定载荷或厂家实测充电曲线。')
    r.p('地图、设施、道路切片查询库、服务参数和冻结策略均复用现有版本，不重新标定或训练。旧资源曲线用于解释规模关系，旧5种子筛选结果不与新20种子混合计算置信区间；旧执行版本的20种子结果也不当作同版本正式结果。费用敏感性在本轮运行结果上重新计费，不额外仿真。')
    r.p('正式种子为20473001至20473020，与已归档训练和筛选种子不重叠。B沿用预先选定的权重及供车信用、拥挤代价系数0.5和0.5。没有在正式运行后重新选模型、调整系数或挑选有利种子。两种工况承担同一冻结策略的场景比较，不声称已获得所有矿区的普适结论。')

    r.heading('二 班末返场保护与方法实现')
    r.p('此前全剥离300车的一次固定窗口运行中，车辆完成换电后仍需等待0.050 min，导致原本可行的返场尾段超出班末约0.23 s。问题位于清空时序与任务链之间，而非SOC不足或最小费用流解算错误。本轮在所有MCF触发器的实际等待动作前统一检查返场余量，不为B设置单独权限，也不放宽审计标准。')
    r.p('当前SOC足以直接返场时，等待后的预计抵达时刻不得越过班末；必须先换电时，采用公共换电准入预测核验等待后的补能与返场尾段，同时保护已接受请求。检查只读取当前状态、计划能耗和公共承诺，不读取未来实际随机装载时长。Basic与立即MCF没有主动聚批等待，但仍服从相同能量、库存、资源和固定停车点返场要求。')
    historical=read(W/'results/regression/spoil/completed.json')['runs']
    hist=next(x for x in historical if x['group']=='historical_return_failure')
    r.p(f"工程核验包括12次运行与5项边界检查。原失败种子修复后完整审计通过，300辆车全部返场，返场保护强制清空计数为{hist['kpi'].get('return_deadline_forced_clears',0)}。该修复属于共同执行基础，不计作B的独有安全增益。正式运行在工程核验通过后启动。")
    r.p('立即MCF不主动等待，只合并同一时刻已经到达的请求，MCF代价及完整任务链保护与其他MCF方法一致。原SS-AMBC保留线性触发，D3QN-MCF保留原冻结触发模型。B沿用增强状态触发器，并对运输候选的供车机会和下游承诺压力进行解析代价修正。')
    equation(r.doc,["c' = c - ", 'αG', ' + ', 'βP'])
    r.p('G是车辆到达后潜在供车机会的时间等价信用，P是下游承诺负担的时间等价代理，均不是实际已减少的断供或企业货币费用。原始周期与排队费用保持不变；不设置每台电铲最低运量配额，也不无条件奖励低利用率电铲。D3QN作为采用的成熟学习工具，不作为原创网络结构。')
    held=sum(x['kpi']['dispatch_hold_min']>1e-8 for x in raw if x['label']=='ss_d3qn_b')
    r.p(f"B的100次正式运行中，存在主动调度等待的运行数为{held}。"+('当前行为以立即清空为主，新增收益不能归于已被验证的自适应等待机制；论文宜突出动态代价与滚动联合分配。' if held==0 else '触发与代价可能共同影响表现；本轮未增加A的正式消融，不能将B的全部差异单独归因于某一新增组件。'))

    r.heading('三 两种工况的主要生产比较')
    for g in [g for g in groups if g['phase']=='main']:
        r.doc.add_heading(CASES[g['case']]+' 百车配置',2)
        r.table(['方法','总运量 t','煤炭 t','剥离 t','铲利用率 %','完整审计'],[
            [NAMES[p],f(mm['total_tons']['mean'],0),f(mm['coal_tons']['mean'],0),f(mm['spoil_tons']['mean'],0),
             f(mm['avg_shovel_utilization_pct']['mean']),str(mm['full_passed'])+'/20'] for p,mm in g['methods'].items()],
            [3.5,3.0,2.8,2.8,2.7,2.2])
        x=next(x for x in core if x['case']==g['case'] and x['phase']=='main')
        r.p(f"B相对立即MCF的平均运量差为{signed(x['tonnage']['mean'],0)} t，95%配对区间为[{f(x['tonnage']['ci95'][0],0)}, {f(x['tonnage']['ci95'][1],0)}] t，种子内相对变化平均为{signed(x['tonnage_relative_pct']['mean'])}%，运量Holm调整p值为{pv(x['tonnage']['p_holm'])}。20个种子中B运量较高的次数为{x['wins_tonnage']}。煤炭差为{signed(x['coal_delta_t']['mean'],0)} t，剥离差为{signed(x['spoil_delta_t']['mean'],0)} t。")
    r.p('运输量为班次内完成卸载的任务吨位。混合工况的煤炭与剥离不可直接当作相同经济价值的产品，综合运量仅为组织效率指标之一。全剥离工况的运输量不称为煤炭产量。')
    r.table(['工况','B的对照','运量差 t','95%区间 t','Holm p'],[
        [CASES[x['case']],NAMES[x['right']],signed(x['tonnage']['mean'],0),
         '['+f(x['tonnage']['ci95'][0],0)+', '+f(x['tonnage']['ci95'][1],0)+']',pv(x['tonnage']['p_holm'])] for x in tests if x['phase']=='main'],
        [2.5,3.0,3.0,6.0,2.5])
    r.p('统计以一次完整种子运行为配对单位，不将车辆、任务或道路切片数量当作独立重复。运输量与示例单位费用分别对预声明的11项比较进行Holm控制。表中95%区间为未同时调整的配对t区间，显著性判断结合调整p值；区间跨零不证明等效。')

    r.heading('四 压力配置与工况适用性')
    for g in [g for g in groups if g['phase']=='pressure']:
        r.doc.add_heading(label(g).replace('/',' '),2)
        r.table(['方法','总运量 t','煤炭 t','剥离 t','铲利用率 %','单位费用'],[
            [NAMES[p],f(mm['total_tons']['mean'],0),f(mm['coal_tons']['mean'],0),f(mm['spoil_tons']['mean'],0),
             f(mm['avg_shovel_utilization_pct']['mean']),f(mm['unit_cost']['mean'],4)] for p,mm in g['methods'].items()],
            [3.1,3.0,2.8,2.8,2.7,2.6])
        x=next(x for x in core if x['case']==g['case'] and x['config']==g['config'])
        r.p(f"B的配对运量变化为{signed(x['tonnage_relative_pct']['mean'])}%，平均差{signed(x['tonnage']['mean'],0)} t，95%区间[{f(x['tonnage']['ci95'][0],0)}, {f(x['tonnage']['ci95'][1],0)}] t；单位示例费用变化为{signed(x['unit_cost_relative_pct']['mean'])}%。完成任务吨公里相对变化为{signed(x['ton_km_relative_pct']['mean'])}%。这组配置只用于复核B对立即MCF的增量，不给其他基线补写排名。")
        if g['case']=='mixed' and g['config'].startswith('210/'):
            r.p('工作面记录显示，B在煤炭电铲FAC_004的平均生产事件数减少140.05，伴随煤炭总量减少13470 t。每车装载等待由132.21增至179.85 min，而换电等待略降。这说明局部供车信用与拥挤修正会改变工作面流向，却不必然改善全任务链衔接；较少换电等待不能掩盖装载压力和煤炭损失。')
        elif g['case']=='mixed':
            r.p('在350车配置中，FAC_002及其并行电铲的平均生产事件数合计增加254.85，FAC_004及其并行电铲合计减少199.90。煤炭增加5325 t、剥离减少1425 t，每车装载等待由311.58降至300.49 min，换电等待则略增。B在这里通过工作面供车重排获得更多煤炭运输，但额外运输工作量并未同时带来更低单位费用。上述记录支持任务组合变化的解释，不等于已识别两项代价修正的独立因果作用。')
    r.image('paired_effects.png','图1 B相对立即MCF的配对变化及95%区间',17.0)
    r.p('两类地图在工作面位置、运输终点和任务组合上存在差别；不同配置还改变车辆、电铲或补能能力。工况间差异不能全部归因于算法。若B仅在部分配置获益，适用性应由相应资源与生产条件限定，不把某一组较优均值推广为统一优势。')
    r.p('全剥离百车配置在旧5种子筛选中曾呈现B的局部正向运量差，但本轮20个新种子未保持该方向。两轮样本不同，旧筛选优势不能代替独立检验；B与立即MCF在本轮均没有主动等待，也不能将这一方向变化简单归因于新增返场保护。正式结论应以本轮冻结方案和新种子为准。')

    r.heading('五 等待构成与能量裕度')
    r.table(['工况配置','方法','装载等待 min/车','卸载等待 min/车','换电等待 min/车','最低到站SOC %'],[
        [label(g),NAMES[p],f(mm['load_queue_min']['mean']/int(g['config'].split('/')[0])),
         f(mm['dump_queue_min']['mean']/int(g['config'].split('/')[0])),f(mm['swap_queue_min']['mean']/int(g['config'].split('/')[0])),
         f(mm['swap_arrival_soc_min_pct']['mean'],3)] for g in groups for p,mm in g['methods'].items()],
        [3.9,2.5,2.4,2.4,2.4,3.4])
    r.p('等待按整个班次累计队列时间除以矿车数，不是每次任务的平均排队。最低到站SOC先在每个种子内取最小值，再对20次运行求平均；其跨种子绝对最小值另外保存在归档中。到站SOC更高并不自动代表更优，可能伴随保守换电和更少生产；SOC裕度与完整执行分别判断。')
    r.p('较高产量可能增加装载或换电排队，队列减少也可能来自少执行任务。瓶颈判断需结合电铲利用率、服务次数、补能周转和等待构成，不只选择一个下降的等待指标作为机制证据。当前没有道路拥堵、全站总充电功率与工作面推进干扰，不据此宣称真实矿区已达全局运力上限。')

    r.heading('六 条件费用与经济性分析')
    r.p('费用采用容量换算电量、车辆与设施的班次资源费用，以及不含电量的换电服务费用。基础归一化系数依次为电量1、矿车小时10、电铲小时100、换电站小时20、电池周转名额小时2和每次换电20。未取得的企业租赁、人工、维修与供电改造价格没有补造，未计入不表示免费。')
    r.table(['工况配置','方法','示例单位费用','换电次数','换算能耗 kWh/t','清空次数'],[
        [label(g),NAMES[p],f(mm['unit_cost']['mean'],4),f(mm['swap_count']['mean'],1),f(mm['equivalent_kwh_per_t']['mean'],4),
         '不适用' if p=='basic' else f(mm['batch_count']['mean'],0)] for g in groups for p,mm in g['methods'].items()],
        [3.9,2.5,2.8,2.2,2.8,2.8])
    r.p('同配置下的固定资源费用相同，单位费用变化既受到资源费用分摊影响，也受到能耗强度和换电频次影响。因此增产不一定降低单位费用，单位费用下降也不等于企业利润增加。计算开销没有折算为货币费用，更没有把机器毫秒值直接作为方法主要排名。')
    r.table(['工况配置','B对照','费用变化 %','费用Holm p','27种价格情景中较低数'],[
        [CASES[x['case']]+' '+x['config'],NAMES[x['right']],signed(x['unit_cost_relative_pct']['mean']),pv(x['unit_cost']['p_holm']),
         str(next(z for z in a['price_sensitivity'] if z['case']==x['case'] and z['config']==x['config'] and z['right']==x['right'])['cheaper_scenarios'])+'/27'] for x in tests],
        [4.2,2.8,3.0,2.5,4.5])
    r.p('价格敏感性使用电量系数0.5、1、2，换电服务费0、20、50及固定资源费用倍数0.5、1、2的27组组合，仅对既有运行重新计费。它们不是企业报价，也不是27个新的独立实验证据。较低费用出现次数描述排序对假设的依赖，不当作概率或统计显著性。')
    r.p('对B与立即MCF，平均单位费用差可写成能源系数、换电服务费和固定资源费用倍数的线性组合。下面系数由20个种子分别按各自运输量归一化后求差得到；给定企业价格即可重算，无需再次仿真。')
    equation(r.doc,['Δu = a p_E + b c_X + d λ'])
    r.table(['工况配置','能源系数 a','换电系数 b','资源系数 d'],[
        [CASES[x['case']]+' '+x['config'],f(x['unit_difference_coefficients']['energy'],6),
         f(x['unit_difference_coefficients']['swap'],6),f(x['unit_difference_coefficients']['fixed_multiplier'],6)]
        for x in a['price_sensitivity'] if x['right']=='immediate_mcf'],[5.9,3.7,3.7,3.7])
    r.p('当上述表达式小于零时，B在该费用参数下的平均单位费用较低。混合物料的收益还取决于煤炭和剥离各自的服务价值，应分别用其增量评价；在价值参数缺失时，不把总吨位增量乘以统一收入单价后宣称利润提高。')
    r.p('系数表已四舍五入，计算费用临界条件时应读取归档中的完整精度。混合百车配置下，Basic的容量换算能耗约为1.0145 kWh/t，B约为1.2122 kWh/t，且两者物料构成不同；因此Basic在示例单位费用上更低，但不能只按总吨位判定其企业收益一定更高。')
    gm=next(g for g in groups if g['case']=='mixed' and g['phase']=='main')
    dc=m(gm,'ss_d3qn_b','total_cost')-m(gm,'basic','total_cost')
    dq=m(gm,'ss_d3qn_b','coal_tons')-m(gm,'basic','coal_tons');ds=m(gm,'ss_d3qn_b','spoil_tons')-m(gm,'basic','spoil_tons')
    r.p(f"以混合百车B对Basic为例，平均煤炭变化为{signed(dq,0)} t、剥离变化为{signed(ds,0)} t，示例总费用变化为{signed(dc,0)}。若企业给出煤炭和剥离每吨服务价值，应比较这两项运输增量的价值之和能否覆盖该费用差；没有价值参数时，本轮只能报告物料和费用权衡，不能宣称利润胜出。")

    r.heading('七 论文方法与创新点建议')
    r.p('方法章节宜以“瓶颈感知动态代价的滚动联合分配方法”为核心名称，说明完整任务链、公共承诺日历、供车机会信用与下游压力代理如何进入决策。保留B既有触发器的真实实现，但不要将采用的D3QN写成原创网络，也不要在缺少主动等待证据时把自适应微批触发列为主要实证创新。')
    r.p('可用于方法章节的表述为：面向纯电动矿车运输与补能资源的动态耦合，构建包含任务链能量可行性和固定停车点返场要求的滚动分配模型。在共享最小费用流候选分配中，引入车辆到达后供车机会及下游公共承诺负担的时间等价修正，通过资源预约、等待前返场复核和独立回放维持执行一致性，并在不同作业工况和资源配置下评价运输表现与条件费用。')
    r.p('主要工作与贡献可以凝练为三个方面。第一，构建历史工况参数到扩展矿区路线需求的可追溯接口，区分原观测、条件迁移与情景外推，使道路切片、任务链与运营测算使用一致的时间和能耗口径。该项属于场景建模与工程方法，不宣称提出新的通用能耗学习算法。')
    r.p('第二，建立面向运输、换电与班末返场的连续可执行性保障，将候选准入、公共资源承诺、等待前返场余量检查与独立审计衔接。贡献重点是约束闭合与执行一致性，公共程序修复不能作为B相对共享基线的独有安全优势。')
    r.p('第三，提出可解释的瓶颈感知费用修正并检验其工况依赖，结合独立配对试验、物料构成、运输工作量和参数费用辨别何时产生增益、何时需要保守采用。创新表述应以本报告正式支持的配置为范围，不能改写成所有工况均显著增产降本。')
    r.doc.add_heading('可直接用于结果章节的文字',2)
    for x in core:
        r.p(f"在{CASES[x['case']]}工况、{x['config']}配置下，B相对立即清空MCF的20种子配对运输量差为{signed(x['tonnage']['mean'],0)} t，95%区间为[{f(x['tonnage']['ci95'][0],0)}, {f(x['tonnage']['ci95'][1],0)}] t，相对变化平均为{signed(x['tonnage_relative_pct']['mean'])}%。统一示例参数下单位运输费用变化为{signed(x['unit_cost_relative_pct']['mean'])}%，完成任务吨公里变化为{signed(x['ton_km_relative_pct']['mean'])}%。")
    r.p('上述结果结合物料与工作面组成解释，不将局部配置表现外推为普遍结论。')
    r.p('结论章节应分别总结状态化分配框架相对Basic的作用、B相对立即MCF的额外作用及条件经济性。若某些配置未获得正向支持，应将其作为适用边界简洁报告，而非删除或与其他配置平均后掩盖。摘要只保留最能代表正式证据的少量指标，不堆叠所有种子和场景参数。')

    r.heading('八 复用证据与复现记录')
    old_rows=[]
    for case,path,tag in [('mixed','mine_operations_v8_immediate_20261020/results/completed.json','immediate_mcf'),
                          ('spoil','mine_operations_v9_spoil_causal_20261020/results/completed.json','immediate_mcf')]:
        rr=read(W.parent/path)['runs'];buckets={}
        for x in rr:
            if x['label']==tag:
                p=x['parameters'];config='/'.join(str(p[k]) for k in ['truck_count','shovel_count','station_count','battery_packs_per_station'])
                buckets.setdefault(config,[]).append(x)
        for config,xx in buckets.items():
            old_rows.append([CASES[case],config,5,f(statistics.mean(x['kpi']['total_tons'] for x in xx),0),f(statistics.mean(x['kpi']['avg_shovel_utilization_pct'] for x in xx))])
    r.table(['旧筛选工况','配置','种子数','立即MCF运量 t','铲利用率 %'],old_rows,[3.0,5.1,2.3,3.8,2.8])
    r.p('上表只复用旧版本的规模筛选证据，用于保持资源分析的连续性，不与本轮新种子合并，不给旧曲线冠以20种子验证。两种混合资源配置之间同时改变多种设施，不能据此定位单一资源的因果拐点。新正式压力比较只检验预声明的三个点，不声称完成高维资源空间全局经济优化。')
    r.p(f"本轮320份回放均由运行进程重新独立审计，发布前核验全部回放散列，另对{len(v['additional_reaudits'])}份分策略分配置回放复审，并对两工况百车B运行做非计时指标确定性复核。原代码与旧结果散列保持不变。完整输入清单、模型标识、参数、种子、指标、失败记录和无损回放均归档。")
    if a['failures']:
        r.p('本轮未通过完整审计的运行如下，均纳入均值且不作为可推荐生产方案。')
        for x in a['failures']:r.p(f"{CASES[x['case']]} {x['config']} {NAMES[x['label']]} 种子{x['seed']}："+str(x['audit']['violations']))
    else:r.p('320次正式运行均通过完整执行、SOC、资源占用、库存与固定停车点返场审计。这是当前仿真条件下的执行一致性证据，不是现场安全认证。')
    r.p('计算入口为study.py的regression与confirm阶段，统计入口为analyze.py。报告表格来自results/analysis.json，逐次结果和回放分别位于results/runs与results/replays。费用可以在原结果上重新计算；改变矿场、需求模型或执行规则则需生成新版本，不能悄悄沿用旧结果。')
    out=W/'delivery/两工况瓶颈感知调度方法正式验证与经济性报告.docx';out.parent.mkdir(parents=True,exist_ok=True)
    r.doc.save(out)
    with zipfile.ZipFile(REFERENCE) as old,zipfile.ZipFile(out) as new:
        preserved=[n for n in old.namelist() if n.startswith(('word/styles','word/theme/','word/numbering','word/header','word/footer','word/media/'))]
        assert all(n in new.namelist() and old.read(n)==new.read(n) for n in preserved)
    assert hashlib.sha256(REFERENCE.read_bytes()).hexdigest()==REFHASH
    (W/'报告文字稿.md').write_text('\n'.join(r.lines),encoding='utf-8')
    print(str(out))


if __name__=='__main__':main()

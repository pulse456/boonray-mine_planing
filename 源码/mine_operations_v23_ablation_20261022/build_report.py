"""Author the report from the complete audited factorial archive only."""
from pathlib import Path
import json, math
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

W=Path('D:/boonray_codex_worktrees/5931/boonray/mine_operations_v23_ablation_20261022')
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/SSAMBCB双因素消融_20261022')
R=DEST/'实验归档'
OUT=DEST/'SS-AMBC-B双因素消融与跨工况改进分析报告.docx'
METHODS=['M00','M10','M01','M11']
CASES={'mixed':'煤剥混合','spoil':'全剥离'}
NAMES={'M00':'立即MCF','M10':'仅D3QN触发','M01':'仅瓶颈代价','M11':'完整B'}
LABELS={'trigger_without_price':'触发作用 无瓶颈代价','trigger_with_price':'触发作用 有瓶颈代价',
 'price_without_trigger':'代价作用 立即清空','price_with_trigger':'代价作用 D3QN触发','interaction':'两模块交互作用'}

def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def f(v,n=1):return f'{v:,.{n}f}'
def signed(v,n=0):return f'{v:+,.{n}f}' if abs(v)>1e-9 else f'{0:.{n}f}'
def ci(a,n=0):return f"[{f(a[0],n)}, {f(a[1],n)}]"
def pvalue(p):return '<0.001' if p<.001 else f'{p:.3f}'


def main():
    a=read(R/'analysis.json');assert a['new_runs']==80 and a['reused_runs']==80 and a['total']==160
    c=a['cases']
    def mean(case,m,key):return c[case]['summary'][m]['metrics'][key]['mean']
    def eff(case,name,key='total_tons'):return c[case]['effects'][name][key]
    for case in CASES:
        assert all(c[case]['summary'][m]['audit_passed']==20 for m in METHODS)
        assert all(len(c[case]['identical_trajectories'][key])==20 for key in ['M10_M00','M11_M01'])
    d=Document();sec=d.sections[0]
    sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    sec.top_margin=sec.bottom_margin=Inches(.65);sec.left_margin=sec.right_margin=Inches(.7)
    for name,size in [('Normal',11),('Title',19),('Subtitle',11),('Heading 1',14),('Heading 2',12),('Caption',10)]:
        style=d.styles[name];style.font.name='Calibri';style.font.size=Pt(size);style.font.color.rgb=RGBColor(0,0,0)
        style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
        style.paragraph_format.space_after=Pt(6)
    d.styles['Normal'].paragraph_format.line_spacing=1.12
    d.core_properties.title='SS AMBC B双因素消融与跨工况改进分析报告'
    d.core_properties.subject='D3QN微批触发与瓶颈感知代价的冻结策略消融'
    d.core_properties.author=''
    footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
    def para(text):
        p=d.add_paragraph(text);p.paragraph_format.widow_control=True;return p
    def head(text,new=False):
        if new:d.add_page_break()
        d.add_heading(text,1)
    def sub(text):d.add_heading(text,2)
    def table(headers,rows,widths):
        t=d.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
        for col,width in zip(t.columns,widths):col.width=Inches(width)
        for row,values in [(t.rows[0],headers)]+[(t.add_row(),values) for values in rows]:
            for i,(cell,text) in enumerate(zip(row.cells,values)):
                cell.width=Inches(widths[i]);cell.text=str(text);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                tcpr=cell._tc.get_or_add_tcPr();margins=OxmlElement('w:tcMar')
                for side,val in [('top',65),('bottom',65),('left',75),('right',75)]:
                    e=OxmlElement('w:'+side);e.set(qn('w:w'),str(val));e.set(qn('w:type'),'dxa');margins.append(e)
                tcpr.append(margins)
                for p in cell.paragraphs:
                    p.paragraph_format.space_after=Pt(0);p.paragraph_format.line_spacing=1.05
                    p.alignment=WD_ALIGN_PARAGRAPH.LEFT if i==0 else WD_ALIGN_PARAGRAPH.CENTER
                    for run in p.runs:run.font.size=Pt(10.5)
            trpr=row._tr.get_or_add_trPr();trpr.append(OxmlElement('w:cantSplit'))
        hdr=t.rows[0];hdr._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
        for cell in hdr.cells:
            sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'DCE6F1');cell._tc.get_or_add_tcPr().append(sh)
            for run in cell.paragraphs[0].runs:run.font.bold=True
        borders=OxmlElement('w:tblBorders')
        for side in ['top','left','bottom','right','insideH','insideV']:
            e=OxmlElement('w:'+side);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'4');e.set(qn('w:color'),'D9D9D9');borders.append(e)
        t._tbl.tblPr.append(borders);d.add_paragraph().paragraph_format.space_after=Pt(1)
        return t
    def metrics_table(case):
        specs=[('总运输量 t','total_tons',0),('采煤量 t','coal_tons',0),('剥离量 t','spoil_tons',0),
          ('电铲利用率 %','avg_shovel_utilization_pct',2),('装载等待 车min','load_queue_min',1),
          ('卸载等待 车min','dump_queue_min',1),('换电等待 车min','swap_queue_min',1),
          ('主动聚批滞留 车min','dispatch_hold_min',1),('换电次数','swap_count',2),
          ('空驶距离 km','empty_distance_km',1),('最低到站SOC均值 %','swap_arrival_soc_min_pct',3),
          ('平均到站SOC %','swap_arrival_soc_mean_pct',3),('单位示例费用 元每吨','unit_example_cost',4),
          ('平均返场时刻 min','return_clock_mean',1),('1170 min前返场车辆数','returns_before1170',2)]
        table(['指标']+[m+'\n'+NAMES[m] for m in METHODS],
          [[label]+[f(mean(case,m,key),n) for m in METHODS] for label,key,n in specs],[2.1,1.22,1.22,1.22,1.22])

    d.add_paragraph('SS AMBC B双因素消融分析报告',style='Title')
    para('煤剥混合与全剥离工况 100辆矿车 10台电铲 5座换电站 每站5个电池周转名额')
    para('完成日期 2026年10月22日')
    head('一 核心结论')
    para('本轮完成80次新增运行，并复用80次冻结归档，构成两类工况各四种版本、每版20个配对种子的双因素消融。全部160次运行经独立回放审计通过。没有重新训练，也没有调整安全约束或返场保护。')
    para('最明确的发现是：在本轮全部配对种子下，仅D3QN触发与立即MCF的执行轨迹完全一致；完整B与仅瓶颈代价的执行轨迹也完全一致。当前冻结学习器在这些运行中没有形成主动等待，因此不能把完整B的生产表现归因于学习型聚批。')
    table(['工况','立即MCF\nM00','仅触发\nM10','仅代价\nM01','完整B\nM11'],
      [[CASES[case]]+[f(mean(case,m,'total_tons'),0) for m in METHODS] for case in CASES],[1.35,1.4,1.4,1.4,1.4])
    para('表中为20次运行的平均总运输量，单位为t。两组相等不仅指平均值相等，还包括每个种子的事件、资源预约、换电、返场和充电记录完全一致。')
    for case in CASES:
        e=eff(case,'price_without_trigger');base=mean(case,'M00','total_tons')
        para(f"{CASES[case]}中，瓶颈代价相对立即MCF的平均运输量差为{signed(e['mean'])} t，变化{signed(e['mean']/base*100,2)}%，配对95%区间为{ci(e['ci95'])} t。它在这套冻结设置下未形成净运量优势。")
    para('当前证据支持将共同的候选约束与MCF联合分配框架作为有效基底，但不支持把运量优势归于上述两个增强模块。下一步应先改善任务代价与运输目标的一致性，并把立即清空保留为可接受行为；不宜先增加D3QN训练次数。当前不能将B称为两类工况下的最大运量方法。')

    head('二 设计与结果复用',True)
    table(['版本','触发方式','瓶颈代价','来源'],[
      ['M00','立即清空','关闭','各工况复用20次'],['M10','冻结D3QN','关闭','各工况新增20次'],
      ['M01','立即清空','开启','各工况新增20次'],['M11','冻结D3QN','开启','各工况复用20次']],[.65,1.55,1.25,3.2])
    para('M10保留B的18维增强状态与原冻结网络，只把α和β设为零；M01保留B的候选、分配代价和配置，仅将有效等待窗口设为零。开启代价时沿用α=β=0.5。两类工况分别使用各自历史选定的B权重，不在本轮重新选择模型。')
    para('立即MCF与B的基础分配配置逐字段核对，差异仅为名称和等待窗口。道路、查询库、候选构建规则、MCF求解器、服务资源、安全裕度和执行复核均保持一致。瓶颈修正可能改变候选排序及截取结果，这属于该模块的作用路径，并不表示四格必须得到完全相同的最终候选清单。')
    table(['项目','共同设置'],[
      ['车队与班次','电牛145 800 kWh 100辆 班次1260 min'],
      ['资源','10台电铲 5座换电站 每站5个独立电池周转名额'],
      ['道路波动','实际时间±10%均匀波动 独立点预测±5%'],
      ['能耗与服务','能耗预测±10%路线类别持续偏差 装卸与换电各±10%三角波动'],
      ['其他条件','SOC观测准确 无故障停运封路 无道路容量拥堵'],
      ['充电','0至100%参考75 min 线性缺电量关系 无随机充电误差']],[1.45,5.2])
    para('配对种子为20485001至20485020。不同策略共享外生随机场定义，但改变任务后遇到的具体事件可能不同。调度只读取当前观测、公开预约和预测，不读取未来真实抽样。充电模型按周转名额并行，未另设站级总功率上限。')
    para('这些种子与结果此前已被查看，本轮属于冻结部署策略的机制分析，而非新的独立确认性优化试验。短班次工程核验仅验证接口与审计，不计入160次正式对照。')

    head('三 两个模块的运量贡献',True)
    para('以运行种子为统计单位，分别计算无代价时的触发作用M10−M00、有代价时的触发作用M11−M01、立即清空时的代价作用M01−M00、有D3QN时的代价作用M11−M10，以及交互作用M11−M10−M01+M00。')
    rows=[]
    for case in CASES:
        for name in LABELS:
            e=eff(case,name)
            rows.append([CASES[case],LABELS[name],signed(e['mean']),ci(e['ci95']),pvalue(e['p_two_sided']),pvalue(e['holm_p_10_tests'])])
    table(['工况','比较','差值 t','配对95%区间 t','原始p','校正p'],rows,[.75,1.55,.8,1.65,.6,.6])
    para('10个主要检验统一使用Holm校正；95%区间为未作同时覆盖校正的逐项配对t区间。混合工况代价效应的逐项区间不跨零，但经10项检验校正后仍不能作显著性结论，不能只选择较有利的统计口径。全剥离的代价效应区间跨零。')
    para('两类工况的触发差值和交互作用均严格为零。这里的零来自逐种子完整执行轨迹一致，而不是用区间跨零推断等效。这能确定当前冻结策略在这些轨迹上没有额外触发收益，不能推广为所有D3QN或所有资源规模均无效。')
    para('若将完整B相对立即MCF的差值按两种加入顺序平均分摊，触发贡献为0，代价贡献等于全部净差值。由于净差值为负，这不应写为“瓶颈代价贡献了全部优势”，而应写为“观测到的差异由代价模块引起”。')

    head('四 煤剥混合工况分析',True)
    metrics_table('mixed')
    coal=eff('mixed','price_without_trigger','coal_tons');soil=eff('mixed','price_without_trigger','spoil_tons')
    para(f"开启瓶颈代价后，采煤量平均变化{signed(coal['mean'])} t，配对95%区间为{ci(coal['ci95'])} t；剥离量平均变化{signed(soil['mean'])} t，区间为{ci(soil['ci95'])} t。总运量下降主要表现为剥离完成量减少，而不是明显增加了采煤任务。采煤差值的区间跨零，不能将其描述为确定的采煤增益。")
    para('当前代价由电铲供车奖励、卸载承诺压力及换电周转忙碌处罚构成。它没有统一计算“该动作及后续补能能够在班内完成多少生产”，因而局部资源压力降低不必然对应班次运量提高。上表的等待、换电和空驶变化属于系统响应，不能直接证明某一个代价子项独立造成运量下降。')
    para('这轮消融只开关整个代价模块，尚不能区分电铲奖励、卸载压力和换电处罚的各自贡献。下一步应从决策日志中检查剥离工作面的任务排序变化，而不是直接把全部差距归到换电或提前返场。分物料差值及过程指标均作为解释性分析。')

    head('五 全剥离工况分析',True)
    metrics_table('spoil')
    e=eff('spoil','price_without_trigger')
    para(f"仅瓶颈代价与完整B平均运输量相同，相对立即MCF的差值为{signed(e['mean'])} t。该差值的95%区间{ci(e['ci95'])} t跨零，不能认定瓶颈代价确定降低运量，也没有证据说明它提高运量。")
    para('全剥离下，代价模块减少了部分卸载与换电等待，但没有转化为更高总运输量。这说明只压低排队并不足以决定生产表现：车辆可能被导向不同工作面，减少等待的同时失去另一处生产机会。应把等待与工作面供车、任务完成数及空驶联合解释，不能以某项等待更低代替运量评价。')
    para('原B曾在另一组20种子中超过ALNS及固定1 min MCF，但那不能证明它优于立即MCF。本轮加入更直接的组件对照后，两类结论可以同时成立。不得将20885001至20885020的归档均值与本轮20485001至20485020混合计算配对差值。')

    head('六 差异发生的时段与工作面',True)
    para('下表按同一种子比较开启代价与关闭代价的累计总运量。由于触发没有改变轨迹，M01−M00与M11−M10完全一致。累计差反映差距何时形成，不单独构成局部机制的因果证明。')
    times=[210,420,630,840,1050,1170,1260]
    table(['班次时刻 min','混合无代价 t','混合有代价 t','差值 t','剥离差值 t'],[
      [str(t),f(c['mixed']['summary']['M00']['cumulative_tons'][str(t)],0),f(c['mixed']['summary']['M01']['cumulative_tons'][str(t)],0),
       signed(c['mixed']['summary']['M01']['cumulative_tons'][str(t)]-c['mixed']['summary']['M00']['cumulative_tons'][str(t)]),
       signed(c['spoil']['summary']['M01']['cumulative_tons'][str(t)]-c['spoil']['summary']['M00']['cumulative_tons'][str(t)])] for t in times],[1.1,1.5,1.5,1.1,1.1])
    para('下表列出每类工况中，平均服务任务数减少最多的三个电铲。它用于定位后续需要检查的路线与资源，不代表应强制平均分配各电铲工作量。任务数量按原始KPI口径统计，最终运量以班内完成的生产事件为准。')
    rows=[]
    for case in CASES:
        x=c[case]['summary']['M00']['shovel_jobs'];y=c[case]['summary']['M01']['shovel_jobs']
        for sid in sorted(x,key=lambda sid:y.get(sid,0)-x[sid])[:3]:
            rows.append([CASES[case],sid,f(x[sid],2),f(y.get(sid,0),2),signed(y.get(sid,0)-x[sid],2)])
    table(['工况','电铲','关闭代价 趟','开启代价 趟','变化 趟'],rows,[1.,1.2,1.65,1.65,1.])
    para('返场保护和安全约束在四个版本中没有改变。若差距在前中期已经形成，不能将其全部解释为班末过早退出。提前返场与换电后的任务延续可以继续检查，但不应先假定放松返场约束就能弥补生产差距。')

    head('七 触发行为与安全经济性',True)
    table(['工况','M10网络清空次数均值','M10网络等待次数','同轨迹M10 M00','同轨迹M11 M01'],[
      [CASES[case],f(mean(case,'M10','d3qn_clear_count'),1),'0','20/20','20/20'] for case in CASES],[1.,1.7,1.2,1.45,1.45])
    para('M10的网络实际进行了推理，且记录到的动作全部为清空；它不是因为模型未加载而退回规则派遣。完整B的零主动等待和逐种子轨迹一致进一步说明，移除该触发没有改变当前执行。这里不以批次数较多或较少人为判定优劣。')
    rows=[]
    for case in CASES:
        q=c[case]['summary']['M01']['diagnostics'];den=q.get('candidate_sets',0)
        rows.append([CASES[case],f(den,1),f(q.get('retained_set_best_task_changed',0),1),f(100*q.get('retained_set_best_task_changed',0)/max(1,den),2)])
    table(['工况','候选集合数均值','保留集合首选变化数','首选变化比例 %'],rows,[1.1,1.85,1.85,1.65])
    para('首选变化是在实际保留下来的候选集合内，比较修正前后最低代价任务得到的诊断比例，含必要回退调用；比例按20次运行的集合总次数计算。它不覆盖被截去的候选，也不是最终MCF分配改变比例，不能据此声称某一比例车辆因代价修正改派。')
    para('全部160次运行均通过SOC、资源占用、电池周转及返场的独立回放检查。最低到站SOC均值是先取每次运行全部到站事件中的最小值，再对20次取平均；总体最差值另列如下，两者不能混用。')
    table(['工况','M00最差到站SOC %','M11最差到站SOC %','M11单位费用变化 %'],[
      [CASES[case],f(c[case]['summary']['M00']['worst_arrival_soc_pct'],3),f(c[case]['summary']['M11']['worst_arrival_soc_pct'],3),
       signed(100*(mean(case,'M11','unit_example_cost')/mean(case,'M00','unit_example_cost')-1),2)] for case in CASES],[1.,1.9,1.9,1.65])
    para('示例费用按容量折算能耗费用、资源班次费用与换电服务费求和，再除以总运输量。基准配置资源项为45150元每班，电能单价取1元每kWh、换电服务取20元每次，属于参数化算例，不是企业实测成本。历史与新增运行的硬件负载和诊断开销不同，计算耗时只作描述，不据此给出严格速度排名。')

    head('八 兼顾两类工况的改进优先级',True)
    sub('先让分配目标与班次生产一致')
    para('保留立即MCF作为强基准和可退化行为。先改进代价对完整任务链的评价：比较本次运输、必要补能及返场后的可完成生产机会，将空驶和等待作为时间消耗纳入同一尺度。供车奖励只计到达后可改善的缺口，拥挤处罚只计新增外部负担，避免重复惩罚原代价已有的排队。')
    sub('再让瓶颈修正具备关闭条件')
    para('不固定要求α=β=0.5始终生效。候选之间缺少真实资源竞争、压力项不能改变有效任务或会牺牲可完成生产时，应允许修正为零。是否启用依据当前公开日历、候选差异和任务链裕度判断，不能依据测试种子或归档排名事后切换。两类工况共享方法结构，参数只能在独立训练与验证阶段选择。')
    sub('最后决定学习器是否仍有必要')
    para('现有冻结网络始终清空，本轮没有支持“继续增加训练次数即可增产”的证据。若改进后的候选和评价确实出现值得等待的联合匹配机会，再用可避免断供、任务冲突和预计净收益构建学习信号，并比较同一代价下的立即、固定窗口与学习触发。若学习器仍无额外收益，应保留更简单的触发，不宜人为强制等待，以免增加生产滞留。')
    sub('混合工况保留分物料约束意识')
    para('本轮关闭代价使总运量提高，但采煤均值略有减少且区间跨零，不能据此宣称所有生产任务均改善。当前没有企业最低煤量或煤剥比例要求，应同时展示煤、剥离、总量与单位费用的权衡；只有企业提供正式目标后，才能将其纳入调度约束。不能通过少采煤、增加易完成的剥离任务来包装降本增效。')
    para('改进版本须在独立验证集选择后冻结，再使用新的配对种子检验两类工况。以同资源下相对立即MCF的运量非劣性、分物料表现和审计合格为先，不把更低示例费用替代生产目标，也不承诺达到未知的系统全局运力上限。本轮不追加这些改进实验。')

    head('九 可用于论文的结果表述',True)
    para('为区分自适应触发与瓶颈感知代价的作用，在煤剥混合和全剥离场景下构建双因素消融。每类场景设置立即清空与冻结D3QN触发两种触发方式，并分别关闭或开启瓶颈代价修正，形成四种方法。各方法使用相同的路网、工况参数、资源配置、常态联合波动及公共执行保护，采用20个相同随机种子开展配对比较。复用立即MCF和完整方法的冻结结果，仅补充另外两种组合，未重新训练模型。')
    for case in CASES:
        base=mean(case,'M00','total_tons');full=mean(case,'M11','total_tons');e=eff(case,'price_without_trigger')
        para(f"{CASES[case]}场景中，立即MCF与仅保留D3QN触发的方法平均运输量均为{f(base,0)} t，仅保留瓶颈代价与完整SS-AMBC-B均为{f(full,0)} t。完整方法相对立即MCF的平均差值为{signed(e['mean'])} t，配对95%区间为{ci(e['ci95'])} t。")
    para('执行轨迹核对表明，两类场景下仅触发版本与立即MCF、完整方法与仅代价版本均逐种子完全一致。冻结学习器在所考察轨迹中未产生主动聚批等待，因此未观察到额外的触发收益；完整方法与立即MCF之间的差异来自瓶颈代价修正。代价模块虽改变部分资源选择及排队过程，但未形成总运输量提升，表明局部资源均衡与班次生产目标之间仍存在需要协调的关系。')
    para('全部运行通过独立回放审计，说明上述生产差异是在共同执行约束下形成的，而非通过放松SOC、资源或返场条件获得。主要运量比较进行多重检验校正后，现有结果不足以支持瓶颈代价在两类场景中具有稳定的净运量优势。后续应围绕完整任务链的生产机会及边际资源负担修正分配评价，并允许在缺少聚批收益时采用立即清空。')
    para('上述结论限于当前资源配置、常态联合波动及冻结参数，不表示D3QN触发在其他状态分布或重新训练后必然无效，也不构成全矿区最大运力的证明。混合场景的采煤与剥离完成量应分别报告，避免综合运输量掩盖物料结构变化。')
    sub('不宜采用的表述')
    para('不宜写“D3QN微批触发显著提升运量”“两个模块形成显著协同”“瓶颈代价贡献全部性能优势”或“该方法在两类工况均达到最大运量”。本轮能够支持的是冻结策略的具体组件作用及其适用边界，而不是预设最优方法的论证。')

    for case in CASES:
        head(('十' if case=='mixed' else '十一')+' '+CASES[case]+'逐种子运输量',True)
        idx={m:{r['seed']:r for r in c[case]['rows'][m]} for m in METHODS}
        table(['随机种子','M00 t','M10 t','M01 t','M11 t','M11−M00 t'],[
          [str(seed)]+[f(idx[m][seed]['kpi']['total_tons'],0) for m in METHODS]+
          [signed(idx['M11'][seed]['kpi']['total_tons']-idx['M00'][seed]['kpi']['total_tons'])] for seed in sorted(idx['M00'])],
          [1.15,1.15,1.15,1.15,1.15,1.25])
        para('每一行对应相同外部种子下的四种方法。M00与M11复用原归档，M10与M01为本轮新增，未剔除任何完成运行。机器计算耗时不参与轨迹一致性判定。')
        e=eff(case,'price_without_trigger')
        para(f"M11相对M00：运量增加{e['positive']}个种子，持平{e['equal']}个种子，减少{e['negative']}个种子。逐种子差值以本表为准，不用平均值方向代替每次运行的结果。")
        if case=='spoil':
            sub('结果追溯')
            para('同目录实验归档包含总分析analysis.json、两类工况的design.json、80份新增单次结果及原归档引用、160次独立回放核查结果和源文件散列。实现保存在mine_operations_v23_ablation_20261022；冻结源文件与旧归档未覆盖。')
            para('本轮数据来自V12联合波动版本，不将其他种子集合或后续R14方法的结果并入消融。正式新增仅80次；另有4次120 min工程核验，不作为生产结果统计。')
    # The bundled default template contains a blue Title paragraph border.
    # Remove style-level and direct paragraph borders rather than hiding it.
    for root in [d.styles.element,d.element]:
        for node in list(root.iter(qn('w:pBdr'))):node.getparent().remove(node)
    OUT.parent.mkdir(parents=True,exist_ok=True);d.save(OUT)
    print(str(OUT))


if __name__=='__main__':main()

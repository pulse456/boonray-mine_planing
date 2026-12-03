"""Word report for the completed, bounded validation-screen experiment."""
from pathlib import Path
import json
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/SSAMBCB分工况参数优化_20261022')
R=DEST/'实验归档'
OUT=DEST/'SS-AMBC-B分工况参数筛选与验证分析报告.docx'
LABEL={'case_b':'分工况B','alns':'ALNS','ga':'GA','fixed_1min':'固定1 min MCF'}
CASES={'mixed':'煤剥混合','spoil':'全剥离'}
ORDER=['case_b','alns','ga','fixed_1min']
def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def f(v,n=1):return f'{v:,.{n}f}'
def sig(v,n=1):return f'{v:+,.{n}f}'


def main():
    a=read(R/'analysis.json');assert a['new_full_shift_runs']==192 and a['new_test_seeds_unopened']
    c=a['cases']
    def m(case,method,key):return c[case]['validation_summary'][method]['mean'][key]
    d=Document();sec=d.sections[0]
    sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    sec.top_margin=sec.bottom_margin=Inches(.65);sec.left_margin=sec.right_margin=Inches(.7)
    for name,size in [('Normal',11),('Title',19),('Heading 1',14),('Heading 2',12)]:
        st=d.styles[name];st.font.name='Calibri';st.font.size=Pt(size);st.font.color.rgb=RGBColor(0,0,0)
        st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体');st.paragraph_format.space_after=Pt(6)
    d.styles['Normal'].paragraph_format.line_spacing=1.12
    d.core_properties.title='SS AMBC B分工况参数筛选与验证分析报告';d.core_properties.author=''
    footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
    def p(text):d.add_paragraph(text)
    def h(text,new=False):
        if new:d.add_page_break()
        d.add_heading(text,1)
    def table(headers,rows,widths):
        t=d.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
        for col,w in zip(t.columns,widths):col.width=Inches(w)
        for row,values in [(t.rows[0],headers)]+[(t.add_row(),v) for v in rows]:
            for i,(cell,value) in enumerate(zip(row.cells,values)):
                cell.width=Inches(widths[i]);cell.text=str(value);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                prop=cell._tc.get_or_add_tcPr();mar=OxmlElement('w:tcMar')
                for side,val in [('top',65),('bottom',65),('left',75),('right',75)]:
                    x=OxmlElement('w:'+side);x.set(qn('w:w'),str(val));x.set(qn('w:type'),'dxa');mar.append(x)
                prop.append(mar)
                for para in cell.paragraphs:
                    para.paragraph_format.space_after=Pt(0);para.paragraph_format.line_spacing=1.05
                    para.alignment=WD_ALIGN_PARAGRAPH.LEFT if i==0 else WD_ALIGN_PARAGRAPH.CENTER
                    for run in para.runs:run.font.size=Pt(10.5)
            row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
        for cell in t.rows[0].cells:
            sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'DCE6F1');cell._tc.get_or_add_tcPr().append(sh)
            for run in cell.paragraphs[0].runs:run.font.bold=True
        borders=OxmlElement('w:tblBorders')
        for side in ['top','left','bottom','right','insideH','insideV']:
            x=OxmlElement('w:'+side);x.set(qn('w:val'),'single');x.set(qn('w:sz'),'4');x.set(qn('w:color'),'D9D9D9');borders.append(x)
        t._tbl.tblPr.append(borders);d.add_paragraph().paragraph_format.space_after=Pt(1)

    d.add_paragraph('SS AMBC B分工况参数筛选与验证',style='Title')
    p('煤剥混合与全剥离工况 100辆车 10台电铲 5座换电站 每站5个电池周转名额')
    h('一 结果与判断')
    p('本轮已完成192次完整班次参数筛选及验证，另完成2次短班次工程检查，并复用20次ALNS与GA验证记录。所有新增运行审计通过。两类工况共用SS-AMBC-B算法结构，分别选择参数，未重新训练D3QN，未修改公共安全约束及返场保护。')
    rows=[]
    for case in CASES:
        for method in ORDER:
            rows.append([CASES[case],LABEL[method],f(m(case,method,'total_tons'),0),f(m(case,method,'coal_tons'),0),f(m(case,method,'spoil_tons'),0)])
    table(['工况','方法','总运输量 t','采煤量 t','剥离量 t'],rows,[1.,1.65,1.35,1.35,1.35])
    p('以上均为5个相同验证种子的平均值。分工况B是根据这些验证结果选出的候选，数值具有模型选择偏差，不能当作独立20种子正式比较，也不据此声称显著优于基线。')
    for case in CASES:
        selected=c[case]['selection'];wins=[LABEL[k] for k,v in selected['exceeds'].items() if v]
        p(f"{CASES[case]}选定{selected['id']}，验证平均运量{f(selected['mean_tons'],0)} t；超过的目标基线为{'、'.join(wins) if wins else '无'}。")
    p('煤剥混合尚未同时超过ALNS、固定1 min MCF与GA，因此未通过预设的共同正式验证启动条件。本轮没有打开新的正式测试种子，也没有围绕测试结果继续调参。参数适配能够带来局部改善，但当前不能交付“两类工况均优于三种目标基线”的确认性结论。')

    h('二 试验流程与信息边界',True)
    table(['阶段','每类工况设置','新增完整班次'],[
      ['初筛','16组固定候选 每组3个探索种子','48'],
      ['第一轮验证','初筛前3组 每组5个验证种子','15'],
      ['邻域筛选','围绕验证最优配置的6个预设邻点 每组3种子','18'],
      ['邻域验证','邻点前2组 每组5个验证种子','10'],
      ['固定窗口参照','固定1 min MCF 5个验证种子','5'],
      ['合计','两类工况各96次','192']],[1.2,4.25,1.25])
    p('探索种子为20883001至20883003，验证种子为20884001至20884005。ALNS和GA采用原六策略研究在各工况下选定的512次评价预算配置，复用对应5个验证种子记录；固定1 min MCF在相同验证种子上补跑。旧数据、策略参数和结果均未覆盖。')
    p('正式测试种子22604301至22604320在开始调参前锁定。启动条件要求两类工况的选定配置均通过5次验证审计，且验证平均总运量超过三种目标基线。本轮共同启动条件未满足，故没有生成正式比较结果。这个筛选流程用于控制试验规模，不代表未通过的候选在其他参数范围中必然无效。')
    p('常态联合波动保持不变：实际道路时间±10%，独立道路时间点预测±5%，路线类别能耗预测±10%持续偏差，装载、卸载与换电各±10%三角波动。SOC观测无误差，无故障、停运、封路和道路容量拥堵。充电采用0至100%参考75 min的确定性线性缺电量模型。')
    p('运输安全裕度、最低到站SOC要求、固定停车点返场及公共资源预约规则没有改变。运行策略只读取当前观测、公开承诺及预测，不读取未来实际扰动。允许调整的换电触发阈值属于运营参数，不等于降低SOC安全下限。')
    p('选择顺序为审计合格率、平均总运量、平均采煤量、单位示例费用，最后按候选编号确定性处理平局。不存在企业最低煤量或煤剥比例要求，不将某个基线的归档产量伪装成企业生产配额。')

    h('三 分工况选定参数',True)
    specs=[('电铲供车奖励α','alpha'),('下游压力系数β','beta'),('运营强制换电触发SOC %','force_swap_soc'),
      ('预防性换电候选SOC %','preventive_swap_soc'),('换电服务代价值','swap_service_cost'),
      ('运输载重奖励系数','payload_reward_weight'),('运输候选保留数量','top_k_transport'),('微批等待上限 min','batch_window_min')]
    table(['参数','原B 混合','选定 混合','原B 剥离','选定 剥离'],[
      [label]+[f(v,4).rstrip('0').rstrip('.') for v in [
        read(R/'mixed/design.json')['base_config'][key],c['mixed']['selection']['config'][key],
        read(R/'spoil/design.json')['base_config'][key],c['spoil']['selection']['config'][key]]] for label,key in specs],
      [2.45,1.05,1.05,1.05,1.05])
    p('两类工况使用相同的状态定义、D3QN等待与清空动作、候选构建规则、MCF模型及执行保护。网络仍为各自此前选定的冻结权重。参数为零或学习器选择立即清空均允许，不强制学习器产生等待，也不将退化为简单行为描述成新的学习贡献。')
    p('候选采用有限的代表性组合，并非穷举所有参数组合。初筛重点覆盖α、β为零或较小值，以及提高运输奖励、改变换电代价、换电触发和候选保留数量的组合。随后仅做一次预先定义的六点坐标邻域，没有在看到验证差距后无限追加搜索。完整参数配置保存在每类工况的design.json与selection.json。')
    p('混合选定配置的运营强制换电触发点位于本轮考察的上边界34%。这提示搜索区间可能尚未覆盖更合适的运营阈值，因此不能把当前未达目标直接解释为算法结构已经达到能力上限。提高这个运营阈值的作用与降低安全下限不同，前者意味着更早安排补能。')
    p('本轮没有把α、β同时视为必须非零的创新要求，也未改造网络、增加前瞻深度或接入R14任务交换等后续机制。所得结果反映的是原B框架的有限参数适配，而非新算法的独立效果。')
    p('选定配置的5次验证中，混合工况累计记录11784次网络清空、全剥离13305次，两类网络等待动作均为0。因此当前改善不能归因于学习型聚批，仍主要体现为运营参数及分配代价配置的变化。')

    for case in CASES:
        h(('四' if case=='mixed' else '五')+' '+CASES[case]+'验证结果',True)
        metrics=[('总运输量 t','total_tons',0),('采煤量 t','coal_tons',0),('剥离量 t','spoil_tons',0),
          ('电铲利用率 %','avg_shovel_utilization_pct',2),('换电次数','swap_count',1),
          ('最低到站SOC均值 %','swap_arrival_soc_min_pct',3),('装载等待 车min','load_queue_min',1),
          ('卸载等待 车min','dump_queue_min',1),('换电等待 车min','swap_queue_min',1),
          ('空驶距离 km','empty_distance_km',1),('平均返场时刻 min','mean_return_clock',1),
          ('900 min前返场车辆数','returns_before900',1),('单位示例费用 元每吨','unit_example_cost',4)]
        table(['指标']+[LABEL[m] for m in ORDER],[[label]+[f(m(case,method,key),n) for method in ORDER] for label,key,n in metrics],
          [2.05,1.24,1.24,1.24,1.24])
        for method in ['alns','ga','fixed_1min']:
            diff=c[case]['validation_mean_differences'][method]['total_tons']
            p(f"相对{LABEL[method]}，选定B的验证平均总运量差为{sig(diff,0)} t，变化{sig(100*diff/m(case,method,'total_tons'),2)}%。")
        if case=='mixed':
            p('相对固定1 min MCF，选定配置的采煤量和剥离量均增加，没有依靠减少采煤获得总运量改善。但相对ALNS和GA，采煤与剥离完成量仍需分别检查，不能仅凭超过固定窗口基线就宣称全面占优。')
            p('混合工况I04与R05在相同5个验证种子上仅联合改变两项运营换电触发参数，其余参数及安全规则保持一致。总运量由174020 t增至187580 t，增加13560 t，采煤和剥离分别增加5720 t与7840 t。该比较有助于解释换电组织的作用，但无法分别归因于其中某一个阈值，也不能消除验证选参产生的偏差。')
        else:
            p('全剥离任务结构更一致，原分配框架已经具有较高的电铲利用率。本轮参数适配是否提高运量、是否增加补能负担，以本表为准。验证均值领先不替代新的独立正式测试；也不能把全剥离的参数直接套用于煤剥混合。')
        p('最低到站SOC均值先取每次运行的最小到站值，再对5次取平均。所有比较保持相同安全条件。单位费用为容量折算能耗与资源费用的参数化算例，不是企业实际成本；机器耗时未作硬件负载控制，不用于严格速度排名。')

    h('六 参数变化与运行响应',True)
    table(['初筛候选','混合平均运量 t','全剥离平均运量 t'],[
      [name,f(c['mixed']['search']['screen'][name]['mean_tons'],0),f(c['spoil']['search']['screen'][name]['mean_tons'],0)]
      for name in sorted(c['mixed']['search']['screen'])],[1.3,2.7,2.7])
    p('每个初筛均值来自3个探索种子，不能与5个验证种子的均值混作配对比较。部分提高运输奖励、推迟换电的组合明显减产，所有对应运行仍通过审计。安全可执行并不保证车辆能够持续生产，参数变化可能使更多车辆在完成较少任务后提前退出。')
    for case in CASES:
        bad=c[case]['worst_explore'];old=c[case]['original_explore']
        p(f"{CASES[case]}中，初筛最低运量配置{bad['id']}的平均返场时刻为{f(bad['summary']['mean']['mean_return_clock'],1)} min，900 min前返场车辆{f(bad['summary']['mean']['returns_before900'],1)}辆；原B在相同探索种子上的对应值为{f(old['summary']['mean']['mean_return_clock'],1)} min和{f(old['summary']['mean']['returns_before900'],1)}辆。")
    p('这些组合同时改变多个运营参数，因而只能说明联合配置出现了过早退出的运行模式，不能把全部损失归因于运输奖励或某一换电阈值。原始回放保留用于后续定位，不剔除表现不佳但审计合格的运行。')

    h('七 结果边界与下一步',True)
    p('分工况参数配置值得保留，但本轮的结论应限定为有限搜索后的验证表现。它尚未达到两类工况同时优于ALNS、固定1 min MCF和GA的目标。正式测试种子保持未打开状态，可供后续真正冻结的新版本使用。')
    p('优先检查混合工况阈值上边界。若继续开展下一轮，可单独定义更早换电的少量配置，例如运营触发SOC为37%或40%，并配套检查预防性候选范围。这里给出的是后续候选建议，不是已完成实验；仍须保持到站SOC、运输储备及返场规则不变。')
    p('第二步应分开检验运营阈值与瓶颈代价。保持选定换电参数，比较α、β为零与非零，避免把更早换电带来的收益归因于瓶颈感知或D3QN。若网络继续始终清空，应如实将其视为当前策略行为，而不是强行增加等待。')
    p('如果扩大合理的运营阈值范围仍不能弥补差距，再考虑候选与评价结构。当前B主要根据电铲生成运输候选，并由既有估计器确定卸载点；独立ALNS和GA显式搜索装卸组合，并预览后续生产及必要换电。这是现有实现的差别，但尚不能仅凭本轮调参确定哪一个结构差别造成剩余运量差距。')
    p('后续涉及结构改动时应另立版本，不能在本轮冻结代码中悄悄修改，也不能将验证阶段的参数筛选结果充当最终先进性证据。论文应先报告分工况适配及运行机制，再用独立配对试验判断是否真正优于目标基线。')
    p('可用于论文的阶段性表述：在相同调度框架与执行约束下，针对两类生产组织分别进行有限参数筛选。验证结果表明，运营换电时机与分配代价的配置能够影响生产连续性，单纯提高运输奖励并不保证班次运量增加。所选参数的独立泛化表现仍需在冻结后的新种子集合中验证。')

    h('八 逐种子验证记录',True)
    for case in CASES:
        index={method:{r['seed']:r for r in rows} for method,rows in c[case]['validation_groups'].items()}
        d.add_heading(CASES[case],2)
        table(['种子','分工况B t','ALNS t','GA t','固定1 min t'],[
          [str(seed)]+[f(index[method][seed]['kpi']['total_tons'],0) for method in ORDER] for seed in sorted(index['case_b'])],
          [1.25,1.35,1.35,1.35,1.35])
    p('运行数核对：本轮新增完整班次192次，短班次工程检查2次；复用ALNS和GA验证运行20次；神经网络新增训练0次；新独立正式测试0次。全部新增运行保留配置、源文件散列、指标与压缩回放，选定方法及基线回放已复核。')
    p('分析与归档位于本报告同目录的实验归档。design.json定义候选与种子，selection.json记录分工况选定参数，analysis.json记录筛选过程、验证指标与结果边界。实现保存在mine_operations_v24_case_tuning_20261022。原论文、旧实验及冻结模型保持不变。')
    for root in [d.styles.element,d.element]:
        for node in list(root.iter(qn('w:pBdr'))):node.getparent().remove(node)
    OUT.parent.mkdir(parents=True,exist_ok=True);d.save(OUT);print(str(OUT))


if __name__=='__main__':main()

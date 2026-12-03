from pathlib import Path
import sys, json, hashlib, re
from docx import Document
from docx.shared import Cm, Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

W=Path(__file__).resolve().parent
ROOT=W.parent
sys.path.insert(0,str(ROOT/'paper_reconstruct_20261023'))
from native_math import math as omath, SYMBOLS
SYMBOLS['mu']='μ'

OUT=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文')/'矿用运输能耗标定方法与新地图参数迁移说明报告_20261029.docx'
inputs=[ROOT/p for p in [
 'operations_rebuild_20261014/calibrate.py','operations_rebuild_20261014/extract_data.py',
 'operations_rebuild_20261014/data/extraction_summary.json','operations_rebuild_20261014/results/model_30.json',
 'operations_rebuild_20261014/results/validation_report.json','operations_rebuild_20261014/results/calibration_checks.json',
 'mine_map_v2_20261019/build_map.py','mine_map_v2_20261019/results/map_transfer_audit.json']]
hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
read=lambda p:json.loads((ROOT/p).read_text(encoding='utf8'))
v=read('operations_rebuild_20261014/results/validation_report.json')
c=read('operations_rebuild_20261014/results/calibration_checks.json')
m=read('operations_rebuild_20261014/results/model_30.json')
a=read('mine_map_v2_20261019/results/map_transfer_audit.json')
assert m['selected']=='joint_shrinkage_100'
assert v['split']['test_tasks']==1500 and c['valid_count']==10368

d=Document();s=d.sections[0]
s.page_width=Inches(8.5);s.page_height=Inches(11)
s.top_margin=Cm(2.05);s.bottom_margin=Cm(2.05);s.left_margin=Cm(2.2);s.right_margin=Cm(2.2)
s.footer_distance=Cm(.85)
for name,size,font in [('Normal',11.5,'宋体'),('Title',20,'黑体'),('Subtitle',10.5,'宋体'),('Heading 1',14,'黑体'),('Heading 2',12,'黑体')]:
 st=d.styles[name];st.font.name='Times New Roman';st.font.size=Pt(size);st.font.color.rgb=RGBColor(0,0,0);st.font.italic=False
 st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),font)
 st.paragraph_format.space_after=Pt(6)
 if name=='Normal':st.paragraph_format.line_spacing=1.23
 if name.startswith('Heading'):st.paragraph_format.space_before=Pt(10);st.paragraph_format.keep_with_next=True
footer=s.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
rr=footer.add_run();fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');rr._r.addnext(fld)
d.core_properties.title='矿用运输能耗标定方法与新地图参数迁移说明报告'
d.core_properties.subject='历史SOC消耗联合标定 任务验证 保守查询 参数迁移'
d.core_properties.author=''

def p(t,style=None):
 z=d.add_paragraph(t,style);z.paragraph_format.widow_control=True
 if not style:z.paragraph_format.first_line_indent=Pt(23)
 return z
def h(t):d.add_paragraph(t,'Heading 1')
def sub(t):d.add_paragraph(t,'Heading 2')
def page(t):d.add_page_break();h(t)
eqs=[]
def eq(tex,n):
 z=d.add_paragraph();z.alignment=WD_ALIGN_PARAGRAPH.CENTER
 z.paragraph_format.keep_with_next=True;z.paragraph_format.space_after=Pt(3)
 rendered_tex=tex.replace(r'\widehat',r'\hat').replace(r'\;',r'\quad').replace(r'\|','‖')
 mm=omath(rendered_tex);z._p.append(mm);z.add_run(f'    （{n}）')
 for mr in mm.iter(qn('m:r')):
  rp=OxmlElement('w:rPr');sz=OxmlElement('w:sz');sz.set(qn('w:val'),'24');rp.append(sz);mr.insert(0,rp)
 z=d.add_paragraph();z.paragraph_format.space_after=Pt(7);z.paragraph_format.line_spacing=1.05
 r=z.add_run('LaTeX：'+tex);r.font.name='Consolas';r.font.size=Pt(8.5);r.font.color.rgb=RGBColor.from_string('444444')
 eqs.append(tex)
def table(headers,rows,widths):
 t=d.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
 for cell,w in zip(t.columns,widths):cell.width=Cm(w)
 for j,val in enumerate(headers):t.rows[0].cells[j].text=str(val)
 for row in rows:
  for cell,val in zip(t.add_row().cells,row):cell.text=str(val)
 borders=OxmlElement('w:tblBorders')
 for edge in ['top','left','bottom','right','insideH','insideV']:
  e=OxmlElement('w:'+edge);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'5');e.set(qn('w:color'),'D9D9D9');borders.append(e)
 t._tbl.tblPr.append(borders)
 for i,row in enumerate(t.rows):
  pr=row._tr.get_or_add_trPr();pr.append(OxmlElement('w:cantSplit'))
  if i==0:pr.append(OxmlElement('w:tblHeader'))
  for j,cell in enumerate(row.cells):
   cell.width=Cm(widths[j]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
   tcpr=cell._tc.get_or_add_tcPr();mar=OxmlElement('w:tcMar')
   for k,val in [('top',85),('bottom',85),('left',100),('right',100)]:
    e=OxmlElement('w:'+k);e.set(qn('w:w'),str(val));e.set(qn('w:type'),'dxa');mar.append(e)
   tcpr.append(mar)
   if i==0:
    sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'EAEAEA');tcpr.append(sh)
   for z in cell.paragraphs:
    z.paragraph_format.space_after=Pt(0);z.paragraph_format.space_before=Pt(0);z.paragraph_format.line_spacing=1.12
    z.alignment=WD_ALIGN_PARAGRAPH.CENTER if j==0 else WD_ALIGN_PARAGRAPH.LEFT
    for r in z.runs:r.font.size=Pt(10.5);r.bold=i==0
 d.add_paragraph().paragraph_format.space_after=Pt(0)
 return t

d.add_paragraph('矿用运输能耗标定方法\n与新地图参数迁移说明报告','Title')
d.add_paragraph('历史观测  工况参数  切片查询  路线累计\n2026年10月29日','Subtitle')
p('本研究利用历史连续行驶区间的SOC变化及工况距离组成，联合估计不同运行条件下的单位里程消耗，再将共享参数赋给道路切片，供路线需求估算和运输仿真调用。道路以30 m为主要查询粒度，约500 m观测区间提供标定信息，完整运输任务用于验证累计结果。扩展矿区沿用冻结参数，通过道路对应和相似工况迁移形成新查询库。')
h('1 数据来源与观测区间构建')
p('标定数据包括运输任务、车辆遥测与道路几何。任务记录给出车辆身份、任务类别及起止时刻；遥测提供GPS、SOC、速度、里程及可用海拔；道路资料用于确定经过位置和方向。历史数据涉及10辆车、13998条任务和22861557个GPS观测点。经共同条件筛选，形成10368条有效运输任务和73963个较长观测区间。')
table(['检查项目','实际规则'],[
 ['时间覆盖','观测跨度不低于任务时长的90%；首末观测距任务边界不超过60 s。'],
 ['连续性与距离','有效记录间隔不超过60 s；任务距离不小于0.5 km；里程变化与GPS距离之比为0.5—2.0。'],
 ['道路匹配','轨迹匹配距离阈值25 m；30 m与50 m版本的匹配距离占比均不低于80%。'],
 ['任务与SOC','主要采用空载返回和重载运输；标记充换电突跳；保留正常SOC平台和较小回升。']],[3.2,13.7])
p('沿连续移动轨迹累计距离，达到约500 m后形成一个观测区间，实际长度由采样位置决定。相邻区间可共享边界点，但不重复累计中间距离。任务末端不足区间长度的部分保留在完整任务评价中，不将已形成区间的标签之和强行作为完整任务标签。')

page('2 工况分类与消耗标签')
p('SOC统一采用0—100的数值。区间标签为同一时间和空间边界上的起点SOC减去终点SOC，单位是SOC百分点，而非相对百分比。例如80%降至78%，表示下降2个百分点。')
eq(r'y_i=SOC_{i,\mathrm{start}}-SOC_{i,\mathrm{end}}',1)
p('计算切片与标定区间采用不同尺度。30 m切片用于定位工况和组织查询，50 m版本用于尺度敏感性分析；较长区间使SOC变化更容易辨识，避免以短切片中大量零变化和少量突跳直接估计逐片消耗。')
table(['分类维度','类别与含义'],[
 ['载荷状态','空载、重载；主要由任务类别及作业关系推断，不视为连续载重量实测。'],
 ['有效坡度','下坡小于−2%；上坡大于2%；其余为平缓；无可靠高程时为未知。'],
 ['行驶方向','ab、ba为历史道路几何的双向索引；反向行驶时坡度符号相应改变。']],[3.2,13.7])
p('上述组合形成16个共享工况单元。高程主要使用训练期观测构建道路剖面，在切片中心附近约150 m窗口中估计趋势；有效支持不足的道路保留未知类别。车辆与路线留出检验使用地图独立支持的坡度版本，避免留出对象的高程记录进入拟合。')
eq(r'y_i=\sum_{k=1}^{16}D_{ik}r_k+\varepsilon_i',2)
p('式中，Dᵢₖ表示区间i在工况k下的累计距离，单位km；rₖ为待标定强度，单位SOC百分点/km。一个区间可同时包含多类工况，模型利用大量区间组成的差异共同估计16个参数，而不是用单个区间独立求解。')
sub('计算示例')
p('假设某重载区间包含0.30 km平缓路和0.20 km上坡路，两类强度分别为1.2和4.0个百分点/km，则预计消耗为0.30×1.2＋0.20×4.0＝1.16个百分点。此数值仅说明计算方式，不属于论文实测结果。')

page('3 工况参数的联合标定')
sub('统计参照与收缩处理')
p('首先，仅在训练数据内，分别计算空载和重载正SOC下降任务的每公里强度均值，形成任务类型参照。其次，按任务占优工况统计净消耗强度中位数，并根据样本数向任务类型参照收缩，得到各工况的参考参数。')
eq(r'r_k^0=w_k\tilde{r}_k+(1-w_k)\mu_{p(k)},\quad w_k=\frac{n_k}{n_k+20}',3)
p('式中，r̃ₖ为占优工况任务的净强度中位数，μₚ₍ₖ₎为对应空重载类型的均值，nₖ为该类别任务数。少样本类别更接近上层参照，无支持类别回退到类型均值。参考参数用于稳定估计，不代表每条切片已有独立测量。')
sub('正则化求解与参数限幅')
p('将训练区间的工况距离组成记为矩阵D，净SOC变化记为向量y，在贴近观测与保留统计参照之间求取平衡。')
eq(r'\min_{\mathbf r}\;\|\mathbf D\mathbf r-\mathbf y\|_2^2+\lambda\|\mathbf r-\mathbf r^0\|_2^2',4)
eq(r'\widehat{\mathbf r}=(\mathbf D^{\top}\mathbf D+\lambda\mathbf I)^{-1}(\mathbf D^{\top}\mathbf y+\lambda\mathbf r^0)',5)
p('实际代码通过线性方程求解获得式（5）的结果，再逐项限幅：下坡类别限制在−5至30个百分点/km，其余类别限制在0至30个百分点/km。因此，该实现是无约束正则化求解后限幅，不应写成已经求得带边界约束目标的最优解。')
p('候选λ为0.1、1、10和100，仅用验证集选择。当前30 m与50 m版本均选择λ＝100。该方法估计16个共享参数，不为每条道路或每个切片单独拟合自由系数。相关工况仍可能共同出现，系数反映观测中的联合运行条件，不能直接解释为坡度、方向或载荷各自的独立因果效应。')

page('4 数据划分与任务尺度验证')
p('样本按完整日期划分，同一任务的切片和所有观测区间进入同一集合。能耗参照、工况系数及主要高程剖面在训练期构建，模型选择在验证期完成，测试期仅用于冻结模型的评价。')
table(['集合','日期范围','有效任务数'],[
 ['训练','2026年6月8日至25日','6802'],['验证','2026年6月26日至7月1日','2066'],['测试','2026年7月2日至7日','1500']],[2.4,11.7,2.8])
p('主方法依据验证集车辆宏平均MAE选择，误差在最优值1%以内时优先采用较简单结构。评价先分别计算每辆车的误差，再对车辆等权平均，避免任务多的车辆主导指标。30 m版本在共同测试任务上的结果如下。')
table(['方法','宏平均MAE','宏平均RMSE'],[
 ['任务类型均值',f"{v['scales']['30']['test']['legacy_type_mean']['macro_mae']:.3f}",f"{v['scales']['30']['test']['legacy_type_mean']['macro_rmse']:.3f}"],
 ['分工况统计',f"{v['scales']['30']['test']['condition_pooled']['macro_mae']:.3f}",f"{v['scales']['30']['test']['condition_pooled']['macro_rmse']:.3f}"],
 ['联合标定 λ＝100',f"{v['scales']['30']['test']['joint_shrinkage_100']['macro_mae']:.3f}",f"{v['scales']['30']['test']['joint_shrinkage_100']['macro_rmse']:.3f}"]],[7.3,4.8,4.8])
p('表中单位均为SOC百分点，评价对象是1500条测试任务、10辆车。联合标定相对类型均值的MAE与RMSE分别减少约48.49%和40.06%。该结论比较的是完整估算方案；原类型均值按正下降任务形成参照，而联合标定拟合带符号净变化，不能将全部差异单独归因于正则化结构。')
p('50 m版本的净消耗MAE为0.805个百分点，结果与30 m接近。逐车和路线留出检验进一步检查共享参数的适用范围。约500 m测试区间的MAE为0.307个百分点，对应区间尺度，不能与完整任务误差混称为同一指标。')
p('目前没有逐切片电能计量真值，因此这些结果支持原历史观测范围内的任务或区间估算效果，不代表30 m切片真实电耗已经逐片验证，也不能直接扩展为新增道路精度。上述数字属于历史能耗标定验证，不是当前联合波动调度试验的策略比较结果。')

page('5 切片查询与运输模型调用')
sub('净消耗与保守需求的两种输出')
p('分析输出保留拟合系数的符号。负净强度可能包含能量回收、SOC量化与状态校正的综合影响，不作为独立再生效率参数。运行查询则将负值截为零，不提前分配未经独立电能计量确认的回收收益。')
eq(r'r_k^{\mathrm{query}}=\max(0,\widehat r_k)',6)
eq(r'\widehat{\Delta SOC}_{\mathrm{route}}=\sum_j d_j r_{k(j)}^{\mathrm{query}}',7)
p('式中，dⱼ为实际经过的切片长度，单位km。历史5710条30 m几何切片依工况调用共享强度，结合车型、载荷和方向形成45680条查询组合；查询记录数量不是独立测量样本数。部分车型记录由配置缩放产生，不构成该车型的实测标定。')
p('当前30 m带符号净消耗任务MAE为0.797个百分点，非负保守查询的MAE为1.201个百分点，二者对应不同输出口径。非负截断只表示不预支负消耗收益，并不保证所有任务均不低估，执行时仍须采用SOC储备和完整任务链检查。')
sub('通行时间与能量单位')
p('行驶时间沿用工况距离表示，以训练任务观测跨度扣除低速停留后的移动时间为目标，拟合每公里通行时间，并限制在对应3—45 km/h的范围内。测试任务已实现的速度不作为提前预测输入；装载、卸载及补能排队由资源模型另外计算。')
eq(r'\widehat T_{\mathrm{route}}=\sum_j d_j\widehat\tau_{k(j)}',8)
eq(r'\widehat E_{\mathrm{kWh}}=\frac{\widehat{\Delta SOC}}{100}C_{\mathrm{nom}}',9)
p('能耗首先以SOC百分点标定，kWh由声明的名义容量换算。当前电牛145主场景容量为800 kWh；历史制表程序中保留过850 kWh等配置值，不能直接将旧表kWh字段视为当前800 kWh结果。应从SOC需求和当前容量重新换算并记录版本。此换算属于条件性估算，不是电表实测电量。')

page('6 扩展地图的冻结参数迁移')
p('扩展地图采用冻结的历史工况库，不重新拟合能耗系数，也不增加标定或预测精度试验。迁移对象是单位里程SOC强度和单位里程通行时间，而不是将旧切片总消耗直接复制到新切片。道路拆分、简化、合并或长度调整后，需求均按新道路实际经过长度累计。')
table(['道路对应情况','迁移处理'],[
 ['原道路可对应','结合位置、走向、连接和工况核对旧切片，转换实际方向后复用参数。'],
 ['旧道路简化或合成','建立新旧分段对应，按覆盖长度累计能耗与时间；速度由总距离和总时间反算。'],
 ['道路位置调整','对应关系可识别但条件不完全一致时，记录条件性迁移，不视为新增实测。'],
 ['完全新增道路','从旧库中选择相同载荷、相近坡度类别的参数；支持不足时回退并标记来源。']],[4.1,12.8])
p('新道路的ab与ba必须依据实际几何方向映射，不能沿用名称。相似工况回退不能把旧矿区任意定义的方向系数视为跨矿通用规律。已知坡度类别冲突时不强制复制；模拟高程用于场景组织，不等同于测绘高程。')
table(['扩展混合矿区来源','道路长度占比'],[
 ['直接对应迁移',f"{a['transfer_distance_fraction']['direct_transfer']*100:.2f}%"],
 ['条件性迁移',f"{a['transfer_distance_fraction']['conditional_transfer']*100:.2f}%"],
 ['相似工况外推',f"{a['transfer_distance_fraction']['similar_condition_extrapolation']*100:.2f}%"]],[11.7,5.2])
p('上述比例对应273条物理道路、3852条计算切片的扩展混合矿区版本，以道路长度为分母，不是任务或车辆覆盖率。全剥离场景的设施接入与切片数量另行管理，不能不经核对直接套用该比例。')
p('迁移后保存新旧切片身份、对应方向、覆盖长度、参数来源和回退原因，并检查分割或合并前后的时间、SOC累计守恒。旧模型的训练任务数只是共享参数支持，不作为新切片实际样本数；原历史数据的误差也不改写为扩展矿区全区域的已验证精度。')

page('7 论文表述与实现追溯')
sub('可用于论文方法部分的表述')
p('针对道路空间表达粒度与SOC观测尺度不一致的问题，本文建立基于较长观测区间的分工况SOC消耗强度联合标定方法。首先，对历史运输任务及车辆轨迹进行时间覆盖、距离一致性和道路匹配检查，构建连续行驶观测区间；随后，根据空重载状态、有效坡度和道路方向统计各区间的工况距离组成，将区间净SOC变化表示为不同工况距离与共享消耗强度的加权和。在此基础上，以分层统计结果为参照进行收缩正则化估计，并通过验证集选择正则化强度。')
p('标定系数映射至30 m道路切片，按照实际经过长度累计形成路线SOC需求，50 m版本用于尺度敏感性分析。模型评价按完整日期分离训练、验证和测试任务，并以车辆宏平均误差检验任务尺度估算效果。运行查询不提前分配负净消耗收益，同时结合SOC储备与完整任务链约束判断任务可执行性。扩展矿区复用冻结参数，通过道路对应及相似工况完成迁移，并保留参数来源和适用条件。')
sub('软件调用与参数管理')
p('标定模块输入任务及区间身份、日期、车辆、载荷、净SOC变化、行驶距离和切片方向距离组成；输出共享系数、时间系数、验证记录及查询库。路线查询输入矿场版本、需求模型版本、车辆配置、载荷和起终点，输出路径、距离、预计时间、SOC需求以及来源覆盖。历史净变化分析与调度查询应使用独立口径字段，不依靠字段名称暗中切换。')
sub('实现与归档位置')
for text in [
 '数据处理：operations_rebuild_20261014/extract_data.py；统计规模见同目录data/extraction_summary.json。',
 '参数拟合与选择：operations_rebuild_20261014/calibrate.py；冻结参数见results/model_30.json。',
 '验证结果：operations_rebuild_20261014/results/validation_report.json及calibration_checks.json。',
 '地图迁移：mine_map_v2_20261019/build_map.py；来源比例见results/map_transfer_audit.json。']:
 z=p(text);z.paragraph_format.first_line_indent=Pt(0)
 for r in z.runs:r.font.size=Pt(9.5)
p('以上位置均相对于本项目根目录。报告仅解释已有方法和归档数据，不改变冻结参数及原论文文件。')

OUT.parent.mkdir(parents=True,exist_ok=True)
if OUT.exists():
 previous=json.loads((W/'build_audit.json').read_text(encoding='utf8'))
 assert hashlib.sha256(OUT.read_bytes()).hexdigest()==previous['sha256'],'Output changed outside this task'
for root in [d.styles.element,d.element]:
 for border in list(root.iter(qn('w:pBdr'))):border.getparent().remove(border)
d.save(OUT)
for path in inputs:assert hashlib.sha256(path.read_bytes()).hexdigest()==hashes[str(path.relative_to(ROOT))]
from zipfile import ZipFile
with ZipFile(OUT) as z:xml=z.read('word/document.xml').decode()
assert xml.count('<m:oMath>')==len(eqs)
assert '[[EQ:' not in xml and 'MERGEFORMAT' not in xml
audit={'output':str(OUT),'sha256':hashlib.sha256(OUT.read_bytes()).hexdigest(),'native_equations':len(eqs),'latex_source_count':len(eqs),'tables':len(d.tables),'source_hashes':hashes,'source_files_unchanged':True,'new_calibration_or_simulation_runs':0,'pages_expected':7}
(W/'build_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(audit,ensure_ascii=False,indent=2))

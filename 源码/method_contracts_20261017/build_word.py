from pathlib import Path
import re,json
from docx import Document
from docx.shared import Inches,Cm,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from build_contracts import W,P,D,ENDPOINTS
from make_docs import typ,describe

doc=Document();sec=doc.sections[0]
sec.page_width=Inches(8.5);sec.page_height=Inches(11)
sec.left_margin=sec.right_margin=Cm(2.1);sec.top_margin=Cm(2);sec.bottom_margin=Cm(1.9)
sec.footer_distance=Cm(.8)
for name,size,east in [('Normal',11,'宋体'),('Title',22,'黑体'),('Subtitle',11,'宋体'),('Heading 1',16,'黑体'),('Heading 2',13,'黑体'),('Heading 3',11.5,'黑体')]:
    st=doc.styles[name];st.font.name='Calibri';st.font.size=Pt(size);st.font.color.rgb=RGBColor(0,0,0)
    st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),east)
    st.font.italic=False
    for border in st.element.xpath('.//w:pBdr'):border.getparent().remove(border)
    st.paragraph_format.space_after=Pt(6)
    st.paragraph_format.line_spacing=1.3
    if name.startswith('Heading'):
        st.paragraph_format.space_before=Pt(12);st.paragraph_format.keep_with_next=True
doc.styles['Normal'].paragraph_format.widow_control=True
style=doc.styles.add_style('CodeBlock',1);style.font.name='Consolas';style.font.size=Pt(9.5);style.paragraph_format.line_spacing=1.15;style.paragraph_format.space_after=Pt(2)
style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')

def runtext(p,tx):
    for chunk in re.split(r'(`[^`]+`)',tx):
        r=p.add_run(chunk[1:-1] if chunk.startswith('`') else chunk)
        if chunk.startswith('`'):r.font.name='Consolas';r.font.size=Pt(10)
def para(tx,style=None):
    p=doc.add_paragraph(style=style);runtext(p,tx);return p
def table(rows,widths=None):
    t=doc.add_table(rows=1,cols=len(rows[0]));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
    widths=widths or ([4.4,5.2,7.79] if len(rows[0])==3 else [3,3.2,3.2,7.99] if len(rows[0])==4 else [8.7,8.69])
    total=sum(widths);widths=[v*17.39/total for v in widths]
    for c,w in zip(t.columns,widths):c.width=Cm(w)
    pr=t._tbl.tblPr
    borders=OxmlElement('w:tblBorders')
    for name in ['top','left','bottom','right','insideH','insideV']:
        z=OxmlElement('w:'+name);z.set(qn('w:val'),'single');z.set(qn('w:sz'),'4');z.set(qn('w:color'),'D9D9D9');borders.append(z)
    pr.append(borders)
    for j,row in enumerate(rows):
        cells=t.rows[0].cells if j==0 else t.add_row().cells
        for k,(c,tx) in enumerate(zip(cells,row)):
            c.width=Cm(widths[k]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cp=c._tc.get_or_add_tcPr();mar=OxmlElement('w:tcMar')
            for edge in ['top','bottom','left','right']:
                a=OxmlElement('w:'+edge);a.set(qn('w:w'),'95');a.set(qn('w:type'),'dxa');mar.append(a)
            cp.append(mar)
            if j==0:
                sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'E4EDF3');cp.append(sh)
            p=c.paragraphs[0];p.paragraph_format.line_spacing=1.2;p.paragraph_format.space_after=Pt(2);p.paragraph_format.space_before=Pt(2)
            p.paragraph_format.keep_with_next=(j==0)
            p.alignment=WD_ALIGN_PARAGRAPH.CENTER if j==0 or (k==0 and len(tx)<9) else WD_ALIGN_PARAGRAPH.LEFT
            runtext(p,tx)
            for r in p.runs:r.font.size=Pt(10.5);r.bold=(j==0)
        if j==0:
            z=OxmlElement('w:tblHeader');t.rows[0]._tr.get_or_add_trPr().append(z)
        z=OxmlElement('w:cantSplit');t.rows[j]._tr.get_or_add_trPr().append(z)
    doc.add_paragraph().paragraph_format.space_after=Pt(2)
    return t

def markdown(path,section_title):
    tx=path.read_text(encoding='utf8').splitlines();doc.add_heading(section_title,level=1)
    code=False;rows=[]
    def flush():
        nonlocal rows
        if rows:table(rows);rows=[]
    for line in tx:
        if line.startswith('# '):continue
        if line.startswith('|'):
            if not re.fullmatch(r'[| :\-]+',line):rows.append([v.strip() for v in line.strip('|').split('|')])
            continue
        flush()
        if line.startswith('```'):code=not code;continue
        if not line.strip():continue
        if code:para(line,'CodeBlock');continue
        if line.startswith('### '):doc.add_heading(line[4:],level=3);continue
        if line.startswith('## '):doc.add_heading(line[3:],level=2);continue
        para(line)
    flush()

title=doc.add_paragraph('矿用电动载运装备论文方法与软件迁移说明书',style='Title')
para('开发者交接版本 1.0.0    2026年10月17日','Subtitle')
para('本说明给出从历史资料到矿场模型、需求参数、运营仿真与费用评价的标准流程。开发者可以据此确定每个模块的数据要求、调用关系、修改影响和验收依据；完整字段、接口与样例随材料包交付。')
para('现有研究实现与目标通用接口分别标识。全部教学数据、请求响应及演示产量均为合成资料；它们用于契约测试，不是论文实验、企业测量或目标软件运行结果。')
para('阅读顺序为总体流程、模块方法、矿场构建、模型管理、接口、字段、迁移清单、教学流程和验收。完整机器定义位于schemas与api目录，任何字段调整应先更新共享定义。')
markdown(P/'docs/01_总流程与对象管理.md','一 总体流程与对象管理')
markdown(P/'docs/02_方法实现与模块契约.md','二 方法实现与模块契约')
markdown(P/'docs/04_矿场构建与微调.md','三 矿场构建与微调')
markdown(P/'docs/06_模型版本与新矿估算.md','四 模型版本与新矿估算')
doc.add_heading('五 接口与产物索引',level=1)
para('下表是目标接口索引，全部处于待实现状态。完整请求响应、错误和生命周期约定见docs中的接口说明，以及api/openapi.json。内部算法调用不依赖HTTP。异步接口的202表示接收请求，最终成功必须查看Job及其产物。')
rows=[['方法与路径','输入定义','响应与HTTP状态']]
for method,path,oid,req,res,status,_,_ in ENDPOINTS:rows.append([method.upper()+' /v1'+path,req or '路径参数',res+'  '+str(status)])
table(rows,[7.4,5.0,4.99])
para('长任务成功产物按类型解析：process为ProcessedDataset，mine_build为MineModel，calibrate为DemandModel，validate_model为ModelValidationResult，simulate为RunResult，audit为AuditReport，compare为ComparisonResult，export为ExportResult。')
para('统一错误含request_id、code、message和可定位issues；常见业务阻断包括不可达、缺工况参数、设施接入超限、库存时钟不一致、未配对种子及费用范围不完整。结果文件和状态持久化，进程中断不能被恢复成一次成功运行。')
doc.add_heading('六 核心记录与字段说明',level=1)
para('下列记录是接入和业务调用的主要入口。字段全集见docs/03_数据字典.md与templates/字段字典.csv；所有必填字段均须出现，可空字段使用null，CSV空单元格转null。复合CSV列填JSON文本。')
for name in ['Task','Telemetry','VehicleType','Facility','MineSource','DemandModel','Scenario','RunResult','CostParameters']:
    doc.add_heading(name,level=2)
    rows=[['字段','类型','含义']]
    for k,v in D[name]['properties'].items():rows.append([k,typ(v),describe(k,v)])
    table(rows,[5.2,4.3,7.89])
markdown(P/'docs/07_现有实现映射与迁移清单.md','七 现有实现与迁移安排')
markdown(P/'docs/09_四条示例流程.md','八 教学流程与核对方法')
markdown(P/'docs/08_验证与开发验收.md','九 验证与开发验收')
p=sec.footer.paragraphs[0];p.alignment=WD_ALIGN_PARAGRAPH.CENTER
fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');p._p.append(fld)
for p in doc.paragraphs:
    # Prevent orphan headings while allowing natural page flow.
    p.paragraph_format.widow_control=True
settings=doc.settings.element;u=OxmlElement('w:updateFields');u.set(qn('w:val'),'true');settings.append(u)
doc.core_properties.title='矿用电动载运装备论文方法与软件迁移说明书'
doc.core_properties.subject='方法实现 数据契约 矿场建模 接口规范 开发验收'
doc.core_properties.author='';doc.core_properties.last_modified_by=''
out=P/'矿用电动载运装备论文方法与软件迁移说明书.docx';doc.save(out)
print(out)

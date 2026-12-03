from pathlib import Path
import json, hashlib, urllib.request, concurrent.futures
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from lxml import etree

W=Path(__file__).resolve().parent
SOURCE=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\矿用运输能耗标定方法与新地图参数迁移说明报告_20261029.docx')
OUTPUT=SOURCE.with_name(SOURCE.stem+'_参考文献增补版.docx')
SOURCE_HASH=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
d=Document(SOURCE)
original=[etree.tostring(x,method='c14n') for x in list(d.element.body)[:-1]]

refs=[
 {'n':1,'authors':'LIU K, YAMAMOTO T, MORIKAWA T','title':'Impact of road gradient on energy consumption of electric vehicles','journal':'Transportation Research Part D: Transport and Environment','year':2017,'volume':'54','pages':'74-81','doi':'10.1016/j.trd.2017.05.005','primary':'https://www.sciencedirect.com/science/article/pii/S1361920917303887'},
 {'n':2,'authors':'QI X, WU G, BORIBOONSOMSIN K, et al.','title':'Data-driven decomposition analysis and estimation of link-level electric vehicle energy consumption under real-world traffic conditions','journal':'Transportation Research Part D: Transport and Environment','year':2018,'volume':'64','pages':'36-52','doi':'10.1016/j.trd.2017.08.008','primary':'https://www.sciencedirect.com/science/article/pii/S1361920916307714'},
 {'n':3,'authors':'LIU K, WANG J, YAMAMOTO T, et al.','title':'Modelling the multilevel structure and mixed effects of the factors influencing the energy consumption of electric vehicles','journal':'Applied Energy','year':2016,'volume':'183','pages':'1351-1360','doi':'10.1016/j.apenergy.2016.09.082','primary':'https://www.sciencedirect.com/science/article/pii/S0306261916313848'},
 {'n':4,'authors':'BASSO R, KULCSÁR B, EGARDT B, et al.','title':'Energy consumption estimation integrated into the Electric Vehicle Routing Problem','journal':'Transportation Research Part D: Transport and Environment','year':2019,'volume':'69','pages':'141-167','doi':'10.1016/j.trd.2019.01.006','primary':'https://www.sciencedirect.com/science/article/pii/S1361920918304760'},
 {'n':5,'authors':'BASSO R, KULCSÁR B, SANCHEZ-DIAZ I','title':'Electric vehicle routing problem with machine learning for energy prediction','journal':'Transportation Research Part B: Methodological','year':2021,'volume':'145','pages':'24-55','doi':'10.1016/j.trb.2020.12.007','primary':'https://research.chalmers.se/publication/522225'},
 {'n':6,'authors':'DE CAUWER C, VERBEKE W, VAN MIERLO J, et al.','title':'A Model for Range Estimation and Energy-Efficient Routing of Electric Vehicles in Real-World Conditions','journal':'IEEE Transactions on Intelligent Transportation Systems','year':2020,'volume':'21(7)','pages':'2787-2800','doi':'10.1109/TITS.2019.2918019','primary':'https://cris.vub.be/ws/portalfiles/portal/109810780/Cedric_De_Cauwer_IEEE_transactions_on_ITS_2019.pdf'},
 {'n':7,'authors':'HUANG H, GAO K, WANG Y, et al.','title':'Sequence-aware energy consumption prediction for electric vehicles using pre-trip realistically accessible data','journal':'Applied Energy','year':2025,'volume':'401','pages':'126673','doi':'10.1016/j.apenergy.2025.126673','primary':'https://research.chalmers.se/publication/548163/file/548163_Fulltext.pdf'}]

def verify(ref):
 request=urllib.request.Request('https://api.crossref.org/works/'+ref['doi'],headers={'User-Agent':'ResearchReferenceCheck/1.0'})
 with urllib.request.urlopen(request,timeout=25) as response:message=json.load(response)['message']
 assert message['title'][0].casefold()==ref['title'].casefold(),(ref,message['title'])
 assert message['container-title'][0]==ref['journal']
 assert message['volume']==ref['volume'].split('(')[0]
 assert message.get('page',message.get('article-number'))==ref['pages']
 assert message['issued']['date-parts'][0][0]==ref['year']
 return {'reference_number':ref['n'],'metadata':message,'verified_fields':['title','journal','volume','pages_or_article_number','volume_publication_year','doi']}

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
 verified=list(executor.map(verify,refs))
(W/'verified_references.json').write_text(json.dumps({'checked_on':'2026-10-29','references':refs,'crossref':verified},ensure_ascii=False,indent=2),encoding='utf8')

def p(text):
 z=d.add_paragraph(text);z.paragraph_format.first_line_indent=Pt(23);z.paragraph_format.widow_control=True
 return z
def h(text):d.add_paragraph(text,'Heading 1')
def sub(text):d.add_paragraph(text,'Heading 2')
def page(text):d.add_page_break();h(text)
def link(paragraph,text,url,size=10.5):
 e=OxmlElement('w:hyperlink');e.set(qn('r:id'),paragraph.part.relate_to(url,RT.HYPERLINK,is_external=True))
 r=OxmlElement('w:r');pr=OxmlElement('w:rPr')
 fonts=OxmlElement('w:rFonts');fonts.set(qn('w:ascii'),'Times New Roman');fonts.set(qn('w:hAnsi'),'Times New Roman');fonts.set(qn('w:eastAsia'),'宋体');pr.append(fonts)
 color=OxmlElement('w:color');color.set(qn('w:val'),'000000');pr.append(color)
 size_el=OxmlElement('w:sz');size_el.set(qn('w:val'),str(round(size*2)));pr.append(size_el)
 under=OxmlElement('w:u');under.set(qn('w:val'),'single');pr.append(under)
 r.append(pr);t=OxmlElement('w:t');t.text=text;r.append(t);e.append(r);paragraph._p.append(e)
def cite(paragraph,n):
 field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),f'REF energy_ref_{n} \\h')
 r=OxmlElement('w:r');t=OxmlElement('w:t');t.text=f'[{n}]';r.append(t);field.append(r);paragraph._p.append(field)
def study(title,n,text,relation):
 sub(title)
 z=p(text);cite(z,n)
 p(relation)
def table(headers,rows,widths):
 t=d.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
 for col,width in zip(t.columns,widths):col.width=Cm(width)
 for j,text in enumerate(headers):t.rows[0].cells[j].text=text
 for row in rows:
  for cell,text in zip(t.add_row().cells,row):cell.text=text
 borders=OxmlElement('w:tblBorders')
 for edge in ['top','left','bottom','right','insideH','insideV']:
  b=OxmlElement('w:'+edge);b.set(qn('w:val'),'single');b.set(qn('w:sz'),'5');b.set(qn('w:color'),'D9D9D9');borders.append(b)
 t._tbl.tblPr.append(borders)
 for i,row in enumerate(t.rows):
  trpr=row._tr.get_or_add_trPr();trpr.append(OxmlElement('w:cantSplit'))
  if i==0:trpr.append(OxmlElement('w:tblHeader'))
  for j,cell in enumerate(row.cells):
   cell.width=Cm(widths[j]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
   pr=cell._tc.get_or_add_tcPr();mar=OxmlElement('w:tcMar')
   for side in ['top','bottom','left','right']:
    v=OxmlElement('w:'+side);v.set(qn('w:w'),'95');v.set(qn('w:type'),'dxa');mar.append(v)
   pr.append(mar)
   if i==0:
    sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'EAEAEA');pr.append(sh)
   for z in cell.paragraphs:
    z.paragraph_format.space_after=Pt(0);z.paragraph_format.line_spacing=1.1
    z.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 else WD_ALIGN_PARAGRAPH.CENTER
    for r in z.runs:r.font.size=Pt(10.5);r.bold=i==0
 spacer=d.add_paragraph();spacer.paragraph_format.space_after=Pt(0);spacer.paragraph_format.space_before=Pt(0);spacer.paragraph_format.line_spacing=1
 for run in spacer.runs:run.font.size=Pt(3)
 return t

page('8 相近方法文献与分区依据')
p('与本文最接近的既有研究，是利用坡度类别及其行程距离组成建立能耗回归，以及由真实运行数据形成路段能耗模型后累计评价路线的方法。以下七篇期刊论文分别支持工况表征、分层估计、道路查询和能耗约束应用。其中，文献[1]与本文的工况距离组成最接近，文献[2]与路段分解及任务累计验证直接相关。')
p('分区统一按2025年中科院期刊分区表升级版的大类公开记录筛选，不将JCR Q1/Q2或2026年新锐期刊分区替代为中科院分区，也不将2025年分区写成论文发表当年的分区。下表为公开查询交叉核对结果，正式学位材料的分区认定以学校订阅的官方记录为准。')
table(['期刊','大类','分区','文献编号'],[
 ['Transportation Research Part D: Transport and Environment','工程技术','一区','[1] [2] [4]'],
 ['Applied Energy','工程技术','一区','[3] [7]'],
 ['Transportation Research Part B: Methodological','工程技术','一区','[5]'],
 ['IEEE Transactions on Intelligent Transportation Systems','计算机科学','二区','[6]']],[8.3,3.0,2.2,3.4])
p('上述论文的方法并不完全相同。本文的16类工况、约500 m观测区间、30 m查询切片、收缩规模20和λ＝100，均属于本研究的具体设计与数据选择，不应声称由这些文献直接给定。多层混合效应、贝叶斯能耗预测和深度序列预测，也不能写成与本文非零参照正则化完全相同的算法。')
sub('分区查询与交叉核查入口')
for title,url in [
 ('Applied Energy 2025年升级版公开记录','https://www.sci365.cn/journals/applied-energy-03062619/'),
 ('Transportation Research Part D 2025年升级版公开记录','https://www.sci365.cn/journals/transportation-research-part-d-transport-and-environment-13619209/'),
 ('Transportation Research Part B 2025年升级版公开记录','https://www.iikx.com/sci/technology/17461.html'),
 ('IEEE TITS 2025年升级版公开记录','https://www.sci365.cn/journals/ieee-transactions-on-intelligent-transportation-systems-15249050/')]:
 z=d.add_paragraph();z.paragraph_format.space_after=Pt(5);link(z,title,url,9.5)
p('题录依据出版商页面、作者所在高校资料及Crossref DOI元数据核对；IEEE文献按正式卷期记为2020年，Qi等的文献按正式卷期记为2018年，不依据DOI字符串中的年份替代出版年份。核查日期为2026年10月29日。')

page('9 工况表征与标定方法的相近研究')
study('坡度类别与行程距离组成',1,
 'Liu、Yamamoto和Morikawa将长期GPS与数字高程资料结合，通过划分道路坡度类别，并将各类坡度所占行程距离比例纳入回归，研究实际行程的电耗差异。其解释变量由行程内部不同坡度的组成构建，与本文利用各类工况累计距离解释区间总消耗的思路直接相关。',
 '建议用于第2节工况距离表征与第3节回归关系的引文。该文支持分类与组成建模，不等于支持本文全部载荷方向组合、区间长度或收缩参数。')
study('能耗分解与路段尺度建模',2,
 'Qi等基于真实交通运行数据，将电动车能耗与正、负动能变化等因素联系，构建路段尺度的数据驱动估计模型，并开展路线或行程层面的应用验证。该研究将道路局部运行条件与全程能耗联系起来，可作为本文切片参数查询与完整任务累计评价的直接参考。',
 '建议用于第2节多尺度表达和第5节路线累计。该文的能耗分解依赖动能及交通特征，不是用长区间SOC总量直接恢复本文16类强度。')
study('重复车辆数据的分层估计',3,
 'Liu等利用实际车辆的长期日常行程数据，建立不同层次结构的混合效应线性回归，研究车辆使用、外部环境和驾驶行为异质性对每公里能耗的影响。其价值在于说明重复车辆记录具有层次结构，统一均值难以充分反映不同运行条件。',
 '建议用于第3节统计参照及第4节车辆尺度评价的相关讨论。本文采用共享工况系数和向统计参照收缩，不应将其重新命名为该文的多层混合效应模型。')
study('道路细节与运输能量约束连接',4,
 'Basso等将道路地形、速度、载荷及加减速等因素纳入能耗估算，再把路径细节转换为车辆路径问题使用的能量费用系数，并以真实重型电动车数据和高保真仿真验证。其研究为能耗估算模块与运输决策模块分开建模、通过路线需求接口衔接提供依据。',
 '建议用于第5节模型调用和第6节扩展地图应用。其主体是近似行驶循环与物理能耗建模，不是本文的区间组成收缩回归，也不证明跨矿迁移精度。')

page('10 路线应用与引用位置建议')
study('能耗预测与充电决策的不确定性',5,
 'Basso、Kulcsár和Sanchez-Diaz采用概率贝叶斯机器学习预测道路、路径及路线的能耗均值与方差，并将其用于带机会约束的电动车路径及补能规划。该研究支持将能耗估计及其不确定性传递给下游任务和补能决策，而不是只评价预测误差。',
 '建议用于第5节任务链应用与不确定性讨论。本文的经验残差范围和SOC储备不是该文的概率模型或机会约束保证，不能直接借用其概率有效性结论。')
study('路段回归与可调用道路需求',6,
 'De Cauwer等结合道路、车辆运行及外部条件，以速度特征预测和多元线性回归构建路段能耗模型，再将道路能量费用接入节能路线搜索及续航估算。其与本文的共同点是先形成道路需求接口，再沿候选路径计算路线需求。',
 '建议用于第5节切片查询与路线累计。该文包含神经网络速度预测、路段衔接和电池损耗分析，本文并未采用其全部模型，不能声称本文实现了相同的综合续航算法。')
study('行前可获得信息与分段预测',7,
 'Huang等强调仅使用出发前现实可获得的信息预测行程能耗，通过序列模型表达相邻路段间的依赖，并比较不同序列和非序列方法。该研究可支持本文不将测试任务未来真实速度作为输入，以及区分道路表达与全程评价的设计。',
 '建议用于第4节信息边界和第5节时间需求估算。其方法是序列感知深度学习，不是本文的线性联合标定；该文也不意味着简单可加模型在任意道路条件下都足够准确。')
sub('可补入论文的方法依据表述')
p('已有研究通过坡度分类及行程距离组成分析电动车能耗差异[1]，并利用真实运行数据建立路段能耗模型，将局部运行条件与路线累计需求连接[2]。考虑重复车辆观测及运行环境的异质性，相关研究进一步引入分层回归[3]。本文在上述工况表征与数据驱动估计思路基础上，利用较长观测区间构建工况距离矩阵，以统计参照稳定共享强度估计，再映射至道路切片并进行任务尺度验证。')
p('能耗与运输决策之间的接口可结合文献[4—6]说明，行前信息边界可结合文献[7]说明。正则化、参数限幅及新地图迁移的具体规则仍按本研究实际实现交代，不因加入文献而提高其验证程度。')

page('参考文献')
z=p('以下编号为本报告附录编号，整合到大论文时应随全文参考文献统一重排。DOI为可点击入口。');z.paragraph_format.space_after=Pt(10)
for ref in refs:
 z=d.add_paragraph();z.paragraph_format.first_line_indent=Pt(-21);z.paragraph_format.left_indent=Pt(21)
 z.paragraph_format.line_spacing=1.12;z.paragraph_format.space_after=Pt(10);z.paragraph_format.keep_together=True
 start=OxmlElement('w:bookmarkStart');start.set(qn('w:id'),str(800+ref['n']));start.set(qn('w:name'),f"energy_ref_{ref['n']}");z._p.append(start)
 z.add_run(f"[{ref['n']}]")
 end=OxmlElement('w:bookmarkEnd');end.set(qn('w:id'),str(800+ref['n']));z._p.append(end)
 z.add_run(f" {ref['authors'].rstrip('.')}. {ref['title']}[J]. {ref['journal']}, {ref['year']}, {ref['volume']}: {ref['pages']}. ")
 link(z,'DOI: '+ref['doi'],'https://doi.org/'+ref['doi'],10.5)
 for r in z.runs:r.font.size=Pt(10.5)

if OUTPUT.exists():
 prior=json.loads((W/'references_append_audit.json').read_text(encoding='utf8'))
 assert hashlib.sha256(OUTPUT.read_bytes()).hexdigest()==prior['output_sha256'],'Output changed outside this task'
new_body=list(d.element.body)
assert [etree.tostring(x,method='c14n') for x in new_body[:len(original)]]==original
d.save(OUTPUT)
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==SOURCE_HASH
names={x.get(qn('w:name')) for x in d.element.iter(qn('w:bookmarkStart'))}
fields=[x.get(qn('w:instr')) for x in d.element.iter(qn('w:fldSimple')) if 'energy_ref_' in x.get(qn('w:instr'),'')]
for value in fields:assert value.split()[1] in names
audit={'source':str(SOURCE),'source_sha256':SOURCE_HASH,'source_unchanged':True,'original_body_elements_preserved':len(original),'output':str(OUTPUT),'output_sha256':hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),'references':len(refs),'crossref_records_checked':len(verified),'citation_fields':len(fields),'native_equations_preserved':len(list(d.element.iter(qn('m:oMath')))),'new_experiments':0,'ranking_basis':'2025 CAS upgraded major category public records; official institutional record is final authority','final_visual_review_required':True}
(W/'references_append_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(audit,ensure_ascii=True,indent=2))

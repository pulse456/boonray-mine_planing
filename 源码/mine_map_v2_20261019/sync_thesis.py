"""Local, traceable edits to the retained seven-chapter thesis and migration manual."""
from pathlib import Path
from copy import deepcopy
from io import BytesIO
import ast,hashlib,json,re,sys
from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

W=Path(__file__).resolve().parent;OLD=W.parent/'operations_rebuild_20261014'
if not OLD.exists():OLD=W/'inputs/legacy_app'
SOURCE=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\数据驱动的矿用电动载运装备运营智能决策支持系统研究_七章重构稿_20261014.docx')
if not SOURCE.exists():SOURCE=W/'inputs/thesis_source.docx'
TITLE='数据驱动的矿用电动载运装备运营智能决策支持系统研究'
OUT=W/'delivery'/(TITLE+'_扩展矿区参数复用修订稿_20261019.docx')
REPORT=W/'delivery/扩展矿区建模与旧参数迁移实施说明_20261019.docx'
COUNT=40000

def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def font(r,size=12,bold=False):
    r.font.name='Times New Roman';r.font.size=Pt(size);r.font.bold=bold;r.font.color.rgb=RGBColor(0,0,0)
    r._r.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'),'宋体');return r
def no_number(p):
    pr=p._p.get_or_add_pPr();old=pr.find(qn('w:numPr'))
    if old is not None:pr.remove(old)
    node=OxmlElement('w:numPr');value=OxmlElement('w:numId');value.set(qn('w:val'),'0');node.append(value);pr.append(node)
def bookmark(p,name,value):
    global COUNT
    COUNT+=1;s=OxmlElement('w:bookmarkStart');s.set(qn('w:id'),str(COUNT));s.set(qn('w:name'),name);p._p.append(s)
    font(p.add_run(value),10.5);e=OxmlElement('w:bookmarkEnd');e.set(qn('w:id'),str(COUNT));p._p.append(e)
def field(p,instr,value):
    f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),instr);r=OxmlElement('w:r');t=OxmlElement('w:t');t.text=value;r.append(t);f.append(r);p._p.append(f)
def settext(p,text,refs=True):
    p.clear();cursor=0
    pattern=r'(表|图)([3456]-\d+)|式（([2345]-\d+)）'
    if refs:
        for m in re.finditer(pattern,text):
            font(p.add_run(text[cursor:m.start()]));kind,num,eq=m.groups()
            if eq:font(p.add_run('式'));field(p,'REF Eq'+eq.replace('-','_')+' \\h','（'+eq+'）')
            else:font(p.add_run(kind));field(p,'REF '+('Table' if kind=='表' else 'Figure')+num.replace('-','_')+' \\h',num)
            cursor=m.end()
    font(p.add_run(text[cursor:]));return p
def body(d,text,anchor=None):
    p=d.add_paragraph(style='正文1' if '正文1' in d.styles else 'Normal');no_number(p);settext(p,text)
    f=p.paragraph_format;f.first_line_indent=Pt(24);f.line_spacing=Pt(20);f.space_after=Pt(0);f.space_before=Pt(0);f.widow_control=True
    if anchor is not None:anchor.addprevious(p._p)
    return p
def heading(d,text,level=2,anchor=None):
    p=d.add_paragraph(style=f'Heading {level}');no_number(p);r=font(p.add_run(text),16 if level==1 else 14 if level==2 else 12,True);r._r.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'),'黑体')
    p.paragraph_format.keep_with_next=True;p.paragraph_format.first_line_indent=Pt(0)
    if level==1:p.paragraph_format.page_break_before=True;p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    if anchor is not None:anchor.addprevious(p._p)
    return p
def caption(d,kind,key,title,anchor=None):
    p=d.add_paragraph(style='图表名' if '图表名' in d.styles else 'Caption');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    no_number(p);p.paragraph_format.space_before=Pt(5);p.paragraph_format.space_after=Pt(6);p.paragraph_format.line_spacing=Pt(18)
    p.paragraph_format.keep_with_next=kind=='Table';p.paragraph_format.keep_together=True;p.paragraph_format.first_line_indent=Pt(0)
    font(p.add_run('表' if kind=='Table' else '图'),10.5,True);bookmark(p,kind+key.replace('-','_'),key);font(p.add_run(' '+title),10.5,True)
    if anchor is not None:anchor.addprevious(p._p)
    return p
def table(d,key,title,rows,anchor=None):
    if key:caption(d,'Table',key,title,anchor)
    t=d.add_table(rows=0,cols=len(rows[0]));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
    total=Cm(16)
    widths=([.24,.25,.25,.26] if len(rows[0])==4 else [.2]*5 if len(rows[0])==5 else [1/len(rows[0])]*len(rows[0]))
    for i,row in enumerate(rows):
        cells=t.add_row().cells
        for j,(cell,tx) in enumerate(zip(cells,row)):
            cell.width=int(total*widths[j]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p=cell.paragraphs[0];p.paragraph_format.first_line_indent=Pt(0);p.paragraph_format.line_spacing=Pt(15);p.paragraph_format.space_after=Pt(3);p.paragraph_format.space_before=Pt(3)
            p.alignment=WD_ALIGN_PARAGRAPH.CENTER if i==0 or j>0 else WD_ALIGN_PARAGRAPH.LEFT;font(p.add_run(str(tx)),9.5,i==0)
            pr=cell._tc.get_or_add_tcPr();sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'E8EDF0' if i==0 else 'FFFFFF');pr.append(sh)
            margins=OxmlElement('w:tcMar')
            for k in ['top','bottom','left','right']:x=OxmlElement('w:'+k);x.set(qn('w:w'),'80');x.set(qn('w:type'),'dxa');margins.append(x)
            pr.append(margins)
        if i==0:repeat=OxmlElement('w:tblHeader');t.rows[-1]._tr.get_or_add_trPr().append(repeat)
    borders=OxmlElement('w:tblBorders')
    for side in ['top','left','bottom','right','insideH','insideV']:
        b=OxmlElement('w:'+side);b.set(qn('w:val'),'single');b.set(qn('w:sz'),'4');b.set(qn('w:color'),'D9D9D9');borders.append(b)
    t._tbl.tblPr.append(borders)
    if anchor is not None:anchor.addprevious(t._tbl)
    return t
def figure(d,key,title,path,anchor=None):
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True;p.paragraph_format.first_line_indent=Pt(0)
    p.add_run().add_picture(str(path),width=Cm(15))
    if anchor is not None:anchor.addprevious(p._p)
    caption(d,'Figure',key,title,anchor)
def replace_figure(p,path):
    p.clear();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True;p.add_run().add_picture(str(path),width=Cm(15))
def native_factory():
    source=(OLD/'build_thesis.py').read_text(encoding='utf-8');tree=ast.parse(source);ns={'OxmlElement':OxmlElement,'qn':qn,'re':re}
    for n in tree.body:
        if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in ['texrun','Tex','native']:exec(compile(ast.Module(body=[n],type_ignores=[]),'<equation_helper>','exec'),ns)
        elif isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='COMMANDS' for t in n.targets):exec(compile(ast.Module(body=[n],type_ignores=[]),'<equation_commands>','exec'),ns)
    return ns['native']
NATIVE=native_factory()
def replace_equation(p,latex,ptex):
    oldmath=p._p.xpath('.//m:oMath')[0];oldmath.getparent().replace(oldmath,NATIVE(latex));settext(ptex,'LaTeX：$'+latex+'$',False);font(ptex.runs[-1],9)
def equation(d,key,latex,anchor):
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True;p._p.append(NATIVE(latex));bookmark(p,'Eq'+key.replace('-','_'),'（'+key+'）');anchor.addprevious(p._p)
    q=body(d,'LaTeX：$'+latex+'$',anchor);q.paragraph_format.first_line_indent=Pt(0);q.paragraph_format.line_spacing=Pt(13);[font(r,9) for r in q.runs]
def rename_xml(root,mapping):
    for x in root.iter():
        if x.tag==qn('w:t') and x.text:
            for a,b in mapping.items():x.text=x.text.replace(a,b)
        if x.tag==qn('w:instrText') and x.text:
            for a,b in mapping.items():x.text=x.text.replace(a.replace('-','_'),b.replace('-','_'))
        for attr in [qn('w:name'),qn('w:instr')]:
            v=x.get(attr)
            if v:
                for a,b in mapping.items():v=v.replace(a.replace('-','_'),b.replace('-','_'))
                x.set(attr,v)
def refresh_ref_caches(root):
    """Update visible caches of renamed REF fields without touching equation numbers."""
    def value(instr):
        m=re.search(r'REF\s+(ArchiveTableA_|ArchiveFigureA_|Table|Figure)([A-Za-z0-9_]+)',instr)
        if not m:return None
        prefix,key=m.groups()
        return ('A-'+key if prefix.startswith('Archive') else key.replace('_','-'))
    for f in root.iter(qn('w:fldSimple')):
        v=value(f.get(qn('w:instr'),''))
        if v:
            for t in f.iter(qn('w:t')):t.text=v
    for p in root.iter(qn('w:p')):
        instr='';cache=False;v=None
        for x in p.iter():
            if x.tag==qn('w:fldChar'):
                typ=x.get(qn('w:fldCharType'))
                if typ=='begin':instr='';cache=False;v=None
                elif typ=='separate':v=value(instr);cache=True
                elif typ=='end':cache=False;v=None
            elif x.tag==qn('w:instrText'):instr+=x.text or ''
            elif x.tag==qn('w:t') and cache and v:x.text=v
def ci_text(v,digits=0):return f"[{v['ci95'][0]:.{digits}f}，{v['ci95'][1]:.{digits}f}]"
def num(v,digits=0):return f'{v:.{digits}f}'

def make_thesis():
    op=read(W/'results/operating_experiments.json');assert op['run_count']==820
    costs=read(W/'results/cost_analysis.json');audit=read(W/'results/map_transfer_audit.json');mine=read(W/'model/mine.json')
    d=Document(SOURCE);ps=list(d.paragraphs);ts=list(d.tables);changes=[]
    archive_context=[deepcopy(ps[i]._p) for i in [635,636,641]]
    def setp(i,text):
        changes.append({'original_paragraph':i,'old':ps[i].text,'new':text});settext(ps[i],text)
        if ps[i].style.name.startswith('Heading'):
            lev=int(ps[i].style.name.split()[-1])
            for r in ps[i].runs:font(r,16 if lev==1 else 14 if lev==2 else 12,True)
    base=op['summaries']['base'];paired=base['paired_ss_ambc_minus_fixed'];mean=lambda p,k:base[p]['metrics'][k]['mean']
    reduction=(1-mean('ss_ambc','batch_count')/mean('fixed_0p050','batch_count'))*100
    # Historical validation remains unchanged; new spatial use is explicitly separated.
    setp(9,f"建立车辆、装载设备、原煤受料点、排土点与换电资源的离散事件模型，将运输、补能和固定归属返场纳入完整任务链。学习增强安全防护自适应微批清空策略将请求释放与最小费用流分配分离，通过顺序预约、提交复核和独立回放维持执行一致性。在扩展矿区的名义配置中，学习型与短固定策略的平均总运输量分别为{mean('ss_ambc','total_tons'):.0f} t和{mean('fixed_0p050','total_tons'):.0f} t，清空次数减少{reduction:.2f}%。原煤卸载量与剥离量分别统计，费用比较以作业目标和执行检查为前提。")
    setp(15,f"A discrete-event model describes vehicles, loading equipment, pit coal receiving points, overburden dumps and independent battery-swapping stations. Complete task-chain checks include transport, replenishment and return to each vehicle's assigned depot. The learning-enhanced safeguarded adaptive micro-batch policy separates request release from minimum-cost-flow assignment, using sequential reservations, submission checks and independent replay. In the expanded-mine nominal scenario, its mean total hauled mass is {mean('ss_ambc','total_tons'):.0f} t, compared with {mean('fixed_0p050','total_tons'):.0f} t for the short fixed-window policy, while clearing calls decrease by {reduction:.2f}%. Coal unloading and overburden delivery are reported separately.")
    setp(213,'矿山运输的基本循环包括空载驶向装载点、等待装载、重载运输和卸载。采煤车辆将原煤运至坑内受料点，剥离车辆将土岩运至相容排土点；煤炭后续破碎和输送不属于本文车辆调度的计算边界。完成卸载后车辆进入下一循环，电量不足时转入补能，班次结束前返回固定归属停车点。单车周转、装卸预约及换电排队共同决定运营表现。')
    setp(299,'道路及设施的历史几何来自矿区地图资源。原历史标定采用5710条30 m切片，50 m参照版本包含3662条，两者用于原日期、车辆与路线验证。为扩展运营分析的空间与作业范围，另在人工整理的矿区路网上完成连接、短边和重复补路检查，形成273条道路、3852个计算切片及29个设施。历史观测几何保留用于参数与精度追溯，扩展路网用于后续运输仿真，二者通过冻结工况参数和切片对应关系连接。')
    setp(300,'道路几何、历史车辆轨迹及扩展情景高程承担不同职责。历史高程按原训练期规则形成工况支持；扩展道路的相对高程属于模拟纵断面，用于确定情景工况，不作为新增测绘结果。参数迁移同时考虑几何位置、运行走向和坡度类别，不能因轨迹靠近某条道路就认为该道路全部状态已被独立测量。')
    anchor=ps[400]._p
    heading(d,'3.5.5 扩展路网的冻结参数迁移',3,anchor)
    body(d,'扩展矿区不再重新拟合能耗或行驶时间模型，而是复用本章已经形成的冻结查询库。对能够对应的原道路，依据空间位置和实际行驶方向确定供体切片；多条旧线合成为一条道路时，沿新道路分段组织供体长度，避免重复累计。新增道路从已有同车型、同载荷及相近坡度类别中取得参照，较少支持的组合回退到原有上层统计。该过程改变参数的空间载体，不增加新的标定或精度比较试验。',anchor)
    body(d,'迁移使用单位里程SOC强度与每公里通行时间，而不是复制旧切片总量。设新切片s的第j个对应部分长度为dₛⱼ，以km计，供体参数rⱼ和θⱼ分别以SOC百分点/km和min/km计，需求按式（3-15）累计。新长度改变时，两项总量同步缩放，速度由累计距离与时间反算。正反方向通过道路走向内积转换，不把不同道路任意定义的ab、ba直接视为相同物理方向。',anchor)
    equation(d,'3-15',r'\delta_s=\sum_j r_j d_{sj},\quad \tau_s=\sum_j\theta_j d_{sj}',anchor)
    body(d,f"按扩展道路长度计算，对应迁移和条件性迁移分别覆盖{audit['transfer_distance_fraction']['direct_transfer']*100:.2f}%与{audit['transfer_distance_fraction']['conditional_transfer']*100:.2f}%，其余{audit['transfer_distance_fraction']['similar_condition_extrapolation']*100:.2f}%采用旧库相似工况参照。三类均保存供体或回退来源，后者不表示新增道路获得了直接观测。旧坡度缺失但几何和运行覆盖相符的部分保留条件性标记，已知坡度类别明显冲突时不直接复制。历史任务上的误差结论仍限定于原验证集合。",anchor)
    figure(d,'3-4','冻结参数向扩展道路迁移的计算流程',W/'figures/transfer_flow.png',anchor)
    setp(402,'独立日期测试表明，冻结工况模型能够为原历史任务提供较稳定的净消耗估算。本文保留净变化分析与保守运行查询的区别，并将已有参数迁移至扩展路网，保存方向、长度和来源关系，不将新增区域的估算视为实测验证。由此形成历史数据验证、参数复用与运营情景分析相衔接的数据基础。')
    setp(407,'纯电动矿车的生产循环包括空载行驶、装载、重载运输和卸载。采煤电铲与坑内原煤受料点构成采煤运输链，剥离电铲与排土点构成土岩运输链；煤炭后续破碎和带式输送仅作为业务背景，不进入本章设备过程仿真。车辆完成卸载后再次申请任务，按需换电，并在班次结束前返回建车时固定的归属停车点。')
    setp(408,'扩展情景配置4台采煤电铲、6台剥离电铲、3个原煤受料点、9个排土点、5座独立换电站和2个停车点，名义车队及服务参数见表4-1。运输候选先在物料相容的卸点中按预计服务完成时刻确定目的地，再检查能量与退出条件。候选携带卸点身份，后续重检与执行使用相同目的地，避免估计与执行分别选择不同任务链。')
    setp(409,'模型聚焦车辆任务级协调。道路采用分车型、分载荷的最短预计时间路线；名义实验沿用既有的不启用道路拥堵与交叉口避碰假设，地图扩充本身不构成道路容量验证。各卸点分别设置单服务预约日历，受料和排土等待进入完成时间。矿石品位混配、开采顺序、工作面耗尽以及输送带能力不在计算边界内；等待和装卸阶段暂不另计辅助电耗。')
    setp(411,'装载时长沿用电铲基准值及±10%的三角分布，候选估计采用上界，提交后使用固定种子生成的服务样本。原煤受料和排土服务时长分别保留3.0 min和2.3 min的情景设定，换电占用工位9 min。服务能力与设施几何分别管理，各参数来源随资源版本归档；本轮不重新标定这些时长，也不将名义配置解释为企业实测能力。')
    setp(418,'历史标定路网与扩展运营路网分别管理。前者保留车辆观测及原切片身份，供第三章已有验证和参数追溯；后者由提供的全区道路、人工补路及设施接入关系构成。本次对279条输入道路检查连接和几何，处理一处同层交叉，收缩6条不足2 m的残边，并删除由收缩暴露的2条完全重合补路，保留4组几何不同的同起终点替代路径，最终形成273条道路。')
    setp(419,'历史移动观测仍按式（4-1）的距离规则组织匹配，不因扩展地图而重新筛选测试标签。新旧道路对应进一步检查走向、训练覆盖和坡度类别；25 m内且条件相符的部分作为对应迁移，至50 m或旧坡度缺失的可识别部分保留条件性标记。不同台阶或已知坡度类别冲突的道路不因距离接近直接合并。')
    setp(422,'扩展路网在显式连接图上保持一个连通分量，设施按道路身份和沿线比例接入，并在相应位置切分计算单元。约30 m的主划分与设施短尾段共同形成3852个切片；所有29个设施的任务起终点均进行可达性检查。图4-1展示道路及两类装载、卸载、换电和停车设施的相对布局，图中编号与软件设施身份一致。')
    replace_figure(ps[423],W/'figures/expanded_mine.png');settext(ps[424],'图4-1 扩展矿区道路与生产服务设施',False)
    # Restore the caption bookmark after replacing its visible text.
    ps[424].clear();font(ps[424].add_run('图'),10.5,True);bookmark(ps[424],'Figure4_1','4-1');font(ps[424].add_run(' 扩展矿区道路与生产服务设施'),10.5,True)
    setp(425,'注：道路几何及设施位置用于扩展运营情景。蓝色为输入文件标记的既有道路，灰绿色为扩充或连接道路，不表示两者均具备实测能耗。相对高程经连续约束整理，最大平均坡度取10%的建模上限，整体模拟高差约260 m；该上限不作为现场道路设计标准。')
    setp(426,'4.2.2 冻结参数复用与工况回退');ps[426].style=d.styles['Heading 3']
    setp(427,'状态查询键由新切片、行驶方向、车型和载荷组成，3852个切片对应30816行完整状态查询。旧主库5710个切片和45680行记录保持冻结，用单位里程SOC需求与通行时间支持对应迁移及工况回退。扩展库保留旧车型缩放设定，但其配置属性不因空间迁移而变为多车型实测结论。')
    setp(428,'表4-2按道路长度概括参数迁移来源。对应与条件性迁移均保存旧切片身份和方向转换，工况外推保存所属类别与回退范围。旧表每行附带的训练任务总数只描述原标定集合，不能作为新切片的直接样本量；新接口改为提供供体训练行驶距离的支持代理及坡度超范围提示。')
    settext(ps[429],'表4-2 扩展道路参数的长度来源',False);ps[429].clear();font(ps[429].add_run('表'),10.5,True);bookmark(ps[429],'Table4_2','4-2');font(ps[429].add_run(' 扩展道路参数的长度来源'),10.5,True)
    setp(431,'注：占比以约110.72 km扩展道路几何长度为分母，每个物理方向不重复扩大道路长度；不表示新增实测里程比例。参数均来自冻结旧库，区别在于其空间对应和工况支持程度。')
    setp(438,'对新切片s的一个对应部分j，先从旧记录取得单位里程SOC强度rⱼ与每公里时间θⱼ，见式（4-4）。此处旧时间已包含其原切片长度，因此先除以原长度，再用于新长度；直接复制旧记录中的总时间或总SOC变化会产生尺度错误。')
    replace_equation(ps[439],r'r_j=\frac{\delta_j^{old}}{L_j^{old}/1000},\quad\theta_j=\frac{\tau_j^{old}}{L_j^{old}/1000}',ps[440])
    replace_equation(ps[441],r'\delta_s=\sum_j r_j L_{sj}/1000,\quad\tau_s=\sum_j\theta_j L_{sj}/1000',ps[442])
    setp(443,'式（4-5）分别累计新道路上的各对应部分，Lₛⱼ以m计。合成道路的总量由长度分配决定，不简单平均不同供体速度。正反方向通过式（4-6）的走向内积判定：内积为负时交换旧方向标签，参数仍与实际行驶方向一致。')
    replace_equation(ps[444],r'c_{sj}=\frac{\mathbf{u}_s^{T}\mathbf{u}_j}{\|\mathbf{u}_s\|\|\mathbf{u}_j\|}',ps[445])
    setp(446,'没有可识别空间供体时，按车辆、载荷和坡度类别使用旧库参照，见式（4-7）与式（4-8）。权重wⱼ取供体在原训练期的经过距离，能耗强度和每公里时间分别加权，不用测试任务更新。类别无有效支持时回退到同载荷的原有上层参照，并保留低支持说明。')
    replace_equation(ps[447],r'\bar{r}_k=\frac{\sum_{j\in\mathcal{D}_k}w_j r_j}{\sum_{j\in\mathcal{D}_k}w_j}',ps[448])
    replace_equation(ps[449],r'\bar\theta_k=\frac{\sum_{j\in\mathcal{D}_k}w_j\theta_j}{\sum_{j\in\mathcal{D}_k}w_j}',ps[450])
    setp(451,'新查询库继续采用非负保守SOC需求，不将缺乏独立计量的下降路线回收收益提前用于准入。供体与新道路坡度类别明显不一致时改用工况参照，模拟坡度超出已观测幅度时保留外推标记。本轮只进行参数迁移和工程一致性检查，不重新拟合或增加预测精度实验。')
    setp(459,'每个路网与查询版本使用独立实例及缓存，模型指纹同时覆盖地图、参数、服务设定和冻结策略。来源距离随实际任务累计，能够区分历史对应部分与新增工况参照。各策略在同一扩展版本内配对比较，不能将新旧地图之间的运量变化直接归因于清空机制。')
    setp(462,'车辆状态包括身份、车型、位置、SOC、作业阶段、固定归属停车点及下一可调度时刻。电铲、原煤受料点和排土点分别保存服务日历，换电站保存独立工位及各满电名额的就绪时刻。候选估计同时读取车辆状态和已经承诺的占用，主要字段见表4-3。')
    setp(472,'装载时长记为pⱼ，当前车辆与电铲候选选定的合法卸点为dᵢⱼ。式（4-12）计算装载结束和卸载完成时刻，其中Aᴰ为该卸点的已预约可用时刻。装载准入采用1.1倍基准时长，实际服务使用三角分布样本；卸载开始取车辆到达与卸点可用时刻的较大值，排队进入完成时间。')
    replace_equation(ps[473],r'f_{ij}^{L}=s_{ij}^{L}+p_j,\quad f_{ij}^{T}=\max(f_{ij}^{L}+\tau_{j,d_{ij}}^{l},A_{d_{ij}}^{D})+p_{d_{ij}}^{D}',ps[474])
    replace_equation(ps[493],r'd_{ij}^{T}=d_{ij}^{e}+d_{j,d_{ij}}^{l},\quad S_{ij}^{D}=S_i-d_{ij}^{T}\geq S_T',ps[494])
    setp(495,'运输准入还需具备班末退出路径。式（4-17）中的P表示该车辆固定归属停车点，不是全车队共用的单一节点。车辆在两个停车点之间按确定顺序建立归属，运行中不因路线远近任意改选。卸载后直接返场需同时满足剩余电量与班次截止要求。')
    setp(510,'式（4-20）的单服务区间约束同时用于电铲、原煤受料点、排土点和独立换电工位。各卸点维护独立预约日历，车辆到达后可能等待，卸载结束后释放服务。五座换电站的工位及满电周转名额分别管理，不因位置集中而自动共享库存。共享分配后新增占用通过顺序提交进入后续复核。')
    setp(529,'固定权重沿用原配置，候选卸载等待随各受料点或排土点日历计算，不再固定为0。MCF仍使用电铲与换电槽位的候选图，卸点作为运输候选确定的任务链组成保存；多个候选对同一卸点的新增竞争在顺序预约和提交重检中落实。因此求解范围是保留候选上的批次分配，不把它解释为同时优化所有装卸与道路时序的全局模型。')
    setp(548,'图4-3展示有向匹配网络及动态提交关系。车辆按SOC、已提交可用时刻和身份排序，逐车读取更新后的资源日历。运输复核通过后预约电铲和选定卸点，补能动作预约独立站工位与名额，再处理后车。新承诺可改变后续可行性，必要时按确定规则修复。')
    # Update the original small configuration table in place.
    config_rows=[['项目','参数设置','含义'],['班次与车辆','1260 min；60辆100 t、40辆60 t','名义车队配置'],['装载与卸载','4台采煤铲、6台剥离铲；3个受料点、9个排土点','各点单服务预约'],['换电与停车','5座独立站、每站5个名额；2个固定归属停车点','工位9 min，名额开始后60 min就绪'],['服务时长','装载沿用原配置；受料3 min、排土2.3 min','名义服务参数，非实测能力'],['参数与交通','旧库迁移；名义实验不启用拥堵','不声称道路容量已验证']]
    replace_table_in_place(d,ts[3],config_rows)
    source_rows=[['来源','道路长度/km','占比/%','说明']]
    for key,label in [('direct_transfer','对应迁移'),('conditional_transfer','条件性迁移'),('similar_condition_extrapolation','相似工况外推')]:source_rows.append([label,f"{audit['transfer_distance_m'][key]/1000:.2f}",f"{audit['transfer_distance_fraction'][key]*100:.2f}",'复用冻结旧参数'])
    replace_table_in_place(d,ts[4],source_rows)
    # Move old-map mechanism and disturbance evidence to a separately labeled appendix.
    first=ps[657]._p;last=ps[710]._p;archive=[];cur=first
    while cur is not last:
        nxt=cur.getnext();archive.append(deepcopy(cur));cur.getparent().remove(cur);cur=nxt
    amap={f'Table5-{n}':f'ArchiveTableA-{n-3}' for n in range(4,10)}
    amap.update({'Figure5-2':'ArchiveFigureA-1','Figure5-3':'ArchiveFigureA-2'})
    for root in archive:
        rename_xml(root,amap)
        archive_figure=next((x.get(qn('w:name')) for x in root.iter(qn('w:bookmarkStart')) if 'ArchiveFigureA_' in x.get(qn('w:name'),'')),None)
        for t in root.iter(qn('w:t')):
            if t.text:
                for n in range(4,10):t.text=t.text.replace(f'表5-{n}',f'表A-{n-3}')
                t.text=t.text.replace('图5-2','图A-1').replace('图5-3','图A-2')
                if t.text in [f'5-{n}' for n in range(4,10)]:t.text='A-'+str(int(t.text.split('-')[1])-3)
                if archive_figure and t.text in ['5-2','5-3']:t.text=archive_figure.replace('ArchiveFigureA_','A-')
                if re.match(r'^5\.5',t.text):t.text=re.sub(r'^5\.5','A.1',t.text)
                elif re.match(r'^5\.6',t.text):t.text=re.sub(r'^5\.6','A.2',t.text)
    # Compact current-map results take the place of repeated old-map results.
    anchor=ps[710]._p
    heading(d,'5.5 扩展矿区正常工况与策略比较',2,anchor)
    heading(d,'5.5.1 运输完成量与物料构成',3,anchor)
    body(d,f"名义配置下，Basic、固定0.050 min MCF和SS-AMBC的平均总运输量分别为{mean('basic','total_tons'):.0f}、{mean('fixed_0p050','total_tons'):.0f}和{mean('ss_ambc','total_tons'):.0f} t。学习型减短固定的配对差为{paired['total_tons']['mean']:.0f} t，95%区间为{ci_text(paired['total_tons'])}。表5-4同时报告原煤卸载量、剥离量和执行检查，使总运输量能够与实际任务构成对应。原煤仅计入完成受料卸载的吨位，不解释为输送系统最终交付量。",anchor)
    normal=[['策略','总运输量/t','原煤卸载/t','剥离量/t','回放通过']]
    for p,label in [('basic','Basic'),('fixed_0p050','固定0.050'),('ss_ambc','SS-AMBC')]:normal.append([label,*[f'{mean(p,k):.0f}' for k in ['total_tons','coal_tons','spoil_tons']],f"{base[p]['audit_passed_count']}/20"])
    table(d,'5-4','扩展矿区名义配置的运输完成量与审计',normal,anchor)
    body(d,'各策略的任务选择遵循相同道路与服务约束，但当前代理目标不强制执行给定采剥比例。路线较短或排队较少的任务可能获得更多分配，因而总运输量相近并不表示两类业务完成量完全相同。对于同时具有原煤和剥离要求的生产安排，后续评价分别设置目标，再筛选费用合格方案。',anchor)
    heading(d,'5.5.2 请求清空与等待构成',3,anchor)
    verb='减少' if paired['batch_count']['mean']<0 else '增加'
    body(d,f"学习型相对短固定平均{verb}{abs(paired['batch_count']['mean']):.1f}次清空，配对区间为{ci_text(paired['batch_count'],1)}次；两者平均清空次数分别为{mean('ss_ambc','batch_count'):.1f}与{mean('fixed_0p050','batch_count'):.1f}次。图5-2将运输完成量、物料构成与清空次数分别展示，避免将优化器调用减少直接解释为等比例生产收益或机器耗时降低。",anchor)
    metrics=[['指标','Basic','固定0.050','SS-AMBC']]
    for k,label in [('load_queue_min','装载等待/truck-min'),('dump_queue_min','卸载等待/truck-min'),('swap_queue_min','换电等待/truck-min'),('dispatch_hold_min','调度滞留/truck-min'),('swap_count','换电次数'),('batch_count','清空次数')]:metrics.append([label,*[('—' if p=='basic' and k=='batch_count' else f'{mean(p,k):.1f}') for p in ['basic','fixed_0p050','ss_ambc']]])
    table(d,'5-5','清空行为与分项等待',metrics,anchor)
    figure(d,'5-2','扩展矿区正常配置的运输构成与清空行为',W/'figures/normal_results.png',anchor)
    body(d,f"学习型减短固定的换电等待差为{paired['swap_queue_min']['mean']:.1f} truck-min，调度滞留差为{paired['dispatch_hold_min']['mean']:.1f} truck-min。两项指标分别描述设施排队与请求聚合代价，应结合装载、卸载等待和分物料完成量判断其作用。冻结评分在扩展布局中的表现属于迁移结果，不代表针对新矿场重新训练后的最优配置。",anchor)
    heading(d,'5.6 资源瓶颈与任务链执行分析',2,anchor)
    heading(d,'5.6.1 装卸服务与生产空间布局',3,anchor)
    body(d,'扩展布局使采煤与剥离具有不同的空间起终点：采煤车辆驶向坑内原煤受料点，剥离车辆驶向相容排土点；两者与坑口集中换电区域之间的空载接近距离也不同。服务能力既影响当前卸载完成时刻，也影响下一循环及补能退出机会。模型为每个卸点保留独立日历，从而使空间扩充与多点受料真实进入任务链，而不是只替换地图显示。',anchor)
    heading(d,'5.6.2 补能周转与固定归属返场',3,anchor)
    body(d,'换电站数量和每站周转名额沿用原有单因素配置清单。五站分别维护库存，减少站点或名额时，不以其他站未声明的电池自动补足。两处停车点固定车辆归属，返场候选、运输退出检查和独立回放均使用相同目的地。对未能满足资源、SOC或班末退出条件的运行，保留失效类型，不将其不完整运量作为可执行低费用方案。',anchor)
    heading(d,'5.6.3 运行结果与原场景证据的关系',3,anchor)
    body(d,'本章主结果对应扩展路网及冻结参数迁移版本。原路网上的清空消融、外部方法适配和设备扰动资料保留于附录A，用于追溯既有机制验证，不与本章新场景均值合并。地图、卸载流程和停车归属发生变化后，原场景的绝对运量及清空减少比例不能直接作为扩展模型结论。',anchor)
    setp(560,'本章沿用学习增强安全防护自适应微批清空方法，将请求释放时机与共享MCF分配分离。方法结构和评分权重保持冻结，本轮不新增训练或调参试验。扩展矿区中重跑原有资源及输入敏感性清单，分别评价两类运输完成量、请求聚合、设施等待和条件性费用；原场景机制验证另在附录A保存。')
    setp(604,'冻结策略的原场景开发采用交叉熵式参数搜索。初始20组配置经精英筛选及两轮高斯采样形成48组候选，边界、整数和重复检查均在当时的开发协议内完成。本节保留其参数来源，不在扩展地图上重复搜索，也不将原选择集表现作为新场景最优性的证明。')
    setp(609,'原开发阶段在合格候选中兼顾平均运输量与累计决策耗时，选择完成后同时冻结窗口、评分系数和防护开关。原选择集的CLEAR比例约59.75%，仅用于说明该旧配置的行为筛选结果。本轮直接使用冻结参数，在20271441—20271460的20个测试种子上评价扩展场景，不根据本轮结果重新选参。')
    setp(634,'扩展场景比较Basic、固定0.050 min MCF和学习型SS-AMBC。Basic保留固定电铲区域及指定换电站，同时使用公共任务链检查；两种MCF策略共享候选规则、分配费用和执行约束，仅请求清空方式不同。相对Basic的差异包含集中匹配与清空组织的共同作用，不能全部归于学习评分。')
    setp(635,'本轮所有正式运行使用同一扩展矿场和参数迁移规则，按原清单改变资源或输入版本。原场景的零等待、解析清空和外部适配方法资料保留于附录A，不在新布局中增加相应训练或比较试验。原参数、原结果与本轮复算均分版本归档。')
    setp(636,'运行指标分别记录原煤卸载、剥离及总运输量，并保留装载、卸载、换电等待和请求滞留。独立回放以新设施身份检查物料相容性和固定停车归属，不能只凭总吨位或优化器返回成功判断方案满足生产条件。')
    setp(640,'注：本轮资源660次、输入版本80次、预计偏差80次互不重复，共820次；接口及短班次工程核验不计入研究样本。')
    setp(641,'本轮全部正式场景使用20271441—20271460的20个配对测试种子。原场景开发、消融、扰动和容量探索的独立种子范围随附录资料保留。不同地图和实验集合的均值不合并，固定策略和模型指纹用于确定复算边界。')
    setp(656,'不同场景版本不合并统计样本。扩展版本使用20个配对测试种子，旧场景开发、消融和扰动资料仅用于历史机制追溯。策略权重、固定窗口、名义车队和服务参数的来源随归档保留，不利用本轮测试结果重新挑选策略参数。')
    setp(710,'5.7 资源配置与条件性费用评价');ps[710].style=d.styles['Heading 2']
    setp(712,'本节统一使用扩展矿区版本B2。道路、设施与服务配置冻结后，在同一参数迁移规则下构建主查询、任务类型均值查询和分工况统计查询，三者均复用原有模型，不重新拟合。学习评分及固定0.050 min窗口沿用原冻结值，结果反映给定策略在扩展矿区中的运营表现。')
    setp(715,'全部820次运行保存地图、查询、策略与内核指纹，并逐次归档压缩事件回放。费用排名先要求20次运行均通过审计，再要求所填写的总运输量或分物料目标均达成。未通过检查的运行保留在结果表中，用于说明配置边界，但不进入推荐。资源配置及主要完成量见表5-6。')
    setp(719,f"正常配置的结果已在5.5节按原煤和剥离分别报告。资源分析进一步考察车队、装载和补能供给的单因素变化，共660次运行，其中{costs['formal_resource_audit_passed']}次通过完整回放。其余160次为原有输入版本及预计需求偏差设置，其中{costs['extra_audit_passed']}次通过。通过数量与完成量共同报告，不能只筛选较高运量运行后重新计算策略均值。")
    fleet=[op['summaries']['base' if n==100 else f'truck_count_{n}']['ss_ambc']['metrics']['total_tons']['mean'] for n in [40,60,80,100,120]]
    setp(720,'学习型在40、60、80、100和120辆配置下的平均总运输量依次为'+ '、'.join(f'{v:.0f}' for v in fleet)+' t。图5-3给出三种策略的规模响应及配对种子对应的均值区间。增加车辆是否形成有效运力，需要结合装卸和换电能力判断，不能按历史10辆观测车的平均周转数线性推算全车队，也不能仅依据道路覆盖扩大认定其通行容量已获验证。')
    replace_figure(ps[721],W/'figures/fleet_capacity.png')
    setp(723,'装载设备减少或换电供给收紧时，原有循环的服务承诺与退出机会随之改变。各组保留两类电铲的近似比例，卸点和停车布局不变，因此组内变化主要反映给定空间条件下的资源匹配。表5-6同时列出审计通过次数，使运量变化与运行条件对应；未给出现场测绘车道能力时，不将车队规模曲线解释为矿区交通容量曲线。')
    crows={x['policy']:x for x in costs['resource_scenarios'] if x['scenario_id']=='base'}
    setp(726,'在归一化能源单价1、车辆占用费10/车·h和换电服务费20/次的范围内，Basic、短固定和学习型的平均已计单位运输费用分别为'+ '、'.join(f"{crows[p]['accounted_cost_per_t']['mean']:.3f}" for p in ['basic','fixed_0p050','ss_ambc'])+'。该分母是两类物料合计运输吨位，不能作为单位商品煤成本。费用与两类任务完成量分别分析，未计维护、折旧及设施投入时，不宣称已经获得企业完整成本或实际利润。')
    setp(727,'表5-7保留原有四档总运输目标，并补充两个同时约束原煤卸载与剥离完成量的后处理算例。两类物料目标仅用于对同一批运行结果进行验收和计费，不增加仿真次数，也不表示企业已经给定相同采剥计划。没有合格候选时报告无可推荐方案，不用较低需求方案替代原目标。')
    setp(730,'推荐限定于本次11组配置、三种冻结策略和明示费用范围。车辆占用费按0.5、1和2倍变化时，直接复用相同运行记录重新计费，不重新仿真。参数变化后的候选排序及未达成目标记录随结果归档，供不同资源和计费条件下的方案比较使用。')
    setp(731,'当两方案在相同计费边界下完成不同运输量时，式（5-13）给出新增运输服务的盈亏平衡单价。该关系只是一致任务构成下的条件性判断；原煤和土岩对应不同合同或收益时，应分别计费，不能以一个合计吨位差替代产品收入。')
    setp(735,'任务类型均值与分工况统计输入沿用旧模型系数，并通过相同空间对应规则生成扩展查询。两组各与短固定和学习型策略配对运行，共80次。规划与仿真执行查询同时改变，因此其结果反映输入版本变化下的运营响应，不用于重新证明预测精度优劣。')
    setp(736,'预计需求偏差设置继续固定执行查询，仅将规划需求乘以0.9或1.1，共80次。三种来源表与偏差设置的完成量、物料构成及审计情况见表5-8。倍率为受控输入条件，不解释为现场BMS误差分布；不通过执行验收的方案不进入费用推荐。')
    setp(739,'本节以相同清单复算扩展布局中的资源和输入响应，形成历史参数、空间任务链、运行结果与费用之间的可追溯联系。研究保留策略评分和既有参数，新增的是运营空间及明确的装卸、返场关系，而不是一组重新训练后未经独立验证的能耗结果。')
    setp(741,f"本章在扩展矿区中完成原有820次运营清单，使用冻结微批策略和旧参数迁移查询。名义学习型平均总运输量为{mean('ss_ambc','total_tons'):.0f} t，原煤卸载与剥离分别记录；清空行为相对短固定的变化通过配对差和等待构成评价。各类资源配置、输入版本及偏差结果均附独立回放，不将未通过运行纳入费用推荐。")
    # Replace current-version resource, recommendation and input tables; keep stable final IDs.
    rr=[['配置：车/铲/站/包','Basic/t','短固定/t','学习型/t','回放通过：三策略']]
    for name,p in op['configuration_grid'].items():
        s=op['summaries'][name];rr.append(['/'.join(str(p[k]) for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']),*[f"{s[q]['metrics']['total_tons']['mean']:.0f}" for q in ['basic','fixed_0p050','ss_ambc']],';'.join(str(s[q]['audit_passed_count'])+'/20' for q in ['basic','fixed_0p050','ss_ambc'])])
    replace_table_in_place(d,ts[17],rr)
    recs=[r for r in costs['recommendations'] if r['vehicle_fee_multiplier']==1];rr=[['目标条件/t','合格候选','平均总运输/t','平均已计费用']]
    for r in recs:
        goal=r['goal'];label='总运输'+str(goal['total_tons']) if 'total_tons' in goal else f"原煤{goal['coal_tons']}；剥离{goal['spoil_tons']}";s=r['selected']
        rr.append([label,('无合格候选' if s is None else s['scenario_id']+' '+s['policy']),('—' if s is None else f"{s['mean_total_tons']:.0f}"),('—' if s is None else f"{s['mean_accounted_cost']:.1f}")])
    replace_table_in_place(d,ts[18],rr)
    rr=[['输入或规划倍率','短固定总运输/t','学习型总运输/t','回放通过：短固定/学习型']]
    for name,label in [('energy_input_legacy_type_mean','任务类型均值'),('energy_input_condition_pooled','分工况统计'),('planned_energy_factor_0.9','规划0.9／执行1.0'),('planned_energy_factor_1.1','规划1.1／执行1.0')]:
        s=op['summaries'][name];rr.append([label,*[f"{s[p]['metrics']['total_tons']['mean']:.0f}" for p in ['fixed_0p050','ss_ambc']],';'.join(str(s[p]['audit_passed_count'])+'/20' for p in ['fixed_0p050','ss_ambc'])])
    replace_table_in_place(d,ts[19],rr)
    # Current chapter 5 references become contiguous after archiving old-only tables.
    rename_xml(d.element.body,{'Table5-10':'Table5-6','Table5-11':'Table5-7','Table5-12':'Table5-8','Figure5-4':'Figure5-3'})
    for p in d.paragraphs:
        for r in p.runs:
            if r.text=='5-10':r.text='5-6'
            elif r.text=='5-11':r.text='5-7'
            elif r.text=='5-12':r.text='5-8'
            elif r.text=='5-4' and p._p is ps[722]._p:r.text='5-3'
    for f in d.element.xpath('.//w:fldSimple'):
        instr=f.get(qn('w:instr'),'')
        for old,new in [('Table5_10','Table5_6'),('Table5_11','Table5_7'),('Table5_12','Table5_8'),('Figure5_4','Figure5_3')]:
            instr=instr.replace(old,new)
        f.set(qn('w:instr'),instr)
        for key,value in [('Table5_6','5-6'),('Table5_7','5-7'),('Table5_8','5-8'),('Figure5_3','5-3')]:
            if ('REF '+key+' ') in instr:
                for t in f.iter(qn('w:t')):t.text=value
    for index,old,new in [(716,'B1资源配置的配对产量与执行检查','扩展矿区资源配置与执行检查'),(722,'B1车队规模与班次产量','扩展矿区车队规模与班次总运输量')]:
        for r in ps[index].runs:r.text=r.text.replace(old,new)
    # Make scope, frozen development and current test list agree.
    replace_table_in_place(d,ts[10],[['实验组','样本与规模','用途'],['既有开发资料','原场景训练及选择，当前不重新训练','说明冻结评分来源'],['扩展资源配置','11配置×3策略×20种子＝660','运力、服务和费用'],['既有输入版本','2输入×2策略×20种子＝80','输入敏感性'],['既有规划偏差','2倍率×2策略×20种子＝80','预计与执行需求分离'],['工程核验','15项契约检查及短班次运行','不计入研究实验样本']])
    setp(757,'切片查询以道路身份、行驶方向、车辆配置和载荷为条件，显示长度、模拟坡度、预计时间、SOC需求及迁移来源。当前主库包含3852个切片与30816行状态查询，旧5710切片库作为供体和历史验证资料保留。来源查询能够追溯供体切片、方向转换及长度分配；训练任务总数不作为新切片实测次数。')
    setp(758,'图6-2展示扩展版本的运行概览。界面分别呈现历史任务精度与当前路网规模，历史日期划分不随地图迁移改写。使用者能够在任务估算前检查模型版本和来源范围，切片状态按分页检索。')
    setp(761,'空间查询与计算使用同一切片身份和设施接入点。道路以局部米制坐标展示，全部相对高程属于模拟设定；五座换电站虽然集中布置，计算中仍分别维护库存。图6-3给出实际新地图查询页面，点击道路可查看对应的SOC需求、坡度与来源标签。')
    setp(766,'在100 t级重载配置下，采煤电铲FAC_001至坑内受料点FAC_020的示例路线约2.14 km，预计行驶时间6.13 min，SOC需求3.143个百分点，按850 kWh配置换算约26.72 kWh。该查询复用旧参数并按新长度累计，不含装卸和排队，也不属于新增路线的实测精度验证。图6-4展示实际输出。')
    setp(771,'场景输入包括车辆、电铲、独立换电站、每站备用名额、班次时长及作业目标。目标可以是总运输量，也可以同时约束原煤卸载和剥离任务；填写的各项目标均需达成。软件支持三种冻结策略及多组资源配置比较，分别显示两类物料完成量、设施等待、补能和请求滞留。当前目标用于验收与推荐，不在在线MCF中强制实现指定采剥比例。')
    setp(780,'应用验证依次执行概览、切片检索、坑内受料路线估算、资源设置、策略运行和报告导出。以20辆车、360 min及种子20271441运行三种策略，Basic、短固定和学习型的总运输量分别为13200、13900和13620 t，三组均通过回放。该算例用于检查业务流程，不与1260 min正式均值合并。')
    setp(781,'在总运输目标5000 t及示例计费条件下，界面能够筛选通过检查的候选并比较已计费用。该短班次中不同策略的物料构成并不相同，因此软件同时提供两类物料目标；另以不可达原煤目标检查推荐门槛，确认总运输达标不会掩盖物料目标未达成。打包程序完成真实OR-Tools最小费用流调用、路线估算、回放归档及三种格式导出。')
    replace_table_in_place(d,ts[20],[['测试对象','检查内容','结果'],['地图与设施','273道路、3852切片、29设施及接入','通过'],['参数迁移','长度守恒、反向、来源与版本','通过'],['运营任务链','物料目的地、独立库存、固定归属返场','通过'],['接口与导出','异步运行、分物料目标、CSV/JSON/HTML','通过'],['独立回放','错误SOC、重叠、错误目的地与错误返场','能够检出']])
    for index,name in [(759,'software_overview.jpg'),(762,'software_map.jpg'),(767,'software_route.jpg'),(776,'software_results.jpg')]:replace_figure(ps[index],W/'figures'/name)
    setp(796,f"（4）研究冻结自适应微批策略在扩展矿区中的运营表现。SS-AMBC保留等待与清空评分，将联合分配和确定性检查分别组织。本轮不重新训练策略，在11组资源配置及既有输入、偏差设置中重跑820次配对清单。名义学习型总运输量为{mean('ss_ambc','total_tons'):.0f} t，相对短固定清空次数减少{reduction:.2f}%；物料完成量和设施等待分别报告。费用评价在全部回放与填写目标达成后比较已计费用，不把总运输量等同于煤炭产量。")
    setp(795,'（3）建立采煤和剥离相区分的运输事件模型。采煤电铲连接坑内受料点，剥离电铲连接相容排土点，各卸点、独立换电站及车辆归属停车点进入任务链。扩展路网273条道路和3852个计算切片通过旧参数映射获得时间与SOC查询，保留条件性迁移和工况外推来源。候选目的地、资源预约、执行更新与独立回放保持一致，研究边界止于车辆卸载，不模拟下游破碎与输送设备。')
    setp(800,'运营能力由车辆规模、装卸服务和补能供给共同决定。扩展情景中的冻结微批策略改变请求协调与等待结构，其作用需结合原煤卸载和剥离完成量判断。费用评价先接受回放及作业目标检查，再比较明示计费范围内的方案。不同目标和费用参数对应不同候选，不能据此声称企业实际降本比例或整个矿山的经济最优。')
    setp(804,'其次，在取得实际道路通行和设备记录后，扩展道路拥堵、交叉口会车、辅助用电以及充电设备能力模型。当前卸载预约描述矿卡受料服务，后续可加入破碎、缓冲及输送能力，以分析半连续系统回堵；独立换电站仍采用固定周转时钟，可进一步引入充电机与电网约束。车辆维护和可靠性应由维修、停机记录支持，不依据短期能耗推断长期寿命。')
    # Append the old-only evidence without losing original media relationships.
    heading(d,'附录A 原场景机制验证与扰动资料',1)
    body(d,'本附录保留扩展前归档场景的正常确认、方法适配、冻结消融和设备扰动资料，用于追溯策略开发及机制检验。道路、设施和输入版本与正文扩展场景不同，以下绝对数值及变化比例不并入正文新场景统计，也不作为扩展路网已完成同类扰动验证的证据。')
    for root in archive_context:d.element.body.insert(len(d.element.body)-1,root)
    for root in archive:d.element.body.insert(len(d.element.body)-1,root)
    refresh_ref_caches(d.element.body)
    # Ensure the main TOC range also covers the appendix.
    for e in list(d.element.xpath('.//w:bookmarkEnd')):
        if e.get(qn('w:id'))=='9999':e.getparent().remove(e);d.paragraphs[-1]._p.append(e)
    # Rebuild a native TOC cache from final headings, with stable heading bookmarks.
    toc_start=ps[19]._p;toc_end=ps[144]._p;cur=toc_start
    while cur is not toc_end:
        nxt=cur.getnext();cur.getparent().remove(cur);cur=nxt
    headings=[];started=False
    for p in d.paragraphs:
        if p is ps[144] or p._p is ps[144]._p:started=True
        if started and p.style.name.startswith('Heading'):
            try:lev=int(p.style.name.split()[-1])
            except ValueError:continue
            headings.append((p,lev))
    for i,(p,lev) in enumerate(headings):
        name='MigrationHeading'+str(i);s=OxmlElement('w:bookmarkStart');s.set(qn('w:id'),str(60000+i));s.set(qn('w:name'),name);p._p.insert(1,s);e=OxmlElement('w:bookmarkEnd');e.set(qn('w:id'),str(60000+i));p._p.append(e)
        q=d.add_paragraph(style=f'toc {lev}' if f'toc {lev}' in d.styles else 'Normal');q.paragraph_format.keep_with_next=False;q.paragraph_format.line_spacing=Pt(15);q.paragraph_format.space_after=Pt(2)
        if i==0:
            for tag,txt in [('begin',None),(None,'TOC \\b MainThesis \\o "1-3" \\h \\z'),('separate',None)]:
                r=OxmlElement('w:r')
                if tag:x=OxmlElement('w:fldChar');x.set(qn('w:fldCharType'),tag)
                else:x=OxmlElement('w:instrText');x.text=txt
                r.append(x);q._p.append(r)
        font(q.add_run(p.text),10.5);q.add_run('\t');field(q,'PAGEREF '+name+' \\h','1');toc_end.addprevious(q._p)
        if i==len(headings)-1:r=OxmlElement('w:r');e=OxmlElement('w:fldChar');e.set(qn('w:fldCharType'),'end');r.append(e);q._p.append(r)
    d.core_properties.title=TITLE;d.core_properties.subject='扩展矿区、冻结参数迁移与运营评价'
    update=d.settings.element.find(qn('w:updateFields'))
    if update is None:update=OxmlElement('w:updateFields');d.settings.element.append(update)
    update.set(qn('w:val'),'true')
    OUT.parent.mkdir(exist_ok=True);d.save(OUT)
    audit_doc={'source':str(SOURCE),'source_sha256':digest(SOURCE),'output':str(OUT),'output_sha256':digest(OUT),'changes':changes,'old_map_evidence_moved_to_appendix':True,'native_math_count':len(d.element.xpath('.//m:oMath')),'picture_count':len(d.inline_shapes),'table_count':len(d.tables),'current_map_version':mine['metadata']['version'],'formal_run_count':820,'toc_headings':[p.text for p,lev in headings]}
    (W/'results/thesis_revision_audit.json').write_text(json.dumps(audit_doc,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'thesis':str(OUT),'changed_paragraphs':len(changes),'native_math':audit_doc['native_math_count']},ensure_ascii=False))

def replace_table_in_place(d,old,rows):
    t=table(d,None,'',rows);old._tbl.addprevious(t._tbl);old._tbl.getparent().remove(old._tbl)

def make_report():
    a=read(W/'results/map_transfer_audit.json');op=read(W/'results/operating_experiments.json');cost=read(W/'results/cost_analysis.json')
    d=Document(SOURCE)
    for x in list(d.element.body):
        if x.tag!=qn('w:sectPr'):d.element.body.remove(x)
    for s in d.sections:
        for h in [s.header,s.footer,s.first_page_header,s.first_page_footer,s.even_page_header,s.even_page_footer]:
            for p in h.paragraphs:p.clear()
        s.top_margin=Cm(2.5);s.bottom_margin=Cm(2.5)
    p=d.add_paragraph(style='Title');font(p.add_run('扩展矿区建模与旧参数迁移实施说明'),20,True)
    body(d,'本说明面向后续论文复核和软件开发，介绍扩展矿区模型、冻结参数迁移、生产流程适配、原有实验复算及接口变化。原道路资源、能耗与时间模型、论文底稿和旧运行结果均保留，新版本不重新拟合能耗模型，也不增加标定或消融试验。')
    heading(d,'1 实施结果与版本关系',2)
    table(d,None,'',[['项目','结果'],['道路与切片',f"273条道路，{a['segment_count']}个切片，约{a['length_m']/1000:.2f} km"],['设施','4采煤铲、6剥离铲、3受料点、9排土点、5独立换电站、2停车点'],['参数库','旧5710切片、45680状态行为供体；新30816状态行'],['研究实验','原清单820次，未增加能耗训练或预测精度试验'],['独立审计',f"{cost['total_audit_passed']}/820通过，未通过运行不进入推荐"],['交付方式','独立模型、源码、Windows程序、结果及修订论文']])
    body(d,'历史验证与扩展运营分别承担证据任务。原历史任务上的误差仍对应原日期和车辆划分；扩展道路的时间和能耗属于旧参数在新空间中的迁移或外推，不附加未经验证的新区域精度。原地图机制结果在修订论文附录A保留，正文运营结论使用本轮新版本。')
    heading(d,'2 道路清理与设施接入',2)
    body(d,'原输入包含245个节点和279条道路，检查确认无向连通分量为1。处理MR001@106与S00080@109的同层交叉；短边收缩后识别两组完全重合补路并去重，保留四组形状不同的同起终点替代路径。几何整理保留删除、分割与供体身份记录，不以邻近为由跨台阶补连。')
    table(d,None,'',[['操作','对象或结果'],['交叉接入','MR001@106与S00080@109，原模拟高差约0.17 m'],['极短边收缩','6条不足2 m边，包括交叉切分产生的残边'],['重合边去重','S00081@110；USR_CONNECT_002，保留等价几何及来源'],['不同替代路径','4组同起终点道路，几何不同而保留'],['设施挂接','道路身份＋沿线比例，切片在接入位置显式切分']])
    figure(d,'R-1','扩展道路与生产服务设施',W/'figures/expanded_mine.png')
    body(d,f"所有相对高程仍为模拟设定。整理以共享节点和纵坡约束维持连续性，将路段平均坡度上限设为10%；高程调整均方根为{a['elevation_adjustment_rms_m']:.2f} m，最终范围约0—260 m。这里的10%是情景约束，不表示已经核实现场设计标准。设施高程随道路剖面同步更新，坡度不逐片独立随机扰动。")
    heading(d,'3 能耗与时间复用方法',2)
    body(d,'先对新道路按不超过5 m的积分部分组织对应，检查与历史训练覆盖道路的距离和走向，再判断坡度类别。位置与工况相符的部分复用旧方向参数；旧坡度缺失或几何有所偏移时保留条件性说明。新增区域取旧库相似工况参照，训练距离为权重；没有类别支持时采用同载荷上层参照。全过程不读取测试任务更新参数。')
    table(d,None,'',[['来源','长度/km','占道路长度/%'],*[[label,f"{a['transfer_distance_m'][key]/1000:.2f}",f"{a['transfer_distance_fraction'][key]*100:.2f}"] for key,label in [('direct_transfer','对应迁移'),('conditional_transfer','条件性迁移'),('similar_condition_extrapolation','相似工况外推')]]])
    body(d,'三类来源都复用旧参数；只有前两类具有空间供体对应，第三类不应被称为新道路实测。保存的新切片映射表包含供体、方向转换、对应长度、偏移及坡度说明。供体训练距离仅为支持代理，不解释为新增切片上的独立样本量。')
    figure(d,'R-2','冻结参数迁移与运行接口',W/'figures/transfer_flow.png')
    body(d,'迁移先将旧总量转换为每公里SOC强度和分钟数，再对新长度累计。路线速度由总距离与总时间反算，不能平均多个速度，也不能直接复制一个30 m切片的总耗电到不同长度。新适配器使用独立实例和完整新表，不依赖旧查询器优先读取旧总量的行为。')
    heading(d,'4 生产流程与资源服务',2)
    body(d,'采煤链为采煤电铲到坑内原煤受料点，剥离链为剥离电铲到排土点。目的地必须与物料相容，候选中保存选定卸点，提交前重检及执行使用同一目的地。每个卸点有独立单服务日历，装卸和换电均记录预约。破碎、缓冲及输送带不在模型中，原煤指标按完成卸载计，不作为下游外运产量。')
    table(d,None,'',[['参数','当前设定','来源'],['装载基准及变化','沿用原电铲配置；三角分布±10%','旧情景假设'],['原煤／排土服务','3.0／2.3 min，每点1服务位','旧物料服务时长，新增有限预约'],['换电工位','各站独立，9 min','旧场景配置'],['周转名额','每站独立，开始换电后60 min重新就绪','旧场景配置'],['停车归属','两停车点确定顺序分配，运行中固定','本轮明确的场景规则'],['道路交通','双向情景；名义实验不启用拥堵','尚非现场容量验证']])
    body(d,'地图设施导出的统一5 min为编辑器默认值，没有作为实际设备能力直接使用。五座换电站虽然集中布置，仍独立维护电池名额。车辆建车时保存固定归属停车点，候选退出、执行返场和独立回放读取同一归属。')
    heading(d,'5 既有实验复算与费用边界',2)
    body(d,'本轮仅重跑原11组资源配置、3策略、20种子共660次，以及原有两类输入版本和±10%规划偏差共160次。策略权重和窗口冻结，没有新增训练、消融或预测精度实验。短班次和接口运行属于工程核验，不并入这820次研究样本。')
    summary=op['summaries']['base'];rows=[['策略','总运输量/t','原煤卸载/t','剥离量/t','回放通过']]
    for p,label in [('basic','Basic'),('fixed_0p050','固定0.050'),('ss_ambc','SS-AMBC')]:rows.append([label,*[f"{summary[p]['metrics'][k]['mean']:.0f}" for k in ['total_tons','coal_tons','spoil_tons']],f"{summary[p]['audit_passed_count']}/20"])
    table(d,None,'',rows)
    body(d,'总运输量是两类物料合计，不能替代煤炭生产量。当前在线代理费用不强制采剥配比，资源推荐必须分别检查所填写的业务目标。费用示例使用能源单价1、车辆占用费10/车·h和换电费20/次，其他项目未计入；没有实测电表和合同账目，不输出企业实际降本比例。')
    heading(d,'6 软件接口与使用',2)
    body(d,'软件保留原导入检查、切片查询、路线估算、异步运行和导出接口，新增矿场元数据及逐切片来源查询。当前设施采用FAC_001等身份，旧COAL_DUMP或PARK请求不静默映射。/api/run可填写总运输、原煤卸载和剥离目标，任一填写目标未达成或回放未通过时不参与费用推荐。')
    table(d,None,'',[['接口','状态','说明'],['GET /api/mine','已实现','道路、设施及矿场版本'],['GET /api/mapping','已实现','新切片供体与长度来源'],['GET /api/slices','已适配','3852切片及分状态参数'],['POST /api/estimate','已适配','当前设施路径与旧工况参照'],['POST /api/run','已适配','冻结策略、多目标验收、回放归档'],['通用地图编辑／重新标定发布','未实现','通过独立构建脚本生成新版本']])
    body(d,'开发者应依次使用矿场包、参数查询、场景配置、策略运行和结果验收，不能在费用模块重新估计产量。修改道路后重建相关切片及路线缓存；仅改费用时利用已有结果重新计费。/api/import只做结构检查，不自动更换冻结模型。详细字段、单位与示例见接口增补说明。')
    heading(d,'7 工程验收与复现',2)
    body(d,'契约检查覆盖原文件哈希、连通性、设施可达性、单位与长度守恒、正反坡度、参数来源、固定返场及确定性。对错误SOC、重叠预约、错误目的地和错误返场的注入均被回放拒绝。源程序和Windows打包程序分别完成15项接口与导出检查，实际使用OR-Tools后端。机器耗时单独记录，不属于确定性生产指标。')
    body(d,'正式运行逐次保存结果JSON和压缩回放，文件名由场景、策略、种子、参数及模型指纹共同确定。中途退出后可续跑，只有相同指纹且回放文件哈希一致的记录才复用。清理过程的冻结前诊断资料另存，不进入最终820次清单。')
    table(d,None,'',[['交付内容','用途'],['修订论文','正文使用扩展场景，原场景机制资料保留附录A'],['model目录','矿场、GeoJSON、主库及旧输入版本迁移表'],['results目录','820次结果、汇总、审计及费用'],['results/replays目录','逐次独立回放记录'],['源码及Windows程序','隔离内核、复现入口与本地软件']])
    for p in d.paragraphs:
        if p.style.name=='正文1' and not p._p.xpath('.//w:drawing'):
            p.paragraph_format.line_spacing=Pt(18)
            for r in p.runs:font(r,11)
    d.core_properties.title='扩展矿区建模与旧参数迁移实施说明';d.save(REPORT)
    print(json.dumps({'report':str(REPORT)},ensure_ascii=False))

if __name__=='__main__':make_thesis();make_report()

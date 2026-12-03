from pathlib import Path
from copy import deepcopy
from io import BytesIO
import json,re,hashlib
from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

W=Path(__file__).resolve().parent
M=json.loads((W/'document_material.json').read_text(encoding='utf8'))
SRC={k:Document(M[k]['path']) for k in ['old2','old5','old6']}
OP=json.loads((W/'results/operating_experiments.json').read_text(encoding='utf8'))
COST=json.loads((W/'results/cost_analysis.json').read_text(encoding='utf8'))
TITLE='数据驱动的矿用电动载运装备运营智能决策支持系统研究'
OUT=W/'delivery'/(TITLE+'_七章重构稿_20261014.docx')
d=Document(M['old5']['path']);sect=deepcopy(d.sections[0]._sectPr)
for x in list(d.element.body):d.element.body.remove(x)
d.element.body.append(sect)
for s in d.sections:
    for h in [s.header,s.first_page_header,s.even_page_header,s.footer,s.first_page_footer,s.even_page_footer]:
        for p in h.paragraphs:p.clear()
    s.header.paragraphs[0].text=TITLE
    s.header.paragraphs[0].alignment=WD_ALIGN_PARAGRAPH.CENTER
    s.footer.paragraphs[0].alignment=WD_ALIGN_PARAGRAPH.CENTER
    s.different_first_page_header_footer=True

bid=2000;eqcounts={};captions={};reuse=[];seenrefs=set()
REFMAP={str(i):i-39 for i in range(40,79)};REFMAP['surgery']=40

def font(r,size=12,bold=False,name='宋体'):
    r.font.name='Times New Roman';r.font.size=Pt(size);r.font.bold=bold;r.font.color.rgb=RGBColor(0,0,0)
    f=r._r.get_or_add_rPr().get_or_add_rFonts();f.set(qn('w:eastAsia'),name);return r
def no_number(p):
    pr=p._p.get_or_add_pPr();num=pr.find(qn('w:numPr'))
    if num is not None:pr.remove(num)
    num=OxmlElement('w:numPr');n=OxmlElement('w:numId');n.set(qn('w:val'),'0');num.append(n);pr.append(num)
def mark(p,name,text):
    global bid
    bid+=1;b=OxmlElement('w:bookmarkStart');b.set(qn('w:id'),str(bid));b.set(qn('w:name'),name)
    e=OxmlElement('w:bookmarkEnd');e.set(qn('w:id'),str(bid));p._p.append(b);font(p.add_run(text),11);p._p.append(e)
def field(p,name,text,sup=False):
    z=OxmlElement('w:fldSimple');z.set(qn('w:instr'),f'REF {name} \\h')
    r=OxmlElement('w:r');pr=OxmlElement('w:rPr');sz=OxmlElement('w:sz');sz.set(qn('w:val'),'20' if sup else '24');pr.append(sz)
    if sup:q=OxmlElement('w:vertAlign');q.set(qn('w:val'),'superscript');pr.append(q)
    r.append(pr);t=OxmlElement('w:t');t.text=text;r.append(t);z.append(r);p._p.append(z)
def bodyline(text):
    p=d.add_paragraph(style='正文1');no_number(p);p.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
    f=p.paragraph_format;f.first_line_indent=Pt(24);f.line_spacing=Pt(20);f.space_before=Pt(0);f.space_after=Pt(0);f.widow_control=True
    wrap=OxmlElement('w:wordWrap');wrap.set(qn('w:val'),'1');p._p.get_or_add_pPr().append(wrap)
    pos=0
    for m in re.finditer(r'\[\[(EQ|TABLE|FIGURE|CITE):([^\]]+)\]\]',text):
        font(p.add_run(text[pos:m.start()]));kind,key=m.groups()
        if kind=='CITE':
            n=REFMAP[key];seenrefs.add(n);field(p,f'Reference{n}',f'[{n}]',True)
        else:field(p,kind.title()+key.replace('-','_'),f'（{key}）' if kind=='EQ' else key)
        pos=m.end()
    font(p.add_run(text[pos:]));return p
def heading(text,lev=1):
    p=d.add_paragraph(style=f'Heading {lev}');no_number(p);font(p.add_run(text),16 if lev==1 else 14 if lev==2 else 12,True,'黑体')
    f=p.paragraph_format;f.first_line_indent=Pt(0);f.line_spacing=Pt(22);f.keep_with_next=True;f.keep_together=True
    f.space_before=Pt(16 if lev<3 else 10);f.space_after=Pt(12 if lev<3 else 6)
    if lev==1:f.page_break_before=True;p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    return p
def texrun(t):
    r=OxmlElement('m:r');z=OxmlElement('m:t');z.text=t;r.append(z);return r
# A small deterministic TeX-to-OMML parser for the formulas authored here.
COMMANDS={'Delta':'Δ','delta':'δ','tau':'τ','lambda':'λ','varepsilon':'ε','pi':'π','gamma':'γ','eta':'η','rho':'ρ','ell':'ℓ','phi':'φ','theta':'θ','alpha':'α','beta':'β','|':'‖','in':'∈','ge':'≥','geq':'≥','le':'≤','leq':'≤','ne':'≠','approx':'≈','times':'×','cdot':'·','gets':'←','infty':'∞','sum':'∑','min':'min','max':'max','arg':'arg','ln':'ln','top':'T','mathcal':'','mathbf':'','mathrm':'','operatorname':'','left':'','right':'','quad':'  ','qquad':'    ','!':'',',':' '}
class Tex:
    def __init__(self,t):self.t=t;self.i=0
    def group(self):
        if self.i<len(self.t) and self.t[self.i]=='{':self.i+=1;return self.parse('}')
        return [self.atom()]
    def atom(self):
        if self.i>=len(self.t):return texrun('')
        c=self.t[self.i];self.i+=1
        if c=='{':nodes=self.parse('}');e=OxmlElement('m:d');pr=OxmlElement('m:dPr')
        if c=='{':
            # Grouping braces do not produce visible delimiters.
            box=OxmlElement('m:box');z=OxmlElement('m:e');[z.append(x) for x in nodes];box.append(z);return box
        if c=='\\':
            m=re.match(r'[A-Za-z]+|.',self.t[self.i:]);cmd=m.group();self.i+=len(cmd)
            if cmd=='frac':
                e=OxmlElement('m:f')
                for k in ['num','den']:z=OxmlElement('m:'+k);[z.append(x) for x in self.group()];e.append(z)
                return e
            if cmd=='sqrt':
                e=OxmlElement('m:rad');pr=OxmlElement('m:radPr');h=OxmlElement('m:degHide');h.set(qn('m:val'),'1');pr.append(h);e.append(pr);e.append(OxmlElement('m:deg'));z=OxmlElement('m:e');[z.append(x) for x in self.group()];e.append(z);return e
            if cmd in ['hat','bar','tilde']:
                e=OxmlElement('m:acc');pr=OxmlElement('m:accPr');ch=OxmlElement('m:chr');ch.set(qn('m:val'),{'hat':'̂','bar':'̄','tilde':'̃'}[cmd]);pr.append(ch);e.append(pr);z=OxmlElement('m:e');[z.append(x) for x in self.group()];e.append(z);return e
            if cmd in ['mathrm','mathbf','mathcal','operatorname']:
                box=OxmlElement('m:box');z=OxmlElement('m:e');[z.append(x) for x in self.group()];box.append(z);return box
            return texrun(COMMANDS.get(cmd,cmd))
        return texrun(c)
    def parse(self,end=None):
        out=[]
        while self.i<len(self.t):
            if end and self.t[self.i]==end:self.i+=1;break
            a=self.atom();sub=sup=None
            while self.i<len(self.t) and self.t[self.i] in '_^':
                k=self.t[self.i];self.i+=1;v=self.group()
                if k=='_':sub=v
                else:sup=v
            if sub is not None or sup is not None:
                e=OxmlElement('m:sSubSup' if sub is not None and sup is not None else 'm:sSub' if sub is not None else 'm:sSup');z=OxmlElement('m:e');z.append(a);e.append(z)
                for k,v in [('sub',sub),('sup',sup)]:
                    if v is not None:z=OxmlElement('m:'+k);[z.append(x) for x in v];e.append(z)
                a=e
            out.append(a)
        return out
def native(tex):
    m=OxmlElement('m:oMath');[m.append(x) for x in Tex(tex).parse()];return m
def equation(key,tex,obj=None):
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;f=p.paragraph_format;f.first_line_indent=Pt(0);f.line_spacing=1.0;f.space_before=Pt(6);f.space_after=Pt(3);f.keep_with_next=True;f.keep_together=True
    p._p.append(deepcopy(obj) if obj is not None else native(tex));font(p.add_run('  '),11);mark(p,'Eq'+key.replace('-','_'),f'（{key}）')
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.LEFT;f=p.paragraph_format;f.first_line_indent=Pt(0);f.line_spacing=Pt(12);f.space_after=Pt(5);f.keep_together=True
    font(p.add_run('LaTeX：'),9);font(p.add_run('$'+tex+'$'),9,False,name='宋体')
    eqcounts[key]=tex
def caption(kind,key,title):
    p=d.add_paragraph(style='图表名');no_number(p);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;f=p.paragraph_format;f.first_line_indent=Pt(0);f.line_spacing=Pt(18);f.space_before=Pt(5);f.space_after=Pt(6);f.keep_with_next=kind=='Table';f.keep_together=True
    font(p.add_run('表' if kind=='Table' else '图'),11,True);mark(p,kind+key.replace('-','_'),key);font(p.add_run(' '+title),11,True);captions[kind+key]=title
def table(key,title,rows,source=None):
    caption('Table',key,title)
    if source is not None:
        e=deepcopy(source._tbl);d.element.body.insert(len(d.element.body)-1,e)
        from docx.table import Table
        t=Table(e,d._body)
    else:
        t=d.add_table(rows=len(rows),cols=len(rows[0]));t.autofit=False
        for i,row in enumerate(rows):
            for j,v in enumerate(row):t.cell(i,j).text=str(v)
    t.alignment=WD_TABLE_ALIGNMENT.CENTER
    for i,row in enumerate(t.rows):
        pr=row._tr.get_or_add_trPr();pr.append(OxmlElement('w:cantSplit'))
        if i==0:pr.append(OxmlElement('w:tblHeader'))
        for c in row.cells:
            c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for p in c.paragraphs:
                no_number(p);pf=p.paragraph_format;pf.first_line_indent=Pt(0);pf.line_spacing=Pt(16);pf.space_before=Pt(0);pf.space_after=Pt(0);pf.keep_with_next=False
                p.alignment=WD_ALIGN_PARAGRAPH.CENTER
                for r in p.runs:font(r,10.5,i==0)
            cp=c._tc.get_or_add_tcPr();pad=OxmlElement('w:tcMar')
            for s in ['top','bottom','left','right']:z=OxmlElement('w:'+s);z.set(qn('w:w'),'75');z.set(qn('w:type'),'dxa');pad.append(z)
            cp.append(pad)
    if source is None:
        for col in t.columns:col.width=Cm(16/len(t.columns))
        borders=OxmlElement('w:tblBorders')
        for edge in ['top','bottom','left','right','insideH','insideV']:
            z=OxmlElement('w:'+edge);z.set(qn('w:val'),'single');z.set(qn('w:sz'),'4');z.set(qn('w:color'),'D9D9D9');borders.append(z)
        t._tbl.tblPr.append(borders)
        for c in t.rows[0].cells:
            z=OxmlElement('w:shd');z.set(qn('w:fill'),'F2F2F2');c._tc.get_or_add_tcPr().append(z)
    p=d.add_paragraph();p.paragraph_format.line_spacing=Pt(5);p.paragraph_format.space_after=Pt(1)
def figure(key,title,path):
    p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;f=p.paragraph_format;f.first_line_indent=Pt(0);f.line_spacing=1.0;f.keep_with_next=True;f.space_before=Pt(6)
    sh=p.add_run().add_picture(str(path) if isinstance(path,Path) else path,width=Cm(15.5));sh._inline.docPr.set('descr',title)
    caption('Figure',key,title)

E={
'2-1':r'E_{\mathrm{ref}}=C_{\mathrm{ref}}\frac{\Delta S}{100}',
'2-2':r'\Delta S_i\approx\sum_k D_{ik}r_k+\varepsilon_i',
'2-3':r'\tau(P)=\sum_{s\in P}\tau_s,\quad\delta(P)=\sum_{s\in P}\delta_s',
'2-4':r'S_i-\delta_{\mathrm{task}}-\delta_{\mathrm{future}}\ge S_{\min}',
'2-12':r'I_j=\mathbf{1}(Q_j\ge M^*),\quad p_{\mathrm{target}}=\frac{1}{N}\sum_{j=1}^N I_j',
'2-13':r'C=c_E E+c_V N_V T_h+c_S N_S+c_M D+c_L N_L T_h+c_B N_B T_h',
'2-14':r'c_{\mathrm{unit}}=\frac{C}{Q}',
'3-1':r'\rho_t=\frac{t_{\mathrm{last}}-t_{\mathrm{first}}}{t_{\mathrm{end}}-t_{\mathrm{start}}}\ge0.90',
'3-2':r'D_{\mathrm{GPS}}=\sum_j\|p_{j+1}-p_j\|,\quad0.5\le\frac{D_{\mathrm{odo}}}{D_{\mathrm{GPS}}}\le2.0',
'3-3':r's^*(p)=\arg\min_s d(p,s),\quad d(p,s^*)\le25\ \mathrm{m},\quad d_j=\mathrm{sign}((p_{j+1}-p_j)^\top u_s)',
'3-4':r'y_i=S(t_i^a)-S(t_i^b)',
'3-5':r'z_j=a+b\ell_j+\varepsilon_j,\quad g_s=100\hat b',
'3-6':r'D_{ik}=\sum_{a\in i}d_a\mathbf{1}(k(a)=k),\quad\sum_kD_{ik}=D_i',
'3-7':r'r_l^{\mathrm{mean}}=\frac{1}{|\mathcal T_l^+|}\sum_{i\in\mathcal T_l^+}\frac{y_i}{D_i}',
'3-8':r'r_k^0=w_k\mathrm{median}\left(\frac{y_i}{D_i}\right)+(1-w_k)r_l^{\mathrm{mean}},\quad w_k=\frac{n_k}{n_k+20}',
'3-9':r'y_i=\sum_k D_{ik}r_k+\varepsilon_i',
'3-10':r'\min_r\|Ar-y\|_2^2+\lambda\|r-r^0\|_2^2',
'3-11':r'\tilde r=(A^\top A+\lambda I)^{-1}(A^\top y+\lambda r^0),\quad r_k=\mathrm{clip}(\tilde r_k,l_k,30)',
'3-12':r'r_k^{\mathrm{query}}=\max(0,r_k),\quad\hat y_i^{\mathrm{query}}=\sum_k D_{ik}r_k^{\mathrm{query}}',
'3-13':r'\hat\tau(P)=\sum_{s\in P}D_s q_{k(s)},\quad\hat\delta(P)=\sum_{s\in P}D_s r_{k(s)}^{\mathrm{query}}',
'3-14':r'\mathrm{MAE}_{\mathrm{macro}}=\frac{1}{V}\sum_v\frac{1}{n_v}\sum_i|\hat y_{vi}-y_{vi}|',
'5-13':r'p_{\mathrm{break}}=\frac{C_A-C_B}{Q_A-Q_B},\quad Q_A>Q_B',
}
TABLES={
'3-1':('历史数据层次与研究用途',[
['数据层','主要字段或规模','用途'],['任务','13998条；车辆、类型、起止时刻','观测边界与空重载推断'],['轨迹','22861557点；位置、速度、SOC、里程','距离、状态变化与道路匹配'],['道路','30 m 5710片；50 m 3662片','方向、工况与路线累计'],['模型','16共享工况系数及来源','查询、运输与费用接口']]),
'3-2':('数据筛选条件与建模规模',[
['检查或规模','规则或数值'],['时间覆盖','比例≥0.90；首末边界≤60 s'],['轨迹连续','最大缺口≤60 s；采样约10 s'],['行驶与距离','移动速度≥0.5 m/s；任务距离≥0.5 km'],['空间匹配','最近线段≤25 m；两尺度匹配距离比例≥0.80'],['里程一致','里程表/GPS距离在0.5—2.0'],['有效任务','10368'],['较长观测区间','73963'],['日期划分任务','训练6802；验证2066；测试1500']]),
'3-3':('独立日期测试的完整任务能耗结果',[
['切片粒度','方法','宏平均MAE/百分点','宏平均RMSE/百分点'],['30 m','任务类型均值','1.547','1.983'],['30 m','分工况统计','1.414','1.895'],['30 m','联合标定','0.797','1.188'],['50 m','联合标定','0.805','1.209'],['30 m','保守运行查询','1.201','—']]),
'6-1':('软件功能测试与结果核对',[
['测试对象','检查内容','结果'],['数据概览与查询','13998任务、5710切片及筛选','通过'],['需求估算','实际路线、快速工况、异常距离','通过'],['求解与运行','打包OR-Tools后端；5700 t算例回放','通过'],['费用规则','缺项不为零；服务打包不重复计费','通过'],['配置边界','整数资源、正目标、场景去重','接口检查'],['结果导出','CSV吨位等于运行记录；报告条件一致','通过']])}
policies=['basic','fixed_0p050','ss_ambc'];PN={'basic':'Basic','fixed_0p050':'短固定','ss_ambc':'学习型'}
rows=[['配置：车/铲/站/包','Basic/t','短固定/t','学习型/t','回放通过：三策略']]
for id,c in OP['configuration_grid'].items():
    z=OP['summaries'][id];rows.append(['/'.join(str(c[k]) for k in ['truck_count','shovel_count','station_count','battery_packs_per_station'])]+[f"{z[p]['metrics']['total_tons']['mean']:.0f}" for p in policies]+['；'.join(f"{z[p]['audit_passed_count']}/20" for p in policies)])
TABLES['5-10']=('B1资源配置的配对产量与执行检查',rows)
rows=[['目标/t','候选配置与策略','平均产量/t','已计总费用/单位']]
for r in COST['recommendations']:
    if r['vehicle_fee_multiplier']==1:
        s=r['selected'];cfg=OP['configuration_grid'][s['scenario_id']];rows.append([str(r['target_tons']),f"{cfg['truck_count']}车{cfg['station_count']}站 {PN[s['policy']]}",f"{s['mean_tons']:.0f}",f"{s['mean_cost']:.1f}"])
TABLES['5-11']=('指定计费范围下达到目标的候选推荐',rows)
rows=[['输入或预计倍率','短固定/t','学习型/t','回放通过：短固定/学习型']]
for sid,label in [('energy_input_legacy_type_mean','类型均值'),('energy_input_condition_pooled','分工况统计'),('planned_energy_factor_0.9','预计0.9，执行1.0'),('planned_energy_factor_1.1','预计1.1，执行1.0')]:
    z=OP['summaries'][sid];rows.append([label]+[f"{z[p]['metrics']['total_tons']['mean']:.0f}" for p in policies[1:]]+['；'.join(f"{z[p]['audit_passed_count']}/20" for p in policies[1:])])
TABLES['5-12']=('输入模型与能耗偏差情景的运行响应',rows)
FIG={
'1-1':('研究内容与总体技术路线','overall_framework'),
'2-1':('数据模型与运营决策支持总体框架','overall_framework'),
'3-1':('较长区间标定与小切片查询的关系','slice_framework'),
'3-2':('完整任务净消耗的独立测试误差','energy_comparison'),
'3-3':('独立日期测试中各车任务MAE','vehicle_errors'),
'5-4':('B1车队规模与班次产量','fleet_capacity'),
'6-1':('本地软件模块与计算接口','software_architecture'),
'6-2':('软件运行概览与工况入口','software_overview'),
'6-3':('道路空间查询与参数来源界面','software_map'),
'6-4':('路线与工况需求估算界面','software_estimate'),
'6-5':('运营配置比较及费用输出界面','software_results')}

def md(path):
    for line in path.read_text(encoding='utf8').splitlines():
        line=line.strip()
        if not line:continue
        if line.startswith('#'):
            lev=len(line)-len(line.lstrip('#'));heading(line[lev:].strip(),lev);continue
        m=re.fullmatch(r'\[\[(EQUATION|TABLE_BLOCK|FIGURE_BLOCK):([\d-]+)\]\]',line)
        if m:
            typ,key=m.groups()
            if typ=='EQUATION':equation(key,E[key])
            elif typ=='TABLE_BLOCK':title,rows=TABLES[key];table(key,title,rows)
            else:title,name=FIG[key];figure(key,title,W/'figures'/(name+'.png'))
            continue
        m=re.fullmatch(r'\[\[COPY_SECTION:old2:(2\.[34])\]\]',line)
        if m:
            section=m.group(1);copy_old2(section);continue
        bodyline(line)

def sourceformula(key,num):
    ps=SRC[key].paragraphs
    for i,p in enumerate(ps):
        if p._p.xpath('.//m:oMath') and re.search(rf'\({key[-1]}-{num}\)|（{key[-1]}-{num}）',p.text):
            tex=ps[i+1].text.split('LaTeX：',1)[-1].strip().strip('$') if 'LaTeX' in ps[i+1].text else None
            return p._p.xpath('.//m:oMath')[0],tex
    raise ValueError((key,num))
def copy_old2(section):
    ps=SRC['old2'].paragraphs;a,b=(53,71) if section=='2.3' else (72,80)
    formulas={15:5,16:6,17:7,18:8,19:9,20:10,21:11}
    latexs={15:r't_{k+1}=\min_{e\in\mathcal E_k}t(e),\quad s_{k+1}=F(s_k,a_k,e_{k+1})',16:r'\min_x\sum_{(u,v)\in A}c_{uv}x_{uv}',17:r'\sum_{w:(v,w)\in A}x_{vw}-\sum_{u:(u,v)\in A}x_{uv}=b_v,\quad v\in V',18:r'0\le x_{uv}\le u_{uv},\quad x_{uv}\in\mathbb Z,\quad\sum_{v\in V}b_v=0',19:r'[a_i,b_i)\cap[a_j,b_j)=\varnothing,\quad i\ne j',20:r'B(t^+)=B(t^-)+N_{\mathrm{ready}}(t)-N_{\mathrm{issue}}(t),\quad B(t^+)\ge0',21:r'a_k^{\mathrm{gate}}=\pi_\phi(o_k),\quad a_k^{\mathrm{gate}}\in\{\mathrm{WAIT},\mathrm{CLEAR}\}'}
    for i in range(a,b):
        p=ps[i];text=p.text
        if p._p.xpath('.//m:oMath'):
            n=int(re.search(r'2-(\d+)',text).group(1));equation(f'2-{formulas[n]}',latexs[n],p._p.xpath('.//m:oMath')[0]);continue
        if i==79:continue
        text=text.replace('第五章','第四章').replace('表2-2概括各模块的职责。','')
        text=re.sub(r'（2-(\d+)）',lambda m:'[[EQ:2-'+str(formulas[int(m.group(1))])+']]',text)
        if p.style.name.startswith('Heading'):heading(text,int(p.style.name[-1]))
        elif text:bodyline(text);reuse.append(['old2',i,'保留或章节引用调整'])

OV4={
1:'第三章形成了道路切片的工况时间和SOC需求参数。本章在此基础上建立纯电矿用运输系统的离散事件模型，将车辆位置、电量、装载服务、换电供给及班末返场共同纳入任务执行条件。模型通过路线汇总、资源日历和完整任务链判断生成可行候选，再以最小费用流完成批次匹配，为下一章运营组织、资源配置与费用比较提供统一环境。',
6:'模型聚焦运输、补能和返场的任务级协调。道路采用分车型、分载荷的最短预计时间路线，名义工况不启用道路拥堵和交叉口避碰，卸点按并行服务处理；矿石品位混配、采场耗尽及开采顺序属于上层生产计划。行驶段承担主要SOC变化，等待、装载阶段不另计辅助电耗。设施排队主要影响任务完成时间，道路工况决定预计需求，两者共同限定任务可行域。',
11:'SOC阈值分别承担候选触发与能量准入作用。预防性、强制换电阈值规定补能候选开放时机，运输储备和返场准入阈值检查任务链剩余电量，到站及执行返场底线用于对应阶段校核。工况查询提供路线SOC需求，保留上述阈值的操作含义。基础权重和阈值固定，各共享分配策略采用同一配置；清空机制的训练、选择与确认协议在第五章介绍。',
14:'路网重构使用匿名地图及两批历史轨迹，几何处理基础与第三章一致。以下保留归档版本B0的空间匹配和查询来源，说明既有运输模型的构建过程；新标定版本B1在同一拓扑上调用第三章工况系数，两个版本分别用于对应实验。约30 m几何划分形成5710条路段，设施接入保持不变。',
21:'注：该图表示归档B0的空间覆盖和设施位置，2800与2910分别为该旧版本最强来源分类，不表示新模型逐片实测能耗；B1参数由第三章较长区间联合标定。',
23:'状态查询键由路段、方向、车型和载荷组成。30 m版本形成45680行完整查询，保存速度、时间、SOC需求及来源。归档B0采用直接统计、反向及载荷推断、车型缩放和经验回退；B1采用第三章共享工况系数，稀缺车型通过情景缩放，并保留连接段假设。完整查询表示接口可计算，不表示全部状态均有独立观测。',
24:'归档B0的速度由移动观测统计，SOC强度由任务类型下降量形成后分配到状态组，来源见表5-2。B1的净消耗标定与保守查询在第三章分别验证，其消耗和时间参数不沿用B0的直接统计标签。后续比较使用同一版本，版本改变时重新运行仿真。',
30:'100 t级和60 t级配置包能量分别为850 kWh与620 kWh。式（5-3）将SOC需求换算为参考电量及强度，用于接口量纲和条件性费用测算。参数为仿真配置，不属于独立电能计量；两类配置分别换算后再汇总车队需求。',
33:'以下经验公式描述归档B0缺失查询的回退规则，便于复现原有实验。坡度百分数值限制在−12至12，空载与重载速度分别按式（5-4）和式（5-5）计算。新版本B1主要调用第三章冻结的工况时间系数，不用这些旧公式重新解释标定结果。',
46:'分层补全使归档B0覆盖全部状态，其公式回退占54.93%的查询行。该来源比例对应旧实验输入，不与B1的训练工况来源合并。B1另保存未知坡度和车型情景缩放，并依据完整任务独立测试确定应用条件。两个版本均通过同一查询接口进入运输模型。',
48:'给定起终点、车型及载荷，按式（5-9）选择预计时间最短路线并累计SOC需求。空载与重载分别使用相应权重，路线缓存按起终点、车辆状态及模型版本索引。版本改变后重建缓存，避免混用不同参数形成的时间与消耗。',
54:'道路查询和路线缓存共同提供时间、SOC需求及来源。每组策略使用同一查询版本，车辆和资源随事件更新，使组内差异能够对应请求组织与任务选择。新标定参数支持运营场景需求估算，来源通过实际通行记录追踪。',
72:'清空策略采用已提交实现完成时刻可见的信息条件，学习特征中的到达间隔由这些事件时刻计算。共享MCF策略使用相同事件机制，仅等待窗口和请求接纳规则不同；尚未形成动作链的潜在完成事件不进入当前观察。实际应用的完成时刻需由任务进度和到达预测提供，并在相应信息条件下验证清空行为。',
83:'换电将SOC恢复至100%，配置包能量在班次内保持不变。模型通过工位服务和固定周转时钟描述备用电池供给，不追踪电池寿命或个体长期变化。后续资源配置比较改变名额数量，不将其直接等同于完整充电设备规划。',
121:'当前位置的返场候选使用同样的路线、能量和截止检查。运输与退出结合后，任务不只评价一次卸载收益，还兼顾车辆继续作业或结束班次的能力。设施等待影响完成时刻，工况需求影响剩余电量，共同决定候选是否进入分配网络。',
135:'式（5-26）分别定义运输执行和规划剩余储备。名义输入下两类需求一致；预计需求偏差试验固定执行需求，并分别计算对应裕度。换电到站及返场按各自路线和阈值检验，实际消耗仅用于状态更新及离线检查，不在提交前提供未知未来消耗的理想保护。',
177:'已经失去预计可行性的动作先尝试可执行换电，再尝试直接返场；无动作时记录约束失败并停止。修复调整当前动作而不重新优化剩余MCF分配，资源日历继续约束后车。提交层依据当前观测和预计需求工作，不预知未知的实际能耗；执行回放另检查实际状态。',
181:'本章建立了纯电矿车事件环境，以分方向、车型和载荷的路线查询连接工况需求与生产循环。车辆事件、资源日历及电池就绪时钟共同描述运行，完整任务链检查运输、补能和返场条件，MCF匹配与顺序预约落实任务分配。该模型为下一章微批组织、资源配置和条件性费用比较提供共同场景与执行依据。'}
OV5={
1:'第四章建立车辆运行、路线需求、设施预约及备用电池周转模型。本章在此基础上研究异步请求组织及其对联合调度的影响。逐车立即分配能够减少调度等待，适度聚合则扩大联合匹配空间，但也增加滞留并压缩补能和返场时间。因此，运营组织既要判断任务可行性，也要决定当前请求集合何时进入优化器。',
2:'本章提出学习增强的安全防护自适应微批清空策略（learned SS-AMBC），将释放时机与MCF联合分配相分离。离线确定的线性评分调整等待或清空，任务链检查和资源承诺由确定性规则承担。5.1—5.6节保留归档B0输入的机制、正常确认、消融及扰动结果；5.7节接入第三章B1参数重新开展资源与费用评价。不同版本分别归档，使清空机制与工况模型的作用保持清晰。',
65:'资源日历构成后续策略的信息输入。任务提交时抽样服务时长并保存完成时刻，与第四章已提交事件机制一致。生产与等待差异解释为承诺日历条件下的调度结果；实际应用需另验证到达时间预测条件。',
85:'执行评价包括严重低SOC、硬约束、未返场、时间线重叠、时间闭合误差及独立回放。资源重检和修复按动作提交统计，与最终执行事件分别说明。新能耗偏差试验的实际状态由固定执行需求更新，不采用未知未来消耗辅助的提交保护。',
92:'95%置信区间采用自由度19的Student t分布，临界值约为2.093，计算见式（6-12）。',
96:'不同实验组不合并统计样本。归档B0正常学习型产量为215900 t，消融完整策略为215571 t，分别对应不同种子。五种子容量探索用于显示场景边界，不套用二十种子区间公式；B1运行另在5.7节按新查询重新计算。'}

def migrate(key,newch):
    src=SRC[key];oldch=5 if key=='old5' else 6
    if key=='old5':
        keep=list(range(0,84))+list(range(112,138))+list(range(142,182));eqold=[i for i in range(1,35) if i not in range(16,21) and i!=27];tbmap={1:1,2:2,3:3,6:4,7:5};ovs=OV4
    else:
        keep=[i for i in range(0,144) if i!=72];eqold=list(range(1,13));tbmap={i:i for i in range(1,10)};ovs=OV5
    em={n:i+1 for i,n in enumerate(eqold)}
    def convert(t):
        t=t.replace('第五章','第四章').replace('第六章','第五章')
        if key=='old5':t=t.replace('5.6.4','4.5.4').replace('5.3.1','4.3.1')
        else:t=t.replace('第5.3节','第4.3节').replace('6.5节','5.5节')
        t=re.sub(r'式（'+str(oldch)+r'-(\d+)）',lambda m:'式[[EQ:'+f'{newch}-{em[int(m.group(1))]}'+']]',t)
        t=re.sub(r'表'+str(oldch)+r'-(\d+)',lambda m:'表[[TABLE:'+f'{newch}-{tbmap[int(m.group(1))]}'+']]',t)
        t=re.sub(r'图'+str(oldch)+r'-(\d+)',lambda m:'图[[FIGURE:'+f'{newch}-{m.group(1)}'+']]',t)
        t=re.sub(r'\[(35|75)\]',lambda m:'[[CITE:'+('61' if m.group(1)=='35' else 'surgery')+']]',t) if key=='old6' else t
        return t
    for i in keep:
        p=src.paragraphs[i];t=p.text
        if 'LaTeX' in t:continue
        if p.style.name.startswith('Heading'):
            lev=int(p.style.name[-1])
            if lev==1:t='第四章 纯电矿用运输系统建模与能量约束' if newch==4 else '第五章 运营方案优化与降本增效评价'
            else:
                t=re.sub(r'^'+str(oldch)+r'\.(\d+)',lambda m:f"{newch}.{int(m.group(1))-(1 if key=='old5' and int(m.group(1))>=5 else 0)}",t)
                if key=='old5' and '.2.2 ' in t:t=t.split(' ',1)[0]+' 工况查询接口与归档回退规则'
            heading(t,lev);continue
        if p._p.xpath('.//m:oMath'):
            n=int(re.search(str(oldch)+r'-(\d+)',t).group(1));obj,tx=sourceformula(key,n);equation(f'{newch}-{em[n]}',tx,obj);continue
        if p._p.xpath('.//a:blip'):
            n=int(re.search(r'图'+str(oldch)+r'-(\d+)',src.paragraphs[i+1].text).group(1));blip=p._p.xpath('.//a:blip')[0];part=src.part.related_parts[blip.get(qn('r:embed'))]
            title=src.paragraphs[i+1].text.split(' ',1)[-1];figure(f'{newch}-{n}',title,W/'figures/dispatch_flow.png' if key=='old6' and n==1 else BytesIO(part.blob));continue
        if p.style.name=='图表名':
            mt=re.search(r'表'+str(oldch)+r'-(\d+)',t)
            if mt:
                n=int(mt.group(1));source=src.tables[n-1]
                if key=='old5' and n in [3,7]:
                    rows=deepcopy(M[key]['tables'][n-1])
                    if n==3:rows[1]=['车辆','身份、车型、位置、SOC、阶段、可用时刻','任务准入与状态更新']
                    else:rows=[rows[0]]+[r for r in rows[1:] if '健康' not in r[0]];rows[1][2]='预计需求下的完整任务链'
                    table(f'{newch}-{tbmap[n]}',t.split(' ',1)[-1],rows)
                elif key=='old6' and n==3:
                    rows=deepcopy(M[key]['tables'][n-1]);rows=[r for r in rows if '健康' not in r[0]];table(f'{newch}-{n}',t.split(' ',1)[-1],rows)
                else:table(f'{newch}-{tbmap[n]}',t.split(' ',1)[-1],None,source)
            continue
        if not t.strip():continue
        if i in ovs:t=ovs[i]
        if re.search('健康|SOH|RUL|有效容量',t):raise ValueError(('unhandled retired text',key,i,t))
        bodyline(convert(t));reuse.append([key,i,'保留' if i not in ovs else '局部改写'])

def front():
    p=d.add_paragraph(style='Title');p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_before=Pt(80);font(p.add_run('上海交通大学\n硕士学位论文'),22,True,'黑体')
    p=d.add_paragraph(style='Title');p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_before=Pt(40);font(p.add_run(TITLE),20,True,'黑体')
    for s in ['研究生：王俊杰','学科专业：交通运输','指导教师：苗瑞','2026年10月']:
        p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_before=Pt(20);font(p.add_run(s),14)
    heading('摘 要')
    for t in [
      '矿用电动载运装备的生产能力受到道路工况、车辆配置、装载与补能供给的共同影响。面向运输需求测算与运营方案选择，本文构建历史工况分析、切片需求估算、资源约束运行和条件性费用评价相衔接的研究框架，并实现Windows本地决策支持软件。',
      '基于矿区历史任务与车辆轨迹，建立时间覆盖、距离一致性及道路匹配检查流程，将道路与车辆状态组织为共享工况。在30 m与50 m切片上描述空间条件，利用较长观测区间联合标定SOC强度，解决计算粒度与观测尺度不一致的问题。按完整日期开展独立验证，30 m模型的任务车辆宏平均MAE为0.797个SOC百分点，较任务类型均值参照减少48.49%。运行查询保留保守需求与来源条件，为路线累计提供可追溯参数。',
      '建立车辆、装载设备、换电工位与备用电池的离散事件模型，将运输、补能和班末返场纳入完整任务链。提出学习增强安全防护自适应微批清空策略，将请求释放与最小费用流分配分离，通过资源预约、提交复核和独立回放连接决策与执行。归档模型下，该策略在与短固定窗口产量接近的同时减少34.21%的清空次数；新标定输入下，配对试验进一步显示清空及换电等待的减少。',
      '通过车队、装载和补能资源配置试验，分析产量平台、目标达成及条件性费用。方案选择先检查执行与目标运量，再比较明确计费范围内的费用，能量与费用换算不等同于企业实测账目。软件集成数据检查、工况查询、路线估算、资源比较及报告导出，并完成打包求解和应用验证。研究为历史能耗规律向运输需求和运营决策转化提供可复算的工程方法。']:
        bodyline(t)
    bodyline('关键词：矿用电动载运装备；工况分类；切片能耗；联合调度；运营决策支持')
    heading('ABSTRACT')
    for t in [
      'The operating capacity of electric mining haulage equipment depends on road conditions, vehicle configurations, loading services and battery-swapping supply. This thesis develops a data-driven framework connecting historical operating conditions, route demand estimation, resource-constrained operations and conditional cost evaluation, and implements a local Windows decision-support application.',
      'Historical task and trajectory records are aligned through time-coverage, distance-consistency and road-matching checks. Road and vehicle conditions are represented by shared categories on 30 m and 50 m slices, while longer observation intervals calibrate SOC-consumption intensities. Independent date-based testing yields a vehicle-macro task MAE of 0.797 SOC percentage points for the 30 m model, a 48.49% reduction relative to the task-type mean baseline. A separate conservative transformation supplies the operational demand queries and retains parameter provenance.',
      'A discrete-event model describes vehicles, loading equipment, swapping bays and ready-battery availability. Complete task-chain checks include haulage, replenishment and end-of-shift return. The learning-enhanced safeguarded adaptive micro-batch clearing policy separates request release from minimum-cost-flow assignment, with sequential reservations, submission checks and independent replay. Under the archived input model, it reduces clearing calls by 34.21% while maintaining production close to the short fixed-window benchmark. Paired experiments with the newly calibrated inputs also show fewer clearings and less swapping waiting.',
      'Resource experiments examine production saturation, target attainment and parameterized costs. Recommendations require executable runs and fulfilled production targets before comparing explicitly accounted costs. Capacity-converted energy and assumed fees are not treated as independently metered consumption or enterprise accounts. The packaged application integrates data checks, condition queries, route estimation, resource comparisons and report exports, providing a reproducible engineering tool for operational analysis.']:
        bodyline(t)
    bodyline('Keywords: electric mining haulage; operating conditions; slice-based energy estimation; joint dispatching; operational decision support')
    heading('目 录');p=d.add_paragraph();z=OxmlElement('w:fldSimple');z.set(qn('w:instr'),'TOC \\b MainThesis \\o "1-3" \\h \\z');r=OxmlElement('w:r');t=OxmlElement('w:t');t.text='目录';r.append(t);z.append(r);p._p.append(z)

front()
md(W/'chapter1.md')
first_chapter=next(p for p in d.paragraphs if p.text=='第一章 绪论')
range_start=OxmlElement('w:bookmarkStart');range_start.set(qn('w:id'),'9999');range_start.set(qn('w:name'),'MainThesis');first_chapter._p.insert(1,range_start)
# Reserve 2-5 through 2-11 for the retained event/MCF equations.
text=(W/'chapter2.md').read_text(encoding='utf8')
for n in [5,6,7]:text=text.replace(f':2-{n}]]',f':2-{n+7}]]')
tmp=W/'chapter2_numbered.md';tmp.write_text(text,encoding='utf8');md(tmp)
md(W/'chapter3.md');migrate('old5',4);migrate('old6',5);md(W/'chapter5_addition.md');md(W/'chapter6.md');md(W/'chapter7.md')
heading('参考文献')
refs={i-39:M['references'][str(i)] for i in range(40,79)}
refs[20]=refs[20].replace('11(6},ARTICLE-NUMBER={587):587','11(6):587')
refs[40]='Zhao L, et al. Large-scale dynamic surgical scheduling under uncertainty by hierarchical reinforcement learning[J]. International Journal of Production Research, 2026, 64(2): 719–750. DOI: 10.1080/00207543.2024.2361449.'
for n,tx in refs.items():
    p=d.add_paragraph();p.paragraph_format.line_spacing=Pt(17);p.paragraph_format.space_after=Pt(5);mark(p,f'Reference{n}',f'[{n}]');font(p.add_run(' '+tx),10.5)
range_end=OxmlElement('w:bookmarkEnd');range_end.set(qn('w:id'),'9999');d.paragraphs[-1]._p.append(range_end)
for s in d.sections:
    p=s.footer.paragraphs[0];z=OxmlElement('w:fldSimple');z.set(qn('w:instr'),'PAGE');r=OxmlElement('w:r');t=OxmlElement('w:t');t.text='1';r.append(t);z.append(r);p._p.append(z)
settings=d.settings.element;u=OxmlElement('w:updateFields');u.set(qn('w:val'),'true');settings.append(u)
d.settings.odd_and_even_pages_header_footer=False
d.core_properties.title=TITLE;d.core_properties.author='王俊杰';d.core_properties.subject='工况能耗、运输运营与决策支持';d.core_properties.comments=''
OUT.parent.mkdir(exist_ok=True);d.save(OUT)
audit={'output':str(OUT),'sha256':hashlib.sha256(OUT.read_bytes()).hexdigest(),'equations':eqcounts,'captions':captions,'source_paragraphs':reuse,'citation_numbers':sorted(seenrefs),'native_math_count':len(d.element.xpath('.//m:oMath')),'tables':len(d.tables),'pictures':len(d.inline_shapes)}
(W/'results/thesis_build_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({k:v for k,v in audit.items() if k not in ['equations','captions','source_paragraphs']},ensure_ascii=False))

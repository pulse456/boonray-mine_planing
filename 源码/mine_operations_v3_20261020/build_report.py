"""Create the Chinese analysis report from frozen machine-readable results."""
from pathlib import Path
import json,argparse,statistics
from docx import Document
from docx.shared import Inches,Pt,RGBColor,Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
W=Path(__file__).resolve().parent;A=W/'results/analysis'

def f(x,n=2):return '—' if x is None else f'{x:,.{n}f}'
def interval(x,n=2):return f"{f(x['mean'],n)} [{f(x['ci95'][0],n)}, {f(x['ci95'][1],n)}]"
def configname(p):return '/'.join(str(p[k]) for k in ['truck_count','shovel_count','station_count','battery_packs_per_station'])
NAMES={'basic':'Basic','fixed_0p050':'固定MCF','ss_ambc':'SS-AMBC','d3qn_mcf':'D3QN-MCF'}

class Report:
    def __init__(self):
        self.doc=Document();s=self.doc.sections[0]
        self.doc.core_properties.title='扩展矿区线性充电与资源配置实验分析'
        self.doc.core_properties.author='';self.doc.core_properties.last_modified_by=''
        s.page_width=Cm(21);s.page_height=Cm(29.7);s.top_margin=Cm(1.9);s.bottom_margin=Cm(1.9);s.left_margin=Cm(2);s.right_margin=Cm(2)
        for name,size,font in [('Normal',10.5,'宋体'),('Title',20,'黑体'),('Heading 1',14,'黑体'),('Heading 2',11.5,'黑体'),('Caption',9,'宋体')]:
            st=self.doc.styles[name];st.font.name=font;st.font.size=Pt(size);st.font.color.rgb=RGBColor(0,0,0)
            st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),font)
        n=self.doc.styles['Normal'];n.paragraph_format.line_spacing=1.22;n.paragraph_format.space_after=Pt(6)
        self.doc.styles['Heading 1'].paragraph_format.space_before=Pt(5)
        for style in self.doc.styles:
            for border in list(style.element.iter(qn('w:pBdr'))):border.getparent().remove(border)
        footer=s.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
        footer.add_run('第 ')
        field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
        footer.add_run(' 页')
        for run in footer.runs:run.font.size=Pt(9)
        self.lines=[]
    def title(self,text):self.doc.add_paragraph(text,'Title');self.lines+=['# '+text,'']
    def heading(self,text,newpage=False):
        if newpage:self.doc.add_page_break()
        self.doc.add_heading(text,1);self.lines+=['## '+text,'']
    def p(self,text):self.doc.add_paragraph(text);self.lines+=[text,'']
    def table(self,heads,rows,widths=None):
        table=self.doc.add_table(rows=1,cols=len(heads));table.alignment=WD_TABLE_ALIGNMENT.CENTER;table.autofit=False
        if widths:
            for c,w in zip(table.columns,widths):c.width=Cm(w)
        for i,h in enumerate(heads):table.rows[0].cells[i].text=h
        repeat=OxmlElement('w:tblHeader');table.rows[0]._tr.get_or_add_trPr().append(repeat)
        for row in rows:
            cells=table.add_row().cells
            for i,v in enumerate(row):cells[i].text=str(v)
        props=table._tbl.tblPr;b=OxmlElement('w:tblBorders')
        for side in ['top','left','bottom','right','insideH','insideV']:
            edge=OxmlElement('w:'+side);edge.set(qn('w:val'),'single');edge.set(qn('w:sz'),'4');edge.set(qn('w:color'),'D9D9D9');b.append(edge)
        props.append(b)
        for ri,row in enumerate(table.rows):
            cant=OxmlElement('w:cantSplit');row._tr.get_or_add_trPr().append(cant)
            for ci,cell in enumerate(row.cells):
                if widths:cell.width=Cm(widths[ci])
                cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                tcPr=cell._tc.get_or_add_tcPr();margin=OxmlElement('w:tcMar')
                for side,val in [('top',70),('bottom',70),('left',80),('right',80)]:
                    el=OxmlElement('w:'+side);el.set(qn('w:w'),str(val));el.set(qn('w:type'),'dxa');margin.append(el)
                tcPr.append(margin)
                if ri==0:
                    shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'E6EDF2');tcPr.append(shade)
                for p in cell.paragraphs:
                    p.alignment=WD_ALIGN_PARAGRAPH.LEFT if ci==0 else WD_ALIGN_PARAGRAPH.CENTER
                    p.paragraph_format.space_after=Pt(1);p.paragraph_format.line_spacing=1.05
                    for run in p.runs:run.font.size=Pt(9);run.font.bold=ri==0
        self.doc.add_paragraph().paragraph_format.space_after=Pt(0)
        self.lines+=['|'+'|'.join(heads)+'|','|'+'|'.join(['---']*len(heads))+'|']+['|'+'|'.join(map(str,r))+'|' for r in rows]+['']
    def image(self,name,caption,width=16):
        p=self.doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.keep_with_next=True;p.add_run().add_picture(str(A/'figures'/name),width=Cm(width))
        p=self.doc.add_paragraph(caption,'Caption');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        self.lines += [f'![{caption}](figures/{name})','']
    def equation(self,linear,latex):
        p=self.doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next=True
        def run(text):
            r=OxmlElement('m:r');t=OxmlElement('m:t');t.text=text;r.append(t);return r
        def sub(base,index):
            s=OxmlElement('m:sSub');e=OxmlElement('m:e');e.append(run(base));i=OxmlElement('m:sub');i.append(run(index));s.extend([e,i]);return s
        def fraction(top,bottom):
            f=OxmlElement('m:f');n=OxmlElement('m:num');d=OxmlElement('m:den')
            for x in top:n.append(x)
            for x in bottom:d.append(x)
            f.extend([n,d]);return f
        if linear.startswith('t_ch'):
            terms=[sub('t','ch'),run('(s)=75(1−'),fraction([run('s')],[run('100')]),run(')')]
        elif linear.startswith('t_ready'):
            terms=[sub('t','ready'),run('='),sub('t','swap,end'),run('+'),sub('t','ch'),run('('),sub('s','arrival'),run(')')]
        elif linear.startswith('λ'):
            terms=[sub('λ','station'),run('≤min{'),fraction([run('1')],[run('6')]),run(','),fraction([run('B')],[run('6+E['),sub('t','ch'),run(']')]),run('}')]
        elif linear.startswith('C='):
            terms=[run('C='),sub('p','E'),run('E+H('),sub('c','N'),run('N+'),sub('c','S'),run('S+'),sub('c','W'),run('W+'),sub('c','B'),run('WB)+'),sub('c','X'),run('X')]
        else:terms=[run(linear)]
        o=OxmlElement('m:oMath')
        for term in terms:o.append(term)
        p._p.append(o)
        p=self.doc.add_paragraph('LaTeX：'+latex);p.paragraph_format.space_after=Pt(6)
        for r in p.runs:r.font.size=Pt(8)
        self.lines += [linear,'',f'LaTeX: `{latex}`','']

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=W/'delivery/线性充电与资源配置实验分析报告.docx');args=parser.parse_args()
    d=json.loads((A/'study_analysis.json').read_text(encoding='utf-8'))
    required={'benchmark','fleet','grid','confirmation','crosscheck'}
    if set(d['stage_counts'])!=required:raise RuntimeError('Final report requires all completed stages')
    diag=json.loads((A/'benchmark_diagnostics.json').read_text(encoding='utf-8'))
    stopped=json.loads((A/'stopped_truck_diagnostics.json').read_text(encoding='utf-8'))
    r=Report();r.title('扩展矿区线性充电与资源配置实验分析')
    r.p('本轮研究在扩展矿区模型上统一采用电牛145与800 kWh配置，将固定恢复时长替换为依据回站电量确定的线性充电过程，并比较四种冻结调度策略、能耗偏差及资源配置。正常基准中的四种策略均完成执行检查；大车队扫描显示，运量增长逐渐受装载、补能周转和班末服务组织约束。经济配置需在运量目标、完整执行和费用条件下筛选，不能仅用最高运输吨位判断。')
    r.heading('一 参数依据与充电实现')
    r.p('本轮沿用清理后的273条道路、3852个30 m切片和29个设施，不重新标定能耗与时间参数。原煤运输止于坑内受料点，剥离运输至排土点；不扩展破碎与输送带内部过程。')
    r.table(['项目','本轮设置','依据或边界'],[
        ['车型与容量','电牛145  800 kWh','用户确认车型 官网容量规格'],['换电服务','6 min','官网规格 每站单服务工位'],['充电参考','640 kW  满充约75 min','官网列功率与约值 0—100%为情景解释'],['名义载荷与班次','100 t  1260 min','沿用研究配置 非核定载荷或现场实测班次'],['充电并行','每名额一条等效独立通道','情景假设 不限制全站总功率'],['备用包与设施','各站独立 初始满电','不跨站共享 车辆固定归属停车点']],[3.1,5.2,8.7])
    r.p('官网同时列出电牛145整备质量58 t与总质量145 t，不能把车型名称或总质量直接当作载荷。当前100 t仅保留为研究名义载荷，不用于宣称车辆核定满载工况。参考来源为伯镭官网产品页 https://en.boonray.com/p/zccp.html ，核查日期2026年10月20日。')
    r.equation('t_ch(s)=75(1−s/100)',r't_{\mathrm{ch}}(s)=75\left(1-\frac{s}{100}\right)')
    r.equation('t_ready=t_swap_end+t_ch(s_arrival)',r't_{\mathrm{ready}}=t_{\mathrm{swap,end}}+t_{\mathrm{ch}}(s_{\mathrm{arrival}})')
    r.p('到站20%、40%、60%、80%分别对应充电60、45、30、15 min。充电在6 min换电作业完成后开始；车辆到站之前，排队预测只使用离站观测与预计消耗，不提前读取未来实际电量。线性满充、无辅助用电及独立通道不代表厂家实测曲线。若640 kW实际属于整站共享功率，本轮高并行资源结论不能直接移用。')

    r.heading('二 试验组织与四策略正常比较',True)
    counts=d['stage_counts'];r.table(['阶段','设计','阶段运行数'],[['正常与偏差基准','四策略正常 各20种子 三种MCF策略偏差',counts['benchmark']],['车队扫描','40—300辆 12级 两策略 各5种子',counts['fleet']],['资源网格','4车队×3电铲×3站数×3名额 两策略',counts['grid']],['独立确认','探索数据选配置 两策略 新20种子',counts['confirmation']],['补充交叉比较','前三配置 Basic与D3QN 新20种子',counts['crosscheck']]],[3.1,11.1,2.8])
    r.p(f"阶段任务合计{sum(counts.values())}次，按模型、策略、配置和种子去重后为{d['unique_runs']}次独立归档运行，车队与网格重叠任务只运行一次。探索种子20281001—20281005；独立确认种子20281101—20281120。学习策略权重和MCF参数保持冻结，不用新结果回调策略。")
    r.p('D3QN-MCF使用原12维状态和冻结权重，实际进行等待或清空决策，并非以固定窗口结果代替。三种MCF策略的共同分配配置已逐项核对，除清空窗口与策略名称外，候选、费用权重及保护参数一致。')
    normal=d['benchmark']['energy_1.0']['policies'];rows=[]
    for p,x in normal.items():
        m=x['metrics'];rows.append([NAMES[p],f(m['total_tons']['mean'],0),f(m['coal_tons']['mean'],0),f(m['spoil_tons']['mean'],0),f(m['batch_count']['mean'],1),f(m['swap_arrival_soc_min_pct']['mean'],3),f"{x['physical_complete_passed']}/{x['n']}"])
    r.table(['策略','运输量 t','原煤 t','剥离 t','清空次数','最低到站 %','完整通过'],rows,[2.5,2.5,2.3,2.4,2.3,2.8,2.2])
    r.p('最低到站SOC先取每次运行中全部实际换电到站事件的最小值，再对20次运行等权平均，以下称最低到站SOC宏平均。它不同于平均到站SOC，也不同于所有事件中仅出现一次的全局最小值；置信区间与配对分析均以运行种子为单位，不把同一班次的到站事件当作独立重复。')
    pair=d['benchmark']['energy_1.0']['paired'][0];batch=pair['metrics']['batch_count'];reduction=-batch['mean']/normal['fixed_0p050']['metrics']['batch_count']['mean']*100
    r.p(f"SS-AMBC相对固定MCF的运输量配对差为{interval(pair['metrics']['total_tons'],0)} t，区间跨零；清空次数减少{reduction:.2f}%。SS-AMBC与D3QN-MCF平均运输量接近，主要区别体现在清空频率，而不是已经证明全面提高生产量。固定MCF相对Basic的配对运输量增量为{interval(d['benchmark']['energy_1.0']['paired'][-1]['metrics']['total_tons'],0)} t。区间均以种子为统计单位，未作多重比较校正。")
    r.image('normal_four_policies.png','图1 正常基准的运输量与清空次数')

    r.heading('三 能耗偏差下的到站电量与完整执行',True)
    r.p('规划倍率0.9表示预计路线消耗低于执行参考10%，并非SOC观测值高估10%。到站未耗尽、操作保留裕度和完整执行是不同指标。到站SOC大于0可作为未耗尽判据，但不自动说明车辆按班末要求返场，也不能代替资源、库存和时间线检查。')
    rows=[]
    for factor in ['0.9','1.0','1.1']:
        for p in ['fixed_0p050','ss_ambc','d3qn_mcf']:
            x=d['benchmark']['energy_'+factor]['policies'][p];m=x['metrics']
            rows.append([factor,NAMES[p],f(m['total_tons']['mean'],0),f(m['swap_arrival_soc_min_pct']['mean'],3),f(m['swap_arrival_soc_mean_pct']['mean'],3),f"{x['physical_complete_passed']}/{x['n']}"])
    r.table(['预计消耗倍率','策略','运输量 t','最低到站宏均 %','平均到站 %','完整通过'],rows,[2.2,2.7,3,3.4,3.2,2.5])
    r.p('三种策略在低估情景下的运输量略高于正常均值，不能解释为低估改善能效：预计消耗偏低放宽了任务准入，同时减少了到站电量裕度，且有车辆在班末保护停留。高估使任务准入更保守，运量降低而到站电量上升。策略之间的差异与输入偏差的影响应分别分析，不能将更高到站SOC本身等同于经济性更优。')
    low=d['benchmark']['energy_0.9']['policies'];rows=[]
    for p,x in low.items():
        m=x['metrics'];z=diag['energy_0.9'][p]
        rows.append([NAMES[p],f(m['swap_arrival_soc_mean_pct']['mean'],3),f(m['swap_arrival_soc_min_pct']['mean'],3),f(z['arrival_global_min_pct'],3),f(m['swap_arrival_soc_p05_pct']['mean'],3),f(m['unreturned_trucks']['mean']),z['nonpositive_arrivals']])
    r.table(['策略','平均到站 %','最低宏均 %','全局最低 %','P5宏均 %','未返场均数','到站≤0'],rows,[2.7,2.4,2.5,2.5,2.5,2.5,1.9])
    r.p('低估情景的三种MCF策略各20次运行均未出现到站SOC≤0，满足到站未耗尽判据。最低到站SOC的宏平均约18.5%，低于19%操作裕度。SS-AMBC与固定MCF的最低到站SOC配对差区间跨零，不能仅据均值的小差别认定一种策略更安全。')
    totals={p:x['stopped_trucks'] for p,x in stopped['summaries']['energy_0.9'].items()};total=sum(totals.values())
    r.p(f"完整执行检查仍记录未返场。三种策略合计{total}次车辆停留均由no_safe_action触发；按停留时刻的实际SOC与路线做事后核查，这些车辆均可在正SOC且班内直达归属停车点，但均不能同时保留19%。因此，这部分结果主要反映估算偏差触及操作底线后，保护规则停止后续任务，不能写成实际电池耗尽或车辆已物理搁浅。该事后可达性没有改变原时间线，也没有补造返场。")
    r.heading('能耗低估的保护停留解释',True)
    r.image('underestimate_minimum_soc_ecdf.png','图2 能耗低估下20次运行最低到站SOC的经验分布',16)
    lowpair=d['benchmark']['energy_0.9']['paired'][0]['metrics']
    r.p(f"低估时SS-AMBC相对固定MCF的平均到站SOC差为{interval(lowpair['swap_arrival_soc_mean_pct'],3)}个百分点，最低到站SOC差为{interval(lowpair['swap_arrival_soc_min_pct'],3)}个百分点。前者表明整体电量分布略有变化，后者尚未支持最不利到站电量存在明确策略差异。全局最低值仅用于描述最不利观测，不以单个极值给策略排序。")
    r.p('从模型实现看，实际到站SOC仅在到站事件发生后用于充电时长和回放，不在先前分配时泄露。当前未返场的直接原因，是保留19%底线的退出规则与任务准入、末班服务之间存在保守边界；它是可解释的操作风险及保护行为，不是电池已经耗尽，也不应简单归因于数据或程序随机错误。如果企业只要求SOC保持正值，需另行定义退出政策并重跑，不能把本轮尚未实际返场的轨迹改写为完成返场。')
    r.p('高估情景到站电量整体更充裕，固定MCF为20/20次完整通过，SS-AMBC为19/20，D3QN-MCF为18/20。少量未完成来自班末换电与返场时限，其中包含一次换电服务延伸到班后，不是SOC耗尽。这提示当前在线服务等待预测与末班收尾仍有边界，不能宣称偏差工况均已完整安全执行。')

    r.heading('四 车队增长与运量趋缓区域',True)
    fx=d['fleet']['fixed_0p050'];ss=d['fleet']['ss_ambc'];rows=[]
    for a,b in zip(fx['points'],ss['points']):
        rows.append([a['truck_count'],f(a['metrics']['total_tons']['mean']/10000),f(b['metrics']['total_tons']['mean']/10000),f(a['metrics']['load_queue_min']['mean']/1000),f(b['metrics']['load_queue_min']['mean']/1000),f"{a['physical_complete_passed']}/5",f"{b['physical_complete_passed']}/5"])
    r.table(['车辆','固定 万t','SS 万t','固定装载等待 千min','SS装载等待 千min','固定通过','SS通过'],rows,[1.3,2.3,2.3,3.6,3.6,2,1.9])
    r.p('固定10台电铲、5座换电站及每站5个名额时，40—140辆之间运量持续增长；140辆后边际增量逐渐下降。约200辆附近观察到的总运量接近平台，同时装载及补能等待上升，部分运行不能完成班末收尾。高车数的运输量没有全部通过完整执行，不能仅按表中最大均值作为推荐。')
    r.p(f"在全部5个探索种子执行通过的配置中，达到各策略已观察到最大平均运量95%的最小扫描规模均为{fx['first_95pct_of_qualified_observed_max_trucks']}辆。该95%阈值是有限扫描的描述性定义，不是经统计证明的唯一数学拐点或经济最优车数，也不是道路交通容量。")
    r.image('fleet_response.png','图3 车队增长下的运输量与换电等待')

    r.heading('五 四维资源关系与配置边界',True)
    r.p('资源网格包含车队60、100、160、220辆，电铲6、8、10台，换电站3、4、5座，每站周转名额3、5、10个。电铲按固定设施清单及约40%采煤、60%剥离选择，站点取固定清单前若干座，因此比较的是既定地理布置下的资源数量组合，不是任意选址优化。')
    grid=d['grid'];qualified=[x for x in grid['groups'] if x['qualified']];best=max(qualified,key=lambda x:x['metrics']['total_tons']['mean'])
    r.p(f"网格中共{len(grid['groups'])}个策略与配置组合，{len(qualified)}个在全部5个探索种子通过完整执行。通过组合中最高平均总运输量为{f(best['metrics']['total_tons']['mean'],0)} t，配置顺序为车辆／电铲／站数／每站名额：{configname(best['configuration'])}，策略为{NAMES[best['policy']]}。这只是探索网格内的候选，后续以新种子检查稳定性。")
    r.image('resource_surface.png','图4 固定10台电铲下车队 站数与周转名额的资源响应',15.2)
    r.p('增加周转名额同时增加初始备用包与独立充电并行能力，并不只是增加仓储位置；站数变化也改变补能距离与工位服务机会。电铲扩容可能使换电站成为瓶颈，而单独增车则可能主要增加等待。因此不宜拟合一个脱离位置、策略与充电假设的固定车铲站比例。')
    r.equation('λ_station≤min{1/6, B/(6+E[t_ch])}',r'\lambda_{\mathrm{station}}\leq\min\left\{\frac{1}{6},\frac{B}{6+\mathbb{E}[t_{\mathrm{ch}}]}\right\}')
    r.p('上述稳态近似以次/min计，分别体现6 min服务工位与B个独立周转名额的限制。以正常MCF策略约43 min平均充电时间估算，约8—9个名额后工位限制可能比库存更突出；具体站点的到站电量、流量和班末条件仍会改变这一转换，不能用全场均值直接确定每站配置。')
    r.heading('资源增加后的边际运量',True)
    rows=[]
    for x in grid['groups']:
        c=x['configuration']
        if x['policy']=='fixed_0p050' and c['truck_count']==160 and ((c['shovel_count']==10 and c['station_count']==5) or (c['battery_packs_per_station']==5 and c['station_count']==5) or (c['shovel_count']==10 and c['battery_packs_per_station']==5)):
            rows.append([configname(c),f(x['metrics']['total_tons']['mean'],0),f"{x['physical_complete_passed']}/5"])
    r.table(['车辆／铲／站／每站名额','固定MCF平均运输量 t','完整通过'],rows,[7,6,4])
    r.p('固定160辆车、5座站、每站5个名额时，电铲由6台增至8台、10台，对应运输量约15.23、20.38、22.80万t，说明少铲条件下继续增车难以发挥作用。固定160辆车、10台铲和每站5个名额时，站数由3增至4、5，平均运量约20.06、20.93、22.80万t，3站配置仅2/5次完整通过，不作为推荐候选。')
    r.p('固定160辆车、10台铲、5座站时，每站名额由3增至5，运量由20.06万t升至22.80万t，且完整执行从0/5改善至5/5；再由5增至10，运量升至23.48万t，增量显著趋缓。此处同时增加备用包和充电并行通道，不能把全部收益解释为单纯增加电池数量。5名额属于中等资源候选，10名额更适合较高运量需求，但是否经济取决于其额外成本。')
    delta=grid['axis_paired_differences'];rows=[]
    labels={'truck_count':'车辆','shovel_count':'电铲','station_count':'换电站','battery_packs_per_station':'周转名额'}
    for axis in labels:
        xx=[x for x in delta if x['axis']==axis and x['both_all_runs_qualified']]
        means=[x['paired_tons_delta']['mean'] for x in xx]
        rows.append([labels[axis],len(xx),f(min(means),0) if means else '—',f(max(means),0) if means else '—'])
    r.table(['只改变的资源','可比相邻组合数','最小运量增量 t','最大运量增量 t'],rows,[4.2,3.6,4.6,4.6])
    r.p('上表是其他资源相同、相邻资源水平之间的种子配对差，只纳入两侧均通过的组合。增量范围跨越不同资源切面，不能作为该资源的独立因果效应；完整分组区间及资源Pareto候选见归档JSON。')

    r.heading('六 独立确认与费用条件',True)
    confirm=d['confirmation']['groups'];configs=sorted({tuple(x['configuration'].values()) for x in confirm});rows=[]
    for config in configs:
        a=next(x for x in confirm if tuple(x['configuration'].values())==config and x['policy']=='fixed_0p050');b=next(x for x in confirm if tuple(x['configuration'].values())==config and x['policy']=='ss_ambc')
        rows.append(['/'.join(map(str,config)),f(a['metrics']['total_tons']['mean']/10000,3),f(b['metrics']['total_tons']['mean']/10000,3),f(a['metrics']['swap_arrival_soc_min_pct']['mean'],3),f(b['metrics']['swap_arrival_soc_min_pct']['mean'],3),f"{a['physical_complete_passed']}/{b['physical_complete_passed']}"])
    r.table(['车辆／铲／站／名额','固定 万t','SS 万t','固定最低 %','SS最低 %','通过 固定/SS'],rows,[4.5,2.3,2.3,2.7,2.7,2.5])
    r.p('候选仅由探索阶段选出，确认阶段使用另外20个种子，不把探索与确认结果合并以缩小区间。探索阶段通过不保证确认阶段仍全部通过；未全部通过的组合在当前推荐规则下排除。补充四策略比较另存crosscheck归档，不用来反向选择或训练学习权重。')
    r.p('上表最后一列为固定MCF和SS-AMBC各自20次中的通过数。160/10/5/10的三种MCF最低到站SOC宏平均均高于21%，但100辆及部分中等资源配置仍接近19%底线。增加补能资源有助于扩大余量，但最低值也受路线、换电时机与事件数量影响，不能把它当作仅由电池数决定的单调指标。')
    r.heading('七 费用与跨策略交叉比较',True)
    r.equation('C=p_E E+H(c_N N+c_S S+c_W W+c_B WB)+c_X X',r'C=p_E E+H\left(c_N N+c_S S+c_W W+c_B W B\right)+c_X X')
    r.p('E为名义容量换算的运行消耗电量，H为班次小时，N、S、W、B依次为车辆、电铲、站数与每站周转名额，X为换电次数。参考费用单位设置为电量1、车时10、铲时100、站时20、名额时2、换电次20，并分别对电量、车时、名额时系数作0.5倍和2倍变化。这些是归一化演示系数，不能写成企业实价、实际利润或已经实现的降本比例。')
    winners=[x for x in d['confirmed_economic_pool']['conditional_cost_winners'] if x['price_profile']=='illustrative_reference'];rows=[]
    for x in winners:
        goal='；'.join(('总量' if k=='total_tons' else '原煤' if k=='coal_tons' else '剥离')+f(v/10000,0)+'万t' for k,v in x['goal'].items());chosen=x['selected']
        rows.append([goal,configname(chosen['configuration']) if chosen else '无合格候选',NAMES[chosen['policy']] if chosen else '—',f(chosen['mean_total_cost'],0) if chosen else '—'])
    r.table(['班次目标','较低费用配置','策略','示例费用单位'],rows,[4.4,5.6,3,4])
    r.p('目标达成要求确认集中每次运行均达到指定总量或分物料目标，并通过完整执行；排序再比较相同计费范围下的平均总费用。排序同时纳入补充验证的Basic与D3QN，但这两种策略只在前三组候选上完成独立确认，不代表四策略已遍历所有配置。费用改变只重新计算归档结果，不重复仿真。样本中20/20通过也不等于未来可靠性100%。')
    r.p('据此，低目标量不宜机械地配置大车队：10万t目标可由40辆车方案承担，15万t目标可由80辆车方案承担；18万t目标的候选为100辆车、10台铲、4座站及每站5名额；20万—21万t目标采用140辆车、10台铲、5座站和每站5名额。以上均指本次已确认候选和示例计费范围，较少车辆配置没有同时遍历更少电铲或全部选址，不能据此断言其设备组合已达到全局最省。')
    r.p('特别要区分备用电池与全场电池：每车自带1块，另加各站初始备用包，因此全场电池总数为N+WB。上述40、80、100、140辆经济候选分别对应65、105、120、165块电池；160/10/5/10对应210块。WB还代表等效独立充电名额，若实际仅扩增库存而没有相应充电能力，不能直接沿用本轮运量。')
    r.p('将电量、车时或周转名额时单价分别减半和加倍后，18万t目标下的最低费用候选仍为100/10/4/5固定MCF。这支持该候选在本次有限价格扰动内较稳定，不代表对任意企业报价都最优。费用临界分析同时保留正的交点；例如固定MCF的40/10/5/5与60/10/4/5，其他系数保持参考值时，车时系数约58.24为两者单位总运量费用交点。交点两侧排序改变，但两者的产出和物料组成不同，仍须先检查目标约束。')
    r.heading('三种MCF的独立交叉确认',True)
    cross=d['crosscheck']['groups'];rows=[]
    for c in sorted({tuple(x['configuration'].values()) for x in cross}):
        values=[]
        for p in ['basic','fixed_0p050','ss_ambc','d3qn_mcf']:
            x=next(x for x in cross+confirm if tuple(x['configuration'].values())==c and x['policy']==p)
            values.append(f(x['metrics']['total_tons']['mean']/10000,3)+f" ({x['physical_complete_passed']}/{x['n']})")
        rows.append(['/'.join(map(str,c)),*values])
    r.table(['配置 车辆／铲／站／名额','Basic 万t','固定 万t','SS 万t','D3QN 万t'],rows,[5.2,2.9,2.9,2.9,3.1])
    r.p('括号为20次完整执行通过数。四策略交叉比较使用相同独立确认种子和配置，避免把旧地图的D3QN结果并入当前对照。费用系数变化后的排序、正的单参数单位运量费用临界值及配对区间均见归档分析；临界值只在其他费用系数固定时成立，原煤与剥离产出组成不同也需分别检查。')
    rows=[]
    for c in sorted({tuple(x['configuration'].values()) for x in cross}):
        for p in ['fixed_0p050','ss_ambc','d3qn_mcf']:
            x=next(x for x in cross+confirm if tuple(x['configuration'].values())==c and x['policy']==p)
            rows.append(['/'.join(map(str,c)),NAMES[p],f(x['metrics']['swap_arrival_soc_mean_pct']['mean'],3),interval(x['metrics']['swap_arrival_soc_min_pct'],3),f"{x['physical_complete_passed']}/20"])
    r.table(['车辆／铲／站／名额','策略','平均到站 %','最低到站宏均及95%区间 %','完整通过'],rows,[4,2.6,2.5,5.9,2])
    highpairs=d['confirmation_paired_by_configuration']['(160, 10, 5, 10)']
    hp=next(x['metrics'] for x in highpairs if x['a']=='d3qn_mcf' and x['b']=='fixed_0p050')
    sp=next(x['metrics'] for x in highpairs if x['a']=='ss_ambc' and x['b']=='d3qn_mcf')
    r.p(f"在160/10/5/10配置，D3QN相对固定MCF的运输量差为{interval(hp['total_tons'],0)} t，最低到站SOC差为{interval(hp['swap_arrival_soc_min_pct'],3)}个百分点；SS相对D3QN的最低到站SOC差为{interval(sp['swap_arrival_soc_min_pct'],3)}个百分点。D3QN的局部运量优势得到该配对区间支持，但最低到站SOC差异尚不明确，不能据SS均值最高就宣称安全性显著优于其他方法。比较未作多重检验校正，也不能推广到未测试资源配置。")

    r.heading('八 论文组织与新旧结果使用',True)
    r.p('扩展道路参数按道路长度计，直接迁移约6.50%、条件性对应迁移约5.06%、相似工况外推约88.43%。模拟高程及新增道路参数构成情景输入，不将历史数据的预测误差改写为扩展矿区全区域实测精度。')
    old=d.get('previous_version_comparison')
    if old:
        rows=[]
        for x in old['comparisons']:
            m=x['metrics'];rows.append([NAMES[x['policy']],f(m['total_tons']['previous_mean'],0),f(m['total_tons']['current_mean'],0),f(m['completed_trips']['previous_mean']),f(m['completed_trips']['current_mean'])])
        r.table(['策略','V2运输量 t','V3运输量 t','V2趟次','V3趟次'],rows,[2.7,3.6,3.6,3.6,3.5])
        r.p('V2为混合名义100 t与60 t车队、850／620 kWh换算、9 min换电和固定60 min恢复；V3为统一145、800 kWh、6 min及SOC线性充电，退出底线也统一为19%。固定MCF与SS-AMBC完成趟次变化较小，而吨位增加主要受车型载荷组成变化影响。不能写成“只改充电模型使运量提高约20%”。旧820次不改名、不重标为本轮结果。')
    r.p('第三章保留历史数据和切片能耗、时间的标定与验证，不新增能耗预测算法。第四章在换电资源模型中替换固定周转公式，补充到站事件、工位服务与充电名额的时序。第五章依次安排四策略比较、偏差下的SOC分布、车队增长、资源组合及条件性费用；第六章以同版本软件展示流程；摘要与结论只引用当前版本已完成的数据。')
    r.p(f"可用于正文的概括为：在扩展矿区情景中，本文采用实际到站电量驱动的线性电池周转模型，比较规则、固定窗口及两类冻结学习型清空策略。正常工况四种策略均通过执行检查，SS-AMBC相对固定窗口减少约{reduction:.2f}%的清空调用，运输量配对差区间跨零。车队增长试验显示，资源固定时运输量随加车逐渐趋缓，继续增加车辆主要扩大等待与收尾压力。通过多维资源配置及独立种子确认，可以在运量、物料目标和费用条件下筛选候选方案。")
    r.p('偏差部分建议表述为：规划能耗低估降低了实际到站电量，但未观察到到站电量耗尽。操作裕度不足会触发保护停留，故进一步区分到站未耗尽与全流程完成，并结合未返场车辆和保护触发位置解释结果。对班末队列造成的少量未完成保留检查记录，不将其包装为全工况安全保证。')
    r.p('结果适用性同时受路网外推、名义载荷、服务时间、充电并行和固定设施位置约束。当前没有独立道路拥堵容量、整站功率上限或新矿实测验证，不将有限网格候选写成连续高维空间的唯一全局最优拐点。')

    r.heading('可直接用于论文的结果表述',True)
    r.p('策略比较：在100辆车、10台电铲、5座换电站及每站5个电池周转名额的正常基准下，固定窗口MCF、SS-AMBC与D3QN-MCF的平均总运输量分别为18.752、18.648和18.646万t，最低到站SOC宏平均分别为19.262%、19.231%和19.270%，各策略20次运行均完成执行检查。SS-AMBC相对固定窗口的运输量配对差95%置信区间跨零，清空次数减少28.50%，体现了减少调用频率的作用；这一结果不等同于已经证明实际运行时间或企业费用同步降低。')
    r.p('独立确认：在160辆车、10台电铲、5座换电站和每站10个周转名额条件下，固定窗口MCF、SS-AMBC与D3QN-MCF平均运输量分别为23.441、23.329和23.517万t，最低到站SOC宏平均分别为21.756%、22.562%和21.966%，均20/20次完成执行。D3QN-MCF相对固定窗口的平均运输量增加760 t，种子配对95%置信区间为[165，1355] t。三种策略的最低到站SOC配对差异尚未显示明确优势，说明运量表现与电量裕度需要联合评价。')
    r.p('资源配置：在电铲、换电站与周转资源固定时，增加车辆能够提高总运输量，但其边际贡献逐渐下降。当前扫描中140辆车达到各策略全通过探索候选最大平均运量的95%，继续加车主要增加排队与班末收尾压力。该结果揭示了既定路网和服务配置下的资源匹配区间，并非道路交通容量或连续资源空间的唯一拐点。增加电铲能够缓解装载限制，增加站点与周转名额能够改善补能供给，但收益受到其他资源约束，不能采用固定车铲站比替代情景计算。')
    r.p('经济评价：采用归一化费用参数，并要求独立确认中每次运行均完成执行且满足目标时，18万t班次目标对应的较低费用候选为100辆车、10台电铲、4座换电站及每站5个周转名额的固定窗口MCF方案；20万至21万t目标对应140辆车、10台电铲、5座换电站及每站5个名额的SS-AMBC方案。由此表明，经济配置应先满足运量与物料约束，再在共同计费范围内比较成本，而不是单纯选取最大车队或最高平均运量。结论限于本次候选集及计费假设，不代表企业实际最低成本。')
    r.p('偏差与安全评价：在预计消耗低估10%的情景中，三种MCF策略各20次运行均未出现到站SOC非正值，最低到站SOC宏平均约18.5%。部分车辆因19%操作保留底线而停止后续行动，事后核查显示其仍可在正SOC且班内直接返场。因此，本文将到站未耗尽、操作保留裕度和全流程完成分别报告，避免将保护停留误判为电池耗尽，也不将事后可达性视为已经执行的返场。')

    r.heading('九 复现与交付核查',True)
    r.p('充电恢复可延续至班后，不等同于车辆服务越班；车辆执行与返场须在班内完成。平均充电时间统计已安排的周转过程，不只统计班内已充完的电池。本研究采用初始满电库存的21 h单班次情景，不据此直接宣布连续多班次的稳态运行能力。')
    r.p('每次运行保存模型与配置哈希、种子、指标、两类检查及压缩回放。压缩前后执行记录逐项一致，并在展开后再次调用独立审计。费用、统计与图表由归档结果计算，未补造成功记录。短班次程序验证、网页算例和安装包验证均与正式试验分开。')
    if d.get('swap_count_boundary_diagnostics'):
        r.p('班末计数另作边界核查：内核按严格班末时刻记录完成换电，回放检查使用0.01 min容差，可能多计入极少量刚越班的服务。相关明细保留在分析JSON，不将这一计数差异额外当成耗尽或资源冲突；同时检查该运行是否另有未返场。原始检查记录不改写。')
    r.table(['文件或入口','用途'],[['run_study.py 与 run_remaining.py','按阶段执行 可续跑 相同输入复用已存结果'],['results/*_manifest_*.json','完整设计清单 冻结模型与种子'],['results/runs 与 results/replays','逐次结果 无损压缩回放'],['results/analysis/study_analysis.json','种子级统计 资源响应 条件性费用候选'],['stopped_truck_diagnostics.json','保护停留的事后可达性 非新增救援运行'],['使用说明.md 与 接口增补说明.md','软件入口 数据字段 参数和结果边界'],['tests 与 packaged_app_test.json','线性公式 信息边界 回放和软件一致性测试']],[6.5,10.5])
    r.p(f"研究模型SHA256：{d['model_sha256']}。本轮{d['unique_runs']}次唯一归档运行中，完整执行通过{d['unique_physical_passes']}次，操作裕度通过{d['unique_margin_passes']}次；该总数混合了正常、偏差及大资源压力任务，只作归档核对，不作为正常工况成功率。")
    r.p('原地图、V2冻结参数与旧结果按保存清单核对，均不覆盖。软件与研究脚本比较相同模型标识、四策略生产指标与检查结果；机器计时不作为可复现生产指标。若后续调整载荷、充电功率分配或返场政策，应生成新模型版本并重跑受影响的正式比较。')
    args.out.parent.mkdir(parents=True,exist_ok=True);r.doc.save(args.out)
    (args.out.parent/'线性充电与资源配置实验分析报告.md').write_text('\n'.join(r.lines),encoding='utf-8')
    print(json.dumps({'docx':str(args.out),'paragraphs':len(r.doc.paragraphs),'tables':len(r.doc.tables)},ensure_ascii=False))

if __name__=='__main__':main()

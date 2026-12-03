"""Final Word report from frozen completed results. Bundled Python only."""
from pathlib import Path
import json,math,statistics as st,hashlib
from PIL import Image,ImageDraw,ImageFont
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/SSAMBCB固定种子分工况优化_20261023')
R=DEST/'实验归档';OUT=DEST/'SS-AMBC-B分工况优化与固定种子比较分析报告.docx'
LABEL={'new':'分工况优化B','alns':'ALNS','ga':'GA','fixed_1min':'固定1 min MCF','ss_ambc_b':'原SS-AMBC-B'}
CASE={'mixed':'煤剥混合','spoil':'全剥离'};ORDER=list(LABEL)
FONT='C:/Windows/Fonts/msyh.ttc'
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def f(v,n=1):return '—' if v is None else f'{v:,.{n}f}'
def signed(v,n=1):return '—' if v is None else f'{v:+,.{n}f}'
def ci(v,scale=1):return f"[{signed(v[0]/scale)}, {signed(v[1]/scale)}]"
def pvalue(v):return '—' if v is None else '<0.0001' if v<.0001 else f'{v:.4f}'

def figures(a):
    out=DEST/'图表';out.mkdir(exist_ok=True)
    font=lambda n:ImageFont.truetype(FONT,n)
    im=Image.new('RGB',(2000,1060),'white');d=ImageDraw.Draw(im)
    d.text((70,25),'新方法相对归档基线的配对运量差及95%区间',font=font(42),fill='black')
    colors=['#1f5f85','#568a75','#7b668c']
    for panel,case in enumerate(['mixed','spoil']):
        x0=120+panel*990;y0=180;w=810
        rows=[a['cases'][case]['comparisons'][m]['total_tons'] for m in ['alns','ga','fixed_1min']]
        lo=min(0,min(r['ci95'][0]/1000 for r in rows));hi=max(0,max(r['ci95'][1]/1000 for r in rows))
        span=max(1,hi-lo);lo-=.12*span;hi+=.12*span
        x=lambda v:x0+(v-lo)/(hi-lo)*w
        d.text((x0,y0-70),CASE[case],font=font(36),fill='black')
        for tick in range(6):
            value=lo+(hi-lo)*tick/5;xx=x(value)
            d.line((xx,y0,xx,840),fill='#e4e7ea',width=2)
            d.text((xx-40,855),f'{value:.1f}',font=font(32),fill='#333333')
        d.line((x(0),y0,x(0),840),fill='#555555',width=3)
        for i,(m,row) in enumerate(zip(['alns','ga','fixed_1min'],rows)):
            yy=290+i*205;lower,upper=[v/1000 for v in row['ci95']];mid=row['difference']/1000
            d.text((x0,yy-90),LABEL[m],font=font(34),fill='black')
            d.line((x(lower),yy,x(upper),yy),fill=colors[i],width=7)
            for vv in [lower,upper]:d.line((x(vv),yy-18,x(vv),yy+18),fill=colors[i],width=5)
            d.ellipse((x(mid)-11,yy-11,x(mid)+11,yy+11),fill=colors[i])
            d.text((x0,yy+35),f"差值 {mid:+.2f} 千t  区间 [{lower:+.2f}, {upper:+.2f}]",font=font(32),fill='#333333')
        d.text((x0+190,930),'新方法减基线运量  千t',font=font(34),fill='black')
    im.save(out/'paired_tonnage.png',dpi=(300,300))
    im=Image.new('RGB',(2000,1080),'white');d=ImageDraw.Draw(im)
    d.text((70,25),'每次运行最低到站SOC的20种子分布',font=font(42),fill='black')
    for panel,case in enumerate(['mixed','spoil']):
        x0=140+panel*990;y0=160;w=800;bottom=865;top=210
        allv=[r['kpi']['swap_arrival_soc_min_pct'] for m in ORDER for r in a['cases'][case]['groups'][m]]
        low=math.floor(min(allv)-1);high=math.ceil(max(allv)+1)
        def y(value):return bottom-(value-low)/(high-low)*(bottom-top)
        d.text((x0,y0-55),CASE[case],font=font(36),fill='black')
        for j in range(6):
            value=low+(high-low)*j/5;yy=y(value)
            d.line((x0,yy,x0+w,yy),fill='#e5e8eb',width=2)
            d.text((x0-90,yy-17),f'{value:.1f}',font=font(32),fill='#333333')
        for i,m in enumerate(ORDER):
            values=sorted(r['kpi']['swap_arrival_soc_min_pct'] for r in a['cases'][case]['groups'][m])
            def quant(p):
                at=(len(values)-1)*p;left=int(at);right=min(left+1,len(values)-1)
                return values[left]+(values[right]-values[left])*(at-left)
            q1,med,q3=quant(.25),quant(.5),quant(.75);xx=x0+85+i*155
            color='#235f86' if m=='new' else '#738496'
            d.line((xx,y(min(values)),xx,y(max(values))),fill=color,width=4)
            d.rectangle((xx-35,y(q3),xx+35,y(q1)),fill='#e5eff5',outline=color,width=4)
            d.line((xx-35,y(med),xx+35,y(med)),fill=color,width=5)
            for j,value in enumerate(values):
                jitter=((j*7)%13-6)*3
                d.ellipse((xx+jitter-4,y(value)-4,xx+jitter+4,y(value)+4),fill=color)
            short={'new':'优化B','alns':'ALNS','ga':'GA','fixed_1min':'固定1min','ss_ambc_b':'原B'}[m]
            label_font=font(32)
            d.text((xx-d.textlength(short,font=label_font)/2,900),short,font=label_font,fill='black')
    d.text((400,990),'纵轴为SOC百分点  每个点代表一次运行',font=font(34),fill='black')
    im.save(out/'minimum_arrival_soc.png',dpi=(300,300))
    return out

def main():
    a=read(R/'analysis.json');assert a['new_formal_runs']==40 and a['baseline_new_runs']==0
    pics=figures(a);d=Document();sec=d.sections[0]
    sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    sec.top_margin=sec.bottom_margin=Inches(.65);sec.left_margin=sec.right_margin=Inches(.7)
    for style in d.styles:
        props=style.element.find(qn('w:pPr'))
        if props is not None:
            for border in list(props.findall(qn('w:pBdr'))):props.remove(border)
    for name,size in [('Normal',11),('Title',19),('Heading 1',14),('Heading 2',12),('Caption',10)]:
        style=d.styles[name];style.font.name='Calibri';style.font.size=Pt(size);style.font.color.rgb=RGBColor(0,0,0)
        style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
        style.paragraph_format.space_after=Pt(7)
    d.styles['Normal'].paragraph_format.line_spacing=1.13
    d.core_properties.title='SS AMBC B分工况优化与固定种子比较分析报告';d.core_properties.author=''
    page=sec.footer.paragraphs[0];page.alignment=WD_ALIGN_PARAGRAPH.CENTER
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');page._p.append(field)
    def p(text):d.add_paragraph(text)
    def h(text,new=False):
        if new and text.startswith(('二 ','三 ')):d.add_page_break()
        d.add_heading(text,1)
    def table(headers,rows,widths=None):
        widths=widths or [7.1/len(headers)]*len(headers)
        t=d.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
        for col,width in zip(t.columns,widths):col.width=Inches(width)
        props=t._tbl.tblPr;borders=OxmlElement('w:tblBorders')
        for side in ['top','left','bottom','right','insideH','insideV']:
            e=OxmlElement('w:'+side);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'5');e.set(qn('w:color'),'D9D9D9');borders.append(e)
        props.append(borders)
        for j,(row,values) in enumerate([(t.rows[0],headers)]+[(t.add_row(),r) for r in rows]):
            if j==0:
                repeat=OxmlElement('w:tblHeader');row._tr.get_or_add_trPr().append(repeat)
            for i,(cell,value) in enumerate(zip(row.cells,values)):
                cell.width=Inches(widths[i]);cell.text=str(value);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                cp=cell._tc.get_or_add_tcPr();margin=OxmlElement('w:tcMar')
                for side in ['top','bottom','left','right']:
                    e=OxmlElement('w:'+side);e.set(qn('w:w'),'75');e.set(qn('w:type'),'dxa');margin.append(e)
                cp.append(margin)
                if j==0 or j%2==0:
                    shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'E5EDF3' if j==0 else 'F5F7F9');cp.append(shade)
                for pp in cell.paragraphs:
                    pp.alignment=WD_ALIGN_PARAGRAPH.LEFT if i==0 else WD_ALIGN_PARAGRAPH.CENTER
                    pp.paragraph_format.space_after=Pt(2);pp.paragraph_format.line_spacing=1.04
                    for run in pp.runs:run.font.size=Pt(9.5);run.font.bold=(j==0)
        d.add_paragraph().paragraph_format.space_after=Pt(1)
        return t
    def m(case,method,key):return a['cases'][case]['summary'][method]['mean'][key]
    def delta(case,method,key='total_tons'):return a['cases'][case]['comparisons'][method][key]
    def pct(v):return signed(v,2)+'%'

    d.add_paragraph('SS AMBC B分工况优化与固定种子比较分析报告','Title')
    p('本报告比较煤剥混合与全剥离工况下的SS-AMBC-B参数配置，重点评价运输量、最低到站SOC、等待、换电、空驶和示例单位费用。两种工况均为100辆电动矿卡、10台电铲、5座换电站、每站5个电池周转名额，班次1260 min。ALNS、GA和固定1分钟MCF仅复用既有归档。')
    h('一 主要结论')
    for case in CASE:
        c=a['cases'][case];sel=c['selection']['candidate'];mnew=m(case,'new','total_tons')
        wins=[LABEL[z] for z in ['alns','ga','fixed_1min'] if delta(case,z)['difference']>0]
        losses=[LABEL[z] for z in ['alns','ga','fixed_1min'] if delta(case,z)['difference']<=0]
        text=f"{CASE[case]}选择{sel['id']}配置，前瞻生产循环数为{sel['method']['preview_cycles']}，20次运行平均总运输量为{f(mnew,0)} t。"
        if wins:text+='相对'+ '、'.join(wins)+'的平均运量较高。'
        if losses:text+='相对'+ '、'.join(losses)+'未取得平均运量优势。'
        text+=f"相对ALNS的配对差为{signed(delta(case,'alns')['difference'],0)} t，95%区间为{ci(delta(case,'alns')['ci95'])} t。"
        text+=f"示例单位费用为{f(m(case,'new','unit_example_cost'),4)}，相对ALNS变化{pct(delta(case,'alns','unit_example_cost')['percent'])}。"
        if delta(case,'alns','unit_example_cost')['difference']>0:
            text+='因此运量优势伴随更高单位费用，不能将该配置直接称为最经济。'
        p(text)
    table(['工况','选定配置','运量 千t','对ALNS','对GA','对固定MCF'],[
      [CASE[c],a['cases'][c]['selection']['candidate']['id'],f(m(c,'new','total_tons')/1000,2),
       pct(delta(c,'alns')['percent']),pct(delta(c,'ga')['percent']),pct(delta(c,'fixed_1min')['percent'])] for c in CASE],
      [1.0,.75,1.05,1.1,1.1,1.65])
    p('分工况配置意味着在相同框架中选择前瞻模块及其参数，并不意味着两种工况使用相同参数。前瞻深度变化属于显式模块配置，不应在论文中写成仅调整两个标量；本轮也没有重新训练D3QN。费用结论需要结合采煤与剥离完成量，不能把减少采煤导致的费用变化直接解释为综合降本。')
    qualified=all(a['cases'][c]['summary']['new']['audits']==20 and all(
        delta(c,z)['difference']>0 and delta(c,z).get('p_holm',1)<.05
        for z in ['alns','ga','fixed_1min']) for c in CASE)
    if qualified:
        p('按照本轮既定比较目标，选定配置在两个工况中均通过20次审计，并分别高于ALNS、GA和固定1分钟MCF，六项主要运量比较经Holm校正后仍有统计支持。因此可将其作为论文的分工况配置方案，但不据此宣称达到系统运力上限。本轮未重新比较立即MCF，也不把超过立即MCF作为验收条件。')
    else:
        p('是否满足论文最终方法的比较目标，应逐工况核对ALNS、GA和固定1分钟MCF的配对差及审计结果，不能仅凭探索阶段最好均值决定。未取得优势的项目在下表及结果章节保留。本轮未重新比较立即MCF，也不把超过立即MCF作为验收条件。')
    p('固定20个种子此前已经被查看，因而本轮属于固定样本上的配对比较，不是全新独立确认。参数选择不使用这20次运行的输出；下文将验证集选择与固定种子结果分开叙述。')

    h('二 实验协议与方法边界',True)
    table(['项目','本轮设置'],[
      ['筛选及验证','探索20883001至20883003；独立于最终对比集的验证20884001至20884005'],
      ['固定对比','20885001至20885020，两种工况各20次；只运行选定的新方法'],
      ['车辆与补能','统一电牛145、800 kWh；基准换电6 min；0%充至100%的线性参考时间75 min'],
      ['道路波动','实际倍率±10%均匀波动；道路点预测采用独立随机场的±5%波动'],
      ['能耗及服务','路线能耗预测±10%；装载、卸载和换电服务各±10%三角分布'],
      ['本轮不加入','SOC观测误差、随机充电误差、设备故障、站点停运和封路'],
      ['执行边界','保留完整任务链、SOC、库存、固定归属停车点及返场约束；不启用理想真实状态预检'],
      ['基线','ALNS、GA、固定1分钟MCF、原SS-AMBC-B均直接读取六策略正式归档']],[1.2,5.55])
    p('调度器只能使用当前观测、公开预约和点预测，不能读取未来实际道路或服务扰动。新方法与归档基线的物理模型标识一致；本轮只改变调度参数与前瞻模块配置，不修改物理执行器、返场保护或独立审计标准。')
    p('道路扰动按路线与5 min时间段生成，预测场与执行场分离；相同路线和时段并不被写成每辆车独立重新抽样。能耗预测偏差按冻结的路线身份生成。环境随机场与搜索或学习组件的随机数分离，各方法使用相同规则与外部种子，但决策改变出发时刻后，经历的实际事件顺序可以不同。')
    if a.get('equivalence_verification'):
        p('实现层对同一公开状态下重复计算的资源价格进行了缓存，未改变评分公式、候选规则或约束。短班次前后回放的车辆初态、时间线、生产、补能、返场与资源记录一致，另在非零瓶颈权重下逐次核对缓存评分与原公式相等。该实现优化不作为运输量提升的独立贡献。')
    p('短前瞻配置沿用原B的任务候选和瓶颈代价；任务链配置复用此前形成的完整任务链候选、到达时刻感知MCF、持续意向日历和有限任务交换。二者共用D3QN触发入口、MCF分配接口和公共执行保护。公开协同机会存在时，可向等待动作的Q值加入冻结偏置；这属于触发校准，不是重新学习。')
    p('前瞻深度0表示不追加后续生产循环，不表示省略当前运输、补能或返场的完整任务链约束。新方法的事件回放重新独立审计；基线复用归档审计结论，并核对其结果文件与回放哈希，不再次执行基线策略。')
    p('候选搜索严格限定为预先写入设计文件的六组配置。每组使用三个探索种子，前两组再用五个验证种子评价；按审计合格比例、平均总运量、采煤量和示例单位费用顺序选择。最终参数先冻结，再运行固定20个种子，不围绕最终排名继续扩展搜索。')

    h('三 分工况参数与独立验证',True)
    for case in CASE:
        c=a['cases'][case];design=read(R/case/'design.json')
        d.add_heading(CASE[case]+'参数配置',2)
        rows=[]
        for x in design['candidates']:
            cfg=x['config'];q=x['method'];score=c['tuning']['screen'][x['id']]
            rows.append([x['id'],q['preview_cycles'],f(cfg['force_swap_soc'],0)+' / '+f(cfg['preventive_swap_soc'],0),
              f(cfg['alpha'],2)+' / '+f(cfg['beta'],2),f(cfg['batch_window_min'],2),f(q['cohort_bonus'],2),f(score['tons']/1000,2)])
        table(['配置','前瞻','换电阈值','α / β','窗口 min','Q偏置','探索 千t'],rows,[.55,.5,1.15,1.1,.85,.8,1.2])
        chosen=c['selection']['candidate'];score=c['selection']['rank']
        table(['验证候选','运量 t','采煤 t','剥离 t','换电次数','审计'],[
          [name,f(z['tons'],0),f(z['coal'],0),f(z['spoil'],0),f(z['swaps']),f"{z['audits']}/{z['n']}"]
          for name,z in c['tuning']['validation'].items()],[.8,1.2,1.1,1.15,1.1,.8])
        p(f"{CASE[case]}最终冻结{chosen['id']}。验证平均运量为{f(score[1],0)} t，配置的前瞻深度为{chosen['method']['preview_cycles']}；强制换电与预防性换电阈值分别为{f(chosen['config']['force_swap_soc'],0)}和{f(chosen['config']['preventive_swap_soc'],0)}个SOC百分点。验证结果只用于选择配置，不以验证集的最优差值作为最终提升结论。")
    p('表中的α为可避免断供收益权重，β为下游资源压力权重。任务链配置将二者作为同尺度时间代价进入有界次级评分；短前瞻配置保留原B的边际代价形式。Q偏置只在多车请求或公开承诺工作存在时作用于等待动作。探索及验证中与既有完整波动配置完全一致的运行可以复用，来源均保存在归档索引。')
    mixed_choice=a['cases']['mixed']['selection']['candidate']
    spoil_choice=a['cases']['spoil']['selection']['candidate']
    p(f"两个工况的验证选择不同：煤剥混合采用{mixed_choice['id']}，全剥离采用{spoil_choice['id']}。当采煤与剥离并存时，可选装卸路径、后续补能位置及任务延续价值更为异质，前瞻配置能够把当前动作与后续生产机会一起评价。全剥离的候选结构相对集中，本轮验证反而选择短前瞻及较早换电。这个结果说明额外前瞻并非在所有配置下都自动增产；由于候选组同时改变多项参数，以上属于与验证结果相容的机制解释，不是单因素因果结论。")
    p('软件可将两套冻结参数登记为煤剥混合和全剥离场景配置，在运行前由用户明确工况并加载对应版本，不根据已经产生的测试运量切换策略。该做法仍是一套调度框架的配置化使用，尚不等于已经学习出可适应任意煤剥比例的统一策略。新增矿区或不同资源规模也不能无验证地继承本轮结论。')

    for case in CASE:
        c=a['cases'][case]
        h('四 煤剥混合工况运输表现' if case=='mixed' else '五 全剥离工况运输表现',True)
        table(['方法','总量 千t','采煤 千t','剥离 千t','趟次','电铲利用率'],[
          [LABEL[z],f(m(case,z,'total_tons')/1000,2),f(m(case,z,'coal_tons')/1000,2),
           f(m(case,z,'spoil_tons')/1000,2),f(m(case,z,'completed_trips'),1),f(m(case,z,'avg_shovel_utilization_pct'),2)+'%']
          for z in ORDER],[1.7,1.0,1.0,1.0,.8,1.25])
        table(['比较对象','配对差 t','变化','95%区间 t','Holm校正p'],[
          [LABEL[z],signed(delta(case,z)['difference'],0),pct(delta(case,z)['percent']),ci(delta(case,z)['ci95']),
           pvalue(delta(case,z).get('p_holm'))] for z in ['alns','ga','fixed_1min']],[1.55,1.,.85,2.3,1.05])
        for z in ['alns']:
            diff=delta(case,z);guard=c['economic_guard'][z]
            text=f"相对{LABEL[z]}，总运量的20种子平均差为{signed(diff['difference'],0)} t（{pct(diff['percent'])}），其中{diff['positive_pairs']}个种子高于对照、{diff['zero_pairs']}个持平、{diff['negative_pairs']}个低于对照。"
            if case=='mixed':text+=f"采煤平均差为{signed(delta(case,z,'coal_tons')['difference'],0)} t，剥离平均差为{signed(delta(case,z,'spoil_tons')['difference'],0)} t。"
            text+=f"示例单位费用变化为{pct(delta(case,z,'unit_example_cost')['percent'])}。"
            if not guard['coal_noninferior_descriptive'] or not guard['spoil_noninferior_descriptive']:
                text+='两类完成量并未同时保持不减，因此该费用变化只适用于本次任务构成，不能表述为同任务结构下的综合降本。'
            p(text)
        old=c['prior_r14'];diff=m(case,'new','total_tons')-old['total_tons']
        p(f"作为补充，既有R14任务链版在相同固定种子上的平均总运量为{f(old['total_tons'],0)} t，采煤{f(old['coal_tons'],0)} t、剥离{f(old['spoil_tons'],0)} t；本轮新方法与其总量差为{signed(diff,0)} t。此前较强版本保留，不以版本号更新代替性能判断。此项为补充描述，不属于三项主要比较的Holm检验族。")
        p('主要统计以一次完整种子运行作为单位，而不是把运输趟次或相邻道路切片视为独立样本。两个工况对三种目标基线的六项总运量比较统一进行Holm校正；区间跨零不表示方法等效，区间不跨零也不自动证明跨矿区泛化。')
    d.add_picture(str(pics/'paired_tonnage.png'),width=Inches(7.0))
    d.paragraphs[-1].paragraph_format.keep_with_next=True
    d.add_paragraph('图1 固定20个种子上的配对运量差',style='Caption')

    h('六 最低到站SOC与执行安全',True)
    for case in CASE:
        d.add_heading(CASE[case],2)
        table(['方法','到站均值','最低值均值','最低值中位数','20次最差值','审计'],[
          [LABEL[z],f(m(case,z,'swap_arrival_soc_mean_pct'),2),
           f(a['cases'][case]['summary'][z]['min_arrival_distribution']['mean'],2),
           f(a['cases'][case]['summary'][z]['min_arrival_distribution']['median'],2),
           f(a['cases'][case]['summary'][z]['min_arrival_distribution']['minimum'],2),
           f"{a['cases'][case]['summary'][z]['audits']}/20"] for z in ORDER],[1.7,1.,1.05,1.15,1.1,.75])
    p('SOC均以百分点表示。“到站均值”是每次运行全部换电到站SOC均值的20次平均；“最低值均值”先取每次运行的最低到站SOC，再在20个种子间平均；“20次最差值”则是所有运行最低值中的最小值。三者不能混称为同一个最低SOC指标。')
    p('较高的到站SOC说明保留了更大能量裕度，但不能单独判定策略更优。强制换电阈值提高可能增加补能频率或减少可用运输机会，须与运量、换电次数和排队代价共同评价。审计结论保持原有SOC、资源预约、换电库存及返场要求，不在观察结果后放宽标准，也不剔除不合格运行。')
    for case in CASE:
        p(f"{CASE[case]}中新方法每次运行的既有执行层修复平均为{f(m(case,'new','post_assignment_repairs'))}次，ALNS为{f(m(case,'alns','post_assignment_repairs'))}次。最终审计通过反映调度与公共执行保护共同作用后的结果，不能据此认为所有原始候选从未出现预测偏差。")
    for case in CASE:
        p(f"{CASE[case]}中，新方法平均充电周转时间为{f(m(case,'new','charging_minutes_mean'),2)} min，ALNS为{f(m(case,'alns','charging_minutes_mean'),2)} min。在线性充电假设下，到站SOC平均提高1个百分点，对应参考充电时间减少0.75 min；但更多的换电也会占用工位。该关系说明换电时机需要同时考虑可用电量、工位和电池周转，不能只比较某一个SOC阈值，也不能写成实测充电规律。")
    p('当前按周转名额独立恢复可用电池，未另外优化站内共享充电总功率或恒流恒压过程。因此库存周转与费用结论依赖本轮线性情景假设，现场应用前仍需结合具体站点的充电能力和计费口径校核。')
    d.add_picture(str(pics/'minimum_arrival_soc.png'),width=Inches(7.0))
    d.paragraphs[-1].paragraph_format.keep_with_next=True
    d.add_paragraph('图2 运行级最低到站SOC分布',style='Caption')

    h('七 等待空驶换电与返场',True)
    for case in CASE:
        d.add_heading(CASE[case],2)
        table(['方法','装载等待','卸载等待','换电等待','调度滞留','换电次数','空驶 km'],[
          [LABEL[z],f(m(case,z,'load_queue_min')/1000,2),f(m(case,z,'dump_queue_min')/1000,2),
           f(m(case,z,'swap_queue_min')/1000,2),f(m(case,z,'dispatch_hold_min')/1000,2),
           f(m(case,z,'swap_count')),f(m(case,z,'empty_distance_km'),0)] for z in ORDER],
          [1.65,.85,.85,.85,.85,.8,1.05])
        p('四类等待与滞留均为车队累计时间，表中单位为千车分钟；换电次数和空驶里程为20次运行的平均。排队降低可能来自协调改善，也可能来自运输量下降，因此需要同时检查单位运量空驶与生产完成量。')
        table(['方法','1170 min前返场车辆','平均返场时刻 min','末90 min换电后无生产次数','示例单位费用'],[
          [LABEL[z],f(m(case,z,'returns_before1170')),f(m(case,z,'mean_return_clock')),
           f(m(case,z,'late_zero_job_swaps')),f(m(case,z,'unit_example_cost'),4)] for z in ORDER],[1.65,1.35,1.35,1.45,1.0])
        p(f"按产出归一化，新方法每千吨空驶{f(m(case,'new','empty_km_per_kt'),2)} km，ALNS为{f(m(case,'alns','empty_km_per_kt'),2)} km；每千吨换电{f(m(case,'new','swaps_per_kt'),2)}次，ALNS为{f(m(case,'alns','swaps_per_kt'),2)}次。包括调度滞留的每趟平均等待为{f(m(case,'new','wait_min_per_trip'),2)} min，ALNS为{f(m(case,'alns','wait_min_per_trip'),2)} min。累计值反映系统总负担，归一化值反映单位运输效率，两者结合解释，不能仅凭其中一个判断优劣。")
        if case=='mixed':
            p(f"煤剥混合的变化表现为路线组织与等待位置重新分配：相对ALNS，空驶总量减少{f(abs(delta(case,'alns','empty_distance_km')['difference']),0)} km，换电排队由{f(m(case,'alns','swap_queue_min'),0)}降至{f(m(case,'new','swap_queue_min'),0)}车分钟，调度滞留也有所下降；但装载与卸载等待同时上升，每趟总等待并未降低。结合采煤、剥离均增加及电铲平均利用率提高，更合理的解释是有效运输及服务衔接改善，而不是所有排队都被消除。")
        else:
            p(f"全剥离中新方法的装载等待与卸载等待均低于ALNS，调度滞留为零，电铲平均利用率达到{f(m(case,'new','avg_shovel_utilization_pct'),2)}%；但换电排队由{f(m(case,'alns','swap_queue_min'),0)}增至{f(m(case,'new','swap_queue_min'),0)}车分钟，资源竞争明显向补能环节集中。到站SOC均值由{f(m(case,'alns','swap_arrival_soc_mean_pct'),2)}%提高至{f(m(case,'new','swap_arrival_soc_mean_pct'),2)}%，单次充电周转缩短，却伴随换电次数增加{f(delta(case,'alns','swap_count')['percent'],2)}%和单位运量空驶增加。较早换电支持了更高运输量，但也带来额外服务及运行费用，不能写成全面降本。")
            p(f"两种策略在1170 min以前返场的车辆平均数均为{f(m(case,'new','returns_before1170'))}和{f(m(case,'alns','returns_before1170'))}，但新方法平均返场时刻为{f(m(case,'new','mean_return_clock'),1)} min，早于ALNS的{f(m(case,'alns','mean_return_clock'),1)} min。班末继续安排任务仍受完整任务链与能量可行性约束，不能仅以返场较早判定保护错误，也不能据当前运量认定系统已达到容量上限。")
    p('“1170 min前返场车辆”是描述性班末指标，不等于违规返场或不合理退出。“末90 min换电后无生产”统计换电结束后、下一次换电或班末之前未完成生产任务的事件，可能包含必要的安全补能。不能为减少这一指标而删除安全约束。')
    p('示例单位费用采用统一参数：折算电量每kWh计1个费用单位，换电服务每次20个费用单位，100/10/5/5配置的班次资源占用合计45,150个费用单位，再按完成运输吨位归一化。折算电量由800 kWh名义容量换算，不是现场电表实测；费用也不是企业实际利润。不同采煤与剥离构成下的单位费用只能作条件性比较。')
    table(['工况与方法','费用合计','折算电耗费用','换电费用','资源占用费用'],[
      [CASE[c]+' '+LABEL[z],f(m(c,z,'total_example_cost'),0),f(m(c,z,'energy_example_cost'),0),
       f(m(c,z,'swap_example_cost'),0),'45,150'] for c in CASE for z in ['new','alns']],[2.0,1.25,1.4,1.15,1.2])
    p('资源数量和班次不变时，资源占用费用保持相同；若总运输量提高，该固定项被更多产出分摊。总费用可以因增加有效运输而上升，同时单位费用下降，这表示单位产出的示例费用改善，不等于企业现金支出已经减少。电耗与换电费用部分还受到路线选择、任务构成和补能时机影响。本例服务费用不含电费；实际合约若已打包电费，应调整口径，不能重复计入。')
    table(['工况','对ALNS单位费用差','95%区间','单位费用较低的方法'],[
      [CASE[c],signed(delta(c,'alns','unit_example_cost')['difference'],4),
       '['+signed(delta(c,'alns','unit_example_cost')['ci95'][0],4)+', '+signed(delta(c,'alns','unit_example_cost')['ci95'][1],4)+']',
       '新方法' if delta(c,'alns','unit_example_cost')['difference']<0 else 'ALNS'] for c in CASE],
      [1.0,1.6,2.6,1.8])
    p('费用区间是统一费用口径下的次要描述性比较，未作为六项主要运量检验的一部分。本轮全剥离高产配置的折算电耗与换电费用较高，固定费用分摊收益未能抵消可变费用增长，应将其定位为生产优先方案，并将ALNS等较低单位费用方案保留为经济性参照。没有企业目标运量、收入或缺产损失参数时，不能确定哪一方案的实际利润更高。')

    h('八 决策开销与学习触发行为',True)
    for case in CASE:
        d.add_heading(CASE[case],2)
        table(['方法','清批次数','平均批量','平均窗口 min','累计决策 s','单次均值 ms'],[
          [LABEL[z],f(m(case,z,'batch_count')),f(m(case,z,'mean_batch_size'),2),
           f(m(case,z,'mean_batch_window_min'),3),f(m(case,z,'decision_time_total_ms')/1000,2),
           f(m(case,z,'decision_time_mean_ms'),2)] for z in ORDER],[1.65,1.,.8,1.1,1.2,1.1])
        trigger=a['cases'][case]['summary']['new']['trigger_totals']
        p(f"新方法共记录D3QN等待{trigger['d3qn_wait_count']:,}次、清空{trigger['d3qn_clear_count']:,}次、安全或窗口覆盖{trigger['d3qn_override_count']:,}次，Q值决策{trigger['d3qn_q_count']:,}次。学习器权重冻结，公开协同偏置及窗口设置会影响动作分布；不能将本轮差异解释为重新训练收益。")
        decisions=trigger['d3qn_wait_count']+trigger['d3qn_clear_count']
        share=trigger['d3qn_wait_count']/max(1,decisions)
        if share<.01:
            p(f"在Q值动作中，等待比例为{100*share:.2f}%，触发行为接近立即清空。因此该工况的收益应联系候选、瓶颈代价和换电参数解释，不能仅因调用了D3QN就声称优势来自学习型聚批。")
        elif share>.90:
            p(f"在Q值动作中，等待比例为{100*share:.2f}%。这一动作分布需要与公开协同偏置共同解释；它表明配置倾向于有界请求聚合，但不能被当作本轮独立训练出新策略的证据。")
    p('任务链前瞻需要构建候选、投影资源日历并评价有限交换，其决策开销可能高于短前瞻。清批次数不是所有底层求解或候选评价次数的同义词。累计决策时间取自各方法的归档计时器，不等于完整仿真的墙钟时间，也不包含全部数据读取与回放处理。基线耗时来自既有归档，与本轮不在同一时段采集，因此耗时表用于描述记录量级，不用于宣称严格同机同负载的计算加速倍数。')
    if (R/'parallelism.json').exists():
        parallel=read(R/'parallelism.json')
        p(f"主验证阶段采用{parallel['validation_workers']}个工作进程，正式运行采用{parallel['formal_workers']}个工作进程；并行度变化不增加候选搜索预算或种子数量，但会影响墙钟时间和单次决策耗时。因此，生产指标采用固定种子配对比较，计算时间不作严格配对加速结论。")
    p('本轮同时调整了前瞻配置和若干标量，属于配置优化而非新一轮消融。若运量改善，能够支持选定配置在两种工况下的表现，但不能仅凭本轮结果把全部优势归因于D3QN或瓶颈代价中的某一项。触发计数可说明组件实际参与程度，独立贡献仍应联系此前消融结果解释。')
    table(['新方法诊断 每次均值','煤剥混合','全剥离'],[
      [label,f(a['cases']['mixed']['summary']['new']['component_means'].get(key)),
       f(a['cases']['spoil']['summary']['new']['component_means'].get(key))]
      for key,label in [('candidate_options','候选选项'),('persistent_intents_published','持续意向发布'),
        ('batches_with_other_vehicle_intents','读取其他车辆意向的批次'),('exchange_evaluations','有限交换评价'),
        ('exchange_accepted','有限交换接受'),('productive_commitments_after_swap','换电后衔接生产承诺')]],
      [3.4,1.65,1.65])
    p('未启用相应任务链模块时以上诊断记为不适用，而不是把缺失字段视为零。意向发布、交换接受及换电后生产衔接可说明机制实际运行情况，但计数与产量之间的同时变化不是独立因果贡献的证明。')

    h('九 可用于论文的表述与建议',True)
    p('方法部分可写：为适应煤剥混合与全剥离在候选路径和资源竞争方面的差异，在统一的安全防护自适应微批框架下，对前瞻深度、换电阈值、瓶颈代价和清批参数分别进行验证选择。D3QN负责等待与清空判断，MCF负责当前任务分配；任务链配置进一步利用公开资源日历与有限交换评价任务延续。全部配置均遵循相同的能量、资源、库存及返场约束，且策略不能访问未来实际扰动。')
    p('协议部分可写：参数筛选与验证使用独立于最终对比集合的随机种子，选定参数后冻结，再在两种工况下分别采用20个固定配对种子开展比较。ALNS、GA和固定1分钟MCF复用兼容的冻结归档，避免基线重复运行。各阶段均采用道路通行、道路预测、路线能耗预测及装卸与换电服务的常态联合波动。')
    for case in CASE:
        c=a['cases'][case];sel=c['selection']['candidate'];x=delta(case,'alns')
        direction='增加' if x['difference']>0 else '减少'
        p(f"结果部分可写：在构建的离散事件仿真环境中，{CASE[case]}工况验证选定{sel['id']}配置的平均总运输量为{f(m(case,'new','total_tons'),0)} t，采煤与剥离完成量分别为{f(m(case,'new','coal_tons'),0)}和{f(m(case,'new','spoil_tons'),0)} t。相对ALNS，总运量平均{direction}{f(abs(x['difference']),0)} t，配对差的95%区间为{ci(x['ci95'])} t。20次运行最低到站SOC的平均值为{f(c['summary']['new']['min_arrival_distribution']['mean'],2)}%，最差值为{f(c['summary']['new']['min_arrival_distribution']['minimum'],2)}%，独立审计通过{c['summary']['new']['audits']}/20次。")
        expense=delta(case,'alns','unit_example_cost')
        if expense['difference']>0:
            p(f"经济性部分可写：在统一示例费用口径下，{CASE[case]}选定配置的单位运输费用相对ALNS提高{f(expense['percent'],2)}%。该配置体现了生产优先条件下的运量收益及其可变费用代价，尚不能据此认定成本最优；实际方案选择还需结合目标运量与企业计费条件。")
        else:
            p(f"经济性部分可写：在统一示例费用口径下，{CASE[case]}选定配置的单位运输费用相对ALNS降低{f(abs(expense['percent']),2)}%。这一结果为当前仿真工况和费用参数下的单位产出比较，不代表已取得企业实际利润增益；同时应结合采煤与剥离的完成量解释任务构成变化。")
    p('结论部分可写：分工况配置在本研究两类场景中均取得高于ALNS、GA和固定1分钟MCF的平均运量。煤剥混合在采煤与剥离完成量同时增加的情况下，降低了示例单位费用；全剥离进一步提高电铲利用率和运输量，但补能频率、空驶及单位费用上升，体现了生产优先与费用控制之间的取舍。上述结论不表示已达到系统运力上限或获得跨场景整体最优策略。')
    p('固定种子已经用于历史方法比较，应将上述结果定位为既有矿区情景中的重复可复现比较，不写成全新、未见数据上的最终泛化结论。后续若需确认跨工况或跨矿区有效性，应另行预注册验证，而不是继续用当前20个种子调参。')

    h('十 复现与交付核验',True)
    p(f"本轮新增长班次运行{a['new_full_shift_runs']}次、短班次工程检查{a['new_short_engineering_runs']}次，复用已有候选筛选或验证运行{a['reused_candidate_runs']}次。固定种子新方法运行共40次，基线新增运行0次，神经网络训练0次。新运行均保留指标、参数、模型标识、事件回放和审计结果；审计通过情况为{'全部通过' if a['all_new_audits_passed'] else '存在未通过运行，均已保留并纳入比较'}。")
    if a.get('incomplete_diagnostic_jobs'):
        p(f"上述已完成次数已包含缓存优化前完成并复用的筛选运行，不重复计数。性能诊断时另停止了{a['incomplete_diagnostic_jobs']}个尚未完成的长前瞻任务；它们没有完整班次输出，不计入运量均值或审计通过率，也不删除其设计与诊断记录。停止原因是重复计算而非观察到不利最终结果。")
    table(['材料','位置或作用'],[
      ['设计与参数',R.name+'下mixed及spoil目录的design.json、selection.json、formal_freeze.json'],
      ['逐次结果','各工况formal目录及formal.json；replays目录为独立回放'],
      ['分析数据',R.name+'下analysis.json与各工况analysis.json'],
      ['基线索引','experiment_protocol_20261023中的protocol.json与baseline_registry.json'],
      ['运行入口',Path(next(k for k in a['source_hashes'] if k.endswith('study.py'))).parent.name+'中的study.py'],
      ['统计与报告','同目录analyze.py、build_report.py；图表均来自归档分析数据']],[1.2,5.55])
    p('后续继续执行时，运行入口会复用本轮已完成的逐次文件，不自动补跑基线。冻结源文件、参数或物理条件发生变化时应新建版本，而不是改写现有结果。报告中的95%区间、均值和费用均可追溯到分析JSON及种子级记录。任务链基础说明字段保留原模块信息，本轮实际参数以method_parameters、config与design.json为准。')
    cleanup=a['permanent_cleanup']
    p(f"按用户明确要求，早期未完整应用联合波动的{cleanup['payload_files_permanently_deleted']:,}个旧实验文件已永久删除，共{cleanup['bytes_permanently_deleted']/1e9:.2f} GB，不再可恢复；仅保留清理清单与审计元数据。当前完整联合波动归档、源代码、原始数据、路网、模型和论文正文均保留。旧论文正文的历史数字未自动改写，不应继续作为本轮比较结果。")
    d.save(OUT)
    a['source_hashes'][str(Path(__file__))]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    (R/'analysis.json').write_text(json.dumps(a,ensure_ascii=False,indent=2),encoding='utf-8')
    print(str(OUT))

if __name__=='__main__':main()

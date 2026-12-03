"""Word analysis report, using verified frozen experiment results only."""
from pathlib import Path
from collections import Counter
import json
import statistics as st
import zipfile
import study as s

DEST=s.R.parent
NAMES={'basic':'Basic','fixed_1min':'固定1 min MCF','ss_ambc_b':'SS-AMBC-B','alns':'ALNS','ga':'GA','vns':'VNS'}


def fmt(value,places=1):return '—' if value is None else f'{value:,.{places}f}'


def average(values):
    values=list(values)
    return st.mean(values) if values else None


def plots(data):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams['font.family']='Microsoft YaHei'
    plt.rcParams['font.size']=14
    plt.rcParams['axes.unicode_minus']=False
    paths=[]
    colors=['#969da7','#526b87','#386f6b','#cc8455','#9c709f','#7a9656']
    fig,axes=plt.subplots(1,2,figsize=(10,4.5),constrained_layout=True)
    for ax,case in zip(axes,['mixed','spoil']):
        groups=data['cases'][case]['groups']
        vals=[groups[a]['total_tons']/1000 for a in s.POLICIES]
        err=[(groups[a]['tons_ci95'][1]-groups[a]['total_tons'])/1000 for a in s.POLICIES]
        ax.bar(range(6),vals,yerr=err,color=colors,capsize=3)
        ax.set_xticks(range(6),[NAMES[a] for a in s.POLICIES],rotation=35,ha='right',fontsize=12)
        ax.set(title='煤剥混合' if case=='mixed' else '全剥离',ylabel='平均运输量 / 千吨')
        ax.set_ylim(bottom=0);ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    path=DEST/'六方法运量比较.png';fig.savefig(path,dpi=190);plt.close(fig);paths.append(path)
    fig,axes=plt.subplots(1,2,figsize=(10,4.5),constrained_layout=True)
    for ax,case in zip(axes,['mixed','spoil']):
        rows=s.read(s.R/'formal'/f'{case}.json')['runs']
        values=[[r['kpi']['swap_arrival_soc_min_pct'] for r in rows if r['label']==a and r['kpi']['swap_arrival_soc_min_pct'] is not None] for a in s.POLICIES]
        ax.boxplot(values,tick_labels=[NAMES[a] for a in s.POLICIES],showmeans=True)
        ax.tick_params(axis='x',labelrotation=35,labelsize=12)
        ax.set(title='煤剥混合' if case=='mixed' else '全剥离',ylabel='每次运行最低到站SOC / %')
        ax.axhline(19,ls='--',lw=.8,color='#b05b51');ax.grid(axis='y',alpha=.2)
    path=DEST/'最低到站SOC分布.png';fig.savefig(path,dpi=190);plt.close(fig);paths.append(path)
    fig,axes=plt.subplots(1,2,figsize=(10,4.5),constrained_layout=True)
    for ax,case in zip(axes,['mixed','spoil']):
        history=data['cases'][case]['selection']['history']
        for a,color in zip(s.ALGORITHMS,colors[3:]):
            for_stage={}
            validated=[row for row in history if row['algorithm']==a and row['stage']=='validate']
            if validated:
                chosen=max(validated,key=lambda row:s.rank(row['summary']))
                for_stage[512]=chosen['summary']['mean_tons']
            for row in history:
                if row['algorithm']!=a or row['stage'] not in ['budget2048','budget4096']:continue
                budget=row['config']['evaluation_budget']
                for_stage[budget]=row['summary']['mean_tons']
            ax.plot(sorted(for_stage),[100*(for_stage[k]/for_stage[512]-1) for k in sorted(for_stage)],'-o',label=NAMES[a],color=color)
        ticks=sorted(set(row['config']['evaluation_budget'] for row in history if row['stage'] in ['validate','budget2048','budget4096']))
        ax.set(xscale='log',xlabel='每批候选解评价预算',ylabel='验证运量相对512次预算变化 / %',title='煤剥混合' if case=='mixed' else '全剥离')
        ax.set_xticks(ticks,[str(t) for t in ticks]);ax.minorticks_off();ax.axhline(0,color='#969da7',lw=.7)
        ax.legend(fontsize=12);ax.grid(alpha=.2)
    path=DEST/'搜索预算与验证表现.png';fig.savefig(path,dpi=190);plt.close(fig);paths.append(path)
    fig,axes=plt.subplots(1,2,figsize=(10,4.5),constrained_layout=True)
    for ax,case in zip(axes,['mixed','spoil']):
        g=data['cases'][case]['groups']
        values=[max(.0001,g[a]['mean_run_seconds']) for a in s.POLICIES]
        ax.bar(range(6),values,color=colors)
        ax.set_xticks(range(6),[NAMES[a] for a in s.POLICIES],rotation=35,ha='right',fontsize=12)
        ax.set(yscale='log',ylabel='每班仿真墙钟耗时 / s 对数轴',title='煤剥混合' if case=='mixed' else '全剥离')
        ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    path=DEST/'六方法计算开销.png';fig.savefig(path,dpi=190);plt.close(fig);paths.append(path)
    return paths


def main():
    from docx import Document
    from docx.shared import Inches,Pt,RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    data=s.read(s.R/'analysis.json')
    assert data['test_runs']==240 and data['verification']['runs']==240
    paths=[DEST/'六方法运量比较.png',DEST/'最低到站SOC分布.png',DEST/'搜索预算与验证表现.png',DEST/'六方法计算开销.png']
    assert all(path.exists() for path in paths),'Verified scientific figures not generated'
    doc=Document();sec=doc.sections[0]
    # The runtime starter may carry a blue paragraph border in its Title style.
    # Remove it explicitly rather than relying on font-color overrides.
    for style in doc.styles:
        for borders in list(style.element.iter(qn('w:pBdr'))):
            borders.getparent().remove(borders)
    for borders in list(doc.element.iter(qn('w:pBdr'))):
        borders.getparent().remove(borders)
    sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    sec.top_margin=sec.bottom_margin=Inches(.75)
    sec.left_margin=sec.right_margin=Inches(.75)
    for name in ['Normal','Title','Subtitle','Heading 1','Heading 2','Caption']:
        style=doc.styles[name];style.font.name='Calibri';style.font.color.rgb=RGBColor(0,0,0)
        style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
    doc.styles['Normal'].font.size=Pt(11)
    doc.styles['Normal'].paragraph_format.line_spacing=1.2
    doc.styles['Normal'].paragraph_format.space_after=Pt(7)
    doc.styles['Title'].font.size=Pt(21)
    doc.styles['Heading 1'].font.size=Pt(15)
    doc.styles['Heading 2'].font.size=Pt(12)
    for name in ['Heading 1','Heading 2']:
        doc.styles[name].paragraph_format.space_before=Pt(14)
        doc.styles[name].paragraph_format.space_after=Pt(7)
    def p(text):return doc.add_paragraph(text)
    def heading(text,level=1):doc.add_heading(text,level)
    def table(headers,rows,widths=None):
        t=doc.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
        widths=widths or [7/len(headers)]*len(headers)
        for c,w in zip(t.columns,widths):c.width=Inches(w)
        for j,h in enumerate(headers):t.rows[0].cells[j].text=str(h)
        for row in rows:
            for c,v in zip(t.add_row().cells,row):c.text=str(v)
        for i,row in enumerate(t.rows):
            for j,c in enumerate(row.cells):
                c.width=Inches(widths[j]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                pr=c._tc.get_or_add_tcPr();borders=OxmlElement('w:tcBorders')
                for edge in ['top','left','bottom','right']:
                    e=OxmlElement('w:'+edge);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'4');e.set(qn('w:color'),'D9D9D9');borders.append(e)
                pr.append(borders)
                margins=OxmlElement('w:tcMar')
                for side in ['top','bottom','left','right']:
                    e=OxmlElement('w:'+side);e.set(qn('w:w'),'75');e.set(qn('w:type'),'dxa');margins.append(e)
                pr.append(margins)
                shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'DCE6EF' if i==0 else 'FFFFFF');pr.append(shade)
                for paragraph in c.paragraphs:
                    paragraph.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 else WD_ALIGN_PARAGRAPH.CENTER
                    paragraph.paragraph_format.space_after=Pt(2);paragraph.paragraph_format.line_spacing=1.08
                    for run in paragraph.runs:run.font.size=Pt(9.5);run.bold=i==0
            no_split=OxmlElement('w:cantSplit');row._tr.get_or_add_trPr().append(no_split)
        repeat=OxmlElement('w:tblHeader');t.rows[0]._tr.get_or_add_trPr().append(repeat)
        doc.add_paragraph().paragraph_format.space_after=Pt(0)
        return t
    def image(path,caption):
        para=doc.add_paragraph();para.paragraph_format.keep_with_next=True
        para.add_run().add_picture(str(path),width=Inches(6.9))
        doc.add_paragraph(caption,style='Caption')
    doc.add_paragraph('常态联合波动下六种矿车调度方法比较',style='Title')
    p('本报告比较Basic、固定1 min MCF、SS-AMBC-B以及独立ALNS、GA和VNS，在两类矿区工况下评价运输表现、到站SOC、资源等待及计算代价。三种元启发式经过独立验证调优，正式阶段统一为每批最多512次候选评价，共240次运行，失败记录全部纳入。')
    heading('一 主要结果')
    for case in ['mixed','spoil']:
        g=data['cases'][case]['groups'];best=max(s.POLICIES,key=lambda a:g[a]['total_tons'])
        qualified=[a for a in s.POLICIES if g[a]['audit_passed']==20]
        chosen=min(qualified,key=lambda a:g[a]['unit_example_cost']) if qualified else None
        gain=100*(g[best]['total_tons']/g['basic']['total_tons']-1)
        title='煤剥混合' if case=='mixed' else '全剥离'
        detail=(f"SS-AMBC-B的平均运输量为{fmt(g['ss_ambc_b']['total_tons'],0)} t。" if best!='ss_ambc_b'
                else f"其相对固定1 min MCF的平均运量变化为{100*(g[best]['total_tons']/g['fixed_1min']['total_tons']-1):+.2f}%。")
        p(f"{title}工况下，平均运输量最高的是{NAMES[best]}，为{fmt(g[best]['total_tons'],0)} t，相对Basic变化{gain:+.2f}%。"+detail+f"满足20次完整审计全部通过的方案中，示例单位费用最低的是{NAMES[chosen] if chosen else '无可推荐方案'}。")
    p('本轮只比较同一100车资源配置下的方法，不估计全矿区的最优车辆或设施数量。示例费用排序不能直接解释为企业实际利润排序。')
    image(paths[0],'图1 六种方法的正式平均运输量及单方法均值95%区间')
    heading('二 实验环境与信息条件')
    p('两类工况均使用100辆电牛145、10台电铲、5座换电站、每站5个电池周转名额，班次1260 min。标称容量800 kWh，换电基准6 min，0至100%充电参考75 min，充电按换下电池的电量缺口线性计算。地图、查询库和公共执行保护均沿用冻结版本，未修复返场保护。')
    p('每个周转名额按独立参考充电能力处理，未设置站级总充电功率约束；充电位利用率描述该假设下的周转占用，不代表实测站内电负荷。')
    p('本轮未新增煤剥比例、工作面最低进度或物料收益权重约束。综合运输量是统一生产指标，但不是煤炭产量或经营收入；混合工况必须同时检查采煤与剥离分项，不能用总吨位变化代替生产结构评价。')
    table(['随机因素','设置'],[
      ['道路实际通行时间','基准值±10%均匀波动'],['道路时间点预测','独立±5%均匀波动'],
      ['路线能耗点预测','±10%路线类别偏差，实际消耗保持基准'],
      ['装载 卸载 换电服务','各采用基准值±10%对称三角分布'],
      ['SOC观测与充电','SOC观测准确，充电时间不额外随机化'],['偶发事件','无故障 停运 封路或新增道路容量拥堵']], [2.0,5.0])
    p('所有调参、验证和正式运行均应用上述扰动。道路随机场由外部种子、路线及出发时间桶确定，服务随机场由资源和作业序号确定。各方法共用同一外生生成规则，但改变任务或时刻后遇到的具体事件不必相同。搜索随机数与环境随机数分离，调度器不读取未来实际抽样。')
    table(['方法','决策机制','MCF参与'],[
      ['Basic','保留既有选铲 换电与退出规则','无'],['固定1 min MCF','请求等待1 min后联合匹配，满批或安全边界允许提前清空','有'],
      ['SS-AMBC-B','冻结D3QN清空触发与瓶颈感知任务代价','有'],
      ['ALNS','自适应破坏修复与模拟退火接受','无'],['GA','种群选择 交叉 变异与精英保留','无'],['VNS','扰动与多个邻域的下降搜索','无']], [1.3,4.8,.9])
    p('SS-AMBC-B内部的D3QN仅控制清空时机，不直接选择全部生产动作。ALNS、GA和VNS属于充分调优的经典元启发式工程适配，不是近期具体SOTA论文的完整复现。')
    heading('三 独立搜索的实现和调优')
    p('三种搜索共用独立预测解码器，不使用MCF候选费用、排序、初始解或匹配修复。任务基因决定运输与补能选择，排列基因决定车辆预约优先级。每次只接收已观察到的可派请求，默认窗口1 min、批量上限20，在120 min内最多预览两个生产循环及必要补能，只执行首个动作。')
    p('解码器复制公开的装载、卸载与换电日历，以已声明的道路和服务上界检查完整任务链。预测完成的100 t任务数量是首要评分，预计完成时间、排队和能耗以有界次级项打破平局。三种搜索使用同一评分与可行性修复。它们与MCF的比较属于整体方法比较，同时包含预测窗口与分配机制差异，不能把全部差异归因于某个搜索算子或微批时机。')
    p('独立搜索的候选目录显式枚举装载点与合法卸载点组合，并选择换电站与预约优先级；现有MCF运输候选则由循环估算过程先确定卸载点，再进行当前批次匹配。因此，本轮也不是仅将同一候选图的求解器从MCF换成元启发式。更大的候选空间与任务链预览可能共同影响结果，需与搜索算法本身的贡献区分。')
    p('独立解码器通常只在班末90 min内主动选择返场，之前允许必要等待；若公共执行复核发现无可执行动作，仍采用共同的安全退出流程。Basic保留既有规则，MCF也保留其原候选和退出逻辑。本轮没有修复公共返场保护，但候选组织及主动等待方式并非完全相同，提前退出生产的差异应作为整体方法机制解释，而不能全部算作搜索算子的贡献。')
    p('本轮未另外设置同解码器下的纯构造贪心对照，因此即使三种元启发式超过Basic，也不能把全部增益解释为搜索算子的独立贡献。搜索改进次数用于确认优化过程实际生效，不替代针对各组件贡献的消融实验。')
    p('ALNS使用随机、劣质任务和关联资源破坏，结合贪心和regret-2修复及自适应算子权重。GA采用锦标赛选择、排列和任务基因交叉、变异与精英保留，不混入VNS。VNS在任务替换、优先级重定位、顺序交换及后续选择邻域间进行扰动和下降。公共执行阶段再次检查实际承诺状态，必要修复与失败均记录。')
    p('每类工况每种算法先评估12组参数，每批128次候选评价，使用3个探索种子；前3组以512次预算在5个验证种子上比较，再对选定配置检查2048次预算。若上一轮扩大预算带来超过1%的验证平均运量改善，继续检查4096次。仍未超过Basic时仅允许一轮邻近参数细化。正式测试种子不参与调参。')
    p('正式测试开启前，统一将ALNS、GA和VNS的评价预算上限固定为每批512次，分别采用该预算验证阶段表现最好的参数配置。2048及4096次预算仅用于补充分析，不据其结果替换正式方法参数或主表运量。原调优记录、预算调整记录与正式参数分别归档。')
    tuning_rows=[]
    for case in ['mixed','spoil']:
        counts=Counter()
        for record in data['cases'][case]['selection']['history']:
            counts[record['stage']]+=record['summary']['n']
        counts['validation_basic']=5
        stage_names={'screen':'参数初筛','validate':'512次预算验证','budget2048':'2048次预算补充',
                     'budget4096':'4096次预算补充','validation_basic':'Basic验证参照','refinement':'邻近参数细化'}
        tuning_rows.extend(['混合' if case=='mixed' else '剥离',stage_names.get(stage,stage),n] for stage,n in counts.items())
    table(['工况','调优阶段','完整班次数'],tuning_rows,[1.2,4.2,1.6])
    p('SS-AMBC-B沿用既有常态联合波动环境下选定的权重，本轮不增加训练；三种元启发式的调参成本按上表单独列示。因此，本轮不是各方法具有相同训练成本的比较，也不将参数搜索和学习训练的计算量视为可以直接互换。')
    table(['工况','算法','正式预算','验证运量 t','超过Basic','审计'],[
      ['混合' if case=='mixed' else '剥离',NAMES[a],v['config']['evaluation_budget'],fmt(v['summary']['mean_tons'],0),
       '是' if data['cases'][case]['selection']['validated_above_basic'][a] else '否',f"{v['summary']['audit_passed']}/{v['summary']['n']}"]
      for case in ['mixed','spoil'] for a,v in data['cases'][case]['selection']['selected'].items()], [.7,.7,.8,1.4,1.1,1.0])
    for case in ['mixed','spoil']:
        p(('煤剥混合' if case=='mixed' else '全剥离')+'冻结参数如下。')
        for a,v in data['cases'][case]['selection']['selected'].items():
            cfg={k:v for k,v in v['config'].items() if k not in ['algorithm','evaluation_budget']}
            p(NAMES[a]+'：'+json.dumps(cfg,ensure_ascii=False)+'。')
    image(paths[2],'图2 固定参数下验证运量相对512次预算的变化')
    budget_rows=[]
    for case in ['mixed','spoil']:
        history=data['cases'][case]['selection']['history']
        for a in s.ALGORITHMS:
            actual={512:data['cases'][case]['selection']['selected'][a]['summary']['mean_tons']}
            actual.update({record['config']['evaluation_budget']:record['summary']['mean_tons'] for record in history
                           if record['algorithm']==a and record['stage'] in ['budget2048','budget4096']})
            budget_rows.append(['混合' if case=='mixed' else '剥离',NAMES[a],fmt(actual[512],0),fmt(actual.get(2048),0),fmt(actual.get(4096),0)])
    table(['工况','算法','512次验证 t','2048次补充 t','4096次补充 t'],budget_rows,[.8,.8,1.8,1.8,1.8])
    p('同5个验证种子上的Basic平均运量为：煤剥混合'+fmt(data['cases']['mixed']['selection']['basic_validation']['mean_tons'],0)+' t，全剥离'+fmt(data['cases']['spoil']['selection']['basic_validation']['mean_tons'],0)+' t。未触发的预算检查在表中记为缺项，不作补算或插值。')
    p('图2仅使用同5个验证种子，对512次预算阶段已选定的参数进行预算比较，不混入后续邻近参数细化；128次预算的探索结果也不与其混画。较大预算保留当前批次已发现的最好预测解，但实际班次会因决策变化而产生不同后续状态，故不能要求真实运量随预算单调增加。搜索空间较小或重复候选较多时，实际独立评价次数可能低于上限，相关记录可在归档中核查。')
    heading('四 正式生产表现和配对比较')
    p('正式测试使用20885001至20885020，六种方法在两类工况各20次，共240次。以下均值包含所有运行。置信区间的统计单位是一次种子运行，不将车辆或运输趟次当作独立重复。')
    for case in ['mixed','spoil']:
        title='煤剥混合' if case=='mixed' else '全剥离';groups=data['cases'][case]['groups']
        heading(title,2)
        table(['方法','总运量 t','采煤 t','剥离 t','电铲利用率 %','审计'],[
          [NAMES[a],fmt(g['total_tons'],0),fmt(g['coal_tons'],0),fmt(g['spoil_tons'],0),fmt(g['avg_shovel_utilization_pct'],2),f"{g['audit_passed']}/20"] for a,g in groups.items()], [1.5,1.2,1.1,1.1,1.2,.9])
        if case=='mixed':
            best=max(s.POLICIES,key=lambda a:groups[a]['total_tons'])
            p('按平均分项运量计算，Basic、固定1 min MCF、SS-AMBC-B、ALNS、GA和VNS的采煤占比分别为'+
              '、'.join(fmt(100*groups[a]['coal_tons']/max(1,groups[a]['total_tons']),2) for a in s.POLICIES)+'%。'+
              f"平均总运量最高的{NAMES[best]}相对Basic的采煤量变化为{groups[best]['coal_tons']-groups['basic']['coal_tons']:+,.0f} t，剥离量变化为{groups[best]['spoil_tons']-groups['basic']['spoil_tons']:+,.0f} t。该分解用于检查总吨位收益的构成，未施加煤剥比例约束时，不能将总量优势直接解释为既定生产计划完成度更高。")
        table(['方法','每趟排队 min','装载等待 min','卸载等待 min','换电等待 min','调度滞留 min','示例费用每吨'],[
          [NAMES[a],fmt(g['queue_min_per_trip'],2),fmt(g['load_queue_min'],0),fmt(g['dump_queue_min'],0),fmt(g['swap_queue_min'],0),fmt(g['dispatch_hold_min'],0),fmt(g['unit_example_cost'],4)] for a,g in groups.items()], [1.4,.9,1.,1.,1.,.9,.8])
        p('等待列为每次运行车辆累计等待的均值；每趟排队为每次运行累计车辆排队除以完成趟次，再对20次取平均。调度滞留另列，不混入装卸或换电排队。运输总量包括采煤和剥离，不能统称为煤炭产量。')
        table(['比较','配对差 t','变化 %','点态95%区间 t','Holm p'],[
          [NAMES[key.split('_vs_')[0]]+' 相对 '+NAMES[key.split('_vs_')[1]],fmt(v['mean_difference_t'],0),f"{v['relative_difference_pct']:+.2f}",f"[{fmt(v['ci95_t'][0],0)}, {fmt(v['ci95_t'][1],0)}]",f"{v['holm_p']:.4g}"] for key,v in data['cases'][case]['comparisons'].items()], [2.3,1.,.7,2.,1.])
        for a in s.ALGORITHMS:
            v=data['cases'][case]['comparisons'][a+'_vs_basic']
            p(f"{NAMES[a]}相对Basic的平均配对运量差为{fmt(v['mean_difference_t'],0)} t，均值相对变化{v['relative_difference_pct']:+.2f}%，20个种子中胜 平 负为{v['wins']} {v['ties']} {v['losses']}。")
        winner=max(s.POLICIES,key=lambda a:groups[a]['total_tons'])
        reference='ss_ambc_b' if winner!='ss_ambc_b' else max((a for a in s.POLICIES if a!=winner),key=lambda a:groups[a]['total_tons'])
        b=groups[reference];w=groups[winner]
        p(f"本工况平均运量最高方法为{NAMES[winner]}。相对{NAMES[reference]}，其平均运量变化为{100*(w['total_tons']/b['total_tons']-1):+.2f}%，每趟排队由{fmt(b['queue_min_per_trip'],2)} min变为{fmt(w['queue_min_per_trip'],2)} min，平均电铲利用率由{fmt(b['avg_shovel_utilization_pct'],2)}%变为{fmt(w['avg_shovel_utilization_pct'],2)}%。这些指标共同反映车辆循环与服务资源组织的变化，但不能单凭等待总量更小认定方案更优，因为运量增加也会增加累计服务与等待事件。")
    p('Holm校正覆盖两类工况共16项预先指定的主要运量比较；表中95%区间仍为未调整的点态配对区间。区间跨零不证明等效，均值排序也不能替代统计不确定性与完整执行评价。')
    heading('五 到站电量与完整执行')
    image(paths[1],'图3 各方法20次运行最低到站SOC的分布 虚线为19%操作裕度')
    for case in ['mixed','spoil']:
        heading('煤剥混合' if case=='mixed' else '全剥离',2)
        table(['方法','最低SOC均值 %','最差SOC %','到站SOC均值 %','到站P05均值 %','换电次数','审计'],[
          [NAMES[a],fmt(g['swap_arrival_soc_min_pct'],2),fmt(g['worst_arrival_soc_pct'],2),fmt(g['swap_arrival_soc_mean_pct'],2),fmt(g['swap_arrival_soc_p05_pct'],2),fmt(g['swap_count'],1),f"{g['audit_passed']}/20"] for a,g in data['cases'][case]['groups'].items()], [1.4,1.05,1.,1.05,1.05,.85,.6])
        bad={a:g['failure_kinds'] for a,g in data['cases'][case]['groups'].items() if g['failure_kinds']}
        if not bad:p('本工况全部正式运行通过完整审计。该结果对应当前有限扰动范围和共同保护条件，不代表对任意SOC观测误差或设备故障均有安全保证。')
        else:
            for a,kinds in bad.items():p(NAMES[a]+'审计问题类型与记录数为'+json.dumps(kinds,ensure_ascii=False)+'。同一次运行可能具有多个审计标记，类型计数不等于失败运行数。')
    p('最低SOC均值是先取每次运行最低到站值，再对20次运行平均；最差SOC是全部运行中的最低到站值。到站SOC均值和P05均值分别是各运行事件均值、5%分位值在20次运行间的平均，不按不同方法换电次数混合加权。没有到站事件时使用缺失值而非零。最低值还受到站次数及路线组合影响，应结合到站次数、低分位及生产表现解释。SOC更高可能来自保守换电，也可能付出更多补能或生产代价，不能单独据此排序。')
    p('到站SOC为正与完整返场是不同条件。若发生未返场或时间线问题，应保留其运输量和失败标记，不用电量为正代替执行合格。')
    heading('六 资源组织与计算经济性分析')
    image(paths[3],'图4 六种方法的整班仿真耗时 纵轴采用对数刻度')
    for case in ['mixed','spoil']:
        heading('煤剥混合' if case=='mixed' else '全剥离',2)
        rows=[]
        for a,g in data['cases'][case]['groups'].items():
            behavior=data['cases'][case]['behavior'][a]
            rows.append([NAMES[a],fmt(st.mean(v['before_half_shift'] for v in behavior),1),
              fmt(st.mean(v['top2_shovel_jobs_pct'] for v in behavior),1),fmt(g['charging_slot_utilization_pct'],1),
              fmt(g['batch_count'],0),fmt(g['meta_evaluations'],0),fmt(g['mean_run_seconds'],1)])
        table(['方法','半班前返场车数','前两铲任务 %','充电位利用 %','清空次数','候选评价数','运行秒'],rows,[1.4,.9,1.,.9,.8,1.1,.9])
        table(['方法','平均返场时刻 min','生产性时间占比 %','承诺后修复次数'],[
          [NAMES[a],fmt(average(v['mean_return_clock_min'] for v in data['cases'][case]['behavior'][a] if v['mean_return_clock_min'] is not None),1),
           fmt(g['truck_productive_utilization_pct'],2),fmt(g['post_assignment_repairs'],1)]
          for a,g in data['cases'][case]['groups'].items()], [1.5,1.8,1.9,1.8])
        table(['方法','记录决策累计 s','平均单次 ms','运行内P95均值 ms','MCF调用数','搜索本体 s'],[
          [NAMES[a],fmt(g['mean_recorded_decision_seconds'],2),fmt(g['decision_time_mean_ms'],2),
           fmt(g['decision_time_p95_ms'],2),fmt(g['mcf_solver_calls'],0),fmt(g['mean_search_seconds'],2)]
          for a,g in data['cases'][case]['groups'].items()], [1.5,1.2,1.1,1.3,.9,1.])
    p('计算开销表分别列出整班仿真墙钟耗时、已记录决策累计耗时和元启发式搜索本体耗时。平均单次及P95均先在每次运行内计算，再对20次运行取平均，并非将所有事件混合后的全局分位数。Basic按单车派发事件计时，批量方法按clear_batch计时；后者不包含清空触发网络的全部判断时间，因此单次耗时的计时单元不完全相同。整班耗时更接近本实现的总计算负担，但仍含仿真、状态维护与结果处理。')
    env=s.read(s.R/'environment.json')
    p(f"运行环境为{env['cpu']}，{env['logical_processors']}个逻辑处理器，Python {env['python']}，六个工作进程并行；数值与优化依赖版本记录于environment.json。每批512次是候选编码评价次数上限，重复编码命中缓存不重复计数，达到尝试次数保护时也会停止。因此预算相同不等于实际评价次数、可行候选数量或墙钟耗时相同。")
    p('同一车辆和设施配置下，策略通过派车目标、预约顺序和补能选择改变资源等待。前两台电铲任务占比仅描述分配集中度，不能把利用率相同或分配均匀作为必然最优目标。由于本轮没有改变资源数量，不能据此推断新增电铲、矿车或换电站的经济拐点。')
    p('平均返场时刻先按每次运行已记录返场车辆的完成时刻求平均，再在20次运行间平均；未返场情况由完整审计单独列示。生产性时间占比按既有统计口径计入运输及装卸等作业时间，用于区别排队减少与持续生产能力变化。更晚返场本身不是目标，只有同时增加有效运输并满足班末返场要求时，才能构成生产收益。')
    mg=data['cases']['mixed']['groups'];mb=data['cases']['mixed']['behavior']
    p(f"混合工况中，ALNS与SS-AMBC-B的平均返场时刻分别为{fmt(average(x['mean_return_clock_min'] for x in mb['alns']),1)}和{fmt(average(x['mean_return_clock_min'] for x in mb['ss_ambc_b']),1)} min，半班前已返场车辆分别为0和{fmt(average(x['before_half_shift'] for x in mb['ss_ambc_b']),1)}辆。ALNS保留较长的后续生产机会，其换电累计等待为{fmt(mg['alns']['swap_queue_min'],0)} min，低于SS-AMBC-B的{fmt(mg['ss_ambc_b']['swap_queue_min'],0)} min，但装卸等待更多。该结果表明其增产并非依靠全面压低等待，而与候选组合、循环预览和退出生产时机共同变化相伴；尚不能将增益单独归因于ALNS算子。")
    sg=data['cases']['spoil']['groups']
    p(f"全剥离中，SS-AMBC-B的累计卸载等待为{fmt(sg['ss_ambc_b']['dump_queue_min'],0)} min，三种元启发式分别为"+
      '、'.join(fmt(sg[a]['dump_queue_min'],0) for a in s.ALGORITHMS)+f" min。即使三种搜索平均返场更晚，其较长卸载排队仍与较低运输量相伴。SS-AMBC-B在此工况下兼有更高电铲利用率和更短每趟排队，说明仅扩大预览范围并不足以保证增产，下游资源承诺的组织同样重要。这是机制层面的证据线索，并非对瓶颈代价单项贡献的独立因果检验。")
    p('两类工况按各自完整生产场景比较，并非针对某一个因素的独立干预试验；方法排名变化不能单独归因于物料类型、道路或某一设施位置。')
    p('示例费用延续既有参数：容量换算电量每kWh为1个费用单位，车辆每小时10，电铲每小时100，换电站每小时20，每个电池周转名额每小时2，每次换电服务20。单位费用为各项示例费用之和除以运输量。容量换算电量不是实测电表数据，算法搜索目标也不是货币成本。')
    p('上述换电服务费用假定不包含电费，电费单独按容量换算能耗计入；若企业实际服务报价已经包含电费，应用时应删除重复计费项。')
    p('车辆和设施的班次固定费用相同，单位费用差异主要由运输量、容量换算能耗和换电次数共同决定。未取得企业计价和算法部署成本，不能宣称实际利润最优或企业已实现特定降本比例。搜索耗时受六进程并行负载、初始化与查询缓存状态影响，仅作当前机器实现代价参考，不是单核独占的严格性能基准，也不是可确定复现的物理生产指标。')
    p('仿真未将算法的实际计算耗时追加到车辆执行时间线，而是单独记录决策开销；固定窗口和主动等待仍按模拟时间计入。因此，本轮可以比较离线决策质量与实现代价，但不能直接据此宣称已满足现场控制系统的实时性要求。')
    for case in ['mixed','spoil']:
        g=data['cases'][case]['groups'];title='煤剥混合' if case=='mixed' else '全剥离'
        best=max(s.POLICIES,key=lambda a:g[a]['total_tons'])
        b=g['ss_ambc_b'];winner=g[best]
        reference='ss_ambc_b' if best!='ss_ambc_b' else max((a for a in s.POLICIES if a!=best),key=lambda a:g[a]['total_tons'])
        p(f"{title}中，SS-AMBC-B相对Basic及固定1 min MCF的平均运量变化分别为{100*(b['total_tons']/g['basic']['total_tons']-1):+.2f}%和{100*(b['total_tons']/g['fixed_1min']['total_tons']-1):+.2f}%。平均运量最高的{NAMES[best]}每班运行耗时为{fmt(winner['mean_run_seconds'],2)} s，{NAMES[reference]}为{fmt(g[reference]['mean_run_seconds'],2)} s。方法选择应同时依据该生产差距与计算负担，不以搜索预算相同推定三种元启发式耗时相同。")
        if best!='ss_ambc_b':
            p(f"在{title}当前配置下，不支持将SS-AMBC-B表述为六种方法中运量最高的方案。论文可保留其相对规则和固定窗口方法的正式比较，同时说明其与{NAMES[best]}之间的生产差距及计算代价，将方法定位与正式证据保持一致。")
        else:
            supported=all(v['mean_difference_t']>0 and v['holm_p']<.05 for key,v in data['cases'][case]['comparisons'].items() if key.startswith('ss_ambc_b_vs_'))
            conclusion=('与其余五种方法的配对运量比较均得到Holm校正检验支持。' if supported else '其优势范围仍应依据各项配对区间与校正检验分别判断。')
            p(f"在{title}当前配置下，SS-AMBC-B的平均运量最高，"+conclusion+'这不等于所有SOC、费用及计算指标均全面占优。')
    p('不同元启发式之间若均值接近，只能描述其在当前场景下的生产表现接近，不能在缺少相应推断检验时宣称统计等效。本轮的方法选择也不替代不同资源规模下的独立验证。')
    p('MCF快速求解给定候选图上的最小费用匹配，并不意味着该匹配使整个班次的运输量最大。候选任务的组织、费用近似和对后续循环的考虑范围，均影响上层生产表现。独立元启发式扩大装卸组合选择并使用有限任务链预览，即使计算更慢，也可能取得更高班次运量；这不构成对MCF求解正确性的否定，而说明局部匹配质量与长时段生产目标之间仍存在建模差异。')
    heading('七 可直接用于论文的表述')
    p('为比较不同调度机制，在相同矿区模型、资源配置和常态联合波动下，设置Basic、固定1 min MCF、SS-AMBC-B及三种独立元启发式基线。ALNS、GA和VNS采用统一的在线预测解码器与任务链约束，不调用MCF生成或修复分配解。利用独立探索与验证种子选择算法参数，正式阶段将候选评价次数上限统一设为每批512次，并在两类工况各20个新配对种子上评价，保留所有执行失败记录。较大搜索预算的验证结果作为补充分析。')
    for case in ['mixed','spoil']:
        g=data['cases'][case]['groups'];title='煤剥混合' if case=='mixed' else '全剥离'
        p(f"{title}工况中，Basic、固定1 min MCF、SS-AMBC-B、ALNS、GA和VNS的平均运输量分别为"+'、'.join(fmt(g[a]['total_tons'],0) for a in s.POLICIES)+' t。'+
          '相应完整审计通过次数分别为'+'、'.join(str(g[a]['audit_passed'])+'/20' for a in s.POLICIES)+'。各方法的运量变化结合配对差值区间及Holm校正结果评价，最低到站SOC与资源等待另行报告。')
        p('六种方法每次运行最低到站SOC的均值依次为'+'、'.join(fmt(g[a]['swap_arrival_soc_min_pct'],2) for a in s.POLICIES)+'%，每趟平均排队时间依次为'+'、'.join(fmt(g[a]['queue_min_per_trip'],2) for a in s.POLICIES)+' min。对应的整班仿真墙钟耗时依次为'+'、'.join(fmt(g[a]['mean_run_seconds'],2) for a in s.POLICIES)+' s。计算耗时未加入物理执行时间线，故该结果反映当前实现条件下的离线运量与计算代价权衡。')
        winner=max(s.POLICIES,key=lambda a:g[a]['total_tons'])
        if winner!='ss_ambc_b':
            paired=data['cases'][case]['comparisons']['ss_ambc_b_vs_'+winner]
            delta=-paired['mean_difference_t'];lo,hi=-paired['ci95_t'][1],-paired['ci95_t'][0]
            p(f"{title}中，{NAMES[winner]}取得最高平均运量，相对SS-AMBC-B增加{fmt(delta,0)} t，配对差值95%区间为[{fmt(lo,0)}, {fmt(hi,0)}] t，Holm校正p值为{paired['holm_p']:.4g}。该生产差距同时结合SOC裕度、等待及计算开销评价，不能将单一指标排名推广为不同资源配置下的普遍结论。")
        else:
            runner=max((a for a in s.POLICIES if a!='ss_ambc_b'),key=lambda a:g[a]['total_tons'])
            paired=data['cases'][case]['comparisons']['ss_ambc_b_vs_'+runner]
            lo,hi=paired['ci95_t']
            p(f"{title}中，SS-AMBC-B取得最高平均运量，相对其余方法中均值最高的{NAMES[runner]}增加{fmt(paired['mean_difference_t'],0)} t，配对差值95%区间为[{fmt(lo,0)}, {fmt(hi,0)}] t，Holm校正p值为{paired['holm_p']:.4g}。最低SOC和计算开销与运量分别评价，未将均值排序视为所有维度上的全面占优。")
    p('独立元启发式与MCF方法的差异同时包含候选空间、任务预览和分配机制差异，结果反映整体调度方案的生产与计算代价权衡。MCF对当前候选图的费用优化不能等同于整班运输量全局最优，有限任务链搜索的生产表现也不构成全局最优性证明。上述结论限定于当前矿区模型、固定资源配置、有界常态波动及共同执行保护条件。')
    heading('八 核验与复现')
    v=data['verification']
    p(f"新进程复核240份正式回放，{v['audit_passed']}/240次通过审计；重算{fmt(v['travel_records'],0)}条道路和{fmt(v['service_records'],0)}条服务时长，并从{fmt(v['arrival_records'],0)}条实际到站记录核对最低、平均及5%分位SOC，逐条检查对应充电记录的75 min满量程线性关系与恢复时刻。原V12源文件、参数库及权重散列未变，三种独立元启发式的MCF调用均为0。")
    p('实验归档中的design.json锁定科学源码、父版本文件、参数候选和随机种子；selection保留原始调优及大预算结果；budget_amendment.json保存测试前预算调整；formal_selection与formal_freeze保存正式512次预算参数及其散列；formal保存240次正式记录；replays保存无损事件回放；analysis和verification保存统计与核验结果。工程核验与调参记录不计入240次正式均值。')
    p('复现使用uniform512.py的tune、formal或all阶段。study.py保留历史协议；中断后按内容散列复用完整记录。源码或输入变动时须建立新版本，SS-AMBC-B须加载对应冻结权重。')
    reference=p('相关文献：Xin J, Qu D, D’Ariano A, Xin B. Battery-aware integrated scheduling of open-pit electric mining trucks: MIP model and three-stage adaptive large neighbourhood search. International Journal of Production Research, 2026: 1–25. DOI: 10.1080/00207543.2026.2644566.')
    reference.paragraph_format.space_after=Pt(0)
    for run in reference.runs:run.font.size=Pt(9.5)
    output=DEST/'常态联合波动下六策略比较分析报告.docx'
    doc.save(output)
    # Small portable source/protocol archive; large results stay separately.
    archive=DEST/'六策略实现与冻结协议.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for source in s.W.glob('*.py'):z.write(source,str(Path(s.W.name)/source.name))
        z.write(s.W/'README.md',str(Path(s.W.name)/'README.md'))
        for source in [s.R/'design.json',s.R/'formal_freeze.json',s.R/'budget_amendment.json',s.R/'analysis.json',s.R/'environment.json']:
            z.write(source,source.name)
        for folder in ['selection','formal_selection']:
            for case in ['mixed','spoil']:z.write(s.R/folder/f'{case}.json',f'{folder}/{case}.json')
    s.write(DEST/'报告已生成待渲染.json',{'report':str(output),'sha256':s.sha(output),'source_archive':str(archive)})
    print(str(output),flush=True)


if __name__=='__main__':main()

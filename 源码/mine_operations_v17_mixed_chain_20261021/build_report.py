"""Author a report from verified new-method and immutable historical results."""
from pathlib import Path
import json
import statistics as st
import experiment as e
from analyze import NAMES,ORDER

def fmt(x,n=1):return '—' if x is None else f'{x:,.{n}f}'

def figures(data):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams.update({'font.family':'Microsoft YaHei','font.size':12,'axes.unicode_minus':False})
    g=data['groups'];colors=['#386F6B','#637B94','#A1A7AE','#C98754'];labels=[NAMES[p] for p in ORDER]
    out=[]
    fig,ax=plt.subplots(figsize=(9.2,4.2),constrained_layout=True)
    ax.bar(range(4),[g[p]['total_tons']/1000 for p in ORDER],color=colors,
       yerr=[(g[p]['total_tons_ci95'][1]-g[p]['total_tons'])/1000 for p in ORDER],capsize=4)
    ax.set_xticks(range(4),labels);ax.set_ylabel('每班平均运输量 / 千吨');ax.set_ylim(bottom=0);ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    f=e.DEST/'运输量比较.png';fig.savefig(f,dpi=190);plt.close(fig);out.append(f)
    fig,axes=plt.subplots(1,2,figsize=(10,4),constrained_layout=True)
    for p,c in zip(ORDER,colors):
        axes[0].plot([0,210,420,630,840,1050,1260],[v/1000 for v in g[p]['cumulative_tons']],'-o',label=NAMES[p],color=c)
        axes[1].plot([0,210,420,630,840,1050,1260],g[p]['cumulative_returns'],'-o',label=NAMES[p],color=c)
    axes[0].set(xlabel='班次时刻 / min',ylabel='累计完成运输量 / 千吨')
    axes[1].set(xlabel='班次时刻 / min',ylabel='累计返场车辆数')
    for ax in axes:ax.grid(alpha=.2);ax.legend(fontsize=10)
    f=e.DEST/'运输与返场时间线.png';fig.savefig(f,dpi=190);plt.close(fig);out.append(f)
    fig,axes=plt.subplots(1,2,figsize=(10,4),constrained_layout=True)
    values=[[r['kpi']['swap_arrival_soc_min_pct'] for r in data['rows'] if r['policy']==p] for p in ORDER]
    axes[0].boxplot(values,tick_labels=labels,showmeans=True);axes[0].axhline(19,color='#B75F52',ls='--',lw=1)
    axes[0].set_ylabel('每次运行最低到站SOC / %')
    axes[1].bar(range(4),[g[p]['swap_count'] for p in ORDER],color=colors)
    axes[1].set_xticks(range(4),labels);axes[1].set_ylabel('每班平均换电次数')
    for ax in axes:ax.tick_params(axis='x',labelrotation=20,labelsize=10);ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    f=e.DEST/'到站SOC与换电次数.png';fig.savefig(f,dpi=190);plt.close(fig);out.append(f)
    return out

def main():
    from docx import Document
    from docx.shared import Inches,Pt,RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    data=e.read(e.R/'analysis.json');g=data['groups'];new=g['ss_ambc_b_chain'];old=g['ss_ambc_b'];alns=g['alns'];imm=g['immediate_mcf']
    paths=[e.DEST/name for name in ['运输量比较.png','运输与返场时间线.png','到站SOC与换电次数.png']]
    assert all(path.exists() for path in paths),'Generate scientific plots in the experiment analysis environment first'
    doc=Document();sec=doc.sections[0]
    sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    sec.top_margin=sec.bottom_margin=Inches(.7);sec.left_margin=sec.right_margin=Inches(.75)
    for name in ['Normal','Title','Heading 1','Heading 2','Caption']:
        style=doc.styles[name];style.font.name='Calibri';style.font.color.rgb=RGBColor(0,0,0)
        style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
        style.paragraph_format.space_after=Pt(6)
        if name!='Normal':
            for b in list(style.element.iter(qn('w:pBdr'))):b.getparent().remove(b)
    doc.styles['Normal'].font.size=Pt(11);doc.styles['Normal'].paragraph_format.line_spacing=1.18
    doc.styles['Title'].font.size=Pt(20)
    doc.styles['Heading 1'].font.size=Pt(14);doc.styles['Heading 1'].paragraph_format.space_before=Pt(10)
    doc.styles['Heading 2'].font.size=Pt(12);doc.styles['Heading 2'].paragraph_format.space_before=Pt(8)
    footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
    def p(t):return doc.add_paragraph(t)
    def h(t,level=1):doc.add_heading(t,level)
    def page(t):doc.add_page_break();h(t)
    def table(headers,rows,widths):
        t=doc.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
        for c,w in zip(t.columns,widths):c.width=Inches(w)
        for c,text in zip(t.rows[0].cells,headers):c.text=str(text)
        for row in rows:
            for c,text in zip(t.add_row().cells,row):c.text=str(text)
        for i,row in enumerate(t.rows):
            trpr=row._tr.get_or_add_trPr();trpr.append(OxmlElement('w:cantSplit'))
            if i==0:trpr.append(OxmlElement('w:tblHeader'))
            for j,c in enumerate(row.cells):
                c.width=Inches(widths[j]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                tcpr=c._tc.get_or_add_tcPr();borders=OxmlElement('w:tcBorders')
                for edge in ['top','bottom','left','right']:
                    x=OxmlElement('w:'+edge);x.set(qn('w:val'),'single');x.set(qn('w:sz'),'4');x.set(qn('w:color'),'D9D9D9');borders.append(x)
                tcpr.append(borders);m=OxmlElement('w:tcMar')
                for side in ['top','bottom','left','right']:
                    x=OxmlElement('w:'+side);x.set(qn('w:w'),'65');x.set(qn('w:type'),'dxa');m.append(x)
                tcpr.append(m);shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'DCE6EF' if i==0 else 'FFFFFF');tcpr.append(shade)
                for para in c.paragraphs:
                    para.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 else WD_ALIGN_PARAGRAPH.CENTER
                    para.paragraph_format.space_after=Pt(2);para.paragraph_format.line_spacing=1.06
                    for r in para.runs:r.font.size=Pt(10);r.bold=i==0
        p('')
    def image(path,caption,width=6.9):
        para=p('');para.paragraph_format.keep_with_next=True
        para.add_run().add_picture(str(path),width=Inches(width));doc.add_paragraph(caption,style='Caption')
    change=lambda a,b:100*(a/b-1) if b else 0
    gain=change(new['total_tons'],old['total_tons']);ag=change(new['total_tons'],alns['total_tons'])
    p0=doc.add_paragraph('煤剥混合工况下任务链感知调度改进分析',style='Title')
    p('本报告评价任务链候选、机会换电和生产退出决策改进后的SS-AMBC-B，在100辆矿车、10台电铲、5座换电站、每站5个电池周转名额条件下的运行表现。仅新增20次新方法正式运行，另作新方法工程核验。原SS-AMBC-B、立即MCF与ALNS全部复用历史归档，未重新运行。')
    h('一 主要结论')
    p(f"新方法平均运输量为{fmt(new['total_tons'],0)} t，相对原SS-AMBC-B变化{gain:+.2f}%，相对ALNS变化{ag:+.2f}%。平均换电{fmt(new['swap_count'],2)}次，半班前返场{fmt(new['half_shift_return_count'],2)}辆，每次运行最低到站SOC的均值为{fmt(new['swap_arrival_soc_min_pct'],3)}%。完整独立审计通过{new['audit_passed']}/20次。")
    table(['方法','运输量 t','换电次数','半班前返场 辆','最低到站SOC %'],
      [[NAMES[a],fmt(g[a]['total_tons'],0),fmt(g[a]['swap_count'],2),fmt(g[a]['half_shift_return_count'],2),fmt(g[a]['swap_arrival_soc_min_pct'],3)] for a in ORDER],
      [1.45,1.35,1.1,1.5,1.6])
    p('表中最低到站SOC为每次运行最小值的20次均值，不是所有到站事件SOC的平均值。立即MCF的种子与另外三种方法不同，只作历史均值参照。提前返场采用半班前630 min的可复核口径，不直接判定每次返场都不合理。')
    if new['total_tons']<alns['total_tons']:
        closed=100*(new['total_tons']-old['total_tons'])/(alns['total_tons']-old['total_tons'])
        p(f'新方法缩小了原B相对ALNS运量差距的{closed:.2f}%，但尚未超过ALNS。20个种子中，新方法运量均高于原B、均低于ALNS。当前结果支持候选与任务链组织的增量改善，不支持宣称该工况最优。')
    else:p('新方法在该固定配置中取得较高运输量，但结论限于本轮场景与已复用种子，不能据此推断全工况最优或替代独立新种子确认。')
    page('二 比较范围与信息条件')
    p('矿区模型、车型、路线查询库及服务资源沿用冻结版本。班次1260 min，统一电牛145和800 kWh电池，换电作业基准6 min。换下电池充电时间按电量缺口线性计算，0%至100%的参考时间为75 min。每个电池周转名额对应独立参考充电能力，未增加站级总功率约束。')
    table(['因素','沿用设置'],[
      ['实际道路时间','基准值±10%均匀波动'],['道路时间点预测','独立±5%均匀波动'],
      ['能耗点预测','±10%路线类别偏差，实际消耗保持基准'],['装载 卸载 换电作业','各为基准值±10%三角分布'],
      ['未加入因素','SOC观测误差、充电随机误差、故障、停运和封路'],
      ['公共安全条件','运输剩余SOC 21.5808%，换电到站与返场SOC 19%；原返场保护不改']], [2.0,5.0])
    p('新方法只读取当前车辆状态、公开服务承诺、路线预测及声明的波动支持范围。当前SOC保持准确，未来实际通行与服务抽样不作为候选评价输入。公开预测日历与实际执行日历分离；选择当前动作后仍由原执行流程进行预约、重检与安全处置。')
    p('新方法采用20885001至20885020，与原B及ALNS逐种子配对。立即MCF复用20485001至20485020，不作配对检验。两组种子使用相同环境随机生成规则，但不是相同随机实现。原B采用冻结的混合工况权重；ALNS保持每批512次候选评价预算。')
    p('这组20个种子的历史结果曾被用于认识原方法的不足，因此本轮属于已有种子上的探索性配对改进评价，而非全新封闭确认。参数在本轮正式运行前冻结，不根据正式排名继续调参。后续若作为主要定论，仍应在另行锁定的新种子上验证；本次未增加该类运行。')
    p(f"工程核验包括短班次确定性回放、规划过程禁止读取未来实际随机抽样、规划不修改物理状态、共享电铲名额不重复，以及一个完整班次的安全检查。20次正式结果均保留，审计未通过时不会从平均值中剔除。旧文件散列核查结果为{'全部保持不变' if data['baseline_sources_unchanged'] else '存在变化需核查'}。")
    page('三 新方法的实际实现')
    h('任务候选与共享资源',2)
    p('对每辆车枚举电铲与合法卸载点组合，用原完整任务链能量和返场检查筛选。每台电铲按当前完成时间、卸载后剩余SOC和后续接近电铲的条件保留最多三个不同代表卸载点，不再对全部候选统一按短循环费用截取前12条。采煤与剥离电铲分别保留选择机会，不新增煤剥比例、产量配额或物料收益权重。')
    p('同一车辆到同一电铲服务名额的多个卸载方案经任务链评价后保留最优方案，再进入共享MCF。名额身份仍为电铲及其虚拟顺序，不按卸载点重复增加容量。虚拟换电顺序名额同样不增加实际工位或电池库存；物理日历仍决定服务开始和结束。')
    h('有限后续生产与机会换电',2)
    p('以120 min为评价窗口，临近班末截断。对第一动作预览一个后续生产循环，必要时插入一次补能。后续电铲按每类物料中距离较近的两台筛选，并枚举合法卸载点。公开日历被复制后用于推演，不占用真实未来资源。跨窗口生产保留分数化终端进度，仅用于评分，不记入实际完成吨位。')
    p('预测生产完成信用以120 min为尺度；已考虑的时间、排队及SOC需求次级系数分别为0.15、0.05和0.02，并保留原B的装载断供与下游拥挤修正。它们是冻结工程参数，不是企业货币价格，也未通过本轮20个种子寻找最优值。有限预览没有精确解决全部车辆的多阶段联合优化。')
    p('原强制换电阈值及预防性换电候选范围不变。非强制换电需体现后续生产机会，否则不参与机会换电竞争；若补能是安全返场所必需，则不能因没有生产收益而删除。现在运输与现在换电均使用同一预测窗口评价，同时计入换电后的生产位置条件。')
    h('安全等待与生产退出',2)
    p('增加车辆级等待后重派，默认1 min复核、连续等待上限5 min。等待前使用原公开返场保护，并确认延迟后的安全出口。当前批次服务名额竞争时也可暂缓某辆车；达到等待上限后重建完整候选，仍无生产或必要补能机会才进入安全退出。该等待不同于D3QN的微批聚合等待。')
    p('D3QN网络及权重不重新训练，MCF求解器不更换，公共执行保护和独立审计不变。因此结果属于候选、后续评价和退出组织共同改动的整体效果，不能把全部收益归于某一个组件。')
    page('四 运输表现与任务结构')
    image(paths[0],'图1 四种方法的平均运输量与单方法均值95%区间')
    table(['方法','采煤量 t','剥离量 t','电铲利用率 %','示例费用 元每吨'],
      [[NAMES[a],fmt(g[a]['coal_tons'],0),fmt(g[a]['spoil_tons'],0),fmt(g[a]['avg_shovel_utilization_pct'],2),fmt(g[a]['unit_example_cost'],3)] for a in ORDER],
      [1.5,1.35,1.35,1.4,1.4])
    p(f"相对原B，新方法采煤量变化{fmt(new['coal_tons']-old['coal_tons'],0)} t，剥离量变化{fmt(new['spoil_tons']-old['spoil_tons'],0)} t。总吨位变化需要结合两类作业分别理解，不能直接称为煤炭产量增益或经营收入增长。平均电铲利用率由{fmt(old['avg_shovel_utilization_pct'],2)}%变为{fmt(new['avg_shovel_utilization_pct'],2)}%。")
    p(f"采煤增量占总运量增量的{100*(new['coal_tons']-old['coal_tons'])/(new['total_tons']-old['total_tons']):.2f}%，本次改善主要来自采煤运输恢复。与ALNS的剩余运量差中，剥离部分占{100*(alns['spoil_tons']-new['spoil_tons'])/(alns['total_tons']-new['total_tons']):.2f}%，因此不能仅凭混合总量把剩余不足概括为采煤任务协调问题。")
    p(f"与ALNS相比，新方法总吨位差为{fmt(new['total_tons']-alns['total_tons'],0)} t，采煤量差为{fmt(new['coal_tons']-alns['coal_tons'],0)} t，剥离量差为{fmt(new['spoil_tons']-alns['spoil_tons'],0)} t。有限后续评价与更广的候选不等同于ALNS的滚动多车辆搜索，因此即使缩小差距，也不能据此认为两者已等效。")
    p('示例费用沿用历史参数：电能1元/kWh、车辆10元/h、电铲100元/h、站点20元/h、周转名额2元/h及每次换电服务20元，服务费不含电费。能量由SOC和配置容量换算，非实测电量；费用只表示一致假设下的相对测算，不代表企业实际结算成本。')
    page('五 提前返场与持续生产')
    image(paths[1],'图2 平均累计运输量及累计返场车辆数')
    table(['方法','630 min前返场 辆','1170 min前返场 辆','平均返场时刻 min','最终返场 辆'],
      [[NAMES[a],fmt(g[a]['half_shift_return_count'],2),fmt(g[a]['before_endgame_return_count'],2),fmt(g[a]['mean_return_clock_min'],2),fmt(g[a]['returned_trucks'],0)] for a in ORDER],
      [1.5,1.45,1.55,1.35,1.15])
    p(f"新方法半班前返场数量相对原B变化{fmt(new['half_shift_return_count']-old['half_shift_return_count'],2)}辆，平均返场时刻变化{fmt(new['mean_return_clock_min']-old['mean_return_clock_min'],2)} min。返场推迟本身不必然有利，需要同时看到班次中后段运输积累是否增加，以及最终安全返场是否完成。")
    counts=data['chain_diagnostics_total'];reasons=data['return_reasons_total']
    p(f"20次新方法共执行车辆级等待{counts.get('vehicle_wait_actions',0):,}次，记录等待后恢复运输{counts.get('resumed_production_after_wait',0):,}次。该数值按恢复事件计数，不是独立车辆数。记录的返场理由为：等待上限后无生产链{reasons.get('no_productive_chain_after_wait',0):,}次，退出时限或无安全等待机会{reasons.get('exit_deadline_or_no_safe_wait',0):,}次。")
    p('逐车核查等待后的下一项非等待动作，2000条等待序列均以返场结束，没有观察到等待后直接恢复运输或经换电恢复生产。因此本轮等待主要起退出前复核作用，未体现直接增产价值；不能把运量增加归因于等待机制。候选与换电组织共同改善持续生产的解释更符合记录，但二者独立贡献仍未分离。')
    p('退出理由是算法作出选择时的诊断，不是事后穷举得到的全局最优反事实。某辆车已无安全或有效后续任务时，合理返场仍应保留；不能把提前返场次数一律压到零作为优化目标。未设置只为延后返场而长期空等的奖励。')
    page('六 换电行为与到站SOC')
    image(paths[2],'图3 每次运行最低到站SOC分布与平均换电次数')
    table(['方法','换电 次','到站SOC均值 %','最低SOC均值 %','20次最差SOC %'],
      [[NAMES[a],fmt(g[a]['swap_count'],2),fmt(g[a]['swap_arrival_soc_mean_pct'],2),fmt(g[a]['swap_arrival_soc_min_pct'],3),fmt(g[a]['worst_arrival_soc_pct'],3)] for a in ORDER],
      [1.5,1.1,1.4,1.5,1.5])
    p(f"新方法平均换电次数相对原B变化{change(new['swap_count'],old['swap_count']):+.2f}%，每次换电对应的全班运输量由{fmt(old['tons_per_swap'],1)} t变为{fmt(new['tons_per_swap'],1)} t；这一比值只描述全班运输量与换电服务负担，不表示单块电池的实测续航。")
    p(f"平均补能绕行距离为{fmt(new['swap_travel_km'],1)} km，原B为{fmt(old['swap_travel_km'],1)} km。换下电池平均充电时间为{fmt(new['charging_minutes_mean'],2)} min，原B为{fmt(old['charging_minutes_mean'],2)} min。延后换电可能减少服务次数，也可能增加单次充电缺口，因此需同时检查换电等待与电池周转，不能只追求更少换电。")
    p(f"新方法换电累计等待为{fmt(new['swap_queue_min'],1)}车·min，原B为{fmt(old['swap_queue_min'],1)}车·min。最低到站SOC的最差值为{fmt(new['worst_arrival_soc_pct'],3)}%，相对19%运行下限仍需按逐次回放判断。较低SOC并不自动意味着更高风险或更好效率；较高SOC也不能独立证明更优安全性。")
    p(f"预防性换电由每班{fmt(old['preventive_swap_count'],2)}次变为{fmt(new['preventive_swap_count'],2)}次，按原阈值分类的强制换电由{fmt(old['forced_swap_count'],2)}次变为{fmt(new['forced_swap_count'],2)}次。这表明补能时机整体后移，并非强制换电阈值下降。最差到站裕度仅为{fmt(new['worst_arrival_soc_pct']-19,3)}个SOC百分点，当前通过审计不等于仍有很大额外误差承受空间。")
    p(f"本轮新方法完整审计通过{new['audit_passed']}/20次。安全结论限于声明的有限波动、准确当前SOC及既有保护条件，未检验SOC观测误差、设备故障与道路封闭。")
    page('七 配对差值与逐次结果')
    table(['比较','运量差 t','95%区间 t','Holm校正p','胜 平 负'],
      [[f"新方法 对 {NAMES[a]}",fmt(data['paired'][a]['total_tons']['mean_difference'],0),
        f"[{fmt(data['paired'][a]['total_tons']['ci95'][0],0)}, {fmt(data['paired'][a]['total_tons']['ci95'][1],0)}]",
        f"{data['paired'][a]['total_tons']['holm_p']:.3g}",
        '/'.join(str(data['paired'][a]['total_tons'][k]) for k in ['wins','ties','losses'])] for a in ['ss_ambc_b','alns']],
       [1.75,1.0,2.05,1.1,1.1])
    p('配对差值定义为新方法减去对应历史方法，统计单位为运行种子。运量采用配对t区间，并对两项主要运量比较作Holm校正；归档同时提供配对自助区间。已有种子曾被查看，因此这些区间用于探索性描述，不能消除方法设计阶段对历史结果的适应。立即MCF不列入配对检验。')
    lookup={a:{r['seed']:r for r in data['rows'] if r['policy']==a} for a in ['ss_ambc_b_chain','ss_ambc_b','alns']}
    table(['种子尾号','新方法 t','原B t','ALNS t','新方法换电 次','新方法最低SOC %'],
      [[str(seed)[-4:],fmt(lookup['ss_ambc_b_chain'][seed]['kpi']['total_tons'],0),
        fmt(lookup['ss_ambc_b'][seed]['kpi']['total_tons'],0),fmt(lookup['alns'][seed]['kpi']['total_tons'],0),
        fmt(lookup['ss_ambc_b_chain'][seed]['kpi']['swap_count'],0),fmt(lookup['ss_ambc_b_chain'][seed]['kpi']['swap_arrival_soc_min_pct'],3)] for seed in e.TEST],
      [.65,1.05,1.05,1.05,1.4,1.8])
    page('八 计算代价与机制判断')
    table(['方法','每班墙钟耗时 s','装载等待 车min','卸载等待 车min','换电等待 车min'],
      [[NAMES[a],fmt(g[a]['mean_run_seconds'],2),fmt(g[a]['load_queue_min'],1),fmt(g[a]['dump_queue_min'],1),fmt(g[a]['swap_queue_min'],1)] for a in ORDER],
      [1.5,1.35,1.4,1.4,1.35])
    p('墙钟耗时来自不同批次的归档运行，新方法正式运行采用4进程并行，历史方法的运行批次和机器负载未统一。因此本表仅说明工程量级，不能作为严格的同机计算速度排名。生产时间轴未扣除机器求解耗时，不能把墙钟秒数直接解释为实际矿区停产损失。')
    p(f"新方法装载累计等待高于原B，但运量和电铲利用率同时提高，说明允许一定的有效排队比一味压低即时等待更有利于本场景的持续生产。与此同时，换电等待仍约为ALNS的{new['swap_queue_min']/alns['swap_queue_min']:.2f}倍，电铲利用率低{alns['avg_shovel_utilization_pct']-new['avg_shovel_utilization_pct']:.2f}个百分点，显示补能与车铲衔接仍有改进空间。这里是机制线索，不是已经定位唯一瓶颈的证明。")
    p(f"新方法共检查装卸组合{counts.get('transport_pairs_examined',0):,}次，公共完整任务链筛选拒绝{counts.get('public_transport_guard_rejected',0):,}次，过滤没有后续生产价值的预防性换电候选{counts.get('unproductive_preventive_swap_filtered',0):,}次。计数包含不同车辆、时刻及重检，同一物理路线可重复出现，不能当作独立任务样本量。")
    p('任务候选扩大可以减少预先固定卸载点造成的机会遗漏；后续生产评价使补能不再只与当前短期服务时间比较；等待后重派将临时不可派与生产结束区分。实际观察到的运输、换电和返场变化与这些机制相符时，可以作为联合解释，但没有逐组件消融，不能量化每一项独立贡献。')
    p('MCF仍主要负责当前批次的共享名额分配。后续推演按单车有限链进行，不会把其他尚未出现的请求假定为已到达，也未联合优化全班次生产比例。后续价值可能高估多个车辆同时争取的生产机会，顺序承诺和公共执行重检只能保证可执行性，不保证全局生产最优。')
    p('本轮只改变一个煤剥混合配置，没有评估全剥离迁移、车铲扩容或新设施经济最优点。所有旧方法保持原配置，属于冻结基线下的增量工程比较，不是重新充分调优全部方法后的最终排名。')
    page('九 可用于论文的表述与使用建议')
    h('方法表述',2)
    p('针对煤剥混合运输中装卸组合、补能时机与生产退出相互影响的问题，在学习增强微批调度框架中引入任务链感知候选组织。方法枚举合法装卸组合，以公开资源承诺和路线需求检查完整任务链，在共享装载服务名额下保留具有不同下游条件的候选，并通过有限后续生产评价协调当前运输与机会补能。对临时不可派车辆设置有界安全等待及重新决策机制，保持原有能量、资源和固定停车点返场约束，由最小费用流完成当前批次分配。')
    h('结果表述',2)
    p(f"在煤剥混合100车、10铲、5座换电站及每站5个电池周转名额的情景中，保持道路、装卸与换电常态联合波动，对改进方法运行20个既有配对种子。其平均运输量为{fmt(new['total_tons'],0)} t，相对原SS-AMBC-B变化{gain:+.2f}%；平均换电次数由{fmt(old['swap_count'],2)}次变为{fmt(new['swap_count'],2)}次，半班前返场车辆由{fmt(old['half_shift_return_count'],2)}辆变为{fmt(new['half_shift_return_count'],2)}辆。每次运行最低到站SOC的平均值为{fmt(new['swap_arrival_soc_min_pct'],3)}%，完整回放审计通过{new['audit_passed']}/20次。")
    if new['total_tons']<alns['total_tons']:
        p(f"与采用512次候选评价预算的ALNS相比，改进方法平均运输量仍相差{fmt(alns['total_tons']-new['total_tons'],0)} t。该结果说明扩大可行候选和改善生产退出能够改变运行表现，但有限任务链评价尚不能替代多车辆滚动搜索；不同方法的综合价值仍需结合运量、补能服务负担和实现开销判断。")
    else:p(f"相对ALNS，改进方法在本配置下平均运输量变化{ag:+.2f}%。该比较属于既有种子上的探索性结果，尚需独立新种子及更多资源配置检验，不能据此宣称跨场景最优。")
    p(f"立即MCF历史平均运输量为{fmt(imm['total_tons'],0)} t，新方法均值相对变化{change(new['total_tons'],imm['total_tons']):+.2f}%。由于种子集合不同，该差异仅作为历史参照，不解释为同种子增益或显著性结论。")
    h('结论使用边界',2)
    p('正文可突出有数据支持的增量改进，但不写成所有工况均优于ALNS，不以更低到站SOC单独证明风险增加或能效提高，也不把推迟返场直接等同于有效增产。实际运营费用仍需企业计费参数与实测电量支持。若用于论文最终主结论，应另行预先锁定新种子确认；本次严格未重跑任何旧方法。')
    p('复现材料与本报告同目录：实验归档包含冻结设计、工程核验、20次正式结果、独立回放、逐次指标及配对统计；实现压缩包保存新增源码和入口。原B及ALNS来自六策略正式归档，立即MCF来自联合波动归档，均通过散列核对保持不变。')
    path=e.DEST/'煤剥混合任务链感知调度改进分析报告.docx';doc.save(path)
    e.write(e.DEST/'报告构建记录.json',dict(report=str(path),sha256=e.sha(path),new_runs=20,qa='awaiting_render'))
    print(str(path))

if __name__=='__main__':main()

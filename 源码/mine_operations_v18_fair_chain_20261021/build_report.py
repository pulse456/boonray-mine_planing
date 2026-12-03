"""Create Word from archived observations, without presupposing improvement."""
import experiment as e
from analyze import NAMES,ORDER

def f(x,n=1):return '—' if x is None else f'{x:,.{n}f}'
def change(x,y):return 100*(x/y-1) if y else 0.

def figures(data):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family':'Microsoft YaHei','font.size':12,'axes.unicode_minus':False})
    g=data['groups'];colors=['#386F6B','#6F9C95','#637B94','#C98754','#A1A7AE'];labels=[NAMES[p] for p in ORDER]
    fig,ax=plt.subplots(figsize=(10,4),constrained_layout=True)
    ax.bar(range(5),[g[p]['total_tons']/1000 for p in ORDER],color=colors,
           yerr=[(g[p]['tons_ci95'][1]-g[p]['total_tons'])/1000 for p in ORDER],capsize=3)
    ax.set_xticks(range(5),labels,rotation=15);ax.set_ylabel('平均运输量 / 千吨');ax.set_ylim(bottom=0);ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    fig.savefig(e.DEST/'运输量比较.png',dpi=190);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(10,4),constrained_layout=True)
    for p,c in zip(ORDER,colors):
        axes[0].plot([0,210,420,630,840,1050,1260],[x/1000 for x in g[p]['cumulative_tons']],'-o',color=c,label=NAMES[p],ms=3)
        axes[1].plot([0,210,420,630,840,1050,1260],g[p]['cumulative_returns'],'-o',color=c,label=NAMES[p],ms=3)
    axes[0].set(xlabel='班次时刻 / min',ylabel='累计运输量 / 千吨')
    axes[1].set(xlabel='班次时刻 / min',ylabel='累计返场车辆数')
    for ax in axes:ax.grid(alpha=.2);ax.legend(fontsize=9)
    fig.savefig(e.DEST/'运输与返场时间线.png',dpi=190);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(10,4),constrained_layout=True)
    vals=[[r['kpi']['swap_arrival_soc_min_pct'] for r in data['rows'] if r['policy']==p] for p in ORDER]
    axes[0].boxplot(vals,tick_labels=labels,showmeans=True);axes[0].axhline(19,color='#B75F52',ls='--',lw=1)
    axes[0].set_ylabel('每次运行最低到站SOC / %')
    axes[1].bar(range(5),[g[p]['swap_wait_per_event_min'] for p in ORDER],color=colors)
    axes[1].set_xticks(range(5),labels);axes[1].set_ylabel('平均单次换电等待 / min')
    for ax in axes:ax.tick_params(axis='x',labelrotation=25,labelsize=9);ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    fig.savefig(e.DEST/'到站SOC与补能等待.png',dpi=190);plt.close(fig)
    fig,ax=plt.subplots(figsize=(10,3.9),constrained_layout=True)
    ids=[f'FAC_{i:03d}' for i in range(5,11)];width=.25
    for j,p in enumerate(['ss_ambc_b_fair','ss_ambc_b_chain','alns']):
        ax.bar([i+(j-1)*width for i in range(6)],[g[p]['shovel_jobs'][sid] for sid in ids],width,label=NAMES[p],color=colors[0 if j==0 else 1 if j==1 else 3])
    ax.set_xticks(range(6),ids);ax.set_ylabel('每班平均完成趟次');ax.legend(fontsize=10);ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    fig.savefig(e.DEST/'剥离电铲任务分布.png',dpi=190);plt.close(fig)

def main():
    from docx import Document
    from docx.shared import Inches,Pt,RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    data=e.read(e.R/'analysis.json');g=data['groups'];n=g['ss_ambc_b_fair'];v1=g['ss_ambc_b_chain'];b=g['ss_ambc_b'];a=g['alns']
    doc=Document();sec=doc.sections[0];sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    sec.top_margin=sec.bottom_margin=Inches(.7);sec.left_margin=sec.right_margin=Inches(.75)
    for name in ['Normal','Title','Heading 1','Heading 2','Caption']:
        style=doc.styles[name];style.font.name='Calibri';style.font.color.rgb=RGBColor(0,0,0)
        style.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体');style.paragraph_format.space_after=Pt(6)
        for border in list(style.element.iter(qn('w:pBdr'))):border.getparent().remove(border)
    doc.styles['Normal'].font.size=Pt(11);doc.styles['Normal'].paragraph_format.line_spacing=1.16
    doc.styles['Title'].font.size=Pt(19);doc.styles['Heading 1'].font.size=Pt(14);doc.styles['Heading 2'].font.size=Pt(12)
    for name in ['Heading 1','Heading 2']:doc.styles[name].paragraph_format.space_before=Pt(9)
    footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');footer._p.append(fld)
    def p(text):return doc.add_paragraph(text)
    def h(text,level=1):doc.add_heading(text,level)
    def page(text):
        heading=doc.add_heading(text,1)
        heading.paragraph_format.page_break_before=True
    def table(headers,rows,widths):
        t=doc.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
        for c,w in zip(t.columns,widths):c.width=Inches(w)
        for c,text in zip(t.rows[0].cells,headers):c.text=str(text)
        for row in rows:
            for c,text in zip(t.add_row().cells,row):c.text=str(text)
        for i,row in enumerate(t.rows):
            pr=row._tr.get_or_add_trPr();pr.append(OxmlElement('w:cantSplit'))
            if i==0:pr.append(OxmlElement('w:tblHeader'))
            for j,c in enumerate(row.cells):
                c.width=Inches(widths[j]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                tcpr=c._tc.get_or_add_tcPr();borders=OxmlElement('w:tcBorders')
                for edge in ['top','bottom','left','right']:
                    x=OxmlElement('w:'+edge);x.set(qn('w:val'),'single');x.set(qn('w:sz'),'4');x.set(qn('w:color'),'D9D9D9');borders.append(x)
                tcpr.append(borders);m=OxmlElement('w:tcMar')
                for side in ['top','bottom','left','right']:
                    x=OxmlElement('w:'+side);x.set(qn('w:w'),'60');x.set(qn('w:type'),'dxa');m.append(x)
                tcpr.append(m);shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'DCE6EF' if i==0 else 'FFFFFF');tcpr.append(shade)
                for para in c.paragraphs:
                    para.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 else WD_ALIGN_PARAGRAPH.CENTER
                    para.paragraph_format.space_after=Pt(2);para.paragraph_format.line_spacing=1.06
                    for r in para.runs:r.font.size=Pt(10);r.bold=i==0
        spacer=p('')
        spacer.paragraph_format.line_spacing=Pt(1)
        spacer.paragraph_format.space_before=Pt(0)
        spacer.paragraph_format.space_after=Pt(3)
        spacer.add_run().font.size=Pt(1)
    def image(name,caption):
        para=p('');para.paragraph_format.keep_with_next=True
        para.add_run().add_picture(str(e.DEST/name),width=Inches(6.9));doc.add_paragraph(caption,style='Caption')
    delta=n['total_tons']-v1['total_tons'];adelta=n['total_tons']-a['total_tons']
    doc.add_paragraph('煤剥混合公平前瞻与共同日历调度分析',style='Title')
    p('本报告评价SS-AMBC-B的新一轮任务链改进，统一换电与运输首动作的生产预览深度，优化剥离及下游任务候选，并引入共同临时日历和事件驱动退出复核。仅新增新版本20次正式运行及必要工程核验，上一任务链版本、原B、ALNS和立即MCF均复用归档，不重新执行。')
    h('一 主要结果')
    p(f"公平前瞻B V2平均运输量为{f(n['total_tons'],0)} t，相对任务链B V1变化{change(n['total_tons'],v1['total_tons']):+.2f}%，相对原B变化{change(n['total_tons'],b['total_tons']):+.2f}%，相对ALNS变化{change(n['total_tons'],a['total_tons']):+.2f}%。平均换电{f(n['swap_count'],2)}次，半班前返场{f(n['half_shift_return_count'],2)}辆，完整审计通过{n['audit_passed']}/20次。")
    table(['方法','运输量 t','换电 次','半班前返场 辆','最低SOC均值 %'],
      [[NAMES[q],f(g[q]['total_tons'],0),f(g[q]['swap_count'],2),f(g[q]['half_shift_return_count'],2),f(g[q]['swap_arrival_soc_min_pct'],3)] for q in ORDER],
      [1.5,1.35,1.1,1.55,1.5])
    if adelta<0:
        p(f"新版本与ALNS仍相差{f(-adelta,0)} t。相对V1的变化应结合换电等待、空驶和退出时间判断，不能因实现了更多机制就预设算法更优。相同20个种子中，新版本对V1的运量胜平负为"+'/'.join(str(data['paired']['ss_ambc_b_chain']['total_tons'][k]) for k in ['wins','ties','losses'])+'。')
    else:
        p(f"本配置中，新版本平均运输量较ALNS变化{f(adelta,0)} t。该结果仅限于复用种子的探索性比较，不代表跨配置最优或新封闭确认。")
    p('最低SOC均值指每次运行最低到站SOC的20次均值。立即MCF使用不同的历史种子，表内均值仅作参照，不进行配对显著性解释。全部正式记录保留，未通过审计的运行不从平均值中删除。')
    p(f"本轮呈现增运与费用的取舍：相对V1，累计换电等待变化{change(n['swap_queue_min'],v1['swap_queue_min']):+.2f}%，但单位示例费用变化{change(n['unit_example_cost'],v1['unit_example_cost']):+.2f}%。因此V2可以作为生产表现改进版本，不能直接称为相对V1的降本优胜方案。")
    page('二 环境与比较口径')
    p('场景固定为煤剥混合100辆电牛145、10台电铲、5座换电站、每站5个电池周转名额，班次1260 min。沿用原地图、路线查询、800 kWh容量及全部服务资源。换电基准6 min；换下电池按SOC缺口线性充电，0%至100%参考75 min。未设置站级总充电功率约束，每个周转名额仍按独立参考充电能力处理。')
    table(['项目','保持设置'],[
      ['实际道路时间','基准值±10%均匀波动'],['道路时间点预测','独立±5%均匀波动'],
      ['路线能耗点预测','±10%路线类别偏差，实际消耗沿用基准'],['装载 卸载 换电服务','各采用基准值±10%三角分布'],
      ['未加入扰动','SOC观测误差、充电随机误差、故障、停运和封路'],
      ['安全边界','运输剩余SOC 21.5808%；换电到站与返场SOC 19%；公共保护不改']], [2.,5.])
    p('新版本使用20885001至20885020，与V1、原B和ALNS逐种子配对。立即MCF复用20485001至20485020，作为非配对历史参照。所有方法共享同一物理模型与随机生成机制；不同任务和时刻可能对应不同具体随机事件，不要求事件逐项相同。')
    p('D3QN采用原混合工况冻结权重，不新增训练。强制换电阈值、预防性换电范围、完整任务链与固定归属停车点不变。算法只读取当前车辆、已观察请求及公开预约；未来实际通行和服务抽样不进入规划。')
    p('这些种子的历史结果已参与问题识别，因此本轮属于探索性改进比较。实现和参数在正式运行前冻结，正式结果未用于再调参。旧基线不重新训练或调优，不能将本轮称为全部方法同预算重新优化后的最终排名。')
    p('工程核验包括两类首动作均可预览两趟生产的结构测试、短班次确定性回放、禁止未来实际随机抽样的规划检查、物理状态不被规划修改、共享名额不重复，以及完整班次独立审计。工程运行不纳入20次正式均值。')
    page('三 新版本的实现')
    h('统一生产深度与换电分支',2)
    p('V1对当前运输通常可预览两趟生产，而当前换电通常只预览一趟后续生产。V2改为所有首动作统一最多两趟生产、最多四个动作及120 min评价窗口，允许换电后继续两趟生产，也允许运输后补能再生产。存在直接运输时仍比较机会换电，不再等直接运输分支消失才展开补能。')
    p('前瞻采用宽度为2的有界候选扩展，保留生产和换电分支，避免换电分支尚未体现生产价值时就被删除。跨评价窗口的生产采用终端进度信用，不计为实际完成吨位。生产信用尺度120，时间、排队及SOC需求次级系数分别为0.15、0.05、0.02；电池周转代理项系数0.05。这些均为正式前冻结的时间尺度评分参数，不是企业货币价格。')
    h('剥离及下游候选',2)
    p('当前任务仍先枚举合法电铲与卸载点，按原完整任务链检查筛选。代表卸载点最多四个，兼顾当前完成、剩余电量、完整下一循环条件及补能接入，并补足不同候选。后续候选不再仅选每类最近两台电铲，而是兼顾预计完成及低能耗的物料分类代表，最多保留八条运输候选。没有针对FAC_008设置禁用规则，也没有新增各电铲均衡配额或煤剥比例。')
    h('共同临时日历与退出复核',2)
    p('同一批次先在共同临时日历中安排全部第一动作，再按预计完成先后推演后续链，避免多车同时领取同一个未承诺机会。最多两轮依据其他车辆第一动作重估边际费用并重新求解MCF，只在共同预测评分提高时接受替换。虚拟装载名额仍共享，不按卸载点增加物理能力。')
    p('退出前再检查完整装卸目录及可行补能。只有公开服务释放、工位释放或电池就绪事件可能恢复生产，且延迟后原安全出口仍存在时，才等待到该公开事件复核；最多三次事件复核，事件候选来自公开日历，不读取实际事件堆时间。不能恢复生产时直接按原保护退出，不再固定每分钟等待五次。')
    p('候选评分仍是有界近似，共同日历也只协调当前已到达请求，不假定未来请求已经到达。MCF负责当前名额分配，未改成全班次多阶段精确优化，也未修复或放松公共返场保护。')
    page('四 运输表现与煤剥构成')
    image('运输量比较.png','图1 各方法平均运输量及单方法均值95%区间')
    table(['方法','采煤量 t','剥离量 t','电铲利用率 %','示例费用 元每吨'],
      [[NAMES[q],f(g[q]['coal_tons'],0),f(g[q]['spoil_tons'],0),f(g[q]['avg_shovel_utilization_pct'],2),f(g[q]['unit_example_cost'],3)] for q in ORDER],
      [1.5,1.35,1.35,1.4,1.4])
    p(f"相对V1，新版本采煤量变化{f(n['coal_tons']-v1['coal_tons'],0)} t，剥离量变化{f(n['spoil_tons']-v1['spoil_tons'],0)} t，总量变化{f(delta,0)} t。相对ALNS，采煤与剥离分项分别相差{f(n['coal_tons']-a['coal_tons'],0)}和{f(n['spoil_tons']-a['spoil_tons'],0)} t。综合吨位不能直接称为煤炭产量或经营收入。")
    p('示例费用沿用电能1元/kWh、车辆10元/h、电铲100元/h、站点20元/h、周转名额2元/h及换电服务20元/次的假设，服务费不含电费。电能由SOC和配置容量换算，非实测计量。费用变化只表示一致范围下的情景测算，不代表企业已经实现的结算降本。')
    p(f"V2单位容量换算电耗为{f(n['equivalent_kwh_per_t'],3)} kWh/t，V1为{f(v1['equivalent_kwh_per_t'],3)}，ALNS为{f(a['equivalent_kwh_per_t'],3)}。V2单位示例费用较V1变化{change(n['unit_example_cost'],v1['unit_example_cost']):+.2f}%，增加的补能服务和单位能量需求没有被新增吨位完全摊薄。")
    page('五 剥离任务流向与空驶')
    image('剥离电铲任务分布.png','图2 六台剥离电铲的平均完成趟次')
    table(['电铲','V2 趟','V1 趟','ALNS 趟'],
      [[sid,f(n['shovel_jobs'][sid],2),f(v1['shovel_jobs'][sid],2),f(a['shovel_jobs'][sid],2)] for sid in [f'FAC_{i:03d}' for i in range(5,11)]],
      [2.,1.65,1.65,1.7])
    p(f"新版本空载接近电铲的平均时间为{f(n['empty_minutes_per_trip'],2)} min/趟，V1为{f(v1['empty_minutes_per_trip'],2)}，ALNS为{f(a['empty_minutes_per_trip'],2)}。空驶里程比例分别为{f(n['empty_distance_ratio']*100,2)}%、{f(v1['empty_distance_ratio']*100,2)}%和{f(a['empty_distance_ratio']*100,2)}%。应同时看任务位置与后续接续，不以电铲利用率越平均越好。")
    p(f"FAC_008在V1中平均完成{f(v1['shovel_jobs']['FAC_008'],2)}趟，V2为{f(n['shovel_jobs']['FAC_008'],2)}趟，ALNS为{f(a['shovel_jobs']['FAC_008'],2)}趟。该变化来自统一候选规则而非人工屏蔽。任务分布是否改善，应结合总量、空驶和能量需求判断，不能把减少某台电铲任务本身当作成功。")
    if n['empty_minutes_per_trip']>v1['empty_minutes_per_trip']:
        p('本轮空载接近时间和空驶比例未按原先预期下降，FAC_008任务也未减少。因此不能声称剥离候选优化已经解决长循环或空驶问题。统一前瞻后生产机会增多，但车辆接续位置仍不够经济，是剩余运量与费用差距的重要线索。')
    p('当前候选与共同日历同时改动，未开展逐组件消融。即使任务流向变化与运量变化一致，也不能将全部增益归因于某一台电铲的重分配。不同方法完成任务的出发位置不同，实际平均循环也不是同起点条件下的路线因果比较。')
    page('六 换电时机与电池周转')
    table(['方法','换电 次','预防性 次','强制 次','平均到站SOC %'],
      [[NAMES[q],f(g[q]['swap_count'],2),f(g[q]['preventive_swap_count'],2),f(g[q]['forced_swap_count'],2),f(g[q]['swap_arrival_soc_mean_pct'],2)] for q in ORDER],
      [1.5,1.25,1.25,1.25,1.75])
    table(['方法','单次等待 min','累计等待 车min','名额就绪等待 车min','平均充电 min'],
      [[NAMES[q],f(g[q]['swap_wait_per_event_min'],2),f(g[q]['swap_queue_min'],1),f(g[q]['inventory_wait_min'],1),f(g[q]['charging_minutes_mean'],2)] for q in ORDER],
      [1.5,1.25,1.45,1.55,1.25])
    p(f"相对V1，新版本换电次数变化{change(n['swap_count'],v1['swap_count']):+.2f}%，平均单次换电等待变化{f(n['swap_wait_per_event_min']-v1['swap_wait_per_event_min'],2)} min。每次换电对应的全班运输量由{f(v1['tons_per_swap'],1)} t变为{f(n['tons_per_swap'],1)} t，该指标仅描述全班产出与服务负担，不是单块电池的实测续航。")
    p(f"当前强制换电占全部换电的比例为{f(100*n['forced_swap_count']/max(1,n['swap_count']),2)}%，V1为{f(100*v1['forced_swap_count']/v1['swap_count'],2)}%。阈值未改变，占比变化反映补能选择与车辆轨迹变化。换电增加可能换取更少库存等待或更多生产，也可能带来额外服务费用，不能单独按次数判断优劣。")
    p('名额就绪等待按所分配周转名额的上次就绪时刻、车辆到站及服务开始时刻计算，是累计换电等待中的一个解释项，不再与累计等待相加。它反映当前配置和到达时序下的库存限制，不代表其他所有电池都不可用，也不能直接替代站级充电功率分析。')
    p(f"充电名额平均利用率为{f(n['charging_slot_utilization_pct'],2)}%，V1为{f(v1['charging_slot_utilization_pct'],2)}%，ALNS为{f(a['charging_slot_utilization_pct'],2)}%。平均占用与局部排队应一起解释，单个配置的结果不足以证明所有补能资源达到系统上限。")
    page('七 到站SOC与完整执行')
    image('到站SOC与补能等待.png','图3 每次运行最低到站SOC分布与平均换电等待')
    table(['方法','最低SOC均值 %','20次最差SOC %','返场车辆 辆','审计通过'],
      [[NAMES[q],f(g[q]['swap_arrival_soc_min_pct'],3),f(g[q]['worst_arrival_soc_pct'],3),f(g[q]['returned_trucks'],0),f"{g[q]['audit_passed']}/20"] for q in ORDER],
      [1.5,1.5,1.5,1.25,1.25])
    p(f"V2最差到站SOC为{f(n['worst_arrival_soc_pct'],3)}%，相对19%运行下限的差为{f(n['worst_arrival_soc_pct']-19,3)}个SOC百分点。该数值描述当前样本的最差裕度，不是额外SOC观测误差的可承受保证。")
    p(f"20次新版本中完整独立审计通过{n['audit_passed']}次。审计覆盖SOC、装卸与换电资源、库存周转、时间线以及固定归属停车点返场。未通过记录的类别为{str(n['violations']) if n['violations'] else '无'}。安全结论只适用于当前声明的随机支持和公共保护条件，不外推到设备故障、SOC测量偏差或无界道路延误。")
    page('八 退出复核与持续生产')
    image('运输与返场时间线.png','图4 平均累计运输量与累计返场车辆数')
    table(['方法','半班前返场 辆','1170分钟前返场 辆','平均返场时刻 min','返场后停车 车min'],
      [[NAMES[q],f(g[q]['half_shift_return_count'],2),f(g[q]['before_endgame_return_count'],2),f(g[q]['mean_return_clock_min'],2),f(g[q]['after_return_parked_min'],1)] for q in ORDER],
      [1.5,1.35,1.55,1.3,1.3])
    diag=n['chain_diagnostics'];follow=n['wait_followups']
    p(f"V2累计车辆等待事件为{diag.get('vehicle_wait_actions',0):,}次，等待后的下一项实际决策记录为{str(follow) if follow else '未发生等待后续序列'}。退出前完整候选复核{diag.get('full_exit_candidate_reviews',0):,}次；事件复核调度计数{diag.get('event_rechecks_scheduled',0):,}次。计数按事件累计，同一车辆可能重复出现。")
    if not follow.get('transport',0) and not follow.get('swap',0):
        p('本轮事件等待没有实际触发，未观察到等待后恢复运输或补能，因此尚不能评价事件复核的复产能力，更不能宣称其直接带来增产。退出前完整候选复核实际执行，固定五分钟等待被取消；运输改善仍需结合候选、前瞻和资源组织解释。')
    else:
        p('等待后的生产或补能记录说明部分公开事件触发了重新参与作业，但没有构建不等待的同车反事实，不能据此把这些车辆全部产出计为事件复核的独立增益。')
    p('返场后的停车时间是执行时间线的实际结果，不等于可全部恢复的生产时间。车辆没有合法完整任务链时及时退出仍然合理，不能以全部车辆必须工作到班末作为安全可行性的替代。')
    page('九 配对差值与逐次记录')
    table(['比较','运量差 t','95%区间 t','Holm校正p','胜 平 负'],
      [[f"V2 对 {NAMES[q]}",f(data['paired'][q]['total_tons']['mean_difference'],0),
        f"[{f(data['paired'][q]['total_tons']['ci95'][0],0)}, {f(data['paired'][q]['total_tons']['ci95'][1],0)}]",
        f"{data['paired'][q]['total_tons']['holm_p']:.3g}",'/'.join(str(data['paired'][q]['total_tons'][k]) for k in ['wins','ties','losses'])]
       for q in ['ss_ambc_b_chain','ss_ambc_b','alns']], [1.65,1.05,2.05,1.15,1.1])
    p('差值为V2减去历史方法，以运行种子为统计单位；三项主要运量比较进行Holm校正，归档同时提供配对自助区间。复用已查看种子的选择适应不能由区间或p值消除，以下均为探索性描述，不代替独立新种子确认。')
    lookup={q:{r['seed']:r for r in data['rows'] if r['policy']==q} for q in ['ss_ambc_b_fair','ss_ambc_b_chain','alns']}
    table(['种子尾号','V2运输量 t','V1运输量 t','ALNS运输量 t','V2换电 次','V2最低SOC %'],
      [[str(seed)[-4:],f(lookup['ss_ambc_b_fair'][seed]['kpi']['total_tons'],0),
        f(lookup['ss_ambc_b_chain'][seed]['kpi']['total_tons'],0),f(lookup['alns'][seed]['kpi']['total_tons'],0),
        f(lookup['ss_ambc_b_fair'][seed]['kpi']['swap_count'],0),f(lookup['ss_ambc_b_fair'][seed]['kpi']['swap_arrival_soc_min_pct'],3)] for seed in e.TEST],
      [.65,1.2,1.2,1.25,1.15,1.55])
    page('十 计算代价与结论解释')
    table(['方法','墙钟耗时 s','装载等待 车min','卸载等待 车min','换电等待 车min'],
      [[NAMES[q],f(g[q]['elapsed_seconds'],2),f(g[q]['load_queue_min'],1),f(g[q]['dump_queue_min'],1),f(g[q]['swap_queue_min'],1)] for q in ORDER],
      [1.5,1.25,1.45,1.4,1.4])
    p(f"新版本共同日历参与{diag.get('common_calendar_batches',0):,}个批次，完成边际费用重估{diag.get('common_calendar_rounds',0):,}轮，接受预测评分改善的方案{diag.get('common_calendar_accepted',0):,}次。首动作换电且预测链包含两趟生产的选定方案累计{diag.get('first_action_swap_two_production_previews',0):,}次。预测链可能使用跨窗口终端信用，不代表两趟都已实际完成。")
    p(f"实际平均批量为{f(n['mean_batch_size'],3)}辆，平均微批等待为{f(n['mean_batch_window_min'],3)} min。共同日历收益受同时可派请求数量限制；不能因为引入了共同日历就宣称完成全车队的持续多阶段联合优化。D3QN权重未变，任何变化不能归功于重新训练。")
    p('逐次记录显示，每个班次共同日历多车批次均为5个，恰对应初始100辆车分成的5个20车批次；总请求数减清空批次数均为95，表明运行期其余批次均为单车。共同日历确实执行，但本轮没有持续获得与ALNS相同规模的多车聚合机会，这限制了其对运行期车辆错配的改善范围。')
    p('墙钟耗时来自不同批次和负载下的归档，新版本正式采用4进程并行，不能据此作严格的同机速度排名。生产时间轴未直接扣除机器求解耗时，计算秒数不等于实际矿区停产时间。工程参数与实现只冻结一个版本，没有追加调参、组件消融或设施扩容。')
    p('三个主要环节同时调整，因此只能评价整体改进，不分配各组件的独立贡献。若相对V1提高但仍低于ALNS，应将结论落在任务链一致性和运营表现改善；若未提高，也应保留结果，并区分结构修正与生产收益。后续算法选择还需结合服务负担、计算代价和多配置验证。')
    page('十一 可直接用于论文的表述')
    h('方法表述',2)
    p('针对煤剥混合运输中运输首动作与补能首动作的前瞻深度不一致问题，构建统一生产趟数约束下的有界任务链评价方法，在相同预测窗口内比较直接运输、机会换电及后续生产。结合完成时间、能量需求和下游接续条件组织装卸候选，在共享临时资源日历上进行有限次边际费用更新与最小费用流分配。对生产退出采用完整候选复核及公开事件驱动的有界重决策，在保持能量、资源及固定停车点返场约束的条件下协调生产与补能。')
    h('结果表述',2)
    p(f"在100辆矿车、10台电铲、5座换电站及每站5个电池周转名额的煤剥混合场景下，保持道路通行、装卸及换电服务常态联合波动，采用20个既有种子评价改进方法。V2平均运输量为{f(n['total_tons'],0)} t，相对V1变化{change(n['total_tons'],v1['total_tons']):+.2f}%，平均换电次数为{f(n['swap_count'],2)}次，平均电铲利用率为{f(n['avg_shovel_utilization_pct'],2)}%。每次运行最低到站SOC的平均值为{f(n['swap_arrival_soc_min_pct'],3)}%，完整回放审计通过{n['audit_passed']}/20次。")
    p(f"与归档ALNS相比，V2平均运输量差为{f(adelta,0)} t，平均单次换电等待差为{f(n['swap_wait_per_event_min']-a['swap_wait_per_event_min'],2)} min。该比较反映固定配置与既有种子上的整体运营表现，不能单独归因于MCF求解器、清空触发或某一个新增组件。立即MCF使用另一组历史种子，其均值仅作参照。")
    p(f"在既定示例费用参数下，V2单位运输费用为{f(n['unit_example_cost'],3)}元/t，V1为{f(v1['unit_example_cost'],3)}元/t。生产量提高并未同时带来单位费用下降，说明统一前瞻与补能时机改进仍需结合空驶和运营费用评价，而不能只依据吨位选择最终方法。")
    h('适用边界',2)
    p('本轮不增加资源配置、SOC观测误差或偶发故障实验，不声称算法在所有工况最优或已达到系统运力上限。既有种子用于问题识别后又用于改进评价，因此主结论应保留探索性限定，后续正式确认需另行冻结独立种子。本轮未重跑任何历史方法，也未将其归档数值改写为新版本结果。')
    p('报告同目录的实验归档包含冻结设计、工程核验、20次新运行、独立回放、逐次指标及配对统计；新增实现与协议压缩包保存入口和源文件。复现依赖既有冻结仿真内核及其数据，归档中保存绝对来源和散列以检查版本一致性。')
    report=e.DEST/'煤剥混合公平前瞻与共同日历改进分析报告.docx';doc.save(report)
    e.write(e.DEST/'报告构建记录.json',dict(report=str(report),sha256=e.sha(report),qa='awaiting_render',formal_new_runs=20))
    print(str(report))

if __name__=='__main__':main()

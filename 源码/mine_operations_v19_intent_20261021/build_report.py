"""Archive-driven report, rendered with the bundled document runtime."""
import experiment as e
from analyze import ORDER,NAMES

def f(x,n=1):return '—' if x is None else f'{x:,.{n}f}'
def pct(x,y):return 100*(x/y-1)

def figures(data):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family':'Microsoft YaHei','font.size':12,'axes.unicode_minus':False})
    g=data['groups'];colors=['#346D72','#829DAB','#C58A52'];labels=[NAMES[p] for p in ORDER]
    fig,axs=plt.subplots(1,2,figsize=(10,3.8),constrained_layout=True)
    axs[0].bar(labels,[g[p]['total_tons']/1000 for p in ORDER],color=colors,
      yerr=[(g[p]['tons_ci95'][1]-g[p]['total_tons'])/1000 for p in ORDER],capsize=3)
    axs[0].set(ylabel='平均运输量 / 千吨',ylim=(0,None))
    axs[1].bar(labels,[g[p]['unit_example_cost'] for p in ORDER],color=colors)
    axs[1].set(ylabel='示例单位费用 / 元每吨',ylim=(0,None))
    for ax in axs:ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    fig.savefig(e.DEST/'运量与费用.png',dpi=180);plt.close(fig)
    fig,axs=plt.subplots(1,2,figsize=(10,3.8),constrained_layout=True)
    for p,c in zip(ORDER,colors):
        axs[0].plot([0,210,420,630,840,1050,1260],[v/1000 for v in g[p]['cumulative_tons']],'-o',color=c,label=NAMES[p],ms=3)
        axs[1].plot([0,210,420,630,840,1050,1260],g[p]['cumulative_returns'],'-o',color=c,label=NAMES[p],ms=3)
    axs[0].set(xlabel='班次时刻 / min',ylabel='累计运输量 / 千吨')
    axs[1].set(xlabel='班次时刻 / min',ylabel='累计返场车辆数')
    for ax in axs:ax.legend(fontsize=10);ax.grid(alpha=.2)
    fig.savefig(e.DEST/'生产与返场.png',dpi=180);plt.close(fig)
    fig,axs=plt.subplots(1,2,figsize=(10,3.8),constrained_layout=True)
    axs[0].bar(labels,[g[p]['empty_minutes_per_trip'] for p in ORDER],color=colors)
    axs[0].set(ylabel='每趟赴铲空驶 / min')
    axs[1].bar(labels,[g[p]['equivalent_kwh_per_t'] for p in ORDER],color=colors)
    axs[1].set(ylabel='容量换算电耗 / kWh每吨')
    for ax in axs:ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    fig.savefig(e.DEST/'空驶与换算电耗.png',dpi=180);plt.close(fig)
    fig,axs=plt.subplots(1,2,figsize=(10,3.8),constrained_layout=True)
    samples=[[r['kpi']['swap_arrival_soc_min_pct'] for r in data['rows'] if r['policy']==p] for p in ORDER]
    axs[0].boxplot(samples,tick_labels=labels,showmeans=True);axs[0].axhline(19,color='#AD6455',ls='--')
    axs[0].set_ylabel('每次运行最低到站SOC / %')
    axs[1].bar(labels,[g[p]['swap_wait_per_event_min'] for p in ORDER],color=colors)
    axs[1].set_ylabel('每次换电平均等待 / min')
    for ax in axs:ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    fig.savefig(e.DEST/'换电等待与SOC.png',dpi=180);plt.close(fig)

def main():
    from docx import Document
    from docx.shared import Inches,Pt,RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    data=e.read(e.R/'analysis.json');g=data['groups'];v=g[ORDER[0]];b=g[ORDER[1]];a=g['alns']
    doc=Document();doc.core_properties.title='煤剥混合到达感知与持续意向调度分析'
    doc.core_properties.subject='100车10铲5站每站5个周转名额的既有种子配对比较'
    sec=doc.sections[0];sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    sec.top_margin=sec.bottom_margin=Inches(.7);sec.left_margin=sec.right_margin=Inches(.75)
    for name in ['Normal','Title','Heading 1','Heading 2','Caption']:
        s=doc.styles[name];s.font.name='Calibri';s.font.color.rgb=RGBColor(0,0,0)
        s.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体');s.paragraph_format.space_after=Pt(6)
    for s in doc.styles:
        for border in list(s.element.iter(qn('w:pBdr'))):border.getparent().remove(border)
    doc.styles['Normal'].font.size=Pt(11);doc.styles['Normal'].paragraph_format.line_spacing=1.16
    doc.styles['Title'].font.size=Pt(19);doc.styles['Heading 1'].font.size=Pt(14);doc.styles['Heading 2'].font.size=Pt(12)
    for name in ['Heading 1','Heading 2']:doc.styles[name].paragraph_format.space_before=Pt(9)
    footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');footer._p.append(fld)
    def p(text):return doc.add_paragraph(text)
    def h(text,level=1):doc.add_heading(text,level)
    def page(text):
        x=doc.add_heading(text,1);x.paragraph_format.page_break_before=True
    def table(headers,rows,widths):
        t=doc.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
        for col,w in zip(t.columns,widths):col.width=Inches(w)
        for c,text in zip(t.rows[0].cells,headers):c.text=str(text)
        for values in rows:
            for c,text in zip(t.add_row().cells,values):c.text=str(text)
        for i,row in enumerate(t.rows):
            pr=row._tr.get_or_add_trPr();pr.append(OxmlElement('w:cantSplit'))
            if i==0:pr.append(OxmlElement('w:tblHeader'))
            for j,c in enumerate(row.cells):
                c.width=Inches(widths[j]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                cp=c._tc.get_or_add_tcPr();bo=OxmlElement('w:tcBorders')
                for edge in ['top','bottom','left','right']:
                    x=OxmlElement('w:'+edge);x.set(qn('w:val'),'single');x.set(qn('w:sz'),'4');x.set(qn('w:color'),'D9D9D9');bo.append(x)
                cp.append(bo);ma=OxmlElement('w:tcMar')
                for side in ['top','bottom','left','right']:
                    x=OxmlElement('w:'+side);x.set(qn('w:w'),'60');x.set(qn('w:type'),'dxa');ma.append(x)
                cp.append(ma);sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'DCE6EF' if i==0 else 'FFFFFF');cp.append(sh)
                for para in c.paragraphs:
                    para.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 else WD_ALIGN_PARAGRAPH.CENTER
                    para.paragraph_format.space_after=Pt(2);para.paragraph_format.line_spacing=1.06
                    for r in para.runs:r.font.size=Pt(10);r.bold=i==0
        spacer=p('');spacer.paragraph_format.line_spacing=Pt(1);spacer.paragraph_format.space_after=Pt(3);spacer.add_run().font.size=Pt(1)
    def image(name,caption):
        x=p('');x.paragraph_format.keep_with_next=True
        shape=x.add_run().add_picture(str(e.DEST/name),width=Inches(6.9));shape._inline.docPr.set('descr',caption)
        doc.add_paragraph(caption,style='Caption')
    def metrics(items):
        table(['指标']+[NAMES[q] for q in ORDER],[[title]+[f(g[q][key],digits) for q in ORDER] for title,key,digits in items],[2.5,1.5,1.5,1.5])
    doc.add_paragraph('煤剥混合到达感知与持续意向调度分析',style='Title')
    p('本报告评价统一任务链目标、到达时刻感知MCF、持续意向日历和有限任务交换的组合改进。场景为100辆矿车、10台电铲、5座换电站及每站5个电池周转名额。仅新增V3的20次正式运行，V2和ALNS均复用同种子归档。')
    h('一 主要结论')
    p(f"V3平均运输量为{f(v['total_tons'],0)} t，相对V2变化{pct(v['total_tons'],b['total_tons']):+.2f}%，相对ALNS变化{pct(v['total_tons'],a['total_tons']):+.2f}%。示例单位费用为{f(v['unit_example_cost'],3)}元/t，相对V2变化{pct(v['unit_example_cost'],b['unit_example_cost']):+.2f}%。完整独立审计通过{v['audit_passed']}/20次。")
    if v['total_tons']<b['total_tons'] and v['unit_example_cost']<b['unit_example_cost']:
        p('本轮形成较低单位费用与较低运量的取舍，未完成同时增运与降费的目标。V3可作为节能取向的候选方案，不能直接取代以生产表现为主的V2；是否采用还取决于最低运量要求及真实计费参数。')
    elif v['total_tons']<b['total_tons']:
        p('本轮没有取得相对V2的运量改善，单位费用也未降低，不建议将V3直接替换为最终主方法。机制被调用并不等于已带来运营收益。')
    elif v['unit_example_cost']<=b['unit_example_cost']:
        p('本轮V3相对V2同时呈现增运与单位费用降低，但其适用性仍限于当前配置和计费边界，是否超过ALNS需按下表分别判断。')
    else:
        p('本轮V3增运但单位费用上升，应定位为生产取向的改进，不能直接称为降本增效。')
    metrics([('总运输量 t','total_tons',0),('采煤运输量 t','coal_tons',0),('剥离运输量 t','spoil_tons',0),
      ('每趟赴铲空驶 min','empty_minutes_per_trip',2),('换电次数','swap_count',2),
      ('容量换算电耗 kWh/t','equivalent_kwh_per_t',3),('示例单位费用 元/t','unit_example_cost',3)])
    p('生产与经济性分别判断，不以单个指标排序代替综合结论。若运输量提高但单位费用未下降，应表述为生产改善而非降本增效；若单位费用下降但运量减少，应说明费用与生产目标之间的取舍。当前费用使用相同示例计费边界，不是企业实际利润。')
    p('20个种子均已在此前结果分析中使用，本轮属于探索性改进比较。以下配对区间用于描述该固定配置下的差异，不能替代新的独立确认，也不能据此声称跨工况最优。')
    page('二 场景与随机机制')
    p('沿用冻结地图、能耗查询与离散事件内核，车队统一为电牛145、800 kWh电池，班次1260 min。换电基准6 min；换下电池从到站电量线性充至100%，0%至100%参考75 min。各站库存分开管理，车辆固定归属停车点。未新增站级总充电功率约束。')
    table(['项目','本轮设置'],[
      ['实际道路通行时间','基准值±10%均匀波动'],['道路时间点预测','独立±5%均匀波动'],
      ['路线能耗点预测','±10%预测偏差；实际能耗沿用冻结基准'],
      ['装载 卸载 换电服务','各为基准值±10%三角分布'],
      ['充电与偶发事件','不加充电随机误差、SOC观测误差、故障、停运或封路'],
      ['能量与返场安全','运输剩余SOC 21.5808%；换电到站和返场SOC 19%；公共执行保护不改']], [2.,5.])
    p('正式种子为20885001至20885020。V2、ALNS与新版本逐种子配对，全部原始运行保留。不同策略产生不同路线和事件时刻，因此共用随机机制不等于逐个执行事件具有完全相同的随机样本。未通过审计的运行也纳入统计，不通过的方案不作可部署推荐。')
    p('规划只使用当前已观察请求、公开预约和预测参数。未来真实行驶与服务抽样不进入候选评价；持续意向不是尚未到达请求的真实状态。工程核验包括时间间隙插入、相同短班次回放一致性、禁止实际随机抽样的规划检查、规划不修改物理资源、任务名额唯一，以及完整班次独立回放。工程运行不计入正式20次均值。')
    page('三 统一目标与资源表达')
    h('任务链评价一致性',2)
    p('候选边排序、共同日历评价及交换方案接受均采用同一个任务链评分。生产信用优先，同时计入较早完成的收益、任务链历时、赴铲与赴换电的空驶时间、排队、预测能量费用、换电服务费、电池周转及意向重叠代价。跨120 min窗口的生产仅给终端进度信用，不计入实际完成吨位。最多预览两趟生产、四个动作，分支宽度保持2。')
    table(['评分项目','冻结设置'],[
      ['单趟生产信用','120，按预测完成或终端进度计入'],['提前完成与历时','提前完成系数12；历时系数0.15'],
      ['空驶与排队','空驶时间系数0.10；排队时间系数0.05'],
      ['预测费用换算','1元/kWh及20元/次；按10元/min换成评分时间尺度'],
      ['电池周转与意向重叠','系数分别为0.05及0.15']], [2.4,4.6])
    p('10元/min仅用于统一算法评分尺度，不是经过企业标定的时间价值。该评分是加权预测目标，不是严格字典序优化，也不保证最大实际吨位或最低实际单位费用。预测模型仍有误差，最终经济性必须由执行结果独立计算。')
    p('这一变化也改变了决策偏好：V2的能耗系数为每SOC百分点0.02，V3按800 kWh容量和费用换算后为0.8，是原值的40倍。因此，本轮不是仅统一函数写法或仅替换MCF表达，还明显提高了能源成本的相对权重；结果中的节能与生产变化不能全部归因于到达日历或任务交换。')
    h('到达时刻感知MCF',2)
    p('从公开承诺构建装载和卸载服务区间，按预计到达时间寻找可插入间隙，生成同一电铲上不重叠的虚拟服务机会。不同卸载选择共享同一电铲机会编号，MCF分配互斥名额。共同评价按预测到达顺序组织首动作，再按预计完成时刻展开后续动作，不再以SOC排序代替预测到达顺序。')
    p('虚拟服务机会属于规划表达，不取代实际执行预约。多资源任务链仍通过共同解码与公共保护校验，不能宣称所有时间耦合约束都由单商品MCF精确求解。原公共准入中较保守的返场和资源检查保留不变。')
    page('四 持续意向与有限交换')
    h('意向与真实任务分离',2)
    p('在当前首动作得到执行后，仅保存其公开预测终点、预测剩余SOC、预计释放时刻和一个后续意向动作。车辆再次实际提出请求时撤销旧意向。其他车辆的意向用于形成未来服务压力的软价格，不占用真实库存，不强制执行，也不赋予尚未释放车辆任何派车资格。预测超过150 min的陈旧记录会被清理。')
    p('聚批使用近期公开释放机会及当前已到达请求。存在协调机会时允许短暂等待，上限1 min，临近班末缩短；能量紧迫或公共返场检查不允许等待时立即处理。该版本以公开协调机会规则调整原触发方式，不新增D3QN训练，也不把本轮变化归因于学习权重提升。')
    h('有限预算局部改进',2)
    p('MCF提供初始匹配后，在保存的候选中尝试首任务替换，以及两辆车之间的任务和服务机会互换。每批最多24次共同预测评价，只接受统一目标改善的方案。搜索不修改已执行动作，只承诺当前首动作。单车批次可以改选任务，但不存在两车互换收益；多车批次才具有真正的匹配交换空间。')
    d=v['chain_diagnostics'];tc=v.get('intent_trigger_counts',{})
    table(['运行诊断','20次累计'],[
      ['多车到达感知批次',str(d.get('arrival_multi_vehicle_batches',0))],
      ['含其他车辆意向的决策批次',str(d.get('batches_with_other_vehicle_intents',0))],
      ['累计公布后续意向',str(d.get('persistent_intents_published',0))],
      ['局部改进评价次数',str(d.get('exchange_evaluations',0))],
      ['局部改进接受次数',str(d.get('exchange_accepted',0))],
      ['公开协调等待判定',str(tc.get('public_coordination_hold',0))]], [4.5,2.5])
    p(f"意向所对应首动作的预计完成时刻，与回放中实际作业完成时刻比较，运行级平均绝对误差的20次均值为{f(v.get('intent_release_error_mae_min'),2)} min；误差不超过1 min的比例均值为{f(100*v.get('intent_release_within_one_min_fraction',0),1)}%。该误差包含道路、排队和服务差异，是事后诊断，不是调度可提前读取的真实信息。")
    p('一次批次可多次作等待判定，因此等待判定数不是实际聚合车辆数；意向公布数也不是兑现次数。局部接受仅表明预测目标改善，不等于每次都提高实际运输量。四项机制同时改变，本轮没有组件消融，不能分配各组件的独立增益。')
    page('五 运输表现与任务分布')
    image('运量与费用.png','图1 平均运输量和示例单位费用')
    table(['电铲']+[NAMES[q] for q in ORDER],[[f'FAC_{i:03d}']+[f(g[q]['shovel_jobs'][f'FAC_{i:03d}'],2) for q in ORDER] for i in range(1,11)],[2.2,1.6,1.6,1.6])
    p('表内为每班平均完成趟次，不是名义分配次数。任务重新分布应结合路线和工作面要求解释，不能把使用较少的电铲直接称为无效设施，也不能仅因利用率均衡就认定分配合理。煤炭与剥离运输分别统计，避免总吨位掩盖物料结构变化。')
    page('六 空驶与补能代价')
    image('空驶与换算电耗.png','图2 每趟赴铲空驶和容量换算电耗')
    metrics([('空驶总里程 km','empty_distance_km',1),('重载总里程 km','loaded_distance_km',1),
      ('空驶里程占比','empty_distance_ratio',4),('赴换电里程 km','swap_travel_km',1),
      ('每次换电对应运量 t','tons_per_swap',2),('电铲利用率 %','avg_shovel_utilization_pct',2),
      ('换电次数','swap_count',2),('预防性换电次数','preventive_swap_count',2),('强制换电次数','forced_swap_count',2)])
    p(f"相对V2，V3每趟赴铲空驶变化{pct(v['empty_minutes_per_trip'],b['empty_minutes_per_trip']):+.2f}%，容量换算电耗变化{pct(v['equivalent_kwh_per_t'],b['equivalent_kwh_per_t']):+.2f}%；相对ALNS，两项变化分别为{pct(v['empty_minutes_per_trip'],a['empty_minutes_per_trip']):+.2f}%和{pct(v['equivalent_kwh_per_t'],a['equivalent_kwh_per_t']):+.2f}%。这些结果共同判断空间衔接是否改善，不以换电次数单独代替能源效率。")
    p('空驶里程包括赴铲、赴换电及返场等空载道路运行；每趟赴铲空驶只统计to_loader状态，两者范围不同。较少换电可能来自更低能耗，也可能来自提前退出，必须同时查看生产和返场时间线。')
    page('七 等待与安全状态')
    image('换电等待与SOC.png','图3 最低到站SOC分布与平均单次换电等待')
    metrics([('累计装载等待 车min','load_queue_min',1),('累计卸载等待 车min','dump_queue_min',1),
      ('累计换电等待 车min','swap_queue_min',1),('库存等待 车min','inventory_wait_min',1),
      ('调度聚批等待 车min','dispatch_hold_min',1),('最低到站SOC均值 %','swap_arrival_soc_min_pct',3),
      ('平均到站SOC %','swap_arrival_soc_mean_pct',3),('电池周转名额利用率 %','charging_slot_utilization_pct',2)])
    p(f"V3每次运行最低到站SOC的最差值为{f(v['worst_arrival_soc_pct'],3)}%，V2为{f(b['worst_arrival_soc_pct'],3)}%，ALNS为{f(a['worst_arrival_soc_pct'],3)}%。完整审计通过次数分别为{v['audit_passed']}、{b['audit_passed']}和{a['audit_passed']}，每种方法均20次。")
    p('最低到站SOC均值先对每次运行取最低值，再对20次取平均。较高的最低SOC不自动意味着更优策略，可能同时伴随保守运行。审计覆盖运输能量裕度、换电到站、固定停车点返场、资源不重叠、库存及时间线一致性；不将未出现违规解释为已证明所有扰动下安全。')
    page('八 时间线与费用分解')
    image('生产与返场.png','图4 累计运输和返场时间线')
    metrics([('平均批量 辆','mean_batch_size',3),('平均聚批窗口 min','mean_batch_window_min',3),
      ('平均返场时刻 min','mean_return_clock_min',2),('半班前返场 辆','half_shift_return_count',2),
      ('1170 min前返场 辆','before_endgame_return_count',2)])
    p('费用边界与前轮一致：容量换算电量按1元/kWh、换电按20元/次，另加每班45,150元相同固定示例费用，再除以实际运输吨位。固定费由前轮示例沿用，不代表企业核定租赁或折旧成本；服务费在此示例中不含电费，未重复计费。')
    p('此配置固定，因此比较不能推导车铲站最经济的数量。算法改善可以降低单位费用，但资源规模的经济拐点仍需要其他资源配置的归档或后续研究。电池周转按独立名额建模，不等同于已验证整站总功率足以同时支持所有充电。')
    page('九 配对差异与逐次结果')
    rows=[]
    for policy in ORDER[1:]:
        for key,title in [('total_tons','运量 t'),('empty_minutes_per_trip','赴铲空驶 min'),('swap_count','换电 次'),('unit_example_cost','费用 元/t')]:
            d=data['paired'][policy][key]
            digits=3 if key=='unit_example_cost' else 2
            rows.append([NAMES[policy],title,f(d['mean_difference'],digits),f"[{f(d['ci95'][0],digits)}, {f(d['ci95'][1],digits)}]",f"{d['holm_p']:.3g}"])
    table(['参照','指标','V3减参照','95%区间','Holm p'],rows,[1.25,1.25,1.35,2.15,1.])
    p('区间为运行种子配对差的双侧t区间，8项主要比较作Holm校正。运量差为正表示V3更多，空驶及费用差为负表示V3更低。区间跨零不能证明等效；这些种子已用于设计分析，不能把p值解释为新独立确认的证据。')
    new={r['seed']:r for r in data['rows'] if r['policy']==ORDER[0]}
    old={r['seed']:r for r in data['rows'] if r['policy']==ORDER[1]}
    alns={r['seed']:r for r in data['rows'] if r['policy']=='alns'}
    table(['种子','V3运量 t','V2运量 t','ALNS运量 t','V3费用 元/t'],
      [[str(s),f(new[s]['kpi']['total_tons'],0),f(old[s]['kpi']['total_tons'],0),f(alns[s]['kpi']['total_tons'],0),f(new[s]['kpi']['unit_example_cost'],3)] for s in e.TEST],
      [1.3,1.4,1.4,1.4,1.5])
    page('十 计算代价与论文表述')
    metrics([('平均批量 辆','mean_batch_size',3),('平均聚批窗口 min','mean_batch_window_min',3)])
    table(['方法','平均归档墙钟耗时 s'],[[NAMES[q],f(g[q]['elapsed_seconds'],2)] for q in ORDER],[3.5,3.5])
    p('墙钟耗时来自不同批次与机器负载，新版本采用6进程并行，不作严格同机算法速度排名。当前仿真未把机器求解耗时直接加进矿车生产时间线，不能把计算秒数当成实际停产时间。新增方法的计算负担需与候选评价和共同评分次数一起解释。')
    h('可用于论文的方法表述',2)
    p('针对在线车辆任务分配中空间衔接不足及跨批次资源竞争难以刻画的问题，构建到达时刻感知的资源机会匹配方法，将运输、补能及后续生产纳入统一有界任务链评价。利用已承诺任务的公开预测维护可撤回的持续意向日历，以软代价表征未来资源竞争；在最小费用流初始分配后实施有限预算任务替换与车辆任务互换，仅承诺当前可派车辆的首动作，并保持公共能量、资源和返场检查不变。')
    h('可用于论文的结果表述',2)
    p(f"在煤剥混合100车、10铲、5站、每站5个电池周转名额的固定配置下，保持道路、装卸及换电服务常态联合波动，采用20个既有配对种子评价改进方法。V3平均运输量为{f(v['total_tons'],0)} t，相对V2变化{pct(v['total_tons'],b['total_tons']):+.2f}%；每趟赴铲空驶为{f(v['empty_minutes_per_trip'],2)} min，示例单位费用为{f(v['unit_example_cost'],3)}元/t，完整审计通过{v['audit_passed']}/20次。相对归档ALNS，平均运输量变化{pct(v['total_tons'],a['total_tons']):+.2f}%，单位费用变化{pct(v['unit_example_cost'],a['unit_example_cost']):+.2f}%。")
    p('本轮同时修改评价、资源表达、意向与局部改进，不能归因于单一组件；未新增D3QN训练，不称为强化学习训练收益。当前结果限于一个资源配置和已查看种子的探索性比较，不声称达到系统运力上限、跨工况最优或企业实际降本比例。')
    page('十一 结果解释与采用建议')
    metrics([('换算能源费用 元/t','unit_energy_cost',3),('换电服务费用 元/t','unit_swap_cost',3),
      ('固定示例费用分摊 元/t','unit_fixed_cost',3),('合计 元/t','unit_example_cost',3)])
    p('上表先按每次运行计算费用分量，再取20次平均，分量之和与单位费用一致。费用下降应区分能源效率、换电服务和固定费用分摊；较少换电本身不能证明电池资源更经济，也不能证明车辆完成了相同工作量。')
    multi=v['chain_diagnostics'].get('arrival_multi_vehicle_batches',0)
    p(f"V3累计多车批次为{multi:,}个，其中每次初始100辆车形成5个20辆批次，20次共100个初始批次；其余约{max(0,multi-100):,}个属于后续运行。V2多车共同日历批次仅100个，均在初始派车。因此，新版已扩展协调时段，但其平均批量为{f(v['mean_batch_size'],3)}辆，仍需与ALNS的{f(a['mean_batch_size'],3)}辆区分。平均批量受触发规则和策略自身诱导的请求到达过程共同影响，不能只据此判断等待越长越好。")
    p(f"意向公布数为{v['chain_diagnostics'].get('persistent_intents_published',0):,}，参与其他车辆评分的批次为{v['chain_diagnostics'].get('batches_with_other_vehicle_intents',0):,}，说明该机制实际参与了稳态决策。但公布的是预测而非保证，平均释放时刻绝对误差为{f(v.get('intent_release_error_mae_min'),2)} min。较短聚批窗口能捕获的协调机会有限，软意向也可能因预测失准产生不必要的避让；本轮不能从总量结果中识别其独立正负作用。")
    p('空驶或费用变化还受到评分偏好的直接影响。能耗权重提高40倍，使方法更倾向选择低消耗路线与任务链，这与仅改善车辆匹配并非同一件事。若出现降费伴随减产，首先应解释生产与费用权衡，而不是把全部减产归为MCF求解器不足。有限交换只在当前候选与有界前瞻中改进预测评分，不具有ALNS的相同搜索空间。')
    table(['方法','最低运量 t','最高运量 t','运行间标准差 t'],
      [[NAMES[q],f(g[q]['tons_min'],0),f(g[q]['tons_max'],0),f(g[q]['tons_sd'],0)] for q in ORDER],
      [1.9,1.7,1.7,1.7])
    p('最低运量与运行间离散程度反映本组随机条件下的稳定性，不是最坏情形保证。较低单位费用也需要满足生产连续性要求，不能忽略低运量运行或只选择有利种子。')
    if a['total_tons']>=v['total_tons'] and a['unit_example_cost']<=v['unit_example_cost']:
        p('按当前配置的均值，ALNS同时具有不低于V3的运输量和不高于V3的单位费用，应优先保留为本场景运营候选。V3的结构改进仍有研究价值，但本轮结果不足以支持将其作为优于ALNS的最终主方法。')
    elif a['total_tons']>v['total_tons'] and a['unit_example_cost']>v['unit_example_cost']:
        p('按当前配置的均值，ALNS运输量更高，而V3单位费用更低，两者构成生产与费用取舍。应先设定最低生产任务，再在满足任务且审计合格的方案中比较费用，不能仅凭最低单位费用或最高吨位宣布总体最优。')
    else:
        p('方法选择应同时满足生产目标和完整审计，再比较相同费用边界下的运行结果。单个固定配置的均值优势不足以证明跨资源规模的最优性。')
    p('本轮按预先冻结版本完成全部20次，没有依据正式排名继续调整权重。若后续继续研究，宜先在独立验证集上明确生产与经济目标的尺度，再分别检验触发、意向和交换的作用，避免再次同时改变多个机制后无法解释收益来源。')
    path=e.DEST/'煤剥混合到达感知与持续意向调度分析报告.docx'
    doc.save(path)
    e.write(e.DEST/'报告构建记录.json',dict(report=str(path),analysis_sha256=e.sha(e.R/'analysis.json'),qa='pending'))
    print(str(path))

if __name__=='__main__':
    import sys
    if '--figures' in sys.argv:figures(e.read(e.R/'analysis.json'))
    else:main()

"""Build a traceable report only after a complete 20-seed comparison exists."""
from pathlib import Path
import json,sys,statistics as st,math
from collections import Counter

W=Path(__file__).resolve().parent
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合生产优先与任务延续改进_20261022')
NAMES={'new':'生产优先延续版','ss_ambc_b_consistent':'V3','alns':'ALNS'}
def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def f(v,n=1):return f'{v:,.{n}f}'

def figures(a,revision):
    from PIL import Image,ImageDraw,ImageFont
    im=Image.new('RGB',(2160,930),'white');draw=ImageDraw.Draw(im)
    font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',42)
    title=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',46)
    colors=['#326B73','#899EAE','#BC8756']
    def text(x,y,s,ft=font):
        box=draw.textbbox((0,0),s,font=ft);draw.text((x-(box[2]-box[0])/2,y),s,font=ft,fill='#222222')
    def marker(x,y,index,color):
        r=8
        if index==0:draw.ellipse((x-r,y-r,x+r,y+r),fill=color)
        elif index==1:draw.rectangle((x-r,y-r,x+r,y+r),fill=color)
        else:draw.polygon([(x,y-r-2),(x-r-2,y+r),(x+r+2,y+r)],fill=color)
    widths=[draw.textlength(NAMES[p],font=font)+110 for p in NAMES];cursor=(2160-sum(widths)-120)/2
    for j,(p,color,width) in enumerate(zip(NAMES,colors,widths)):
        draw.line((cursor,75,cursor+75,75),fill=color,width=7);marker(cursor+38,75,j,color)
        draw.text((cursor+95,45),NAMES[p],font=font,fill='#222222');cursor+=width+60
    for i,(material,label,ymax,step) in enumerate([('coal','采煤',100,25),('spoil','剥离',150,50),('total','总运输',250,50)]):
        x0=115+710*i;x1=x0+580;top=230;bottom=760
        text((x0+x1)/2,150,label+'累计量 / 千吨',title)
        for v in range(0,ymax+1,step):
            y=bottom-(bottom-top)*v/ymax;draw.line((x0,y,x1,y),fill='#E4E7EA',width=2)
            draw.text((x0-20-draw.textlength(str(v),font=font),y-27),str(v),font=font,fill='#333333')
        draw.line((x0,top,x0,bottom,x1,bottom),fill='#555555',width=3)
        for v in [0,420,840,1260]:
            x=x0+(x1-x0)*v/1260;draw.line((x,bottom,x,bottom+10),fill='#555555',width=3);text(x,bottom+20,str(v))
        text((x0+x1)/2,850,'班次时刻 / min')
        for j,(p,color) in enumerate(zip(NAMES,colors)):
            c=a['summary'][p]['cumulative'];xs=sorted(map(int,c))
            ys=[(c[str(t)]['coal']+c[str(t)]['spoil'] if material=='total' else c[str(t)][material])/1000 for t in xs]
            assert max(ys)<=ymax
            points=[(x0+(x1-x0)*t/1260,bottom-(bottom-top)*v/ymax) for t,v in zip(xs,ys)]
            draw.line(points,fill=color,width=7)
            for x,y in points:marker(x,y,j,color)
    path=DEST/f'分物料累计运输_{revision}.png';im.save(path,dpi=(300,300));return path

def main():
    from docx import Document
    from docx.shared import Inches,Pt,RGBColor
    from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    revision=sys.argv[1];root=DEST/'实验归档'/revision;a=read(root/'comparison.json')
    assert a['complete_20'],'Do not present a partial screen as the full experiment'
    g={p:v['means'] for p,v in a['summary'].items()};new=g['new'];alns=g['alns'];v3=g['ss_ambc_b_consistent']
    doc=Document();sec=doc.sections[0];sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    sec.top_margin=sec.bottom_margin=Inches(.65);sec.left_margin=sec.right_margin=Inches(.7)
    for name,size in [('Normal',11),('Title',19),('Heading 1',14),('Heading 2',12),('Caption',10)]:
        s=doc.styles[name];s.font.name='Calibri';s.font.size=Pt(size);s.font.color.rgb=RGBColor(0,0,0)
        s.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
        s.paragraph_format.space_after=Pt(7)
    doc.styles['Normal'].paragraph_format.line_spacing=1.12
    doc.core_properties.title='煤剥混合生产优先与任务延续调度分析'
    def para(s):doc.add_paragraph(s)
    def head(s,page=False):
        if page:doc.add_page_break()
        doc.add_heading(s,level=1)
    def table(headers,rows,widths=None):
        t=doc.add_table(rows=1, cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
        widths=widths or [7.1/len(headers)]*len(headers)
        for column,width in zip(t.columns,widths):column.width=Inches(width)
        for c,x in zip(t.rows[0].cells,headers):c.text=str(x)
        for values in rows:
            for c,x in zip(t.add_row().cells,values):c.text=str(x)
        for i,row in enumerate(t.rows):
            trpr=row._tr.get_or_add_trPr();cant=OxmlElement('w:cantSplit');trpr.append(cant)
            if not i:trpr.append(OxmlElement('w:tblHeader'))
            for j,c in enumerate(row.cells):
                c.width=Inches(widths[j]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                pr=c._tc.get_or_add_tcPr();borders=OxmlElement('w:tcBorders')
                for side in ['top','left','bottom','right']:
                    z=OxmlElement('w:'+side);z.set(qn('w:val'),'single');z.set(qn('w:sz'),'4');z.set(qn('w:color'),'D9D9D9');borders.append(z)
                pr.append(borders);fill=OxmlElement('w:shd');fill.set(qn('w:fill'),'DFE8EF' if i==0 else 'FFFFFF' if i%2 else 'F5F7F9');pr.append(fill)
                for p in c.paragraphs:
                    p.paragraph_format.space_after=Pt(4);p.paragraph_format.space_before=Pt(4)
                    p.paragraph_format.keep_with_next=i<3
                    p.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 else WD_ALIGN_PARAGRAPH.CENTER
                    for r in p.runs:r.font.size=Pt(10);r.bold=i==0
        doc.add_paragraph().paragraph_format.space_after=Pt(1)
    def metrics(keys):
        table(['指标','新版本','V3','ALNS'],[(label,*[f(g[p][key],dec) for p in NAMES]) for key,label,dec in keys],[2.6,1.5,1.5,1.5])

    doc.add_heading('煤剥混合生产优先与任务延续调度分析',0)
    para('本报告评价生产优先、换电后软任务承接与班末有界待命相结合的新调度版本。在100辆矿车、10台电铲、5座换电站和每站5个电池周转名额下，仅运行新版本，V3与ALNS均读取原有归档。比较采用既有20个配对种子，保留常态联合波动和公共执行安全约束。')
    passed=a['gate']['passed']
    para('按本轮事后比较条件，新版本已达到三类运量均值不低于ALNS且20次审计全部通过的门槛。' if passed else '新版本尚未达到本轮全部比较门槛，不能仅凭单项运量或费用优势认定改进成功。')
    metrics([('coal_tons','采煤运输量 t',0),('spoil_tons','采土及剥离运输量 t',0),('total_tons','总作业量 煤加土 t',0),
      ('unit_example_cost','示例单位费用 元每吨',3),('empty_distance_km','空驶距离 km',0),
      ('swap_arrival_soc_min_pct','逐运行最低到站SOC均值 %',2),('swap_count','换电次数',2)])
    for baseline in ['ss_ambc_b_consistent','alns']:
        b=g[baseline]
        para(f"相对{NAMES[baseline]}，采煤量变化{100*(new['coal_tons']/b['coal_tons']-1):+.2f}%，剥离量变化{100*(new['spoil_tons']/b['spoil_tons']-1):+.2f}%，总运输量变化{100*(new['total_tons']/b['total_tons']-1):+.2f}%，示例单位费用变化{100*(new['unit_example_cost']/b['unit_example_cost']-1):+.2f}%。三类作业量分别报告，不以总吨位替代采煤完成程度。")
    para('这里的达标仅指本轮配对运行的均值比较，不是企业真实生产计划保证，也不是统计等效证明。已有种子被用于迭代检查，因此结果属于探索性改进，不能表述为全新独立确认性测试。')
    para('总作业量沿用原实验的有效总运输量口径，等于班次结束前完成卸载的采煤与采土吨位之和，不将尚未完成卸载的任务预先计入，也不把它解释为商品煤产量。')

    head('一 版本机制与共同实验条件',True)
    para('V3采用生产收益、费用和资源压力的软加权评价。新版本优先保留预测窗口内可完整完成的运输任务，再以有界的提前完成、能耗、空驶、资源等待与软意向冲突项区分候选。有限交换与MCF候选采用同一评价尺度，公共能量与返场准入规则不变。')
    scope=read(root/'design.json')['spec'].get('continuation_scope','all productive requests')
    if 'following a swap' in scope:
        para('软任务承接仅用于换电后的首项生产任务：保留换电前公开预测的后续机会，并在实际换电完成或短时待命后重新核验。普通运输循环仍重新比较任务，不为维持路线稳定而无条件锁定原工作面。可行承接只有有限次级偏好，不自动转为真实预约，也不绕过执行前复核。')
    else:
        para('车辆重新请求调度时，先保留其上次公开计划中的下一任务，并在当前状态下再次检查。可行的软承接获得有限次级偏好，不自动转为真实预约，也不绕过执行前复核。')
    para('班末暂时无生产候选的车辆允许短时待命：根据公开资源释放事件或1分钟步长复核，连续待命最多30分钟，每次等待仍须保留安全返场路径。承接奖励在候选边和共同日历交换中按相同口径计算，不重复累计。')
    spec=read(root/'design.json')['spec']
    para(f"本次选定实现为{spec['version']}。未取得企业班次任务量时，不把研究比较门槛作为虚构的生产计划输入。本轮按分物料结果分别验收，完整任务奖励优先于有界的运行代价；具体材料偏好与计数口径随冻结协议归档。")
    para(f"冻结评价参数包括完整任务奖励{spec['completed_job_credit']:g}、采煤次级偏好{spec.get('coal_secondary_credit',0):g}、提前完成权重{spec['early_credit']:g}、承接奖励{spec['continuation_credit']:g}及运行代价上限{spec['secondary_cost_cap']:g}。这些是内部排序量，不是货币价格或企业实际任务额度。")
    if spec.get('coal_secondary_credit',0)==0:
        para('最终版本未设置额外采煤加分，也未强制煤剥比例。采煤完成量是独立验收指标，调度本身仍在统一完成收益下比较可行任务。结果达到本轮煤炭比较条件，不等于已经实现具有任意煤炭产量保证的生产计划优化。')
    if spec.get('future_candidate_coverage'):
        para('后续运输候选按电铲身份分层保留，每台具有可行路线的电铲至少提供一个代表，并补充煤、土两类的低能耗选择。短时前瞻保留4条有区别的分支，分别覆盖采煤、剥离、必要换电和其他较优延续；仍限制为120分钟、最多2次生产和4个动作。候选覆盖不等于强制平均利用所有电铲，最终选择仍需通过联合评价和执行复核。')
    if spec.get('clearing_rule'):
        para('微批触发不要求另一个车辆的预测释放时刻恰好落在1分钟内。当前已有多个请求，或存在已公开承诺的生产与补能工作时，允许在有界窗口内等待已经发生的新请求；资源空闲且没有公开协同工作时可立即清空。最大窗口为1分钟，并沿用班末收缩、电量紧迫和返场保护。')
    if spec.get('exchange_evaluations'):
        para(f"MCF先生成可行的联合分配，再进行每批最多{spec['exchange_evaluations']}次共同日历试算。试算覆盖同一电铲的替代卸载点、其他电铲或换电站，以及两辆车的首任务互换；每次接受改进后，下一次试算从当前解出发。不同到达时隙若代表同一实际任务，不再挤占任务多样性的试算机会。所有调整均重新核验公开资源日历与原任务链约束。")
    table(['项目','统一设置'],[
      ('车辆与班次','电牛145 800 kWh 1260 min'),('道路实际时间','基准上下10%均匀波动'),
      ('道路点预测','独立上下5%波动'),('能耗预测','上下10%偏差 实际消耗保持冻结基准'),
      ('装载 卸载 换电','各上下10%三角波动'),('换电及充电','基准换电6 min 充电按到站SOC线性计算'),
      ('SOC观测与偶发事件','不新增SOC观测误差 故障 停运或封路'),('信息边界','仅当前观测与公开计划 不读取未来真实随机扰动')],[2,5.1])
    para('本轮触发器采用公开协同机会规则，未调用D3QN网络推断，也没有增加神经网络训练。新版本应描述为生产优先的任务延续与共同日历MCF方法，不能将其增益归结为D3QN训练或学习触发器的改进。模型与执行均使用相同冻结能耗参数，费用改变不反向影响车辆实际能耗。')

    head('二 三类运量的配对比较')
    rows=[]
    for baseline in ['ss_ambc_b_consistent','alns']:
        for key,label in [('coal_tons','采煤'),('spoil_tons','剥离'),('total_tons','总运输')]:
            d=a['paired'][baseline][key]
            rows.append((NAMES[baseline],label,f(d['mean_difference'],0),f"[{f(d['ci95'][0],0)}, {f(d['ci95'][1],0)}]",f"{d['positive']}/{d['zero']}/{d['negative']}"))
    table(['参照','指标','差值 t','配对95%区间 t','高于 相同 低于'],rows,[1.1,.8,1.1,2.6,1.5])
    para('差值为新版本减参照方法，以完整种子运行而非相邻切片或单趟车辆为统计单位。区间用于描述这些既有种子上的配对变化，不因区间包含零就声称等效；本轮反复迭代也使常规区间不能承担全新测试的确认性解释。')
    labels={'coal_tons':'采煤均值不低于ALNS','spoil_tons':'采土均值不低于ALNS','total_tons':'总作业量均值不低于ALNS'}
    table(['比较门槛','结果'],[(labels[k],'满足' if v else '未满足') for k,v in a['gate']['point_means'].items()]+[('20次独立回放审计',str(a['summary']['new']['audit_passed'])+'/20')],[3.5,3.6])
    para('煤炭与剥离是两种生产任务，不宜随意给定吨位兑换系数。经济推荐应先检查企业外部给定的两类任务目标，再在同一计费范围内比较费用；当目标缺失时，保持分物料展示，不宣称企业总收益最优。')

    head('三 换电后的生产衔接与班末退出')
    metrics([('swaps_1050_1170','1050至1170 min换电完成次数',2),
      ('post_swap_jobs_1050_1170','上述换电后的运输趟次合计',2),
      ('zero_productive_swaps_1050_1170','上述换电后零运输次数',2),
      ('swaps_1170_1260','1170 min后换电次数',2),
      ('zero_productive_swaps_1170_1260','1170 min后零运输换电次数',2),
      ('last_production_clock','车辆末次运输完成平均时刻 min',2),
      ('mean_return_clock_min','平均返场时刻 min',2),('returns_before1200','1200 min前返场车辆数',2),
      ('dispatch_hold_min','调度待命累计 车min',1),('after_return_parked_min','返场后停车累计 车min',1)])
    para('换电后运输统计截止该车辆下一次换电或班次结束，按换电完成时刻分组。零运输换电可能承担安全返场功能，因此不能全部认定为浪费。较晚返场也不等于持续生产，须同时查看最后运输完成时刻、待命与返场后停车。')
    def period(p,lo,hi,m):return a['summary'][p]['cumulative'][str(hi)][m]-a['summary'][p]['cumulative'][str(lo)][m]
    table(['最后210 min','新版本','V3','ALNS'],[(label,*[f(period(p,1050,1260,m),0) for p in NAMES]) for m,label in [('coal','采煤 t'),('spoil','剥离 t')]], [2.6,1.5,1.5,1.5])
    para('末段运输结果用于检查改进是否真正延续了生产，而不是仅把返场时刻向后平移。已退出车辆在另一策略下是否一定能够继续完成任务，不能由这些回放直接作因果判断。')
    def difference(lo,hi):return sum(period('new',lo,hi,m)-period('alns',lo,hi,m) for m in ['coal','spoil'])
    para(f"相对ALNS，1050分钟前已累计增加{f(difference(0,1050),0)} t，最后210分钟增加{f(difference(1050,1260),0)} t，最后90分钟则变化{f(difference(1170,1260),0)} t。新增总量主要在班次前段积累，不能将全部增益归因于延迟返场，也不能声称班末每个时间段都占优。新版本平均最后生产完成时刻较ALNS推后{f(new['last_production_clock']-alns['last_production_clock'],2)} min，但平均返场反而提前{f(alns['mean_return_clock_min']-new['mean_return_clock_min'],2)} min，说明晚返场本身不是生产延续的充分指标。")

    head('四 生产过程与联合协调',True)
    doc.add_picture(str(figures(a,revision)),width=Inches(7.05))
    doc.paragraphs[-1].paragraph_format.keep_with_next=True
    doc.add_paragraph('图1 采煤 剥离与总运输量的累计过程',style='Caption')
    table(['时段','指标','新版本 t','V3 t','ALNS t'],[
      (f'{lo}至{hi} min',label,*[f(period(p,lo,hi,m),0) for p in NAMES])
      for lo,hi in [(0,1050),(1050,1170),(1170,1260)] for m,label in [('coal','采煤'),('spoil','剥离')]], [1.4,.8,1.6,1.6,1.7])
    metrics([('mean_batch_size','实际平均批量 辆',3),('mean_batch_window_min','实际平均聚合时长 min',3),
      ('avg_shovel_utilization_pct','平均电铲利用率 %',2),('post_assignment_repairs','执行前修复次数',2)])
    para('聚合时机改变可供联合优化的请求集合，但等待本身也消耗车辆时间。新版本仅依据当前已观察到的请求和公开承诺判断是否保留短暂协同窗口，不依据事件堆中的未来真实到达时刻。批量和等待变化应结合分物料运量与执行结果解释，不能仅以批次更大认定方法更好。')
    diag=a['summary']['new'].get('chain_diagnostics',{})
    if diag.get('exchange_evaluations'):
        table(['交换类型','每班试算均值','每班接受均值'],[
          (label,f(diag.get('exchange_'+key+'_tried',0),1),f(diag.get('exchange_'+key+'_accepted',0),1))
          for key,label in [('alternate_dump','同电铲替代卸载点'),('other_resource','其他电铲或换电站'),('pair','两车首任务交换')]], [3.1,2,2])
        para(f"每班平均有{f(diag.get('batches_with_other_vehicle_intents',0),1)}个批次使用其他车辆的持续软意向，说明共同日历并非仅在初始派车阶段起作用。交换接受次数表示预测联合评价得到改善，并不等于相同次数的实际增产；本轮没有单独关闭每项机制的消融，不能把整体现象全部归因于某一项调整。")
    head('五 工作面分布与任务构成')
    shovels=sorted(set().union(*(a['summary'][p].get('shovel_jobs',{}) for p in NAMES)))
    table(['电铲','新版本趟次','V3趟次','ALNS趟次'],[(sid,*[f(a['summary'][p]['shovel_jobs'].get(sid,0),2) for p in NAMES]) for sid in shovels],[2.6,1.5,1.5,1.5])
    if 'FAC_003' in shovels:
        jobs=[a['summary'][p]['shovel_jobs']['FAC_003'] for p in NAMES]
        para(f"FAC_003的平均完成趟次由V3的{f(jobs[1],2)}恢复至{f(jobs[0],2)}，ALNS为{f(jobs[2],2)}。按本场景每趟100 t计，这一工作面的增量对应{f((jobs[0]-jobs[1])*100,0)} t，是相对V3采煤增长的主要空间来源。它表明高需求采煤任务获得了更多服务，但多项机制同时变化，不能仅凭该分布证明某个单独算子的因果效果。")
    para('各工作面的通行距离、装载时长和合法卸载点不同，均匀分配车辆不一定得到最高运量。本表用于检查任务集中程度与弱供车工作面的变化，不把每台电铲利用率相同作为目标。是否需要维持特定工作面进度，应由企业另行给定生产任务约束。')
    table(['分物料直接行驶','新版本','V3','ALNS'],[(label,*[f(a['summary'][p]['material_travel'][m]['approach_and_loaded_kwh_per_t'],3) for p in NAMES]) for m,label in [('coal','采煤容量换算电量 kWh每吨'),('spoil','剥离容量换算电量 kWh每吨')]], [2.6,1.5,1.5,1.5])
    para('上表只计算对应物料任务的赴铲空驶与重载运输，不分摊赴换电站、返场和固定费用。它能辅助识别煤剥构成之外的路线组织差异，但仍受具体工作面及卸载点选择影响，不是控制所有任务条件后的因果节能估计。完整费用仍采用下一节的一致计费范围。')

    head('六 等待 能耗 费用与计算开销')
    metrics([('load_queue_min','装载排队 车min',1),('dump_queue_min','卸载排队 车min',1),('swap_queue_min','换电排队 车min',1),
      ('approach_driving_min','赴铲空驶累计 车min',1),('loaded_driving_min','重载行驶累计 车min',1),
      ('empty_minutes_per_trip','每趟赴铲空驶 min',2),('empty_distance_km','空驶距离 km',1),
      ('equivalent_kwh_per_t','容量换算电量 kWh每吨',3),('unit_example_cost','示例单位费用 元每吨',3),
      ('swap_arrival_soc_mean_pct','平均到站SOC %',2),('swap_arrival_soc_min_pct','逐运行最低到站SOC均值 %',2)])
    table(['到站SOC极值','新版本','V3','ALNS'],[('20次运行中的最低值 %',*[f(a['summary'][p]['worst_arrival_soc_pct'],3) for p in NAMES])],[2.6,1.5,1.5,1.5])
    metrics([('returned_trucks','每班完成返场车辆数',1),('unreturned_trucks','未返场车辆数',1),
      ('low_soc_events','低SOC事件数',1),('hard_constraint_violations','硬约束违规计数',1)])
    para(f"相对ALNS，新版本平均赴铲空驶时间变化{f(new['approach_driving_min']-alns['approach_driving_min'],1)}车min，装载与卸载排队合计变化{f(new['load_queue_min']+new['dump_queue_min']-alns['load_queue_min']-alns['dump_queue_min'],1)}车min。更高的设备利用率可能伴随更长队列，不能把所有等待减少设为同时必须满足的条件；应结合行驶、服务、待命和最终卸载吨位判断时间是否用于更多有效作业。")
    para('费用沿用同一示例范围：容量换算电量按1元/kWh、换电服务按20元/次，另计每班45150元固定示例费用，再除以实际完成总运输吨位。换电服务费不含电费，避免重复计入。容量换算电量不是独立电表读数，示例费用不代表企业核定租赁成本或已实现利润。')
    table(['方法','清空批次','累计决策 s','均次决策 ms','运行P95均值 ms','运行总耗时 s'],[
      (NAMES[p],f(g[p]['batch_count'],1),f(g[p]['decision_time_total_ms']/1000,2),
       f(g[p]['decision_time_mean_ms'],2),f(g[p]['decision_time_p95_ms'],2),f(a['summary'][p]['elapsed_seconds'],2))
      for p in NAMES],[1.3,1.0,1.2,1.2,1.2,1.2])
    para('运行耗时受批次、并发负载与机器环境影响，并未计入仿真生产时间，不能作为严格同机延迟基准。该配置固定，也不能据此推出车铲站和电池数量的全局经济最优点。')

    head('七 二十个种子的分物料结果')
    old={p:{r['seed']:r for r in a['rows'][p]} for p in ['alns','ss_ambc_b_consistent']}
    table(['种子','新煤 t','新土 t','新总量 t','ALNS煤 t','ALNS土 t','ALNS总量 t','审计'],[
      (str(r['seed']),*[f(r['kpi'][key],0) for key in ['coal_tons','spoil_tons','total_tons']],
       *[f(old['alns'][r['seed']]['kpi'][key],0) for key in ['coal_tons','spoil_tons','total_tons']],
       '通过' if r['audit_passed'] else '未通过') for r in a['rows']['new']], [.75,.85,.85,.95,.9,.9,1.0,.9])
    para('表中每一行都保留对应结果文件、模型版本、随机种子和独立回放记录。均值达到比较门槛，不代表每一个种子都超过参照，逐次差异见本表和前述配对统计。')

    head('八 迭代过程与小论文能耗部分更新')
    iterations=[]
    for p in sorted((DEST/'实验归档').glob('r*'),key=lambda p:int(p.name[1:])):
        rs=[read(x) for x in sorted((p/'formal').glob('*.json'))]
        if rs:iterations.append((p.name,len(rs),*[f(st.mean(r['kpi'][key] for r in rs),0) for key in ['coal_tons','spoil_tons','total_tons']]))
    table(['版本','运行数','采煤均值 t','采土均值 t','总量均值 t'],iterations,[.7,.7,1.9,1.9,1.9])
    para('小规模版本仅用于定位问题和继续改进，不能与20种子结果混作同等证据。早期采煤固定偏好过强，使剥离量下降；工程检查还发现递归修复可能重复累计材料承诺，后续以唯一公开计划标识计数，并核对承诺数与实际运输分配数一致。初始尝试、工程检查和正式配对材料均保留。')
    para('指定小论文另存能耗联合标定修订稿，更新了较长连续区间标定、16类工况、向先验收缩的联合回归、日期分离验证，以及净SOC预测与保守查询的区别。10368条有效任务按日期划分为6802/2066/1500条训练、验证和测试任务，30米计算尺度的联合净SOC宏平均MAE为0.797个百分点，任务类型均值为1.547；转为非负调度查询后MAE为1.201。任务级精度不能解释为独立切片级实测精度。')
    para('小论文原有调度实验仍保留其历史冻结输入和结论，不能把新能耗模型倒算为原实验已经取得的收益。本次新调度版本与V3、ALNS保持同一冻结输入，比较差异来自决策层变化，而非更换能耗库。')

    head('九 论文可采用的结果表述与适用范围')
    para(f"在煤剥混合作业及常态联合波动条件下，采用100辆矿车、10台电铲、5座换电站和每站5个电池周转名额，对生产优先任务延续方法开展20种子配对评价。新方法的平均采煤量、剥离量和总运输量分别为{f(new['coal_tons'],0)}、{f(new['spoil_tons'],0)}和{f(new['total_tons'],0)} t；ALNS对应为{f(alns['coal_tons'],0)}、{f(alns['spoil_tons'],0)}和{f(alns['total_tons'],0)} t。各方法均保持相同的路线需求、执行安全约束和随机机制，基线直接复用冻结归档。")
    para(f"新方法通过完整生产任务优先的候选评价、换电后软任务承接复核和班末有界待命组织运输，其示例单位费用为{f(new['unit_example_cost'],3)}元/t，ALNS为{f(alns['unit_example_cost'],3)}元/t。经济性解释同时结合采煤与剥离完成量，不把任务构成变化单独解释为降本。所有新版本运行的执行安全性通过独立事件回放复核，最低到站SOC按每次运行分别统计。")
    para('本轮使用已经查看过的既有种子，并在同一工况上进行版本迭代，结论限于探索性比较。方法没有增加道路拥堵、偶发故障或SOC观测误差，也未改变电池充电功率约束；当前独立电池周转名额不等于整站共享功率已经建模。企业应用仍需输入真实煤剥生产计划，并在新的独立场景中检验完成率、费用和运行延迟。')
    para('复现材料包括各版本冻结设计、方法源码、逐次结果、无损压缩回放及配对比较数据。源V3与ALNS未重新运行，也未覆盖原始小论文、历史模型或归档结果。')
    para(f"复现顺序为使用项目原Python 3.12环境运行run_revision{revision[1:]}.py formal，再运行analyze_versions.py {revision}。前者只补齐该版本缺失种子，已有结果必须满足冻结设计散列；后者只读取新结果及旧归档进行配对分析。文档生成使用独立的打包文档运行时，不参与仿真参数选择。")
    for border in list(doc.styles.element.xpath('.//w:pBdr'))+list(doc.element.xpath('.//w:pPr/w:pBdr')):
        border.getparent().remove(border)
    doc.styles['Title'].font.underline=False
    target=DEST/f'煤剥混合生产优先与任务延续分析报告_{revision}.docx';doc.save(target)
    print(target)

if __name__=='__main__':main()

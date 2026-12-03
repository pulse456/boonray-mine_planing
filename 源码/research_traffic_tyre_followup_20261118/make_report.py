"""Word study report from the frozen paired results."""
import json
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

P=Path(__file__).resolve().parent
s=json.loads((P/"summary.json").read_text(encoding="utf8"))
g=s["groups"]
pair=s["contrasts"]
d=Document()
sec=d.sections[0]
sec.page_width=Cm(21)
sec.page_height=Cm(29.7)
sec.top_margin=Cm(1.9)
sec.bottom_margin=Cm(1.9)
sec.left_margin=Cm(2.05)
sec.right_margin=Cm(2.05)
for name, size, chinese in (("Normal",11,"宋体"),("Title",23,"黑体"),("Heading 1",16,"黑体"),
                            ("Heading 2",12,"黑体"),("Caption",9.5,"宋体"),("Subtitle",10,"宋体")):
    style=d.styles[name]
    style.font.name="Times New Roman"
    style.font.size=Pt(size)
    style.font.color.rgb=RGBColor(0,0,0)
    prop=style.element.get_or_add_rPr()
    fonts=prop.find(qn("w:rFonts"))
    fonts.set(qn("w:eastAsia"),chinese)
    for border in style.element.findall(".//"+qn("w:pBdr")):
        border.getparent().remove(border)
normal=d.styles["Normal"].paragraph_format
normal.space_after=Pt(7)
normal.line_spacing=1.22
normal.widow_control=True
footer=sec.footer.paragraphs[0]
footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
f=OxmlElement("w:fldSimple")
f.set(qn("w:instr"),"PAGE")
footer._p.append(f)


def heading(text, level=1):
    return d.add_heading(text,level)


def para(text):
    return d.add_paragraph(text)


def caption(cn,en):
    for text in (cn,en):
        item=d.add_paragraph(text,"Caption")
        item.alignment=WD_ALIGN_PARAGRAPH.CENTER
        item.paragraph_format.space_before=Pt(2)
        item.paragraph_format.space_after=Pt(3)
        item.paragraph_format.keep_with_next=text==cn


def table(headers, rows):
    t=d.add_table(rows=1,cols=len(headers))
    t.autofit=False
    for col in t.columns:
        col.width=Cm(16.9/len(headers))
    for i,row in enumerate([headers,*rows]):
        cells=t.rows[0].cells if i==0 else t.add_row().cells
        for j,(cell,value) in enumerate(zip(cells,row)):
            p=cell.paragraphs[0]
            p.alignment=WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before=Pt(3)
            p.paragraph_format.space_after=Pt(3)
            p.paragraph_format.line_spacing=1.08
            r=p.add_run(str(value))
            r.bold=i==0
            r.font.size=Pt(9.3)
            if i==0 or i==len(rows):
                borders=OxmlElement("w:tcBorders")
                for n in (("top","bottom") if i==0 else ("bottom",)):
                    b=OxmlElement("w:"+n)
                    b.set(qn("w:val"),"single")
                    b.set(qn("w:sz"),"8" if n=="top" or i==len(rows) else "4")
                    b.set(qn("w:color"),"000000")
                    borders.append(b)
                cell._tc.get_or_add_tcPr().append(borders)
        props=t.rows[i]._tr.get_or_add_trPr()
        props.append(OxmlElement("w:cantSplit"))
        if i==0:
            props.append(OxmlElement("w:tblHeader"))
    return t


def fig(file,cn,en):
    p=d.add_paragraph()
    p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next=True
    p.add_run().add_picture(str(P/file),width=Cm(16.6))
    caption(cn,en)


def new_page():
    d.add_page_break()


def label(key):
    return {"reference":"参考放行","calendar":"路口日历","platoon":"加同向放行","bay":"加会车点"}[key]


d.add_paragraph("矿区交通组织与分轴轮胎费用研究", "Title")
d.add_paragraph("配对仿真与归档复算分析报告  2026年11月18日", "Subtitle")
para(f"路口日历、有限同向放行和中途会车点已在独立研究模型中完成12次整矿配对运行，独立回放通过{s['audit_passed']}次。"
     "在本算例中，会车点最明显的收益是缩短窄路等待。其班次总运量与参考组接近，采煤量略低，"
     "现有数据不足以支持投资回收结论。单独放宽同向放行的结果对工况较敏感。")
heading("一 研究范围与比较条件")
para("先复用上一轮30份历史仿真轨迹，离线核算前轴组和后轴组的轮胎损耗。随后以煤剥混合情景验证交通机制，"
     "四种设置均使用100辆车、4台采煤电铲、6台剥离电铲、5座换电站、每站5个周转名额，班次21小时。"
     "采用物料各自的有效装载上限，煤炭49.5 t，剥离物87 t。")
para("采用既有探索种子20883001至20883003，四组的物理道路分段、位置、随机机制和参考分配准则一致。"
     "参考组使用统一分段后的图，以消除会车点位置切分对容量和车头间隔的影响。前一轮的30份记录用于轮胎复算，"
     "新交通效应以同一分段图上的配对为准。三个种子的差值用于描述方向和幅度。")
para("道路实际时间采用±10%均匀波动，时间点预测采用独立±5%波动，能耗点预测采用±10%偏差。"
     "装载、卸载和换电时长各采用±10%三角波动。线性充电、固定停车点返场、SOC准入和共同参考分配准则"
     "按上一轮研究口径组织。道路随机场按道路、方向和时间区间生成，状态变化会使同种子下的车辆访问不同区间。")
caption("表1 四种交通设置","Table 1 Traffic configurations")
table(["方案","路口","窄路","会车点"],[
    ("参考放行","整路口互斥","对向依次放行","—"),("路口日历","公开到达日历","对向依次放行","—"),
    ("加同向放行","公开到达日历","有限同向车队","—"),("加会车点","公开到达日历","两侧分区","中部独立避让位"),
])
para("本次研究沿用前一轮的固定参考控制器。变化来自道路执行规则和调度器所能获得的交通预测。"
     "正式软件、论文及旧算法归档维持原有版本。")

new_page()
heading("二 分轴轮胎费用复算")
para("方法参考 Pascual 等按路线匹配轮胎寿命、价格和热负荷约束的做法[1]。沿用8000元/条、4000小时及20 km/h的参考值。"
     "车轮暂分成前2、后8的两个情景组，后组不细分实体轴。中心假设的空载和87 t重载前组质量占比分别为45%和35%，"
     "中间载荷线性插值。另检验48%/40%和42%/30%的两组轴荷假设。")
para("按单胎轴荷和行驶距离累加消耗，参考单胎载荷取145 t除以10条。磨耗倍率采用单胎载荷比的1、2或3次幂。"
     "坡度敏感项采用截断的绝对坡度代理，坡度系数设为0、0.25或0.75。该项表达路线条件对费用排序的可能影响。"
     "机械磨耗保留独立里程项，轮胎费用替换旧合并费用中的对应部分。30份轨迹得到810组费用测算。")
caption("表2 普通双向道路归档的中心情景费用","Table 2 Central conditional costs on archived two-way traffic")
table(["有效装载率","前组 元/班","后组 元/班","合计运营 元/t","情景区间 元/t"],[
    (f"{float(k):.0%}",f"{v['front_wear_cny']:,.0f}",f"{v['rear_wear_cny']:,.0f}",f"{v['conditional_cny_per_t']:.3f}",
     f"{v['conditional_cost_min']:.3f}–{v['conditional_cost_max']:.3f}")
    for k,v in s["old_tyre_ordinary"].items()
])
fig("tyre_by_axle.png","图1 分组轮胎磨耗及单位费用敏感性","Figure 1 Axle-group tyre wear and conditional cost sensitivity")
heat=s["old_heat_full_ordinary"]
para(f"普通双向有效满载时，前组轮胎费用约占轮胎总费用的59%。按相邻两次完成卸载界定完整循环，"
     f"前后组循环热负荷代理的95分位数分别约为{heat['front']['p95_cycle_proxy']:.0f}和{heat['rear']['p95_cycle_proxy']:.0f} t·km/h，"
     f"仅按移动时间汇总的中位数分别约为{heat['front']['median_moving_proxy']:.0f}和{heat['rear']['median_moving_proxy']:.0f} t·km/h。"
     "等待会降低循环口径下的平均值。额定TKPH及其温度、距离修正需按实际轮胎规格确定。")
para("有效满载的每班轮胎费用高于半载。运量分摊这一增量后，全部考察参数组合下的单位运营费用仍低于半载。"
     "这些数值为情景测算，采用归档运量及线路，维修与停机损失不计入表2。")

new_page()
heading("三 路口日历和窄路执行机制")
heading("路口通行日历",2)
para("参考 Zhang 等的时间占用路口资源及 Yang 等的到达协调思路[2–3]，在已选5个节点保存公开预约。"
     "主要输入包括在途车辆预计到达时刻、已观察到的路口占用和路线预测。规划插入最早可用的5秒通行时段。"
     "出发前暂缓只用于驶向装载点的空车，允许在配置的设施节点最多等待30秒，同一节点设2个等待名额。"
     "只有预计到达不会更晚且预计能耗不会增加时才接受等待。")
para("预约提供预计通行时段。实际放行核对冲突资源和下游存储位置，车辆通过后撤去预约。"
     "接近速度档位、转向并发和实测路口尺寸可在有可靠几何或交通数据时补充。"
     "这一步沿用整路口互斥，避免在缺少车道几何时直接假设多车并行。")
heading("有限同向放行与会车点",2)
para("在3条历史通行流量较高的走廊配置约300 m的窄路。连续窄路共享方向控制，同向车辆按间隔跟进。"
     "对向车辆可申请时，再放行的同向车辆限3辆，或对向等待达到45秒后暂停新增同向车辆，待在途车辆清空后换向。"
     "45秒是停止追加放行的条件，已有车辆驶出需要额外时间。")
para("会车点设在每个情景区段中部，取30 m的布置尺度，两个方向各有1个存车位。"
     "进入通往会车点的窄路前先检查并保留接收位置，避免车辆到达后排在共享段内。"
     "物理道路分段在四组中相同，会车组在中部释放方向互斥并分别管理两侧冲突区。")
heading("预检与整矿审计",2)
para("7项预检覆盖交叉放行、下游满位、对向清空、会车容量、同向追加上限、公开日历的信息隔离与几何一致性。"
     "另做12车短班次衔接验证。正式探索逐次回放连续路径、道路与会车位置占用、同向间隔、交叉口清空、"
     "车辆能耗、SOC状态、服务时间、换电周转、物料吨位与返场。未通过结果完整保留。")
para("资料对照方面，OpenMines提供道路事件记录和整矿调度接口[4]。MineSim-Dynamic的路口和跟驰算例提供局部验证思路[5]。"
     "整矿结果由本项目的中观事件运行生成。")

new_page()
heading("四 整矿配对结果")
caption("表3 三个探索种子的班次均值及独立回放","Table 3 Shift results across the three paired seeds")
counts={k:3-sum(z["arm"]==k for z in s["audit_failures"]) for k in g}
table(["设置","总量 t","采煤 t","剥离 t","道路 车·min","到站最低SOC %","回放"],[
    (label(k),f"{v['total_tons']:,.1f}",f"{v['coal_tons']:,.1f}",f"{v['spoil_tons']:,.1f}",
     f"{v['road_total_min']:,.0f}",f"{v['min_swap_arrival_soc']:.2f}",f"{counts[k]}/3") for k,v in g.items()
])
para("最低到站SOC先在每次运行内取最小值，再对三个种子求均值。道路超额时间相对于自由行驶，包括跟驰、"
     "路口清空、路侧阻塞和出发暂缓。图2按等待的位置归类，路口或窄路入口上游的阻塞均可能与下游排队有关。")
fig("paired_traffic_results.png","图2 分物料运输及道路超额时间","Figure 2 Material throughput and excess road time")
caption("表4 典型等待指标及条件费用","Table 4 Queue and conditional cost indicators")
table(["设置","窄路P95 s","窄路最长 s","装载 车·min","换电 车·min","费用 元/t"],[
    (label(k),f"{v['narrow_p95_s']:.0f}",f"{v['narrow_max_s']:.0f}",f"{v['loading_wait_truck_min']:,.0f}",
     f"{v['swap_wait_truck_min']:,.0f}",f"{v['conditional_axle_cny_per_t']:.3f}") for k,v in g.items()
])
para("P95及最长等待先按每次运行的车辆窄路通行记录计算，再对三个种子求均值。"
     "费用包含车辆和设施占用、等效电量、换电、分轴轮胎及机械使用磨耗。会车点建设支出需另行计入。")

new_page()
heading("五 交通差异与退出失败")
para("路口日历相对参考组平均少等待约123车分钟，总运量差值为−158 t，三个配对差值为−807至447 t。"
     "全部道路时间的改善主要出现在窄路等环节，路口本身平均只少约1.5车分钟，无法单独解释整矿变化。"
     "已发布时段与实际通行开始时刻的绝对偏差P95约103秒，明显大于5秒的时段尺度。"
     "结果支持后续按车辆经过上游关键节点的观测更新预约，并用到达窗口表达预测误差。")
para("有限同向放行令三条连续窄路的方向切换由日历组平均1771次降至1432次。"
     "与此同时，窄路等待P95从约137秒增至304秒，总运量平均减少约965 t。"
     "固定车队放行上限可能把更多等待留给对向车辆，拥挤也可能向相邻路段转移。"
     "规则调优应同时看对向尾部等待和下游容量。")
para("会车点比有限同向放行组少约2051车分钟道路超额时间，三个种子下总运量都更高。"
     "与参考组相比，会车点的道路超额时间平均减少约1146车分钟（35.6%），窄路等待P95从约146秒降至65秒。"
     "但装载与换电等待分别增加约773和577车分钟。总运量平均仅多192 t，配对差值为−533至1343 t，"
     "其中采煤量平均少215 t，剥离量多406 t。该结果支持会车点缓解道路等待，生产增益仍受下游设施制约。")
caption("表5 两次未返场记录","Table 5 Cases without a feasible exit certificate")
table(["设置及车辆","卸载结束 min","当前SOC %","直接返场预测SOC %","最优换电站预测SOC %"],[
    ("日历 V016","917.99","31.22","18.46","18.22"),("同向 V000","918.74","31.60","18.84","18.59"),
])
para("两辆车处于同一探索种子，均在FAC_020完成卸载后停止接受任务。距班末仍有约341–342分钟，"
     "事件记录显示缺少退出证书，无道路未完成事件或电池耗尽。表5为读取该时点和SOC后，"
     "清空预测道路队列重新计算的估计，直接返场和最佳换电出口仍低于19%门槛。"
     "可据此定位为保守能量准入下的返场方案丢失。该诊断不等同于证明车辆物理上无法返回。")
para("后续应重点核对运输准入时的预计退出证书在卸载后为何失效。可在准入时记录同一条退出路径的SOC裕度，"
     "并在装载开始、装载结束及卸载前按可观测排队重检。原来的固定归属停车点与19%阈值继续作为研究约束。")

new_page()
heading("六 运营判断与复现")
para("当前结果优先支持在既有共享坡道上调查会车条件。会车点组平均单位费用为4.136元/t，"
     "参考组为4.141元/t，三个种子的费用配对差值为−0.029至0.012元/t。"
     "费用优势小于跨种子的波动，而且物料结构有变化。投资测算应给定可比的采煤和剥离目标，"
     "分别核算节省的道路时间、下游等待及新增工程支出。")
para("轮胎方面，建议优先补充空重载称重、前后轴实配轮胎规格及失效原因。"
     "有轴荷和厂家数据后，可替换情景权重与热负荷参照，并按里程、路况和故障类型分别核算。"
     "固定班次占用费用已计入车辆成本，直接维修费及停机小时应分别处理。")
para("后续若开展交通机制确认，应先处理上述退出证书问题，再连同参考方案冻结规则。"
     "优先比较能降低窄路P95等待并维持两类物料运输的配置。报告采用3个既有探索种子，"
     "所有整矿结果适用于当前参考控制器、指定几何和价格假设。")
heading("资料及归档",2)
for item in [
    "[1] PASCUAL R, ROMÁN M, LÓPEZ-CAMPOS M, et al. Reducing mining footprint by matching haul fleet demand and route-oriented tire types. Journal of Cleaner Production, 2019, 227: 645–651. DOI 10.1016/j.jclepro.2019.04.069.",
    "[2] ZHANG L, SHAN W, ZHOU B, et al. A dynamic dispatching problem for autonomous mine trucks in open-pit mines considering endogenous congestion. Transportation Research Part C, 2023, 150: 104080. DOI 10.1016/j.trc.2023.104080.",
    "[3] YANG L, WU J, WANG S, et al. Scheduling trucks in a time-space network of open-pit mines. Transportation Research Part B, 2026, 205: 103400. DOI 10.1016/j.trb.2026.103400.",
    "[4] OpenMines. https://github.com/370025263/openmines.",
    "[5] MineSim-Dynamic. https://github.com/BUAA-TRANS-Mine-Group/MineSim-Dynamic.",
]:
    para(item)
para("研究目录中，tyre_costs.csv和tyre_cycle_heat.csv保存复算值，paired_plan.json保存方案与哈希，"
     "paired_metrics.csv保存逐次结果，summary.json保存配对差值，runs与replay目录保存完整事件和独立审计。")
d.core_properties.title="矿区交通组织与分轴轮胎费用研究"
d.core_properties.author=""
d.save(P/"矿区交通组织与分轴轮胎费用分析报告.docx")

"""Publish the paired road and production findings in Word."""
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
rows=s["rows"]
doc=Document()
sec=doc.sections[0]
sec.page_width=Cm(21)
sec.page_height=Cm(29.7)
sec.left_margin=sec.right_margin=Cm(2)
sec.top_margin=sec.bottom_margin=Cm(1.85)
for name,size,east in (("Normal",11,"宋体"),("Title",22,"黑体"),("Heading 1",16,"黑体"),
                       ("Heading 2",12,"黑体"),("Caption",9.5,"宋体"),("Subtitle",10,"宋体")):
    style=doc.styles[name]
    style.font.name="Times New Roman"
    style.font.size=Pt(size)
    style.font.color.rgb=RGBColor.from_string("000000")
    style.element.get_or_add_rPr().find(qn("w:rFonts")).set(qn("w:eastAsia"),east)
    for item in style.element.findall(".//"+qn("w:pBdr")):
        item.getparent().remove(item)
doc.styles["Normal"].paragraph_format.line_spacing=1.18
doc.styles["Normal"].paragraph_format.space_after=Pt(8)
f=OxmlElement("w:fldSimple")
f.set(qn("w:instr"),"PAGE")
footer=sec.footer.paragraphs[0]
footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
footer._p.append(f)


def p(t,style=None):
    return doc.add_paragraph(t,style)


def h(t):
    return doc.add_heading(t,1)


def caption(cn,en,table=False):
    for i,t in enumerate((cn,en)):
        x=p(t,"Caption")
        x.alignment=WD_ALIGN_PARAGRAPH.CENTER
        x.paragraph_format.keep_with_next=table or i==0
        x.paragraph_format.space_before=Pt(2)
        x.paragraph_format.space_after=Pt(4)


def table(header,body):
    t=doc.add_table(rows=1,cols=len(header))
    for i,row in enumerate([header,*body]):
        r=t.rows[0] if i==0 else t.add_row()
        prop=r._tr.get_or_add_trPr()
        prop.append(OxmlElement("w:cantSplit"))
        if i==0:
            prop.append(OxmlElement("w:tblHeader"))
        for c,v in zip(r.cells,row):
            para=c.paragraphs[0]
            para.alignment=WD_ALIGN_PARAGRAPH.CENTER
            para.paragraph_format.space_before=Pt(3)
            para.paragraph_format.space_after=Pt(3)
            para.paragraph_format.line_spacing=1.04
            text=para.add_run(str(v))
            text.font.size=Pt(9.5)
            text.bold=i==0
            if i in (0,len(body)):
                frames=OxmlElement("w:tcBorders")
                for side in (("top","bottom") if i==0 else ("bottom",)):
                    item=OxmlElement("w:"+side)
                    for k,val in (("val","single"),("sz","4" if i==0 and side=="bottom" else "8"),("color","000000")):
                        item.set(qn("w:"+k),val)
                    frames.append(item)
                c._tc.get_or_add_tcPr().append(frames)


def fig(file,cn,en):
    x=p("")
    x.alignment=WD_ALIGN_PARAGRAPH.CENTER
    x.paragraph_format.space_before=Pt(6)
    x.paragraph_format.keep_with_next=True
    x.add_run().add_picture(str(P/file),width=Cm(16.5))
    caption(cn,en)


def n(x,d=1):
    return f"{x:,.{d}f}" if x is not None else "—"


def sign(x,d=1):
    return "0" if x==0 else (f"{x:+,.{d}f}" if x is not None else "—")


arm_names={"calendar":"路口日历","platoon":"同向放行"}
ver_names={"before_guard":"保护前","guard":"上一版保护","flow":"本轮新版"}
new=[r for r in rows if r["version"]=="flow"]
eligible=sum(r["audit_passed"] for r in new)
return_count=sum(r["returned"] for r in new)

p("窄路到达协调与返场保护配对研究","Title")
p("煤剥混合矿区  三个既有探索种子  2026年11月19日","Subtitle")
p(f"本轮新版在6次整矿运行中完成{return_count}/600车次按时返场，独立回放通过{eligible}/6。"
  "完整返场、采煤量和剥离量分别核对。运量追回以保护前的同种子运量为目标，"
  "改进幅度以上一版返场保护为直接对照。")
h("一 比较口径与分物料结论")
p("路口日历、路口日历加同向放行各运行种子20883001、20883002和20883003。两层归档按同设置、"
  "同种子只读复用。班次为1260分钟，配置100辆车、10台电铲、5座换电站和每站5个周转名额，"
  "煤炭和剥离物趟载分别为49.5 t和87 t。")
caption("表1 返场与两类物料的班次均值","Table 1 Return audit and mean material throughput",True)
table(["设置","版本","采煤 t","剥离 t","总运量 t","返场车次","审计"],[
    (arm_names[arm],ver_names[ver],n(a["mean"]["coal_tons"]),n(a["mean"]["spoil_tons"]),
     n(a["mean"]["total_tons"]),f'{round(a["mean"]["returned"]*3)}/300',f'{a["audit"]}/3')
    for arm,u in g.items() for ver in ver_names for a in [u[ver]]
])
for arm,u in g.items():
    d=u["vs_guard"]["mean"]
    b=u["vs_before_guard"]["mean"]
    p(f"{arm_names[arm]}组相对上一版保护的平均变化为采煤{sign(d['coal_tons'])} t、"
      f"剥离{sign(d['spoil_tons'])} t。相对保护前归档分别为{sign(b['coal_tons'])} t和{sign(b['spoil_tons'])} t。")
p("各组结论采用三个既有探索种子，逐次配对结果用于衡量变化方向和规模。两层旧归档原有的未返场结果均保留。")
doc.add_page_break()

h("二 S00077@102的拥堵变化")
p("使用在途车辆公开路线估计到达，车辆通过上游路段后用已观测时刻更新。估计还纳入已抵达入口的车辆及"
  "已派单车辆的后续重载行程。候选任务按方向估计能否接续同向通行，或需等对向车清空。预计延误进入两段运输评分，"
  "也用于换电路线计算。调度器只读已公布和已发生的信息。")
p("同向放行组只在S00077@102启用双向竞争时的先到优先规则。对向没有申请时，同向车仍按现有车头间隔跟进。"
  "其他窄路沿用原放行设置。道路几何、方向互斥、储车容量和普通路段跟驰均沿用上一轮。")
fig("corridor_pairs.png","图1 同种子下目标窄路累计等待","Figure 1 Focal corridor waiting by paired seed")
caption("表2 窄路与全路网等待变化","Table 2 Focal corridor and network waiting",True)
table(["指标","路口日历  上一版→新版","同向放行  上一版→新版"],[
    (name,*(f'{n(x["guard"]["mean"][k],d)} → {n(x["flow"]["mean"][k],d)}' for x in g.values()))
    for k,name,d in [("corridor_wait","目标区段等待，车·min",0),("entry_wait_p95_s","入口等待P95，s",0),
                     ("five_min_peak_requests","单5分钟峰值申请，辆",1),("traffic_wait_truck_min","全路网超额时间，车·min",0)]
])
p("目标区段累计等待包含进入和在连续控制区内转移时记录的等待。入口等待和5分钟峰值按申请到达计算，"
  "同一辆车可以有多次通行记录。全路网超额时间另含跟驰、路口清空及出发暂缓。")
p("同向放行组的入口等待P95由约559秒降至143秒，三个种子的目标区段累计等待都减少。"
  "但5分钟峰值从9.67辆变为10.00辆，双向同时到达也仍存在。新版在高峰请求下缩短了排队，"
  "现有结果尚未显示入口到达峰值被削平。")
doc.add_page_break()

h("三 逐种子运量和补能反馈")
caption("表3 相对上一版返场保护的配对变化","Table 3 Paired changes from the preceding guarded version",True)
table(["设置","种子尾号","采煤 t","剥离 t","合计 t","换电次数","目标等待差 车·min"],[
    (arm_names[arm],str(r["seed"])[-2:],sign(r["coal_tons"]),sign(r["spoil_tons"]),sign(r["total_tons"]),
     sign(r["swaps"],0),sign(r["corridor_wait"],0))
    for arm,x in g.items() for r in x["vs_guard"]["paired"]
])
fig("production_pairs.png","图2 两类物料的逐种子运量变化","Figure 2 Paired coal and spoil production changes")
caption("表4 相对上一版的运营反馈","Table 4 Shift-level operational feedback",True)
table(["设置","换电次数差","空驶 km差","装载等待差 车·min","换电等待差 车·min","最低到站SOC均值"],[
    (arm_names[a],sign(x["vs_guard"]["mean"]["swaps"]),sign(x["vs_guard"]["mean"]["empty_km"]),
     sign(x["vs_guard"]["mean"]["loading_wait_truck_min"],0),sign(x["vs_guard"]["mean"]["swap_wait_truck_min"],0),
     n(x["flow"]["mean"]["min_swap_arrival_soc"],2)+"%")
    for a,x in g.items()
])
p("换电最低到站SOC先对每次运行取最小值，再在三个种子上取均值。空驶与等待变化包含车辆补能时机和后续派车改变的共同作用。")
doc.add_page_break()

h("四 安全与恢复运量的判断")
p("返场证书、装载前复核、19%换电到站及固定停车点余量全部沿用上一版。含预测误差的能耗点值不参与安全上界，"
  "安全路径的路段能耗、等待额度与停车重启额度亦沿用。道路实际时间±10%，独立道路时间预测±5%、能耗点预测±10%，"
  "装、卸及换电作业各±10%三角波动。充电规则沿用线性模型。")
p("补能机会按到站、已知库存与工位等待、换电后首趟合规卸载完成时刻排序。"
  "可直接运输且首选任务仍可行时维持生产。若首选任务缺少余量，先找通过证书检查的低排序生产任务，"
  "仅在安全换电能更早完成一趟时提前补能。若无合规生产候选，则检查继续生产用换电机会及退出方案。")
caption("表5 保护动作及实际安全状态","Table 5 Guard actions and realized safety",True)
table(["设置","装载前复核","取消装载","先补能快于改派","最低返场SOC","未达卸载估计下界"],[
    (arm_names[a],n(sum(z["preload_checks"] for z in rr),0),n(sum(z["preload_cancellations"] for z in rr),0),
     n(sum(z["swap_before_slow_reassignment"] for z in rr),0),
     n(min(z["min_home_soc"] for z in rr if z["min_home_soc"] is not None),2)+"%",
     n(sum(z["unload_below_bound"] for z in rr),0))
    for a in g for rr in [[z for z in new if z["arm"]==a]]
])
for z in s["trace_seed02"]:
    p(f"{arm_names[z['arm']]}组的原未返场车辆{z['vehicle']}本轮完成{z['trips']}趟、换电{z['swaps']}次，"
      + (f"第{n(z['time_min'],2)}分钟返回固定停车点，返场SOC为{z['arrival_soc']:.2f}%。" if z["returned"]
         else "班次内未完成返场。"))
for arm,u in g.items():
    d=u["vs_before_guard"]["mean"]
    held=[name for key,name in (("coal_tons","采煤"),("spoil_tons","剥离")) if d[key]>=-1.e-6]
    phrase=("两类都达到保护前均值" if len(held)==2 else
            (f"{held[0]}达到保护前均值" if held else "两类均低于保护前均值"))
    p(f"{arm_names[arm]}组在相同三个种子下{phrase}。"
      f"全量回放通过{u['flow']['audit']}/3次。")
p("同向放行组追回上一版采煤损失的87.5%、剥离损失的84.0%。三次总量均高于上一版，"
  "平均总量仍比保护前低480.5 t。全路网超额时间平均减少约4894车分钟，装载等待增加约3016车分钟。"
  "运量恢复伴随装载等待增加，若要进一步增产，需检查装载负荷能否更均衡地分配。")
p("独立回放先保留了原检查器的一条全局车队上限告警。核对发现该车辆比对向队首早约2.37秒到达。"
  "重审按已登记的规则分别检查目标窄路先到优先和其他窄路的三车追加上限，车辆事件与产量均沿用原记录。")
p("本轮同时调整了交通预测、目标窄路竞争顺序和补能排序。配对差值反映这些改动的合计表现。"
  "归档包括两层对照哈希、各次新结果、独立回放、逐次指标及配对差值。")
doc.core_properties.title="窄路到达协调与返场保护配对研究"
doc.core_properties.author=""
doc.save(P/"窄路到达协调与返场保护配对分析报告.docx")

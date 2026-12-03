"""Build the Word report from the frozen paired analysis."""
from pathlib import Path
import json

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

P = Path(__file__).resolve().parent
s = json.loads((P/"summary.json").read_text(encoding="utf8"))
groups=s["groups"]
rows=s["rows"]
doc=Document()
section=doc.sections[0]
section.page_width=Cm(21)
section.page_height=Cm(29.7)
section.left_margin=section.right_margin=Cm(2)
section.top_margin=section.bottom_margin=Cm(1.85)
for name,size,east in [("Normal",11,"宋体"),("Title",22,"黑体"),("Heading 1",16,"黑体"),
                       ("Heading 2",12,"黑体"),("Caption",10,"宋体"),("Subtitle",10,"宋体")]:
    style=doc.styles[name]
    style.font.name="Times New Roman"
    style.font.size=Pt(size)
    style.font.color.rgb=RGBColor.from_string("000000")
    style.element.get_or_add_rPr().find(qn("w:rFonts")).set(qn("w:eastAsia"),east)
    for border in style.element.findall(".//"+qn("w:pBdr")):
        border.getparent().remove(border)
doc.styles["Normal"].paragraph_format.line_spacing=1.20
doc.styles["Normal"].paragraph_format.space_after=Pt(8)
doc.styles["Normal"].paragraph_format.widow_control=True
footer=section.footer.paragraphs[0]
footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
field=OxmlElement("w:fldSimple")
field.set(qn("w:instr"),"PAGE")
footer._p.append(field)


def p(text,style=None):
    return doc.add_paragraph(text,style)


def h(text):
    return doc.add_heading(text,1)


def caption(cn,en,table=False):
    for i,txt in enumerate([cn,en]):
        par=p(txt,"Caption")
        par.alignment=WD_ALIGN_PARAGRAPH.CENTER
        par.paragraph_format.keep_with_next=(i==0 or table)
        par.paragraph_format.space_before=Pt(2)
        par.paragraph_format.space_after=Pt(4)


def tbl(head,body):
    t=doc.add_table(rows=1,cols=len(head))
    for i,values in enumerate([head,*body]):
        row=t.rows[0] if i==0 else t.add_row()
        props=row._tr.get_or_add_trPr()
        props.append(OxmlElement("w:cantSplit"))
        if i==0:
            props.append(OxmlElement("w:tblHeader"))
        for cell,value in zip(row.cells,values):
            par=cell.paragraphs[0]
            par.alignment=WD_ALIGN_PARAGRAPH.CENTER
            par.paragraph_format.space_before=Pt(3)
            par.paragraph_format.space_after=Pt(3)
            par.paragraph_format.line_spacing=1.04
            run=par.add_run(str(value))
            run.bold=i==0
            run.font.size=Pt(9.5)
            if i in (0,len(body)):
                borders=OxmlElement("w:tcBorders")
                for side in (("top","bottom") if i==0 else ("bottom",)):
                    b=OxmlElement("w:"+side)
                    for k,v in (("val","single"),("sz","4" if i==0 and side=="bottom" else "8"),("color","000000")):
                        b.set(qn("w:"+k),v)
                    borders.append(b)
                cell._tc.get_or_add_tcPr().append(borders)


def n(x, decimals=1):
    return "—" if x is None else f"{x:,.{decimals}f}"


def delta(x, decimals=1):
    return ("0" if x==0 else f"{x:+,.{decimals}f}") if x is not None else "—"


names={"calendar":"路口日历","platoon":"同向放行"}
recent=[r for r in rows if r["version"]=="new"]
old=[r for r in rows if r["version"]=="archive"]
completed=sum(r["returned"] for r in recent)
audit=sum(r["audit_passed"] for r in recent)
old_complete=sum(r["returned"] for r in old)
old_audit=sum(r["audit_passed"] for r in old)

p("返场复核与分物料运量配对研究","Title")
p("煤剥混合矿区  100辆车  原探索种子复用","Subtitle")
if completed==600 and audit==6:
    p(f"新保护在6次整矿运行中完成600车次固定停车点返场，6次均通过独立回放。归档对应结果为{old_complete}车次返场和{old_audit}次通过。"
      "以下分别报告采煤和剥离吨位，以判断返场改善是否伴随物料产出转移。")
else:
    p(f"新保护在6次整矿运行中完成{completed}/600车次固定停车点返场，独立回放通过{audit}/6。"
      f"归档对应结果为{old_complete}/600车次返场和{old_audit}/6次通过。"
      "运量均保留所有配对结果。")
h("一 实验范围与成效概况")
p("两种交通设置分别采用种子20883001至20883003。表中同向放行组同时启用路口日历，每种仅运行新保护。"
  "对照从同设置同种子的归档读取，"
  "两个旧未通过结果均纳入。沿用100辆车、4台采煤铲、6台剥离铲、5座换电站及每站5个周转名额，班次1260分钟，"
  "采煤和剥离载荷分别为49.5 t与87 t。两种物料的车辆分组沿用前一轮设置。")
caption("表1 各设置三种子均值及返场审计","Table 1 Mean throughput and return audit by traffic setting",True)
table_rows=[]
for arm,x in groups.items():
    for label,k,a in [("归档","archive",x["audit_old"]),("新保护","new",x["audit_new"])]:
        v=x[k]
        table_rows.append((names[arm],label,n(v["coal_tons"]),n(v["spoil_tons"]),n(v["total_tons"]),
                           f'{int(round(v["returned"]*3))}/300',f"{a}/3"))
tbl(["交通设置","版本","采煤 t","剥离 t","合计 t","返场","审计"],table_rows)
for arm,x in groups.items():
    d=x["mean_delta"]
    signs=[d[k]>=0 for k in ("coal_tons","spoil_tons")]
    verdict="两类平均运量均保住" if all(signs) else ("两类平均运量均下降" if not any(signs) else "一类增加、一类下降")
    p(f"{names[arm]}组的平均配对差值为采煤{delta(d['coal_tons'])} t、剥离{delta(d['spoil_tons'])} t，"
      f"总量{delta(d['total_tons'])} t（{d['total_tons']/x['archive']['total_tons']:+.2%}）。按均值判断，{verdict}。")
p("配对比较使用此前已查看的探索种子。观察到的差值用于评价此处保护修订及其调度反馈，"
  "样本规模支持描述性比较。常态联合波动和19%门槛共同应用。")
doc.add_page_break()

h("二 退出证书与装载前复核")
p("旧模型的退出检查直接用含±10%波动的能耗点预测，再除以0.9。两辆车跨到新的5分钟预测区间后，"
  "同一资源路径的安全判断随随机因子变化。新模型保留有波动的点预测用于营运估计和日志，"
  "生产排序仍以预计任务完成时间为主。安全条件调用独立能耗预算。")
p("行驶段预算取实际道路通行时间在0.9与1.1倍标称时间处的较大正耗电，不计再生收益。"
  "道路附件能耗及停车重启单独预算，基本延误额度为120秒，每跨一个窄路控制区再加180秒，"
  "并计入已配置路口的清空时长。重启预算覆盖能耗最大的前2次，每跨一个窄路区再多预算1次。")
p("装卸或换电的等待用公开日历的预计值乘1.10，再加入1个基础服务时段。"
  "任务检查先估算卸载SOC下界，再验证直接返场或经换电返场的能量与时间。"
  "可行退出路径及最低卸载SOC随任务存档。换电路径仍根据公开工位和电池周转状态预测，"
  "道路与资源等待采用情景预算，整体证书的保守程度依赖这些额度。")
p("车辆排到装载队首后先扣除实际队列附件耗电，再复核原卸载点和退出路径。原任务不可行时，"
  "先试同一物料的替代卸载点，仍不可行时放弃当前装载并重新选派或补能。"
  "车辆已装上物料后继续执行所承诺的卸载，避免中途取消生产链。卸载后若没有下一趟可安全执行，"
  "检查继续生产用的换电机会和已保存的退出方案。可用换电站按行驶安全预算与公开等待的合计时长排序。")
p("实际道路时间±10%均匀波动，独立道路时间预测±5%，能耗点预测±10%，装载、卸载和换电时长各±10%三角波动。"
  "仿真执行抽样与调度公开信息隔离，充电按原线性关系计算。独立回放重算SOC、运输链、道路占用、"
  "工位和电池周转，并检查所有车辆是否在班末前返回固定停车点。")
caption("表2 保护动作及证书核查汇总","Table 2 Guard interventions and certificate checks",True)
tbl(["设置","装载前复核","装载前改卸点","取消装载","选了低排序可行任务","补能续作","兑现SOC低于估计下界"],[
    (names[arm],*(n(sum((row[key] or 0) for row in recent if row["arm"]==arm),0)
                  for key in ("preload_checks","preload_outlet_changes","preload_cancellations",
                              "production_rerouted","swap_to_continue","realized_unload_below_bound")))
    for arm in groups
])
p("表2按三次运行合计。补能续作包含原有同类补能决策，在配对结果中另列实际换电次数变化。"
  "兑现SOC低于估计下界反映工程排队预算的覆盖情况，应与到站和返场是否满足19%分别理解。")
doc.add_page_break()

h("三 逐种子运量和SOC")
caption("表3 新版减归档的配对差值","Table 3 New minus archived paired differences",True)
tbl(["交通设置","种子尾号","采煤 t","剥离 t","合计 t","换电 次","返场增量","新版审计"],[
    (names[arm],str(x["seed"])[-2:],delta(x["coal_tons"]),delta(x["spoil_tons"]),delta(x["total_tons"]),
     delta(x["swaps"],0),delta(x["returned"],0),
     "通过" if next(r for r in recent if r["arm"]==arm and r["seed"]==x["seed"])["audit_passed"] else "未通过")
    for arm,g in groups.items() for x in g["paired_deltas"]
])
fig=p("")
fig.alignment=WD_ALIGN_PARAGRAPH.CENTER
fig.paragraph_format.space_before=Pt(7)
fig.paragraph_format.keep_with_next=True
fig.add_run().add_picture(str(P/"paired_production.png"),width=Cm(16.5))
caption("图1 三个种子的分物料运量差值","Figure 1 Material-specific throughput differences")
caption("表4 安全余量与运行反馈","Table 4 SOC and operating feedback",True)
tbl(["设置","归档／新最低到站SOC均值","换电差 次","空驶差 km","装载等待差 车·min","换电等待差 车·min"],[
    (names[a],f'{g["archive"]["min_swap_arrival_soc"]:.2f}%／{g["new"]["min_swap_arrival_soc"]:.2f}%',
     delta(g["mean_delta"]["swaps"]),delta(g["mean_delta"]["empty_km"]),
     delta(g["mean_delta"]["loading_wait_truck_min"],0),delta(g["mean_delta"]["swap_wait_truck_min"],0))
    for a,g in groups.items()
])
p("最低到站SOC按每次运行内的最低换电到站记录计算，表4为三个种子的均值。差值均保留执行未通过的旧运行。")
doc.add_page_break()

h("四 原未返场车辆的后续轨迹")
caption("表5 种子02的同编号车辆","Table 5 The previously unreturned vehicles at seed 02",True)
tbl(["设置／车辆","归档趟次","新趟次","归档／新换电","新返场时刻 min","新返场SOC","新返场"],[
    (f'{names[x["arm"]]} {x["vehicle"]}',x["old"]["jobs"],x["new"]["jobs"],
     f'{x["old"]["swap"]}／{x["new"]["swap"]}',n(x["new"]["return_min"],2),f'{x["new"]["soc"]:.2f}%',
     "完成" if x["new"]["returned"] else "未完成")
    for x in s["case_trace"]
])
for x in s["case_trace"]:
    k=x["new"]
    times="、".join(n(t,2) for t in k["swap_done_min"]) if k["swap_done_min"] else "无"
    p(f'{names[x["arm"]]}组{x["vehicle"]}的新轨迹中，换电完成时刻为{times}（班次分钟）。'
      f'完成趟次由{x["old"]["jobs"]}变为{k["jobs"]}。同种子和车辆编号用于定位原案例，'
      "新派车会改变其他车辆到达顺序，因此班次整体收益以表3的配对结果为准。")
doc.add_heading("运量损失集中在哪些环节",2)
cal=groups["calendar"]
pla=groups["platoon"]
p(f"路口日历组在三个种子中都少运了煤和剥离物。平均换电只增加{n(cal['mean_delta']['swaps'])}次，"
  f"换电等待增加{n(cal['mean_delta']['swap_wait_truck_min'],0)}车分钟。"
  "本组无法只用换电次数解释降幅，需同时考虑车辆到站时机和任务调整。")
p(f"同向放行组的损失主要在剥离。三个种子的剥离车辆道路额外时间差分别为"
  f"{'、'.join(delta(x['spoil_road_wait_min'],0) for x in pla['paired_deltas'])}车分钟，"
  f"其中S00077@102窄路入口的等待差为"
  f"{'、'.join(delta(x['s00077_entry_wait_min'],0) for x in pla['paired_deltas'])}车分钟。"
  "前两个种子的剥离运量下降同时伴随明显积压，第三个种子的道路等待回落、剥离量增加。"
  "这提示准入变化会改变车流抵达顺序，同向放行对集中到达较敏感。")
if audit<6:
    failed=[f'{names[z["arm"]]} {z["seed"]}（{z["audit_errors"]}）' for z in recent if not z["audit_passed"]]
    p("新版未通过记录为"+"、".join(failed)+"。相应运行及审计日志均归档。")
if audit==6 and all(g["mean_delta"][k]>=0 for g in groups.values() for k in ("coal_tons","spoil_tons")):
    p("此次保护在两个交通设置中均实现整班返场，并维持了两类物料的平均运量。逐种子差值仍应作为选择配置的依据。")
else:
    p("下一步宜保留稳定的退出预算，只在最优生产候选未通过时，比较改派与换电后可兑现的剩余趟次。"
      "重点处理剥离车流在S00077@102的集中到达。"
      "本轮没有装载前取消，降低运量的证据主要出现在派单与车流反馈环节。")
p("归档包括配对运行计划、旧结果SHA256、6份新时间线及独立回放、逐种子CSV和汇总JSON。正式软件与论文维持原版本。")
doc.core_properties.title="返场复核与分物料运量配对研究"
doc.core_properties.author=""
doc.save(P/"矿区返场保护与分物料运量配对分析报告.docx")

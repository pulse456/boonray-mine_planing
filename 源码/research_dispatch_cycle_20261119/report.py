"""Build the paired experiment report from aggregated, audited results."""
from pathlib import Path
import json

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
RESULTS = json.loads((HERE/"results.json").read_text(encoding="utf8"))
LABELS = {"before":"加保护前", "guard":"初版返场保护", "flow":"上一版窄路协调",
          "dispatch":"分批发车与电铲分流", "full":"完整优化版"}
OUTPUT = HERE/"矿区分批发车与班末返场优化配对分析报告.docx"


def value(version, field):
    return RESULTS[version]["mean"][field]


def delta(a, b, field):
    return value(a, field) - value(b, field)


def n(x, places=1):
    return f"{x:,.{places}f}"


def change(x, places=1):
    return f"{x:+,.{places}f}"


def make_document():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21)
    sec.page_height = Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    sec.top_margin = sec.bottom_margin = Cm(1.85)
    for name, size, east in (("Normal",11,"宋体"), ("Title",22,"黑体"), ("Heading 1",16,"黑体"),
                             ("Caption",9.5,"宋体"), ("Subtitle",10,"宋体")):
        style = doc.styles[name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor(0,0,0)
        style.element.get_or_add_rPr().find(qn("w:rFonts")).set(qn("w:eastAsia"),east)
        for item in style.element.findall(".//"+qn("w:pBdr")):
            item.getparent().remove(item)
    doc.styles["Normal"].paragraph_format.line_spacing = 1.16
    doc.styles["Normal"].paragraph_format.space_after = Pt(7)
    doc.styles["Heading 1"].paragraph_format.space_before = Pt(10)
    footer = sec.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"),"PAGE")
    footer._p.append(fld)
    return doc


def table(doc, cn, en, headers, entries):
    for title in (cn,en):
        par = doc.add_paragraph(title, style="Caption")
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.paragraph_format.keep_with_next = True
        par.paragraph_format.space_after = Pt(3)
    grid = doc.add_table(rows=0, cols=len(headers))
    for i, vals in enumerate([headers,*entries]):
        row = grid.add_row()
        prop = row._tr.get_or_add_trPr()
        prop.append(OxmlElement("w:cantSplit"))
        if not i:
            prop.append(OxmlElement("w:tblHeader"))
        for col, val in zip(row.cells, vals):
            par = col.paragraphs[0]
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
            par.paragraph_format.space_before = Pt(3)
            par.paragraph_format.space_after = Pt(3)
            par.paragraph_format.line_spacing = 1.04
            r = par.add_run(str(val))
            r.font.size = Pt(9.5)
            r.bold = i == 0
            if i in (0,len(entries)):
                borders = OxmlElement("w:tcBorders")
                for side in (("top","bottom") if i == 0 else ("bottom",)):
                    el = OxmlElement("w:"+side)
                    el.set(qn("w:val"),"single")
                    el.set(qn("w:sz"),"4" if i == 0 and side == "bottom" else "8")
                    el.set(qn("w:color"),"000000")
                    borders.append(el)
                col._tc.get_or_add_tcPr().append(borders)


def paired_counts(a, b, field):
    return sum(x[field] > y[field] for x, y in zip(RESULTS[a]["rows"],RESULTS[b]["rows"]))


def main():
    d = make_document()
    p = d.add_paragraph
    h = lambda title: d.add_heading(title, 1)
    q = "full"
    previous = "flow"
    stage = "dispatch"
    passed = RESULTS[q]["audit_passed"]
    returned = sum(row["returned"] for row in RESULTS[q]["rows"])
    result = (f"完整优化版有 {returned}/300 车次按时返场，独立回放通过 {passed}/3 次。"
              f"相对上一版窄路协调，班均采煤量变化 {change(delta(q,previous,'coal_tons'))} t，"
              f"剥离量变化 {change(delta(q,previous,'spoil_tons'))} t。"
              f"班均装载累计等待变化 {change(delta(q,previous,'loading_wait_truck_min'),0)} 车·min，"
              f"换电累计等待变化 {change(delta(q,previous,'swap_wait_truck_min'),0)} 车·min。")
    p("矿区分批发车与班末返场优化配对分析", "Title")
    p("煤剥混合工况  三个既有配对种子  2026 年 11 月 19 日", "Subtitle")
    p(result)
    h("一  实验条件与两步优化")
    p("采用上一版同向放行情景。每班 1,260 min，配置 100 辆矿车、10 台电铲、"
      "5 座换电站和每站 5 个电池周转名额。40 辆车用于采煤运输，60 辆车用于剥离运输，"
      "两类单趟载荷分别为 49.5 t 和 87 t。两版各运行 20883001 至 20883003 三个既有种子，"
      "归档按工况和种子复用。")
    p("第一步在每个停车点按分钟释放车辆，每批至多 5 辆，并在释放次序中交错安排两类车辆。"
      "派车时用窄路预计延误更新装载到达时刻与后续卸载预测。预计装载排队超过两个装载周期时，"
      "将超出部分按一半折算为额外时间代价，最多计 10 min。车辆可在相同物料的电铲之间比较完整运输链。")
    p("第二步以当前队列、已承诺任务和路线时间重新核算班末裕度，在派车和装载前分别复核。"
      "附加时间缓冲以 15 min 为下限，加入预计窄路延误后最多为 60 min。换电选站根据工位与满电包共同可用的时刻，"
      "比较换电后的首趟可行卸载时间。发车、缓冲和选站参数均为本次情景设定。")
    p("两步均保留固定停车点返场、换电到站与返场的 19% SOC 门槛、运输规划的 21.5808% 预留及装载前复核。"
      "道路执行用时、道路点预测、能耗点预测的波动幅度分别为 ±10%、±5%、±10%，装卸与换电作业时长各保留 ±10% 波动。"
      "调度使用已发生事件与公开预测，充电时间按换下电池的剩余 SOC 线性计算。")
    versions = ("before","guard","flow","dispatch","full")
    prod = [(LABELS[v],n(value(v,"coal_tons")),n(value(v,"spoil_tons")),n(value(v,"total_tons")),
             f"{sum(a['returned'] for a in RESULTS[v]['rows'])}/300",
             f"{RESULTS[v]['audit_passed']}/3") for v in versions]
    table(d,"表 1  班次平均运量与返场审计","Table 1  Mean throughput and return audit",
          ("版本","采煤 t","剥离 t","合计 t","返场车次","独立回放"),prod)
    d.add_page_break()

    h("二  等待时间与排队位置")
    wait_set = (("loading","装载"),("unloading","卸载"),("swapping","换电"),("corridor","目标窄路"))
    wait_rows = []
    for key, label in wait_set:
        for v in (previous,stage,q):
            z = RESULTS[v]["waits"][key]
            wait_rows.append((label,LABELS[v],n(z["mean"],2),n(z["p50"],2),n(z["p95"],2),n(z["max"],2)))
    table(d,"表 2  逐次排队与通行延误分布 min","Table 2  Event-level waiting and corridor delay in minutes",
          ("环节","版本","均值","中位数","P95","最大值"),wait_rows)
    p("设施等待从到达排队位置计至服务开始，分布以实际开始服务的事件计算。S00077@102 按单趟通过该道路各子段的"
      "超额时间汇总。全路网累计超额时间另含其他道路的排队、跟驰和路口清空时间。")
    metrics = (("装载累计等待","loading_wait_truck_min"),("卸载累计等待","unloading_wait_truck_min"),
               ("换电累计等待","swap_wait_truck_min"),("缺满电包期间的换电等待","no_pack_truck_min"),
               ("全路网累计超额时间","traffic_wait_truck_min"),("开班两条出场路超额时间","park_traffic_truck_min"),
               ("开班分批发车计划滞留","planned_launch_hold_truck_min"))
    table(d,"表 3  班均累计等待 车·min","Table 3  Mean accumulated waiting in truck-minutes per shift",
          ("环节",LABELS[previous],"分批与分流","完整优化版"),
          [(label,*[n(value(v,key),0) for v in (previous,stage,q)]) for label,key in metrics])
    p(f"第一步将单停车点同一时刻的首次出场请求峰值由 {n(value(previous,'peak_park_start'),0)} 辆移至"
      f" {n(value(stage,'peak_park_start'),0)} 辆，班均开班出场路段超额时间变化 "
      f"{change(delta(stage,previous,'park_traffic_truck_min'),0)} 车·min。"
      "计划滞留与出场路段超额时间需合看，才能判断开班的净时间变化。")
    proportion = 100*value(q,"no_pack_truck_min")/value(q,"swap_wait_truck_min")
    p(f"装载等待超过 30 min 的比例由 {n(value(previous,'load_wait_above_30_pct'))}% "
      f"变为第一步的 {n(value(stage,'load_wait_above_30_pct'))}% 和完整优化版的 {n(value(q,'load_wait_above_30_pct'))}%。"
      f"完整优化版有约 {n(proportion,0)}% 的换电等待与缺少满电包的时段重叠。")
    d.add_page_break()

    h("三  分物料运量与班末执行")
    pairs = []
    for version in (stage,q):
        for a,b in zip(RESULTS[version]["rows"],RESULTS[previous]["rows"]):
            pairs.append((LABELS[version],str(a["seed"])[-2:],change(a["coal_tons"]-b["coal_tons"]),
                          change(a["spoil_tons"]-b["spoil_tons"]),change(a["total_tons"]-b["total_tons"])))
    table(d,"表 4  相对上一版窄路协调的同种子运量差 t",
          "Table 4  Paired throughput differences relative to the corridor dispatcher",
          ("版本","种子尾号","采煤","剥离","合计"),pairs)
    p(f"以加保护前的归档为目标，完整优化版班均采煤量相差 {change(delta(q,'before','coal_tons'))} t，"
      f"剥离量相差 {change(delta(q,'before','spoil_tons'))} t。三个种子中，采煤和剥离分别有"
      f" {paired_counts(q,'before','coal_tons')}/3 和 {paired_counts(q,'before','spoil_tons')}/3 高于各自的归档值。")
    safety_rows = []
    for v in (previous,stage,q):
        rows = RESULTS[v]["rows"]
        safety_rows.append((LABELS[v],n(value(v,"return_margin_median"),1),n(min(s["return_margin_min"] for s in rows),1),
                            f"{min(s['min_home_soc'] for s in rows):.2f}%",f"{min(s['min_swap_arrival_soc'] for s in rows):.2f}%",
                            n(value(v,"late_coal"),1),n(value(v,"late_spoil"),1)))
    table(d,"表 5  返场余量与最后一小时完成趟次",
          "Table 5  Return margins and final-hour trips",
          ("版本","典型提前 min","最少提前 min","最低返场 SOC","最低换电到站 SOC","采煤 趟","剥离 趟"),
          safety_rows)
    p("典型提前量为三个班次返场提前量中位数的平均。最少提前量和最低 SOC 取本版本全部同种子运行的极值。"
      "末小时趟数为班均值，按卸载完成时间归属。")
    p(f"完整优化版班均换电 {n(value(q,'swaps'))} 次，其中班均 {n(value(q,'swap_no_follow'))} 次换电后"
      "未再完成运输。装载前共复核 "
      f"{n(sum(a['preload_count'] for a in RESULTS[q]['rows']),0)} 次，取消装载 "
      f"{n(sum(a['preload_canceled'] for a in RESULTS[q]['rows']),0)} 次。")
    p("比较单位为班次种子，逐次排队记录反映班内运行过程。两个阶段各包含多项改动，"
      "阶段差异用于判断改动组合的效果。结果适用于本次路网、设备配置和三个既有探索种子。")
    d.add_page_break()

    h("四  运行诊断与结论")
    notes = HERE/"findings.json"
    for paragraph in json.loads(notes.read_text(encoding="utf8")):
        p(paragraph)
    h("五  复核记录")
    p("同向放行归档含加保护前、初版返场保护及上一版窄路协调。运行清单和归档哈希存于 plan.json，"
      "逐种子结果和等待分布存于 results.json。新版本的运行记录及独立回放分别归档于 runs 与 replay。"
      "回放核验道路占用、窄路放行顺序、资源时间线、电池周转、实际 SOC 及固定停车点返场，"
      "完整优化版另核验任务链的动态时间证书。")
    d.save(OUTPUT)


if __name__ == "__main__":
    main()

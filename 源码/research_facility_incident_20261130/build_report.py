"""Build the Word report from the verified paired analysis."""
import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
OUT = HERE / "矿车调度设施故障配对实验分析报告.docx"
LABELS = {"ss_ambc": "SS-AMBC", "fixed_1min": "固定1 min MCF", "forward_r14": "生产连续性前瞻 MCF"}
EVENTS = {"coal_receiver_outage": "原煤受料点停运", "swap_station_outage": "换电站停运"}


def read(file):
    return json.loads((HERE / file).read_text(encoding="utf-8-sig"))


def number(value, n=1, sign=False):
    if value is None:
        return "—"
    if abs(value) < 0.5 * 10 ** -n:
        value = 0.
    flag = "+" if sign and value else ""
    return f"{value:{flag},.{n}f}"


def entry(a, b, key, pct=False):
    prefix = f"{number(a[key])} → {number(b[key])}"
    change = 100 * (b[key] - a[key]) / a[key] if pct else b[key] - a[key]
    return f"{prefix}（{number(change, 2 if pct else 1, True)}{'%' if pct else ''}）"


def interval(data, n=1):
    ci = data["ci95"]
    return "—" if ci is None else f"[{number(ci[0], n)}, {number(ci[1], n)}]"


def pvalue(value):
    if value is None:
        return "—"
    return "<0.001" if value < .001 else f"{value:.3f}"


def style_font(style, east_asia, size, bold=False):
    style.font.name = "Times New Roman"
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = RGBColor(0, 0, 0)
    style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), east_asia)


def make_doc():
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2.1)
    section.left_margin = section.right_margin = Cm(2.15)
    section.header_distance = section.footer_distance = Cm(1)
    normal = doc.styles["Normal"]
    style_font(normal, "宋体", 11)
    normal.paragraph_format.line_spacing = 1.4
    normal.paragraph_format.space_after = Pt(8)
    for name, size in (("Title", 24), ("Heading 1", 16), ("Heading 2", 12)):
        style = doc.styles[name]
        style_font(style, "黑体", size, True)
        style.paragraph_format.space_before = Pt(8)
        style.paragraph_format.space_after = Pt(8)
        style.paragraph_format.keep_with_next = True
        properties = style.element.get_or_add_pPr()
        border = properties.find(qn("w:pBdr"))
        if border is not None:
            properties.remove(border)
    style_font(doc.styles["Caption"], "宋体", 10)
    doc.styles["Caption"].paragraph_format.space_after = Pt(5)
    header = section.header.paragraphs[0]
    header.add_run("矿用电动载运装备运营调度研究").font.size = Pt(9)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    doc.core_properties.title = "矿车调度设施故障配对实验分析报告"
    return doc


def table(doc, title, headings, rows, widths):
    caption = doc.add_paragraph(title, style="Caption")
    caption.paragraph_format.keep_with_next = True
    tab = doc.add_table(rows=1, cols=len(headings))
    tab.alignment = WD_TABLE_ALIGNMENT.CENTER
    tab.autofit = False
    for col, width in zip(tab.columns, widths):
        col.width = Cm(width)
    properties = tab._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        item = OxmlElement(f"w:{edge}")
        item.set(qn("w:val"), "single")
        item.set(qn("w:sz"), "5")
        item.set(qn("w:color"), "D9D9D9")
        borders.append(item)
    properties.append(borders)
    margins = OxmlElement("w:tblCellMar")
    for key, width in (("top", "60"), ("bottom", "60"), ("left", "85"), ("right", "85")):
        part = OxmlElement(f"w:{key}")
        part.set(qn("w:w"), width)
        part.set(qn("w:type"), "dxa")
        margins.append(part)
    properties.append(margins)
    head = tab.rows[0]
    head._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for index, values in enumerate([headings, *rows]):
        tr = head if not index else tab.add_row()
        tr._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for col, (cell, value) in enumerate(zip(tr.cells, values)):
            cell.width = Cm(widths[col])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if not index:
                fill = OxmlElement("w:shd")
                fill.set(qn("w:fill"), "E6EDF3")
                cell._tc.get_or_add_tcPr().append(fill)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if col == 0 else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing = 1.13
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(str(value))
            run.bold = not index
            run.font.size = Pt(9.5)
    gap = doc.add_paragraph()
    gap.paragraph_format.space_after = Pt(2)
    gap.paragraph_format.line_spacing = Pt(4)


def difference_text(stat, unit):
    m = stat["mean"]
    direction = "高" if m > 0 else "低" if m < 0 else "相同"
    return f"平均{direction}{number(abs(m))} {unit}，95%区间{interval(stat)}"


def derive_judgment(comparison):
    tons = comparison["fault"]["total_tons"]
    resilience = comparison["change"]["total_tons"]
    if tons["mean"] > 0 and tons["p_holm"] < .05:
        absolute = "本次故障条件下，SS-AMBC 的平均总运量优势得到配对统计支持。"
    elif tons["mean"] < 0 and tons["p_holm"] < .05:
        absolute = "本次故障条件下，对照方法的平均总运量优势得到配对统计支持。"
    else:
        absolute = "本次故障条件下，两种方法的平均总运量差异尚无明确统计支持。"
    if resilience["p_holm"] < .05:
        subject = "SS-AMBC" if resilience["mean"] > 0 else "对照方法"
        resistance = f"{subject} 的总运量变化更有利，配对差中差通过校正。"
    else:
        resistance = "两种方法的总运量损失差异尚无明确统计支持。"
    return absolute + resistance


def main():
    analysis = read("analysis.json")
    plan = read("design.json")
    methods, comparisons = analysis["methods"], analysis["comparisons"]
    doc = make_doc()
    add = doc.add_paragraph
    title = doc.add_heading
    doc.add_paragraph("矿车调度设施故障配对实验分析报告", style="Title")
    add("煤剥混合工况  100辆车  20个配对种子")
    fixed = comparisons["ss_ambc_vs_fixed_1min"]
    forward = comparisons["ss_ambc_vs_forward_r14"]
    title("主要结论", level=1)
    add(f"故障情景下，SS-AMBC 较固定1 min MCF 的班均总运量{difference_text(fixed['fault']['total_tons'], 't')}。"
        f"SS-AMBC 在相同种子的20个故障班次中均完成更多运量。无故障班次的平均差距为"
        f"{number(fixed['normal']['total_tons']['mean'])} t，故障造成的产量变化差经校正后仍有较大统计不确定性。")
    add(f"相对生产连续性前瞻 MCF（R14），SS-AMBC 的故障班均总运量{difference_text(forward['fault']['total_tons'], 't')}，"
        f"总等待{difference_text(forward['fault']['total_wait_truck_min'], '车·min')}，两项差异经 Holm 校正后均达到5%统计阈值。"
        "以各自无故障为参照，两种方法的运量损失差和恢复时间差均缺乏明确统计证据。")
    title("实验设计", level=1)
    add("采用论文煤剥混合冻结模型，设置100辆同型电动矿卡、10台电铲、5座换电站和每站5个电池周转名额，班次为1,260 min，按冻结设定记每趟100 t。三种策略使用20885001–20885020，分别比较受相同故障影响的运行和各自同种子的无故障运行。60个无故障班次由已验证归档提供，本次新增60个故障班次。")
    table(doc, "表1  故障试验表", ("事件", "设施", "开始（min）", "恢复（min）", "停运（min）"),
          [(EVENTS[e["name"]], e["resource"], number(e["start"], 0), number(e["end"], 0),
            number(e["end"] - e["start"], 0)) for e in plan["incidents"]], [5.3, 3., 2.6, 2.6, 2.6])
    add("三种策略共用故障处理。停运期间禁止新服务开始，在停运前已开工的服务可完成。事件发生后，调度器读取受影响资源和预计恢复时刻。道路实际时间±10%、时间预测±5%、能耗预测±10%，装载、卸载和换电时长保留±10%三角波动。换电到站和返场SOC门槛为19%，运输规划储备为21.5808%。")
    add("策略版本分别为论文煤剥混合冻结配置 L2、固定1 min MCF，以及带资源多样候选和有界任务交换的生产连续性前瞻 MCF R14。软件中的封路与半幅通行采用另一套道路执行模型，本轮证据范围为同一冻结模型下的两类设施停运。")

    doc.add_page_break()
    title("煤剥运量与故障损失", level=1)
    add("各策略的故障损失按同种子“无故障运量减有故障运量”计算。正值代表少运。班均总产差反映故障班次中哪个策略完成量较高，差中差反映两种策略相对于各自无故障水平的变化是否不同。")
    table(doc, "表2  无故障与故障班均运量及变化（t）",
          ("策略", "采煤量", "剥离量", "总运量"),
          [(LABELS[m], *(entry(z["normal"], z["fault"], k) for k in ("coal_tons", "spoil_tons", "total_tons")))
           for m, z in methods.items()], [3.4, 4.1, 4.1, 4.5])
    table(doc, "表3  班均运量损失与95%区间（t）", ("策略", "采煤损失", "剥离损失", "总运量损失"),
          [(LABELS[m], *(f"{number(-z['fault_minus_normal'][k]['mean'])}\n"
                         f"[{number(-z['fault_minus_normal'][k]['ci95'][1])}, {number(-z['fault_minus_normal'][k]['ci95'][0])}]"
                         for k in ("coal_tons", "spoil_tons", "total_tons"))) for m, z in methods.items()],
          [3.4, 4.1, 4.1, 4.5])
    table(doc, "表4  主要策略间总运量比较（t）", ("配对比较", "故障下总运量差", "故障变化差中差", "校正 p 值\n故障／差中差"),
          [(label, f"{number(c['fault']['total_tons']['mean'], sign=True)}\n{interval(c['fault']['total_tons'])}",
            f"{number(c['change']['total_tons']['mean'], sign=True)}\n{interval(c['change']['total_tons'])}",
            f"{pvalue(c['fault']['total_tons']['p_holm'])}／{pvalue(c['change']['total_tons']['p_holm'])}")
           for label, c in (("SS-AMBC 对固定1 min MCF", fixed), ("SS-AMBC 对前瞻 MCF", forward),
                            ("前瞻 MCF 对固定1 min MCF", comparisons["forward_r14_vs_fixed_1min"]))],
          [4.6, 4.25, 4.25, 3.0])
    add("表4的差值均为前一策略减后一策略。差中差为两种策略各自“故障减无故障”的差值，正值表示前一策略的产量变化更有利。区间以班次配对差为单位，用 t 分布构建。按故障水平和差中差分别对三组总运量、三组总等待的主要比较进行 Holm 校正。")
    fixed_loss = methods["fixed_1min"]["fault_minus_normal"]["total_tons"]
    add(f"固定1 min MCF 的故障组班均多完成 {number(fixed_loss['mean'])} t，95%配对区间{interval(fixed_loss)} t跨零。"
        "该变化可由配对班次中任务重排及累计波动解释，当前证据不足以归纳停运后的产量增益。")

    doc.add_page_break()
    title("等待时间与返场审计", level=1)
    add("全班总等待由日志中的装载排队、卸载排队、换电排队和调度滞留累加，每段按班次边界截断。故障引起的到站排队已经进入等待统计。论文冻结内核保留道路行程时间随机波动，道路拥堵排队模块在本组试验中关闭。")
    table(doc, "表5  班均等待与相对无故障变化（车·min）", ("策略", "无故障合计", "故障合计", "变化及95%区间", "故障下分项\n装载／卸载／换电／调度"),
          [(LABELS[m], number(z["normal"]["total_wait_truck_min"]), number(z["fault"]["total_wait_truck_min"]),
            f"{number(z['fault_minus_normal']['total_wait_truck_min']['mean'], sign=True)}\n"
            f"{interval(z['fault_minus_normal']['total_wait_truck_min'])}",
            " / ".join(number(z["fault"][k], 0) for k in ("queue_load", "queue_dump", "queue_swap", "dispatch_hold")))
           for m, z in methods.items()], [3.1, 2.4, 2.4, 3.3, 4.9])
    for name, data in (("固定1 min MCF", fixed), ("前瞻 MCF", forward)):
        wait = data["fault"]["total_wait_truck_min"]
        change = data["change"]["total_wait_truck_min"]
        add(f"SS-AMBC 相对{name}，故障下总等待{difference_text(wait, '车·min')}，"
            f"Holm 校正 p 值为 {pvalue(wait['p_holm'])}。故障前后等待变化的差中差为 "
            f"{number(change['mean'], sign=True)} 车·min，95%区间{interval(change)}，校正 p 值为 {pvalue(change['p_holm'])}。")
    add("按故障组已完成趟次折算，三种策略的组内总等待除以总趟次为" +
        "、".join(f"{LABELS[m]} {number(z['fault']['total_wait_truck_min'] * 100 / z['fault']['total_tons'], 2)}"
                 for m, z in methods.items()) + "车·min/趟。该口径用于辅助区分全班等待和每趟等待。")
    table(doc, "表6  返场与独立回放结果", ("策略", "无故障／故障\n全部返场", "无故障／故障\n审计通过",
          "故障最低\n到站SOC", "故障最低\n返场SOC", "故障班均末车\n返场时刻（min）"),
          [(LABELS[m], "／".join(f"{v}/20" for v in z["fully_returned"]), "／".join(f"{v}/20" for v in z["audits"]),
            number(z["min_fault_arrival_soc"], 2) + "%", number(z["min_fault_return_soc"], 2) + "%",
            number(z["fault"]["last_return_min"], 2)) for m, z in methods.items()], [3.4, 2.9, 2.9, 2.2, 2.2, 2.5])
    add("最低SOC列取20个故障班次中记录的最小值。审计核对资源独占、SOC、换电库存、固定停车点和班末时限，并另外检查停运窗口内是否出现新服务。发生审计失败或返场不足的班次照常保留在运量和等待统计中。")

    doc.add_page_break()
    title("维修后恢复用时", level=1)
    add("设施恢复用时为维修结束至下次实际开工的间隔，报告中位数。生产恢复为连续两个15 min窗口的运量分别达到同策略、同种子无故障同期运量的90%，且对照窗口产量为正。以第二个窗口结束计为恢复，最早为维修后30 min。受限均值将120 min内未恢复的班次按120 min计入。")
    for i, name in enumerate(EVENTS, 7):
        def recovery(row, mat):
            x = row["recovery"][mat]
            return f"{x['recovered']}/20\n{number(x['mean_restricted_min'])} min"
        table(doc, f"表{i}  {EVENTS[name]}后的恢复",
              ("策略", "正常同期\n服务启动次数", "设施重启\n中位间隔（min）", "采煤恢复\n次数／受限均值",
               "剥离恢复\n次数／受限均值", "总量恢复\n次数／受限均值"),
              [(LABELS[m], number(z[name]["normal_service_starts_during_mean"], 2),
                f"{number(z[name]['time_to_first_service_median'], 2)}\n({z[name]['time_to_first_service_n']}/20)",
                *(recovery(z[name], k) for k in ("coal", "spoil", "all"))) for m, z in methods.items()],
              [3.2, 2.5, 2.6, 2.6, 2.6, 2.6])
    add("三个策略在受料点维修后均于第一个可判定时刻达到总运量恢复标准。设施重启间隔的中位数可为零，表示有车辆在维修结束时已具备开工条件。")
    swap_recovery = analysis["recovery_comparison"]["swap_station_outage"]
    parts = [f"相对{LABELS[m]}为 {number(z['mean'], 2, sign=True)} min"
             f"（95%区间{interval(z)}，校正 p={pvalue(z['p_holm'])}）" for m, z in swap_recovery.items()]
    add("换电站维修后，SS-AMBC 的总运量恢复用时受限均值配对差" + "，".join(parts) + "。")

    doc.add_page_break()
    title("证据边界与论文表述", level=1)
    table(doc, "表9  班均局部产量损失（t）", ("事件与策略", "停运期间\n采煤／剥离", "停运至维修后120 min\n采煤／剥离"),
          [(f"{label} · {LABELS[m]}",
            " / ".join(number(z[event]["loss_during"][k]["mean"]) for k in ("coal", "spoil")),
            " / ".join(number(z[event]["loss_through_120_min_after"][k]["mean"]) for k in ("coal", "spoil")))
           for event, label in EVENTS.items() for m, z in methods.items()], [7., 4.6, 5.1])
    add("表9的负值表示故障班次在对应窗口中完成更多运量。受料点恢复观察结束于第300 min，早于换电站停运。换电站恢复观察结束于第494 min，期间可能仍有前一事件的后续影响。")
    matches = [z["early_trajectory_match"] for z in methods.values()]
    add("首次停运前的逐趟卸载事件与各自归档逐班核对。" +
        " ".join(f"{LABELS[m]}一致 {n}/20 班。" for m, n in zip(methods, matches)))
    add("本轮使用论文预先固定并已使用过的配对种子，保持冻结参数。结果支持对所设停运情景的配对比较。不同故障时长、并发故障、封路、维修结束时刻未知等条件仍需分别评价。各方法采用同一故障接口，方法间差异反映完整策略配置，单独组件的增量贡献还需对应消融。")
    title("可用于论文的文字", level=2)
    a, b, c = (methods[m] for m in ("ss_ambc", "fixed_1min", "forward_r14"))
    add("在煤剥混合工况下，选取原煤受料点和换电站停运作为扰动情景。三种方法共用设施停运逻辑与执行约束，以相同20个种子逐班配对。"
        f"故障下 SS-AMBC、固定1 min MCF 和生产连续性前瞻 MCF 的班均总运量分别为"
        f"{number(a['fault']['total_tons'])}、{number(b['fault']['total_tons'])}和{number(c['fault']['total_tons'])} t。"
        f"对应故障班次的完整返场数为{a['fully_returned'][1]}/20、{b['fully_returned'][1]}/20和{c['fully_returned'][1]}/20。"
        + derive_judgment(fixed) + "前瞻基准的对照结果见表4，煤剥分项损失、等待和恢复时间共同用于说明故障下的运营表现。")
    title("复核资料", level=2)
    add("design.json 保存固定种子、故障场景、常态联合波动参数和60条无故障归档索引。analysis.json 包含各班次的产量、等待、最低SOC、返场、恢复与配对统计。runs 及 replays 目录存放60次故障运行和压缩回放。")
    add("campaign.py 可复核故障发生后的公共信息与私有执行分离方式。analyze.py 可复核从回放生成的等待、恢复和统计口径。")
    doc.save(OUT)


if __name__ == "__main__":
    main()

"""Build the graduate-thesis paper DOCX from verified experiment outputs."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor


TASK_ROOT = Path(__file__).resolve().parents[1]
DOCS = TASK_ROOT / "docs"
FIGURES = DOCS / "thesis_figures"
OUTPUT = DOCS / "真实矿山路网下无人电动矿卡调度优化研究_研究生论文稿.docx"
FONT_REGULAR = Path(r"C:\Windows\Fonts\msyh.ttc")
FONT_BOLD = Path(r"C:\Windows\Fonts\simhei.ttf")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size=size)


def rounded_box(draw: ImageDraw.ImageDraw, xy, fill, outline, text, text_font, radius=16) -> None:
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=3)
    left, top, right, bottom = xy
    bbox = draw.multiline_textbbox((0, 0), text, font=text_font, spacing=8, align="center")
    x = (left + right - (bbox[2] - bbox[0])) / 2
    y = (top + bottom - (bbox[3] - bbox[1])) / 2
    draw.multiline_text((x, y), text, font=text_font, fill="#17202a", spacing=8, align="center")


def arrow(draw: ImageDraw.ImageDraw, start, end, color="#536471") -> None:
    draw.line([start, end], fill=color, width=5)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    length = 18
    for offset in (2.55, -2.55):
        point = (end[0] + length * math.cos(angle + offset), end[1] + length * math.sin(angle + offset))
        draw.line([end, point], fill=color, width=5)


def build_workflow(path: Path) -> None:
    img = Image.new("RGB", (1600, 900), "white")
    draw = ImageDraw.Draw(img)
    draw.text((800, 52), "真实数据驱动的无人电动矿卡调度研究流程", font=font(44, True), fill="#17202a", anchor="mm")
    boxes = [
        ((70, 150, 390, 300), "现场数据层\nGPS轨迹 + HD地图资源", "#e8f4f8"),
        ((460, 150, 780, 300), "矿区重建层\n路网、设施、速度与能耗表", "#edf7ed"),
        ((850, 150, 1170, 300), "仿真评价层\n离散事件、排队、SOC演化", "#fff4df"),
        ((1240, 150, 1550, 300), "策略优化层\n集中式拍卖 + 混合搜索", "#f4ebf7"),
        ((210, 480, 590, 650), "KPI审计\n轨迹裁剪、时间闭合、低SOC", "#fdecea"),
        ((700, 480, 1080, 650), "论文验证\n20场景稳健性 + 组件消融", "#eaf2f8"),
        ((1190, 480, 1510, 650), "独立留出验证\n二维因子筛选 + 20场景", "#e8f6f3"),
    ]
    for xy, text, fill in boxes:
        rounded_box(draw, xy, fill, "#7f8c8d", text, font(29, True))
    arrow(draw, (390, 225), (460, 225)); arrow(draw, (780, 225), (850, 225)); arrow(draw, (1170, 225), (1240, 225))
    arrow(draw, (1395, 300), (1350, 480)); arrow(draw, (1190, 565), (1080, 565)); arrow(draw, (700, 565), (590, 565))
    arrow(draw, (400, 480), (400, 330)); arrow(draw, (400, 330), (1010, 330)); arrow(draw, (1010, 330), (1010, 300))
    draw.text((800, 790), "以同场景配对比较和 Student-t 置信区间形成可复核的论文证据链", font=font(29), fill="#34495e", anchor="mm")
    img.save(path, quality=95)


def draw_bar_chart(path: Path, title: str, labels: list[str], values: list[float], cis: list[tuple[float, float]] | None = None) -> None:
    width, height = 1600, 900
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    draw.text((width / 2, 55), title, font=font(42, True), fill="#17202a", anchor="mm")
    left, right, top, bottom = 250, 1500, 130, 770
    all_values = list(values)
    if cis:
        all_values += [x for pair in cis for x in pair]
    low = min(0.0, min(all_values)); high = max(all_values)
    span = max(1.0, high - low); low -= span * 0.08; high += span * 0.08
    zero_x = left + (0 - low) / (high - low) * (right - left)
    draw.line((zero_x, top, zero_x, bottom), fill="#7f8c8d", width=3)
    row_h = (bottom - top) / len(labels)
    colors = ["#236b8e", "#3c8d5a", "#b26a2c", "#7a5195", "#2f4b7c", "#a05195"]
    for idx, (label, value) in enumerate(zip(labels, values)):
        y = top + row_h * (idx + 0.5)
        x = left + (value - low) / (high - low) * (right - left)
        draw.rectangle((min(zero_x, x), y - 24, max(zero_x, x), y + 24), fill=colors[idx % len(colors)])
        draw.text((left - 20, y), label, font=font(25), fill="#263238", anchor="rm")
        draw.text((x + (12 if value >= 0 else -12), y), f"{value:+,.1f}", font=font(24, True), fill="#17202a", anchor="lm" if value >= 0 else "rm")
        if cis:
            lo, hi = cis[idx]
            x1 = left + (lo - low) / (high - low) * (right - left)
            x2 = left + (hi - low) / (high - low) * (right - left)
            draw.line((x1, y, x2, y), fill="#111111", width=4)
            draw.line((x1, y - 10, x1, y + 10), fill="#111111", width=3)
            draw.line((x2, y - 10, x2, y + 10), fill="#111111", width=3)
    draw.text((875, 835), "柱形为均值，误差线为配对 Student-t 95%置信区间", font=font(23), fill="#536471", anchor="mm")
    img.save(path, quality=95)


def draw_heatmap(path: Path, refinement: dict[str, Any]) -> None:
    values = [0.0, 0.04, 0.08, 0.1568]; duplicates = [0.0, 0.4, 0.8, 1.4021]
    matrix = {}
    for name, cfg in refinement["screening_configs"].items():
        matrix[(float(cfg["shovel_balance_weight"]), float(cfg["duplicate_penalty_weight"]))] = refinement["screening_summaries"][name]["thesis_reward"]["mean"]
    scores = list(matrix.values()); lo, hi = min(scores), max(scores)
    img = Image.new("RGB", (1400, 920), "white"); draw = ImageDraw.Draw(img)
    draw.text((700, 55), "装载分配权重二维筛选：平均综合奖励", font=font(40, True), fill="#17202a", anchor="mm")
    x0, y0, cell_w, cell_h = 310, 170, 240, 145
    for col, dup in enumerate(duplicates):
        draw.text((x0 + col * cell_w + cell_w / 2, y0 - 45), f"{dup:g}", font=font(26, True), fill="#263238", anchor="mm")
    for row, shovel in enumerate(values):
        draw.text((x0 - 35, y0 + row * cell_h + cell_h / 2), f"{shovel:g}", font=font(26, True), fill="#263238", anchor="rm")
        for col, dup in enumerate(duplicates):
            score = matrix[(shovel, dup)]; ratio = (score - lo) / max(1.0, hi - lo)
            fill = (int(236 - 130 * ratio), int(244 - 45 * ratio), int(248 - 80 * ratio))
            xy = (x0 + col * cell_w, y0 + row * cell_h, x0 + (col + 1) * cell_w, y0 + (row + 1) * cell_h)
            draw.rectangle(xy, fill=fill, outline="#ffffff", width=4)
            draw.text(((xy[0] + xy[2]) / 2, (xy[1] + xy[3]) / 2), f"{score:,.0f}", font=font(27, True), fill="#17202a", anchor="mm")
    draw.text((790, 815), "duplicate_penalty_weight", font=font(28, True), fill="#263238", anchor="mm")
    draw.text((75, 460), "shovel_balance_weight", font=font(28, True), fill="#263238", anchor="mm")
    draw.text((700, 870), "最优组合：shovel balance=0.04，duplicate penalty=0", font=font(25), fill="#34495e", anchor="mm")
    img.save(path, quality=95)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr(); shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd"); tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_text(cell, text: Any, bold: bool = False, color: str | None = None) -> None:
    cell.text = str(text)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    for paragraph in cell.paragraphs:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in paragraph.runs:
            run.font.name = "Times New Roman"; run._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
            run.font.size = Pt(9); run.bold = bold
            if color:
                run.font.color.rgb = RGBColor.from_string(color)


def add_table(doc: Document, headers: list[str], rows: list[list[Any]], widths: list[float] | None = None) -> None:
    table = doc.add_table(rows=1, cols=len(headers)); table.alignment = WD_TABLE_ALIGNMENT.CENTER; table.style = "Table Grid"
    table.autofit = True
    for idx, header in enumerate(headers):
        set_cell_text(table.rows[0].cells[idx], header, bold=True, color="FFFFFF"); set_cell_shading(table.rows[0].cells[idx], "30566D")
    for row_idx, row in enumerate(rows):
        cells = table.add_row().cells
        for idx, value in enumerate(row):
            set_cell_text(cells[idx], value)
            if row_idx % 2:
                set_cell_shading(cells[idx], "EDF3F6")
    if widths:
        for row in table.rows:
            for idx, width in enumerate(widths):
                row.cells[idx].width = Cm(width)
    doc.add_paragraph()


def add_caption(doc: Document, text: str) -> None:
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(text); r.font.name = "Times New Roman"; r._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体"); r.font.size = Pt(10.5)


def add_figure(doc: Document, path: Path, caption: str, width_cm: float = 15.5) -> None:
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=Cm(width_cm)); add_caption(doc, caption)


def add_equation(doc: Document, text: str, number: int) -> None:
    table = doc.add_table(rows=1, cols=2); table.autofit = False
    table.columns[0].width = Cm(14.5); table.columns[1].width = Cm(1.5)
    set_cell_text(table.cell(0, 0), text); set_cell_text(table.cell(0, 1), f"({number})")
    for cell in table.rows[0].cells:
        tc_pr = cell._tc.get_or_add_tcPr(); borders = OxmlElement("w:tcBorders"); tc_pr.append(borders)


def set_run_font(run, size=12, bold=False, chinese="宋体") -> None:
    run.font.name = "Times New Roman"; run._element.rPr.rFonts.set(qn("w:eastAsia"), chinese)
    run.font.size = Pt(size); run.bold = bold


def add_body(doc: Document, text: str, bold_prefix: str | None = None) -> None:
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.first_line_indent = Pt(24); p.paragraph_format.line_spacing = 1.5; p.paragraph_format.space_after = Pt(4)
    if bold_prefix and text.startswith(bold_prefix):
        a = p.add_run(bold_prefix); set_run_font(a, bold=True, chinese="黑体")
        b = p.add_run(text[len(bold_prefix):]); set_run_font(b)
    else:
        r = p.add_run(text); set_run_font(r)


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet"); p.paragraph_format.line_spacing = 1.4
        r = p.add_run(item); set_run_font(r, 11)


def add_heading(doc: Document, text: str, level: int) -> None:
    doc.add_heading(text, level=level)


def add_field(paragraph, instruction: str) -> None:
    run = paragraph.add_run(); begin = OxmlElement("w:fldChar"); begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText"); instr.set(qn("xml:space"), "preserve"); instr.text = instruction
    separate = OxmlElement("w:fldChar"); separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar"); end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, end])


def configure_document(doc: Document) -> None:
    section = doc.sections[0]; section.page_height = Cm(29.7); section.page_width = Cm(21)
    section.different_first_page_header_footer = True
    section.top_margin = Cm(2.5); section.bottom_margin = Cm(2.5); section.left_margin = Cm(2.8); section.right_margin = Cm(2.5)
    normal = doc.styles["Normal"]; normal.font.name = "Times New Roman"; normal._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体"); normal.font.size = Pt(12)
    for level, size in ((1, 16), (2, 14), (3, 12)):
        style = doc.styles[f"Heading {level}"]; style.font.name = "Times New Roman"; style._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
        style.font.size = Pt(size); style.font.bold = True; style.font.color.rgb = RGBColor(23, 32, 42)
        style.paragraph_format.space_before = Pt(12); style.paragraph_format.space_after = Pt(6)
    header = section.header.paragraphs[0]; header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = header.add_run("真实矿山路网下无人电动矿卡调度优化研究"); set_run_font(r, 9)
    footer = section.footer.paragraphs[0]; footer.alignment = WD_ALIGN_PARAGRAPH.CENTER; add_field(footer, "PAGE")


def add_toc_entry(doc: Document, title: str, page: int, level: int = 1) -> None:
    p = doc.add_paragraph(); p.paragraph_format.left_indent = Cm(0.6 * (level - 1)); p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(15.0), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    r = p.add_run(f"{title}\t{page}"); set_run_font(r, 12 if level == 1 else 10.5, level == 1, "黑体" if level == 1 else "宋体")


def build_document() -> Path:
    FIGURES.mkdir(parents=True, exist_ok=True)
    robust = load_json(TASK_ROOT / "outputs" / "robustness_analysis.json")
    ablation = load_json(TASK_ROOT / "outputs" / "layer11_policy_ablation.json")
    refinement = load_json(TASK_ROOT / "outputs" / "loading_assignment_weight_refinement.json")
    full_match = load_json(TASK_ROOT / "outputs" / "full_match_summary.json")
    resources = load_json(TASK_ROOT / "outputs" / "resource_summary.json")
    config = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")

    workflow = FIGURES / "fig1_workflow.png"; build_workflow(workflow)
    delta = robust["paired_deltas_vs_rolling"]
    robust_fig = FIGURES / "fig2_robustness_delta.png"
    names = ["Layer 9", "Layer 10", "Layer 11平衡", "Layer 11产量"]
    keys = ["layer9", "layer10", "layer11_balanced", "layer11_production"]
    draw_bar_chart(robust_fig, "各优化策略相对 Rolling 的配对运量差（t）", names,
                   [delta[k]["total_tons"]["mean"] for k in keys],
                   [(delta[k]["total_tons"]["ci95_low"], delta[k]["total_tons"]["ci95_high"]) for k in keys])
    abl_fig = FIGURES / "fig3_ablation.png"
    abl_keys = ["no_payload_reward", "no_loading_balance", "no_station_balance", "no_arrival_soc_guard", "no_queue_cost", "sequential_clearing"]
    abl_names = ["去载重奖励", "去装载均衡组合", "去站点均衡", "去到站SOC保护", "去等待成本", "逐车清算"]
    draw_bar_chart(abl_fig, "组件移除后相对完整策略的配对运量变化（t）", abl_names,
                   [ablation["paired_deltas_vs_full"][k]["total_tons"]["mean"] for k in abl_keys],
                   [(ablation["paired_deltas_vs_full"][k]["total_tons"]["ci95_low"], ablation["paired_deltas_vs_full"][k]["total_tons"]["ci95_high"]) for k in abl_keys])
    heatmap = FIGURES / "fig4_refinement_heatmap.png"; draw_heatmap(heatmap, refinement)
    holdout_fig = FIGURES / "fig5_holdout_delta.png"
    hd = refinement["paired_deltas"]["refined_vs_original"]
    draw_bar_chart(holdout_fig, "精炼策略相对原 Layer 11 的关键KPI变化", ["运量/t", "总排队/min", "换电排队/min"],
                   [hd["total_tons"]["mean"], hd["truck_queue_min"]["mean"], hd["swap_queue_min"]["mean"]],
                   [(hd["total_tons"]["ci95_low"], hd["total_tons"]["ci95_high"]),
                    (hd["truck_queue_min"]["ci95_low"], hd["truck_queue_min"]["ci95_high"]),
                    (hd["swap_queue_min"]["ci95_low"], hd["swap_queue_min"]["ci95_high"])])

    doc = Document(); configure_document(doc)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before = Pt(65)
    r = p.add_run("硕士学位论文阶段性研究稿"); set_run_font(r, 18, True, "黑体")
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_before = Pt(55)
    r = p.add_run("真实矿山路网下无人电动矿卡调度优化研究"); set_run_font(r, 26, True, "黑体")
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("——基于离散事件仿真、集中式拍卖与稳健参数搜索"); set_run_font(r, 17, True, "黑体")
    for _ in range(5): doc.add_paragraph()
    for label, value in [("作者", "________"), ("学号", "________"), ("学院", "________"), ("专业", "________"), ("指导教师", "________"), ("完成日期", "2026年7月")]:
        p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(f"{label}：{value}"); set_run_font(r, 14, False, "黑体")
    doc.add_page_break()

    add_heading(doc, "摘  要", 1)
    add_body(doc, "露天矿无人电动矿卡调度同时受到真实路网通行时间、异构车辆载重、挖机服务能力、换电站排队以及电量安全约束影响，是典型的大规模动态组合优化问题。针对规则调度难以协调产量、排队与电量风险，且纯粹依赖理想化路网难以形成可信论文证据的问题，本文构建了真实矿山数据驱动的离散事件仿真与调度优化框架。研究首先从高精地图资源中解析车道、设施和区域约束，将车道聚合为5,710个约30 m道路段；随后处理3,276个历史任务和5,530,051个GPS点，其中移动点3,157,013个、成功匹配2,953,360个，移动点匹配率达到93.55%。结合任务起终点、SOC变化和海拔差，推断空载回程、重载运输、停车场出入和换电通行四类业务状态，并生成覆盖道路方向、车型和载重状态的45,680行速度—能耗查询表。")
    add_body(doc, "在优化层，本文以Basic Rule和Rolling Optimization为基准，构建车辆—任务候选投标与最小费用流集中清算模型，并进一步使用代理模型辅助的交叉熵搜索、信赖域精炼和大邻域扰动优化策略参数。研究过程中发现旧批处理实现会将未来才空闲的车辆提前调度，导致时间线重叠和利用率超过100%。本文据此修正批次决策时刻，并从轨迹片段逐段裁剪计算班内KPI，形成时间闭合审计机制。修正后共完成120次稳健性仿真、84次组件消融以及188次权重筛选与独立留出验证，全部满足时间线重叠为0、时间闭合误差为0。")
    add_body(doc, "20个配对扰动场景结果表明，Layer 11平衡策略相对Rolling平均增产6,603 t，配对Student-t 95%置信区间为[4,219，8,987] t；总排队平均减少5,964 min，换电排队减少11,400 min，且所有场景低SOC事件均为0。消融实验显示，载重奖励、等待成本和批量集中清算具有稳定贡献。进一步将挖机均衡与重复任务惩罚拆分为4×4二维因子设计，并在20个全新留出场景验证，得到shovel_balance_weight=0.04、duplicate_penalty_weight=0的精炼方案。相对原Layer 11，该方案平均增产415 t，95%置信区间为[68.8，761.2] t，综合奖励提高636.2，同时换电排队减少3,841 min。结果说明，在真实路网和参数不确定性下，仿真驱动的集中式调度能够稳定提升运输产出并控制电量风险。")
    add_body(doc, "关键词：无人电动矿卡；露天矿调度；离散事件仿真；集中式拍卖；最小费用流；稳健性分析；换电调度")

    add_heading(doc, "Abstract", 1)
    add_body(doc, "This study investigates dispatch optimization for autonomous battery-electric haul trucks on a reconstructed open-pit mine road network. A data-driven discrete-event simulation is established from HD-map resources and GPS task trajectories. The reconstructed network contains 5,710 road segments, while 2,953,360 out of 3,157,013 moving GPS points are map-matched, yielding a 93.55% matching rate. A centralized vehicle-task auction is formulated and cleared by minimum-cost flow. Surrogate-assisted cross-entropy search, trust-region refinement, and large-neighborhood perturbation are then used to tune the dispatch policy.")
    add_body(doc, "A timing defect in the original batching logic is identified and corrected: trucks that become available later in a dispatch window must not be dispatched at the beginning of that window. All time-based KPIs are consequently recomputed from shift-clipped trajectory intervals. Across 20 paired uncertainty scenarios, the balanced Layer 11 policy improves production by 6,603 t over Rolling Optimization, with a paired Student-t 95% confidence interval of [4,219, 8,987] t, while reducing total queue time by 5,964 min and maintaining zero low-SOC events. A 4-by-4 factorial refinement followed by 20 independent holdout scenarios selects a shovel-balance weight of 0.04 and a duplicate-task penalty of zero. The refined policy improves production by another 415 t over the original Layer 11 policy, with a 95% confidence interval of [68.8, 761.2] t. These results demonstrate statistically robust gains without claiming field deployment performance or global optimality.")
    add_body(doc, "Keywords: autonomous electric haul truck; open-pit mine dispatch; discrete-event simulation; centralized auction; minimum-cost flow; robustness analysis; battery swapping")
    doc.add_page_break()

    add_heading(doc, "目  录", 1)
    for title, page in [
        ("1 绪论", 5), ("2 矿区数据重建与仿真基础", 6), ("3 调度问题建模", 8),
        ("4 仿真与优化方法", 8), ("5 实验设计", 9), ("6 结果与分析", 10),
        ("7 有效性威胁与研究边界", 15), ("8 结论与展望", 16),
        ("参考文献", 16), ("附录", 17),
    ]:
        add_toc_entry(doc, title, page)
    doc.add_page_break()

    add_heading(doc, "1 绪论", 1)
    add_heading(doc, "1.1 研究背景与意义", 2)
    add_body(doc, "露天矿运输系统通常承担采剥作业中最高比例的运营成本。无人化与电动化使矿卡能够减少人员暴露和局部排放，但也把传统的车辆—挖机匹配问题扩展为同时包含SOC演化、换电资源和电池库存的动态调度问题。车辆路径、载重、坡度和排队相互影响：追求挖机连续作业可能增加车队排队，过早换电会损失运输机会，过晚换电又可能形成低SOC风险。因此，以真实道路和真实轨迹校准仿真，并在统一评价环境中研究调度策略，具有工程与学术双重价值。")
    add_body(doc, "现有研究可概括为规则调度、数学规划、元启发式、仿真优化和强化学习等路线[1-8]。规则策略易解释但难以利用系统全局信息；精确模型能给出严格结构，却难以直接覆盖100辆车、21小时和动态队列；强化学习依赖高可信训练环境及大量交互。本文采用离散事件仿真与集中式拍卖相结合的折中路线，以最小费用流求解批次内车辆—任务匹配，再用代理模型和大邻域思想搜索可解释的策略参数。")
    add_heading(doc, "1.2 研究问题", 2)
    add_bullets(doc, [
        "如何从现场GPS和高精地图资源构建可用于调度仿真的真实路网与速度—能耗查询层；",
        "如何在100车规模下协调运输任务、挖机服务和换电站选择，并将低SOC作为硬安全约束；",
        "如何修正仿真KPI时间口径，使产量、排队、利用率和SOC风险能够闭合且可审计；",
        "如何通过配对扰动场景、组件消融和独立留出集证明策略改进并非单场景偶然结果。",
    ])
    add_heading(doc, "1.3 主要贡献", 2)
    add_body(doc, "本文贡献包括：第一，形成从资源解析、道路切段、GPS地图匹配到速度—能耗表的真实数据建模流程；第二，建立包含异构车型、装载排队、换电服务和电量演化的21小时离散事件仿真；第三，提出集中式车辆—任务投标和最小费用流清算策略，并结合代理模型、交叉熵与大邻域扰动进行参数搜索；第四，发现并修复批次提前调度造成的KPI污染，建立轨迹级时间闭合审计；第五，使用20场景配对稳健性、12场景消融以及独立留出验证形成研究生论文所需的证据链。")
    add_figure(doc, workflow, "图1-1 真实数据驱动的调度优化研究流程")

    add_heading(doc, "2 矿区数据重建与仿真基础", 1)
    add_heading(doc, "2.1 数据来源与规模", 2)
    add_body(doc, "静态数据来自矿区资源文件，包括HD车道、临时车道、装卸设施、换电设施、停车场和区域约束；动态数据来自10个车辆GPS任务文件。为避免逐点全量存储造成内存压力，处理流程采用流式JSON解析和网格空间索引。")
    counts = resources["counts"]; counters = full_match["counters"]
    add_table(doc, ["数据对象", "数量", "用途"], [
        ["HD车道/临时车道", counts["lanes"], "真实道路拓扑与几何"], ["设施", counts["facilities"], "装料、卸载、换电与停车资源"],
        ["区域约束", counts["regions"], "限速、坡度、矿界等规则"], ["GPS任务", counters["tasks"], "任务类型、速度、SOC与路线校准"],
        ["GPS点", f"{counters['points']:,}", "运行轨迹"], ["移动点", f"{counters['moving_points']:,}", "地图匹配样本"],
        ["匹配移动点", f"{counters['matched_points']:,}", "路段速度统计"], ["完整查询表", "45,680行", "路段×方向×车型×载重状态"],
    ])
    add_heading(doc, "2.2 路网重建与地图匹配", 2)
    add_body(doc, "车道中心线按累计长度切分为约30 m道路段，保留方向、限速、坡度和临时道路属性。地图匹配使用网格空间索引，在候选半径内计算GPS点到道路段的最近距离，低于25 m时判定成功。全量处理得到5,710个道路段，移动点匹配率为93.55%，说明路网对历史运行轨迹具有较好覆盖。未匹配点主要可能来自临时道路变化、定位漂移、地图更新滞后或道路段端点连接误差。")
    add_heading(doc, "2.3 任务类型与载重状态推断", 2)
    add_table(doc, ["task_type_id", "推断业务含义", "主要证据"], [
        [101, "空载返回装料区", "dump_site→loading_area；SOC/km较低；平均下降126.9 m"],
        [102, "重载运往卸载端", "loading_area→dump_site；SOC/km较高；平均上升140.7 m"],
        [103, "停车场出入/回收", "任务终点高度集中于parking_lot"],
        [104, "换电相关通行", "任务终点高度集中于battery_swap_position"],
    ])
    add_body(doc, "任务类型推断用于构建第一版载重状态。由于缺少现场业务字典与独立载重字段，本文将该映射视为数据驱动假设，并在局限性中明确其外部有效性边界。")
    add_heading(doc, "2.4 速度与能耗查询", 2)
    add_equation(doc, "(v, τ, e, ΔSOC) = F(segment, direction, truck_type, payload_state)", 1)
    add_body(doc, "查询层优先使用GPS校准记录；样本不足时依次回退到同类道路统计、车型替代和保守经验公式。每行记录保留source与confidence，避免把回退值误写为实测值。本文的SOC消耗仍主要由任务类型级SOC/km分摊到道路段，因此结果适合策略相对比较，而不能替代车端功率级能耗模型。")

    add_heading(doc, "3 调度问题建模", 1)
    add_heading(doc, "3.1 系统集合与状态", 2)
    add_table(doc, ["符号", "定义"], [["I", "矿卡集合，|I|=100"], ["E", "挖机集合，|E|=10"], ["B", "换电站集合，|B|=5"], ["R", "真实道路段集合"], ["K", "煤/渣土运输任务类型"], ["S_i(t)", "车辆位置、SOC、车型、状态与可用时刻"]])
    add_heading(doc, "3.2 决策变量与目标函数", 2)
    add_body(doc, "在每次批量清算中，候选决策包括车辆是否执行运输、选择哪台挖机、选择哪个换电站以及同一资源的候选任务槽。车辆i选择任务j的二元变量记为x_ij。")
    add_equation(doc, "min Σ_i Σ_j c_ij x_ij", 2)
    add_equation(doc, "c_ij = T_ij + w_L Q^L_ij + w_S Q^S_ij + w_B B_ij + w_D D_ij - w_P P_i - w_SOC SOC_i + M·risk_ij", 3)
    add_body(doc, "式中T为预计周期时间，Q^L和Q^S分别为装载与换电等待，B为挖机负载不均衡，D为重复任务槽惩罚，P为车型载重奖励，risk为到站SOC不足惩罚。论文综合评价使用硬安全奖励：")
    add_equation(doc, "J = total_tons - 10^6·low_soc_events - 0.03·truck_queue - 0.06·swap_queue", 4)
    add_heading(doc, "3.3 主要约束", 2)
    add_bullets(doc, ["每辆车每个清算批次最多选择一个任务；每个运输任务槽最多分配一辆车。", "车辆执行运输后必须满足剩余SOC安全阈值，并能够到达候选换电站。", "一台挖机同一时刻只服务一辆车，其余车辆按到达时刻排队。", "每个换电站包含单服务工位和有限满电电池可用时刻，车辆需等待服务台与满电电池同时可用。", "卸载端依据现场补充信息视为可多车并行卸载，不设置有限服务台。", "只有在21小时班次内完成卸载的任务计入有效运输量。"])

    add_heading(doc, "4 仿真与优化方法", 1)
    add_heading(doc, "4.1 离散事件仿真", 2)
    add_body(doc, "仿真以车辆完成运输或换电为事件。运输事件包含空载行驶、装载排队、装载、重载行驶和卸载；换电事件包含进站行驶、排队和9 min服务。事件推进保证车辆状态、挖机可用时刻、换电服务台和电池就绪时刻按时间递推。相同场景与随机种子用于策略配对比较，以降低环境波动对差值估计的方差。")
    add_heading(doc, "4.2 基准与集中式清算", 2)
    add_body(doc, "Basic Rule按固定挖机辖区和SOC阈值决策；Rolling Optimization利用实时预测队列选择挖机和换电站。集中式策略在短批窗口内收集即将可用车辆，为每辆车生成Top-K运输和换电候选，构造source→vehicle→task-slot→sink最小费用流网络，使用OR-Tools求得一对一分配；不可用时回退至Hungarian或纯Python清算器。")
    add_heading(doc, "4.3 代理模型与混合搜索", 2)
    add_body(doc, "Layer 10将批窗口、候选集大小、排队权重、SOC阈值和安全惩罚等视为连续或离散参数向量。以已评估仿真样本训练岭回归代理模型，交叉熵方法围绕精英样本更新采样分布，再由真实仿真验证高潜力候选[4-6]。Layer 11进一步加入信赖域采样和成组大邻域扰动，使参数搜索集中于安全可行区域。该方法属于仿真优化与策略参数学习，不等同于端到端深度强化学习。")
    add_heading(doc, "4.4 KPI时间口径修正", 2)
    add_body(doc, "旧实现把未来批窗口内才完成上一任务的车辆按窗口起点执行新任务，造成车辆时间线重叠。修正后，批次决策时刻取批内所有车辆实际可用时刻的最大值。所有状态时间由轨迹片段与[0,1260] min班次区间求交后累加；每辆车的覆盖区间再进行合并，以显式计算overlap、idle和accounting error。")
    add_equation(doc, "fleet_capacity = productive + queue + idle - overlap", 5)
    add_table(doc, ["实验数据集", "运行数", "最大重叠/min", "最大闭合误差/min", "最大车辆生产利用率", "最大挖机利用率"], [
        ["稳健性", 120, 0, 0, "70.95%", "99.73%"], ["消融", 84, 0, 0, "69.02%", "99.73%"], ["参数精炼", 188, 0, 0, "70.75%", "99.73%"],
    ])

    add_heading(doc, "5 实验设计", 1)
    add_heading(doc, "5.1 基准场景与扰动因素", 2)
    add_table(doc, ["项目", "设定"], [["车辆", "100辆；dn145约60%，载重100 t；dn105约40%，载重60 t"], ["班次", "21小时（1,260 min）"], ["挖机", "10台，其中煤4台、渣土6台"], ["换电站", "5座；单工位；每站5块电池；换电服务9 min"], ["道路", "5,710个真实道路段"], ["扰动", "行驶时间、能耗、装卸时间、换电时间、初始SOC"], ["统计", "同场景配对差值；Student-t 95%置信区间"]])
    add_heading(doc, "5.2 稳健性与独立留出设计", 2)
    add_body(doc, "稳健性实验使用20个分层抽样场景，各策略在相同扰动向量和种子上运行。消融使用12个配对场景。参数精炼先在8个筛选场景评价4×4权重组合，再以不同随机种子生成20个全新场景进行留出验证。若精炼方案相对原方案的综合奖励配对95%区间下界大于0，且零低SOC率与时间线有效率均为100%，才接受新配置。")
    add_equation(doc, "CI_95 = mean(Δ) ± t_(0.975,n-1) · s_Δ / √n", 6)
    add_heading(doc, "5.3 评价指标", 2)
    add_table(doc, ["指标", "定义与作用"], [["total_tons", "班次内完成卸载的煤与渣土总吨位"], ["completed_trips", "班次内完成运输任务数"], ["truck_queue_min", "装载、卸载和换电排队总分钟"], ["p95_swap_wait", "单次换电等待的95分位数"], ["minimum_soc", "所有SOC观测的最小值"], ["zero_low_soc_rate", "低于15% SOC事件为0的场景比例"], ["timeline_valid_rate", "重叠和闭合误差均为0的场景比例"]])

    add_heading(doc, "6 结果与分析", 1)
    add_heading(doc, "6.1 多场景稳健性", 2)
    summary = robust["summaries"]
    labels = robust["labels"]
    add_table(doc, ["策略", "平均运量/t", "平均趟次", "总排队/min", "换电排队/min", "最低SOC", "零低SOC率"], [[labels[k], f"{summary[k]['total_tons']['mean']:,.0f}", f"{summary[k]['completed_trips']['mean']:,.2f}", f"{summary[k]['truck_queue_min']['mean']:,.1f}", f"{summary[k]['swap_queue_min']['mean']:,.1f}", f"{summary[k]['minimum_soc_pct']['mean']:.2f}", f"{summary[k]['zero_low_soc_rate']*100:.0f}%"] for k in labels])
    add_figure(doc, robust_fig, "图6-1 各优化策略相对Rolling的配对运量差")
    add_body(doc, "Layer 11平衡策略相对Rolling平均增产6,603 t，95%置信区间[4,219，8,987] t不跨0；总排队减少5,964 min，置信区间同样不跨0。Layer 9、Layer 10和两种Layer 11配置在全部20个场景中均无低SOC事件。Layer 11平衡与产量配置差异很小，说明搜索已经进入局部平台；论文贡献不应表述为单场景40 t微增，而应表述为跨场景稳定增益和排队结构改善。")
    add_heading(doc, "6.2 组件消融", 2)
    ad = ablation["paired_deltas_vs_full"]
    add_table(doc, ["移除组件", "运量变化/t", "95% CI/t", "总排队变化/min", "结论"], [[ablation["labels"][k], f"{ad[k]['total_tons']['mean']:+,.1f}", f"[{ad[k]['total_tons']['ci95_low']:+,.1f}, {ad[k]['total_tons']['ci95_high']:+,.1f}]", f"{ad[k]['truck_queue_min']['mean']:+,.1f}", conclusion] for k, conclusion in [
        ("no_payload_reward", "载重奖励稳定有效"), ("no_loading_balance", "原装载均衡组合存在负贡献"), ("no_station_balance", "常规扰动下不显著"), ("no_arrival_soc_guard", "需高能耗压力测试"), ("no_queue_cost", "等待成本为核心机制"), ("sequential_clearing", "批量集中清算稳定有效")]])
    add_figure(doc, abl_fig, "图6-2 组件消融的配对运量变化")
    add_body(doc, "去除等待成本使平均运量下降31,003 t，表明显式考虑装载和换电拥堵是集中式策略的主要收益来源。逐车清算平均损失1,857 t并增加3,875 min排队，证明批量优化确有全局协调作用。去除载重奖励损失1,138 t，说明吨位目标需要识别异构车型。装载均衡与重复任务惩罚被共同移除后反而增产，推动后续将两者拆分。")
    add_heading(doc, "6.3 装载分配权重精炼", 2)
    add_figure(doc, heatmap, "图6-3 shovel balance与duplicate penalty二维筛选热力图")
    add_body(doc, "二维筛选最优点为shovel_balance_weight=0.04、duplicate_penalty_weight=0。前四名均使用零重复惩罚，说明原1.4021权重系统性过强；但完全取消挖机均衡并非最优，较小的0.04仍能在负载集中与全局效率之间形成折中。")
    hs = refinement["holdout_summaries"]
    add_table(doc, ["策略", "平均运量/t", "平均趟次", "总排队/min", "换电排队/min", "P95换电等待/min", "综合奖励"], [[refinement["holdout_labels"][k], f"{hs[k]['total_tons']['mean']:,.0f}", f"{hs[k]['completed_trips']['mean']:.2f}", f"{hs[k]['truck_queue_min']['mean']:,.1f}", f"{hs[k]['swap_queue_min']['mean']:,.1f}", f"{hs[k]['p95_swap_wait_min']['mean']:.2f}", f"{hs[k]['thesis_reward']['mean']:,.1f}"] for k in ["rolling", "original", "refined"]])
    add_figure(doc, holdout_fig, "图6-4 精炼策略相对原Layer 11的关键KPI变化")
    add_body(doc, "独立留出集中，精炼方案相对原Layer 11平均增产415 t，95%置信区间[68.8，761.2] t；综合奖励提高636.2，区间[287.0，985.4]。完成趟次平均减少6.25，而吨位增加，说明策略将更多有效任务配置给100 t车型。换电排队减少3,841 min，但装载排队增加4,151 min，总排队净增加309 min，体现拥堵从换电端向装载端转移。由于综合奖励显著改善且低SOC保持为0，候选通过预先设定的留出接受规则。")
    add_heading(doc, "6.4 结果讨论", 2)
    add_body(doc, "第一，产量提升并非由增加任务数单独驱动，异构车辆的载重结构同样关键。第二，优化策略显著降低换电拥堵，但装载设施逐渐成为主要瓶颈，后续提高收益需要联动挖机服务和生产计划，而非继续单独增大换电权重。第三，到站SOC保护在常规扰动下消融不显著，不意味着可以删除；其价值应在能耗放大、站点故障和道路绕行压力场景中检验。第四，本文全部结论属于仿真内相对效果，不能直接解释为现场可实现吨位。")

    add_heading(doc, "7 有效性威胁与研究边界", 1)
    add_heading(doc, "7.1 内部有效性", 2)
    add_body(doc, "本文通过同场景配对、独立留出、时间线闭合和固定接受规则降低内部偏差。但代理模型和参数搜索仍可能偏向当前仿真器，且多个指标共同参与奖励，权重反映研究偏好而非现场经济价值。")
    add_heading(doc, "7.2 外部有效性", 2)
    add_body(doc, "任务类型由数据特征推断，仍需现场业务字典确认；完整能耗表包含回退值；换电站电池数、并行充电能力和卸载并行假设需要现场核验；尚未建模道路会车、拥堵传播、挖机移动和设备故障。因此本文适合作为研究生论文中的方法与仿真实证部分，不应声称已经完成生产部署。")
    add_heading(doc, "7.3 构念与统计有效性", 2)
    add_body(doc, "低SOC以15%阈值事件定义，同时补充最低SOC和P5 SOC，避免单一计数掩盖风险。置信区间使用配对Student-t方法，但20个场景仍不足以刻画极端尾部风险。未来应增加多日历史回放、站点故障和高能耗压力测试，并考虑非参数配对检验与多重比较校正。")

    add_heading(doc, "8 结论与展望", 1)
    add_heading(doc, "8.1 主要结论", 2)
    add_bullets(doc, [
        "真实GPS与高精地图能够支持路网级调度仿真，移动点匹配率达到93.55%。",
        "修正批次提前调度后，全部正式实验实现时间线重叠和闭合误差为0，KPI具备审计基础。",
        "Layer 11相对Rolling在20个扰动场景中平均增产6,603 t并显著减少排队，安全率为100%。",
        "等待成本、批量集中清算和载重奖励是稳定有效组件；原重复任务惩罚过强。",
        "精炼配置保留0.04挖机均衡、删除重复惩罚，在独立留出集中显著提高综合奖励。",
    ])
    add_heading(doc, "8.2 后续研究", 2)
    add_body(doc, "下一阶段应优先完成现场业务字典与换电参数确认，使用多日GPS/SOC/载重数据重新校准能耗；增加道路容量、会车、设备故障和挖机移动；构建小规模CP-SAT或MILP上界用于报告最优差距；在高能耗与站点不可用场景验证SOC保护；最后开展历史回放与现场影子运行，使论文结论从仿真内有效性逐步扩展到生产决策支持。")

    add_heading(doc, "参考文献", 1)
    references = [
        "[1] Banks J, Carson J S, Nelson B L, Nicol D M. Discrete-Event System Simulation. 5th ed. Pearson, 2010.",
        "[2] Fu M C. Optimization for simulation: Theory vs. practice. INFORMS Journal on Computing, 2002, 14(3): 192-215.",
        "[3] Law A M. Simulation Modeling and Analysis. 5th ed. McGraw-Hill, 2015.",
        "[4] Rubinstein R Y. The cross-entropy method for combinatorial and continuous optimization. Methodology and Computing in Applied Probability, 1999, 1: 127-190.",
        "[5] Forrester A I J, Keane A J. Recent advances in surrogate-based optimization. Progress in Aerospace Sciences, 2009, 45(1-3): 50-79.",
        "[6] Pisinger D, Ropke S. A general heuristic for vehicle routing problems. Computers & Operations Research, 2007, 34(8): 2403-2435.",
        "[7] Rawlings J B, Mayne D Q, Diehl M. Model Predictive Control: Theory, Computation, and Design. 2nd ed. Nob Hill, 2017.",
        "[8] Dijkstra E W. A note on two problems in connexion with graphs. Numerische Mathematik, 1959, 1: 269-271.",
        "[9] OpenMines: A Light and Comprehensive Mining Simulation Environment for Truck Dispatching. arXiv:2404.00622, 2024.",
        "[10] Mining-Gym: A Configurable RL Benchmarking Environment for Truck Dispatch Scheduling. arXiv:2503.19195, 2025.",
        "[11] Scheduling of EV Battery Swapping, I: Centralized Solution. arXiv:1611.07943, 2016.",
        "[12] Scheduling of EV Battery Swapping, II: Distributed Solutions. arXiv:1611.10296, 2016.",
    ]
    for ref in references: add_body(doc, ref)

    add_heading(doc, "附录A 最终推荐配置", 1)
    add_table(doc, ["参数", "取值"], [[key, value] for key, value in config.items()])
    add_heading(doc, "附录B 复现实验命令", 1)
    commands = [
        "python real_mine_reconstruction/scripts/26_run_robustness_analysis.py --scenarios 20 --truck-count 100 --workers 4",
        "python real_mine_reconstruction/scripts/27_run_policy_ablation_study.py --scenarios 12 --truck-count 100 --workers 4",
        "python real_mine_reconstruction/scripts/29_refine_loading_assignment_weights.py --screening-scenarios 8 --holdout-scenarios 20 --truck-count 100 --workers 4",
        "python real_mine_reconstruction/scripts/30_build_thesis_docx.py",
    ]
    for command in commands:
        p = doc.add_paragraph(); p.style = doc.styles["Normal"]; p.paragraph_format.left_indent = Cm(0.5)
        r = p.add_run(command); r.font.name = "Consolas"; r.font.size = Pt(9)
    add_heading(doc, "附录C 结果文件", 1)
    add_bullets(doc, ["outputs/robustness_analysis.json：20场景、6策略、120次运行。", "outputs/layer11_policy_ablation.json：12场景、7变体、84次运行。", "outputs/loading_assignment_weight_refinement.json：128次筛选与60次独立留出运行。", "docs/kpi_accounting_and_thesis_validation.md：KPI修正与论文结论边界。"])

    props = doc.core_properties; props.title = "真实矿山路网下无人电动矿卡调度优化研究"; props.subject = "研究生论文阶段性研究稿"; props.author = "待填写"; props.keywords = "无人电动矿卡, 调度优化, 离散事件仿真, 稳健性"
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    path = build_document(); print(path); print(path.stat().st_size)

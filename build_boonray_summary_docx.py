from pathlib import Path
from datetime import date

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "Boonray无人电动矿卡调度优化项目研究工作详细总结.docx"
FIG_DIR = ROOT / "real_mine_reconstruction" / "docs" / "thesis_figures"

NAVY = "18324A"
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
TEAL = "2A6F6B"
GOLD = "B58A35"
INK = "222A33"
MUTED = "5C6773"
LIGHT_BLUE = "EAF2F8"
LIGHT_TEAL = "EAF5F3"
LIGHT_GOLD = "FBF4E6"
LIGHT_GRAY = "F2F4F7"
BORDER = "CAD3DC"
WHITE = "FFFFFF"


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=100, start=120, bottom=100, end=120):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin_name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin_name}"))
        if node is None:
            node = OxmlElement(f"w:{margin_name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_borders(table, color=BORDER, size=6):
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = qn(f"w:{edge}")
        node = borders.find(tag)
        if node is None:
            node = OxmlElement(f"w:{edge}")
            borders.append(node)
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), str(size))
        node.set(qn("w:space"), "0")
        node.set(qn("w:color"), color)


def set_table_geometry(table, widths_dxa, indent_dxa=120):
    total = sum(widths_dxa)
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total))
    tbl_w.set(qn("w:type"), "dxa")

    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(indent_dxa))
    tbl_ind.set(qn("w:type"), "dxa")

    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")

    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_dxa:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)

    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths_dxa[idx]))
            tc_w.set(qn("w:type"), "dxa")
            cell.width = Inches(widths_dxa[idx] / 1440)
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_run_font(run, size=None, bold=None, italic=None, color=None, western="Calibri", east_asia="Microsoft YaHei"):
    run.font.name = western
    run._element.get_or_add_rPr()
    run._element.rPr.rFonts.set(qn("w:ascii"), western)
    run._element.rPr.rFonts.set(qn("w:hAnsi"), western)
    run._element.rPr.rFonts.set(qn("w:eastAsia"), east_asia)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)


def set_style_font(style, western="Calibri", east_asia="Microsoft YaHei", size=11, color=INK, bold=None):
    style.font.name = western
    style._element.get_or_add_rPr()
    style._element.rPr.rFonts.set(qn("w:ascii"), western)
    style._element.rPr.rFonts.set(qn("w:hAnsi"), western)
    style._element.rPr.rFonts.set(qn("w:eastAsia"), east_asia)
    style.font.size = Pt(size)
    style.font.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        style.font.bold = bold


def add_page_field(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    set_run_font(run, size=9, color=MUTED)
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = " PAGE "
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.append(fld_char1)
    run._r.append(instr_text)
    run._r.append(fld_char2)
    run2 = paragraph.add_run(" 页")
    set_run_font(run2, size=9, color=MUTED)


def keep_with_next(paragraph):
    paragraph.paragraph_format.keep_with_next = True


def add_body(doc, text, bold_lead=None):
    p = doc.add_paragraph(style="Normal")
    if bold_lead and text.startswith(bold_lead):
        r1 = p.add_run(bold_lead)
        set_run_font(r1, bold=True, color=INK)
        r2 = p.add_run(text[len(bold_lead):])
        set_run_font(r2, color=INK)
    else:
        r = p.add_run(text)
        set_run_font(r, color=INK)
    return p


def add_bullet(doc, text, level=0):
    style = "List Bullet" if level == 0 else "List Bullet 2"
    p = doc.add_paragraph(style=style)
    r = p.add_run(text)
    set_run_font(r, color=INK)
    return p


def add_number(doc, text):
    p = doc.add_paragraph(style="List Number")
    r = p.add_run(text)
    set_run_font(r, color=INK)
    return p


def add_callout(doc, label, text, fill=LIGHT_BLUE, accent=BLUE):
    table = doc.add_table(rows=1, cols=1)
    set_table_geometry(table, [9360], indent_dxa=120)
    set_table_borders(table, color=accent, size=7)
    cell = table.cell(0, 0)
    set_cell_shading(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.15
    r1 = p.add_run(f"{label}  ")
    set_run_font(r1, bold=True, color=accent)
    r2 = p.add_run(text)
    set_run_font(r2, color=INK)
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(2)
    return table


def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.add_run(text)
    keep_with_next(p)
    return p


def add_table(doc, headers, rows, widths_dxa, aligns=None, header_fill=NAVY, font_size=9.0):
    table = doc.add_table(rows=1, cols=len(headers))
    set_table_geometry(table, widths_dxa, indent_dxa=120)
    set_table_borders(table)
    repeat_table_header(table.rows[0])
    hdr = table.rows[0].cells
    for idx, value in enumerate(headers):
        set_cell_shading(hdr[idx], header_fill)
        p = hdr[idx].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.05
        r = p.add_run(str(value))
        set_run_font(r, size=font_size, bold=True, color=WHITE)
    for row_idx, values in enumerate(rows):
        cells = table.add_row().cells
        for idx, value in enumerate(values):
            if row_idx % 2 == 1:
                set_cell_shading(cells[idx], "F8FAFC")
            p = cells[idx].paragraphs[0]
            align = aligns[idx] if aligns else WD_ALIGN_PARAGRAPH.LEFT
            p.alignment = align
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.08
            r = p.add_run(str(value))
            set_run_font(r, size=font_size, color=INK)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2)
    return table


def add_caption(doc, text):
    p = doc.add_paragraph(style="Caption")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(text)
    set_run_font(r, size=9.5, italic=True, color=MUTED)
    keep_with_next(p)
    return p


def add_figure(doc, filename, caption, width=6.25):
    path = FIG_DIR / filename
    if not path.exists():
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run()
    run.add_picture(str(path), width=Inches(width))
    p.paragraph_format.keep_with_next = True
    add_caption(doc, caption)


def add_equation(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run(text)
    set_run_font(r, size=10.5, italic=True, color=DARK_BLUE, western="Cambria")
    return p


def configure_document(doc):
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1.0)
    section.bottom_margin = Inches(1.0)
    section.left_margin = Inches(1.0)
    section.right_margin = Inches(1.0)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)
    section.different_first_page_header_footer = True

    styles = doc.styles
    normal = styles["Normal"]
    set_style_font(normal, size=10.8, color=INK)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(8)
    normal.paragraph_format.line_spacing = 1.28
    normal.paragraph_format.widow_control = True

    h1 = styles["Heading 1"]
    set_style_font(h1, size=16, color=BLUE, bold=True)
    h1.paragraph_format.space_before = Pt(18)
    h1.paragraph_format.space_after = Pt(10)
    h1.paragraph_format.keep_with_next = True
    h1.paragraph_format.page_break_before = False

    h2 = styles["Heading 2"]
    set_style_font(h2, size=13, color=BLUE, bold=True)
    h2.paragraph_format.space_before = Pt(12)
    h2.paragraph_format.space_after = Pt(6)
    h2.paragraph_format.keep_with_next = True

    h3 = styles["Heading 3"]
    set_style_font(h3, size=11.5, color=DARK_BLUE, bold=True)
    h3.paragraph_format.space_before = Pt(8)
    h3.paragraph_format.space_after = Pt(4)
    h3.paragraph_format.keep_with_next = True

    caption = styles["Caption"]
    set_style_font(caption, size=9.5, color=MUTED)
    caption.paragraph_format.space_before = Pt(2)
    caption.paragraph_format.space_after = Pt(8)

    for style_name in ("List Bullet", "List Bullet 2", "List Number"):
        style = styles[style_name]
        set_style_font(style, size=10.5, color=INK)
        style.paragraph_format.space_before = Pt(0)
        style.paragraph_format.space_after = Pt(4)
        style.paragraph_format.line_spacing = 1.2

    header = section.header
    hp = header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    hr = hp.add_run("BOONRAY  |  无人电动矿卡调度优化研究")
    set_run_font(hr, size=8.5, bold=True, color=MUTED)

    footer = section.footer
    add_page_field(footer.paragraphs[0])


def cover_page(doc):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(78)
    r = p.add_run("研究工作总结")
    set_run_font(r, size=10.5, bold=True, color=GOLD)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(14)
    r = p.add_run("Boonray 无人电动矿卡\n调度优化项目")
    set_run_font(r, size=28, bold=True, color=NAVY)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(30)
    r = p.add_run("研究思路、研究内容、创新点、成果与意义的系统总结")
    set_run_font(r, size=14, color=DARK_BLUE)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(84)
    r = p.add_run("真实矿山路网  ·  电动矿卡能耗  ·  离散事件仿真\n集中式联合调度  ·  自适应微批  ·  可信实验验证")
    set_run_font(r, size=11, color=MUTED)

    table = doc.add_table(rows=3, cols=2)
    set_table_geometry(table, [2100, 7260], indent_dxa=120)
    set_table_borders(table, color="D6DEE6", size=5)
    rows = [
        ("研究对象", "100辆无人电动矿卡、10台挖机、5个换电站及真实矿区道路网络"),
        ("总结范围", "从简化GIS原型到真实矿山重建、Layer0—Layer12策略演进与论文验证"),
        ("版本说明", "基于当前工作区材料；最终定量口径采用KPI修正后的配对实验与独立留出结果"),
    ]
    for ridx, (label, value) in enumerate(rows):
        c0, c1 = table.rows[ridx].cells
        set_cell_shading(c0, LIGHT_BLUE)
        p0 = c0.paragraphs[0]
        r0 = p0.add_run(label)
        set_run_font(r0, size=9.5, bold=True, color=DARK_BLUE)
        p1 = c1.paragraphs[0]
        r1 = p1.add_run(value)
        set_run_font(r1, size=9.5, color=INK)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(34)
    r = p.add_run("2026年7月")
    set_run_font(r, size=10.5, color=MUTED)
    doc.add_page_break()


def executive_summary(doc):
    add_heading(doc, "摘要与核心结论", 1)
    add_callout(
        doc,
        "项目定位",
        "Boonray项目围绕露天矿无人电动矿卡的“真实路网—能耗—排队—换电—班末回场”耦合调度问题，"
        "构建了可追溯的数据模型、可审计的离散事件仿真平台和由规则基线逐步演进到集中式最小费用流、"
        "混合搜索与机会成本自适应微批的优化体系。",
        fill=LIGHT_BLUE,
        accent=BLUE,
    )
    add_body(
        doc,
        "项目最初从一个可运行的GIS仿真原型出发，逐步引入真实矿山HD地图资源和近2 GB车辆GPS任务轨迹，"
        "完成车道与设施解析、30 m道路切段、全量GPS地图匹配、任务类型推断、速度—能耗混合标定、"
        "100车21小时离散事件仿真、调度策略迭代和网页可视化。随后针对论文可信度进一步重构调度契约与KPI审计，"
        "修正了旧版集中式批处理的提前调度与时间重叠问题，并通过共同随机数配对、Student-t置信区间、"
        "组件消融和独立留出场景形成可复核证据链。"
    )
    add_body(
        doc,
        "在修正口径后的20场景稳健性实验中，Layer11固定微批策略相对Rolling Optimization平均增运6,603 t，"
        "95%置信区间为[4,219, 8,987] t；平均总排队减少5,964.48 min，平均换电排队减少11,399.64 min，"
        "且所有场景低SOC事件均为0。装载分配权重拆分后，精炼配置在20个全新留出场景中相对原Layer11平均增运415 t，"
        "同时减少换电排队3,841.3 min，成为当前Layer11推荐配置。"
    )
    add_body(
        doc,
        "Layer12进一步把固定2.1 min微批窗口升级为机会成本驱动的自适应清算。20个未参与筛选的留出种子表明，"
        "Layer12相对Layer11平均增运187 t，95%置信区间[3.62, 370.38] t；微批等待减少1,453.66 truck-min，"
        "平均实际窗口由1.690 min降至0.753 min，并保持低SOC、不可达、未回场、时间重叠和时间闭合误差全部为0。"
        "但设施排队增加1,933.44 min，说明其优势属于“硬约束—产量—排队”字典序下的清算效率改进，"
        "不能表述为所有KPI的Pareto改进。"
    )
    add_callout(
        doc,
        "最重要的研究价值",
        "本项目的核心不只是获得一个更高产量数字，而是把真实数据可信度、能量安全、资源未来占用、"
        "异步集中决策和实验时间审计整合到同一研究框架中，使算法性能、工程可行性与论文证据能够相互对应。",
        fill=LIGHT_TEAL,
        accent=TEAL,
    )

    add_heading(doc, "内容导航", 2)
    nav = [
        "1. 研究背景、问题定义与研究目标",
        "2. 总体研究思路与技术路线",
        "3. 简化GIS仿真原型与工程起点",
        "4. 真实矿山数据重建与可信度可追溯建模",
        "5. 速度—能耗模型、仿真内核与KPI审计",
        "6. 调度策略从Layer0到Layer12的演进",
        "7. 主要实验设计、最终结果与结论边界",
        "8. 核心创新点",
        "9. 理论、工程与应用意义",
        "10. 已形成成果、局限与后续研究建议",
    ]
    for item in nav:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.18)
        p.paragraph_format.space_after = Pt(3)
        r = p.add_run(item)
        set_run_font(r, size=10.2, color=DARK_BLUE)
    doc.add_page_break()


def section_background_and_objectives(doc):
    add_heading(doc, "1 研究背景、问题定义与研究目标", 1)
    add_heading(doc, "1.1 研究背景", 2)
    add_body(
        doc,
        "露天矿运输系统具有车辆规模大、作业周期长、路况与坡度变化明显、装卸与补能资源有限等特征。"
        "当矿卡进一步采用无人驾驶和电动化方案后，调度问题不再只是“把哪辆车派给哪台挖机”，还必须同时处理"
        "车辆SOC、换电站电池与工位、任务链可达性、道路方向与载重差异、异步事件到达以及班末回场等约束。"
        "局部最优的单车决策可能把拥堵从挖机转移到换电站，也可能在提高短期产量的同时放大低SOC风险。"
    )
    add_body(
        doc,
        "因此，本研究把对象定义为一个真实路网驱动的100辆无人电动矿卡系统：包含10台挖机、5个换电站、"
        "停车场、装料与卸载设施以及连接各设施的矿区道路网络。默认班次长度为21小时。系统要求在保证能量安全、"
        "任务可达和班末回场的前提下最大化有效运输量，并在产量相近时降低装载排队、换电排队和调度等待。"
    )

    add_heading(doc, "1.2 核心科学与工程问题", 2)
    problems = [
        "如何把HD地图、GPS轨迹、SOC、载重状态和设施信息转化为可被仿真与优化统一调用的路段级模型？",
        "如何在真实道路时间、能耗和有限服务资源下，建立车辆状态连续、队列可复现、时间口径闭合的仿真平台？",
        "如何从逐车贪心决策升级为多车联合分配，同时避免集中式批处理造成无条件等待或提前调度？",
        "如何把SOC安全从目标函数罚项提升为完整任务链的硬可行性约束，并处理班末停止派新任务与回场？",
        "如何用配对随机实验、置信区间、消融和独立留出验证来区分真实改进、偶然波动与无效复杂度？",
    ]
    for item in problems:
        add_number(doc, item)

    add_heading(doc, "1.3 研究目标与评价优先级", 2)
    add_body(doc, "项目采用具有明确优先级的多目标框架，而不是把所有指标简单压缩成一个缺乏解释性的总分：")
    priorities = [
        ("第一优先级：硬约束可行", "低SOC、不可达、资源冲突、班末未回场、时间重叠和时间闭合误差必须为0。"),
        ("第二优先级：运输产出", "最大化21小时内完成的煤矿与渣土有效运输量和完成趟次。"),
        ("第三优先级：系统等待", "在产量相近时，降低总排队、换电排队、装载排队和微批等待。"),
        ("第四优先级：运行均衡与实时性", "改善设施利用均衡、SOC分布、调度耗时和策略可部署性。"),
    ]
    for label, text in priorities:
        add_body(doc, f"{label}。{text}", bold_lead=f"{label}。")

    add_table(
        doc,
        ["系统对象", "当前研究设定", "调度关注点"],
        [
            ("矿卡", "100辆；dn145 60辆、dn105 40辆；异构载重", "任务选择、SOC安全、换电与回场"),
            ("挖机", "10台；单服务位；装载时间具有随机波动", "车辆—挖机匹配、排队与负载均衡"),
            ("换电站", "5站；电池库存、工位与并行充电能力", "站点选择、等待、到站SOC与未来占用"),
            ("卸载端", "按现场补充信息建模为可多车并行卸载", "当前不是容量瓶颈，dump queue为0"),
            ("道路网络", "5,710个约30 m有向路段", "方向、坡度、速度、载重与能耗差异"),
            ("班次", "1,260 min；班末停止派新任务并安全回场", "任务完成可行性与收车约束"),
        ],
        [1450, 3950, 3960],
        aligns=[WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT],
        font_size=8.8,
    )


def section_overall_route(doc):
    add_heading(doc, "2 总体研究思路与技术路线", 1)
    add_body(
        doc,
        "项目采取“先构建可运行闭环，再逐层提升真实性、优化能力与证据强度”的渐进式路线。"
        "各阶段不是彼此割裂的脚本堆叠，而是围绕统一的速度/能耗查询接口、事件驱动状态机、调度契约和KPI审计逐步演进。"
    )
    add_figure(doc, "fig1_workflow.png", "图1 真实数据驱动的无人电动矿卡调度研究流程", width=6.25)

    add_heading(doc, "2.1 六层研究闭环", 2)
    layers = [
        ("现场数据层", "解析HD地图资源和GPS任务轨迹，识别车道、设施、区域、任务类型、速度与SOC变化。"),
        ("矿区重建层", "把车道中心线切分为约30 m路段，建立有向图与设施锚点，形成真实可达路径网络。"),
        ("仿真评价层", "通过离散事件推进车辆、挖机、换电站、电池与队列状态，输出轨迹和KPI。"),
        ("策略优化层", "从Basic和Rolling基线逐步升级至Auction、ALNS、集中式最小费用流和混合搜索。"),
        ("论文验证层", "采用共同随机数、配对差值、置信区间、鲁棒性场景、组件消融与独立留出。"),
        ("KPI审计层", "对轨迹裁剪、区间合并、时间闭合、资源利用率、低SOC和回场可行性进行验收。"),
    ]
    add_table(
        doc,
        ["层次", "主要工作与作用"],
        layers,
        [1850, 7510],
        font_size=9.2,
        header_fill=TEAL,
    )

    add_heading(doc, "2.2 研究方法上的关键原则", 2)
    principles = [
        "接口稳定：保持query_speed_energy(truck_type, payload, segment, direction)等核心接口稳定，使数据模型可替换而仿真与前端不必重写。",
        "由基线到复杂策略：先固定Basic与Rolling，再判断MPC、Auction、ALNS、OR-Tools、CEM和自适应微批是否带来可验证增益。",
        "硬约束先于奖励：SOC可达、班末回场和资源一致性由动作掩码与验证器控制，不能仅依赖大额罚分。",
        "同场景配对：各策略共享同一随机种子与扰动场景，使差异尽可能归因于策略本身。",
        "开发记录与论文结论分离：保留早期Layer结果用于追踪，但最终结论以时间口径修正后的实验为准。",
        "性能与可信度同时报告：除产量、排队和SOC外，报告实际行驶里程中的GPS校准、推断和公式回退占比。",
    ]
    for item in principles:
        add_bullet(doc, item)


def section_prototype(doc):
    add_heading(doc, "3 简化GIS仿真原型与工程起点", 1)
    add_body(
        doc,
        "项目第一阶段建立了一个可运行的合成矿山原型，用于快速验证对象建模、调度规则、换电流程、轨迹输出和网页展示。"
        "该原型采用约30 m地块与道路切段，生成100辆车、10台挖机、5个换电站的21小时场景，"
        "实现Basic Rule与增强规则的对比，并支持从网页端修改SOC阈值、队列阈值、换电流程和仿真时长。"
    )
    add_heading(doc, "3.1 原型完成的核心模块", 2)
    modules = [
        ("src/mine_model.py", "生成GIS网格、道路段、设施和车辆场景。"),
        ("src/energy_model.py", "提供速度、时间、能耗与SOC变化的统一查询接口。"),
        ("src/dispatch_policies.py", "实现Basic Rule和增强调度策略。"),
        ("src/simulator.py", "推进车辆状态、排队、换电和班末收车。"),
        ("src/run_pipeline.py", "生成场景并批量运行基准与优化仿真。"),
        ("web/index.html + app.js", "展示道路、设施、车辆轨迹、状态统计和参数面板。"),
    ]
    add_table(doc, ["模块", "主要作用"], modules, [3100, 6260], font_size=9.2)

    add_heading(doc, "3.2 原型阶段的研究价值", 2)
    for item in [
        "验证了车辆状态机、挖机排队、换电站服务和班末收车能够在同一仿真器内闭环运行。",
        "提前固化了真实数据接入所需的速度/能耗接口，使后续真实矿山重建可以渐进替换底层数据。",
        "通过100车同时运行暴露局部排队、换电拥堵与策略失衡问题，为真实场景优化确定了研究重点。",
        "形成可视化反馈，使车辆“消失”、状态总数不闭合或队列异常等工程问题更容易被发现。",
    ]:
        add_bullet(doc, item)
    add_callout(
        doc,
        "阶段判断",
        "合成原型的作用是打通研究链路，而不是作为最终论文证据。后续研究已把主要结论迁移到真实路网与可审计仿真平台。",
        fill=LIGHT_GOLD,
        accent=GOLD,
    )


def section_data_model(doc):
    add_heading(doc, "4 真实矿山数据重建与可信度可追溯建模", 1)
    add_heading(doc, "4.1 数据来源与数据画像", 2)
    add_body(
        doc,
        "真实矿山重建使用两类互补数据。第一类是约32 MB、包含1,972个资源对象的HD地图资源文件，"
        "提供车道中心线、拓扑、限速、坡区、停车场、换电站、装卸位置和各类作业区多边形；"
        "第二类是10辆车近2 GB的GPS任务数据，包含任务时间、经纬度、海拔、速度、坡度、SOC和里程表等字段。"
    )
    add_table(
        doc,
        ["数据对象", "规模/结果", "研究用途"],
        [
            ("HD地图资源", "1,972个对象；1,284条车道；395个设施；124个区域", "路网、设施、区域约束与道路属性"),
            ("GPS任务轨迹", "3,276个任务；5,530,051个轨迹点", "速度校准、SOC/里程变化与任务类型推断"),
            ("移动点匹配", "3,157,013个移动点；2,953,360个成功匹配", "全量匹配率93.55%"),
            ("道路模型", "5,710个约30 m路段", "最短时间路径与路段级速度/能耗查询"),
            ("完整组合表", "45,680行", "覆盖路段×方向×车型×载重状态"),
        ],
        [2200, 3200, 3960],
        font_size=8.8,
        header_fill=TEAL,
    )

    add_heading(doc, "4.2 路网、设施与区域重建", 2)
    add_body(
        doc,
        "车道解析优先使用HD车道与HD临时车道，提取uid、中心线、宽度、方向、限速、临时道路标识以及前后继关系。"
        "中心线按约30 m切段，形成segment_id、端点坐标、距离、双向坡度、限速与道路属性。"
        "换电站、换电位、停车场、装料位、装料工作区、卸料位、排土场和排土工作区被映射到路网节点；"
        "限速区、上下坡区、碾压区、会车区和矿界等区域通过几何关系映射到路段。"
    )
    add_body(
        doc,
        "在路径层面，车辆不再沿展示线条任意移动，而是在真实有向图上进行最短时间路径搜索。"
        "这使装载、卸载、换电与回场动作共享同一套空间可达性和行驶代价，为后续SOC全链检查和资源预留提供基础。"
    )

    add_heading(doc, "4.3 GPS地图匹配与任务类型推断", 2)
    add_body(
        doc,
        "全量GPS处理采用网格空间索引，过滤低于0.5 m/s的停车点，并在25 m最大匹配距离内寻找最近道路段。"
        "全量处理在约523 s内完成，对移动点的匹配率为93.55%。在缺少现场任务字典的情况下，"
        "项目进一步把任务起终点、区域停留、SOC/里程/海拔变化及任务序列联合起来，对task_type_id进行数据驱动推断。"
    )
    add_table(
        doc,
        ["任务类型", "数据驱动解释", "关键证据"],
        [
            ("101", "空车从卸载端返回装料区", "1,351次；SOC约0.541%/km；整体下坡"),
            ("102", "重载从装料区运往卸载端", "1,436次；SOC约3.675%/km；整体上坡"),
            ("103", "停车场出入或回收", "164次；162次终点落在停车场"),
            ("104", "换电相关通行", "325次；323次终点落在换电位"),
        ],
        [1450, 3900, 4010],
        font_size=8.9,
    )
    add_callout(
        doc,
        "解释边界",
        "101—104的含义来自数据证据而非现场业务字典。正式应用仍需用现场字典确认，文档与代码已保留这一不确定性。",
        fill=LIGHT_GOLD,
        accent=GOLD,
    )

    add_heading(doc, "4.4 速度—能耗混合标定与来源追溯", 2)
    add_body(
        doc,
        "最终查询结构统一为“路段×方向×车型×载重状态→速度、通行时间、SOC消耗、数据来源与置信度”。"
        "真实GPS能够直接覆盖的组合优先采用GPS统计；缺失组合依次通过反向方向推断、载重状态修正、车型缩放和经验公式补全。"
        "少量高程跳变导致的异常坡度仅在补全估计中裁剪到[-12%, 12%]，原始几何仍被保留。"
    )
    add_table(
        doc,
        ["来源层级", "记录数", "置信度与说明"],
        [
            ("GPS直接校准", "6,046", "高；来自匹配轨迹的速度和任务级SOC/km"),
            ("反向方向推断", "4,918", "中；根据反方向同车型同载重记录修正"),
            ("载重状态推断", "2,840", "中低；依据空载/重载差异修正"),
            ("公式回退", "31,876", "低；依据距离、坡度、载重与车型经验公式"),
        ],
        [2300, 1550, 5510],
        aligns=[WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT],
        font_size=9.0,
        header_fill=TEAL,
    )
    add_body(
        doc,
        "组合表的100%可查询并不等于所有路线都被GPS充分校准。因此，重构后的实验会按实际行驶距离统计每种来源占比。"
        "例如Layer12正式验证中，GPS直接校准里程占16.800%，方向/载重推断占27.643%，公式回退占55.557%。"
        "该审计机制把“模型是否有值”和“结果由多强的数据证据支持”明确区分开。"
    )


def section_simulation_architecture(doc):
    add_heading(doc, "5 速度—能耗模型、仿真内核与KPI审计", 1)
    add_heading(doc, "5.1 离散事件仿真对象与状态", 2)
    add_body(
        doc,
        "真实矿山仿真采用基于heapq事件池的离散事件推进。车辆事件包括派车、空载行驶、装载排队、装载、"
        "重载行驶、卸载、换电排队、换电、回场和等待；挖机维护当前服务与预留队列；换电站维护工位、"
        "电池库存、充电能力和未来占用。卸载点依据现场补充信息设置为可多车并行，因此当前主要瓶颈位于装载和换电环节。"
    )
    add_heading(doc, "5.2 重构后的研究平台边界", 2)
    add_table(
        doc,
        ["模块", "职责"],
        [
            ("ExperimentRunner", "统一场景、策略、随机种子、配置哈希、结果版本、配对统计和验收。"),
            ("SmallScaleSimulator", "推进事件、车辆与资源状态、SOC、预留和轨迹，并执行KPI审计。"),
            ("dispatch_contract.py", "定义不可变快照、请求、动作、动作掩码、验证器及RL预留契约。"),
            ("CentralizedMinCostFlowDispatcher", "对微批车辆执行在线最小费用流联合分配。"),
            ("EnergyModel / RealRouteNetwork", "提供真实路径、路段时间、能耗和来源占比统计。"),
            ("cp_sat_benchmark.py", "为5—15 min小窗口提供精确基准，不改变在线调度接口。"),
        ],
        [3000, 6360],
        font_size=8.9,
    )

    add_heading(doc, "5.3 SOC全链可行性与资源预留", 2)
    add_body(
        doc,
        "运输动作不是只检查“当前点到挖机”的电量，而是检查完整任务链：当前点到挖机、满载到卸载点、"
        "卸载后到可达换电站或停车场。若任一环节无法维持安全储备，该动作在进入优化器前就被掩码排除。"
        "班末阶段还要验证剩余时间内是否能够完成任务并回场；若不可行，只允许换电、回场或等待。"
    )
    add_equation(doc, "SOC_now − E(current→shovel→dump→safe_station/parking) ≥ SOC_reserve")
    add_body(
        doc,
        "集中式分配完成后，系统会原子验证动作，并把挖机服务、换电工位、电池库存和任务占用登记为未来预留。"
        "后续调度在不可变全局快照中看到这些占用，避免多辆车基于同一“空闲资源”重复做出冲突决策。"
    )

    add_heading(doc, "5.4 KPI时间口径修正与审计", 2)
    add_body(
        doc,
        "旧版集中式拍卖曾把未来窗口内才完成上一任务的车辆提前加入当前批次并统一从批次起点执行，"
        "造成任务轨迹重叠、平均挖机利用率超过100%等异常。项目随后完成关键修正：批次清算时刻取批内车辆实际可用时刻的最大值；"
        "所有生产、排队和服务轨迹裁剪到21小时班次；按车辆合并时间区间并报告重叠、未计入时间和闭合误差；"
        "挖机利用率、换电次数与等待均由班内实际轨迹重新计算。"
    )
    add_table(
        doc,
        ["验收数据集", "运行数", "最大时间线重叠", "最大闭合误差", "非法运行数"],
        [
            ("稳健性实验", "120", "0 min", "0 min", "0"),
            ("组件消融", "84", "0 min", "0 min", "0"),
        ],
        [2500, 1200, 1950, 1950, 1760],
        aligns=[WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER],
        font_size=8.9,
        header_fill=TEAL,
    )
    add_callout(
        doc,
        "口径声明",
        "早期Layer9/10/11单场景绝对数值保留为开发过程记录，不再作为论文最终定量结论；"
        "最终结论以KPI修正后的多场景配对、独立留出和对应JSON为准。",
        fill=LIGHT_GOLD,
        accent=GOLD,
    )


def section_strategy_evolution(doc):
    add_heading(doc, "6 调度策略从Layer0到Layer12的演进", 1)
    add_body(
        doc,
        "策略演进遵循“基线—局部预测—价格协调—邻域搜索—集中式联合分配—参数学习—混合精炼—自适应清算”的路线。"
        "每一层都服务于一个明确问题，而不是单纯增加算法名词。"
    )
    rows = [
        ("Layer0", "Basic / Rolling基线", "真实路网逐车决策", "固定可解释基线；Rolling显著优于Basic"),
        ("Layer1", "短时域MPC", "当前趟+下一趟可行性", "50车有潜力，但安全与权重敏感"),
        ("Layer2", "Auction动态价格", "队列和资源负载价格", "调参后20/50车提升产量"),
        ("Layer3", "ALNS参数邻域", "destroy/repair式参数扰动", "验证Auction可进一步精炼"),
        ("Layer4", "任务链ALNS", "显式考虑未来任务链结构", "从单步选择转向序列层思考"),
        ("Layer5", "滚动窗口任务链ALNS", "随仿真时间滚动更新", "增强动态适应性"),
        ("Layer6", "集中式拍卖", "多车批量联合任务分配", "开始突破逐车贪心局限"),
        ("Layer7", "目标函数调优", "产量、排队、换电和SOC权重", "形成可复现参数搜索"),
        ("Layer8", "安全约束目标", "低SOC与到站SOC保护", "把安全性提升为主要筛选条件"),
        ("Layer9", "100车安全搜索", "针对规模外推失效重新搜索", "100车下消除低SOC"),
        ("Layer10", "代理模型+CEM", "Ridge surrogate与精英采样", "在昂贵仿真预算下学习目标参数"),
        ("Layer11", "混合精炼+最小费用流", "信赖域、CEM、大邻域与微批联合分配", "形成论文主线策略"),
        ("Layer12", "机会成本自适应微批", "在线决定是否继续等待下一车辆", "新增清算时机决策层"),
    ]
    add_table(
        doc,
        ["阶段", "核心方法", "解决的问题", "阶段作用"],
        rows,
        [1000, 2200, 2800, 3360],
        font_size=7.9,
        header_fill=NAVY,
    )

    add_heading(doc, "6.1 Layer0—Layer3：基线、预测、价格与邻域搜索", 2)
    add_body(
        doc,
        "Layer0固定Basic Rule与Rolling Greedy。Basic采用固定挖机与home station，并以SOC阈值触发换电；"
        "Rolling在每辆车空闲时综合评估真实路网时间、SOC、装载队列、卸载队列和换电等待。"
        "20车与50车早期实验表明，Rolling能够显著提高产量并消除低SOC，是后续所有复杂策略必须超越的强基线。"
    )
    add_body(
        doc,
        "Layer1引入短时域MPC，评价当前趟之外的下一趟可行性与SOC缓冲。结果显示，简单增加预测窗口并不必然优于Rolling，"
        "权重过保守会牺牲即时高收益任务。Layer2将任务选择改造成动态价格机制，把挖机负载、装卸队列、换电等待和站点均衡"
        "显式写入代价；调参后，Auction在20车和50车场景出现产量优势。Layer3进一步用ALNS式邻域搜索扰动这些参数，"
        "验证价格机制具有可调优空间，但也明确指出真正的任务链ALNS应直接作用于未来任务序列。"
    )

    add_heading(doc, "6.2 Layer4—Layer8：任务链、滚动窗口与安全约束", 2)
    add_body(
        doc,
        "Layer4和Layer5把优化视角从单次派车扩展到车辆未来任务链，并通过滚动窗口反复更新；"
        "Layer6引入集中式拍卖，使同一批次车辆在共享系统状态下进行联合分配；Layer7系统调优目标函数，"
        "Layer8则进一步把低SOC风险、到站SOC与换电安全纳入优先目标。"
    )
    add_body(
        doc,
        "这一阶段的关键认识是：随着车队规模扩大，局部贪心造成的拥堵转移和资源争用更明显，"
        "而50车上得到的参数不能直接外推到100车。调度器需要同时看到多个车辆请求、资源未来占用和完整能量链。"
    )

    add_heading(doc, "6.3 Layer9—Layer11：100车专门搜索与混合优化", 2)
    add_body(
        doc,
        "Layer9针对100车重新进行安全约束搜索，重点惩罚换电到站SOC风险；Layer10把调度目标函数参数视为可学习策略，"
        "使用Ridge代理模型辅助Cross-Entropy Method，将有限仿真预算投向高潜力参数区域，并增加载重奖励特征；"
        "Layer11进一步组合代理模型信赖域、精英分布更新和大邻域成组扰动。"
    )
    add_body(
        doc,
        "软件重构后，Layer11的在线主体被明确为CentralizedMinCostFlowDispatcher：车辆异步提交请求，"
        "短窗口内形成微批，调度器在不可变快照上对运输、换电、回场和等待动作进行最小费用流联合分配。"
        "离线混合搜索只负责生成CentralizedDispatchConfig，不再通过模块级变量隐式改变算法。"
    )
    add_callout(
        doc,
        "为什么没有直接使用深度强化学习",
        "100车真实路网仿真代价较高，且硬约束与可解释性要求强。代理模型+CEM、最小费用流和大邻域搜索"
        "能利用较少仿真样本、保持明确动作可行性，并更容易形成可复现实验。代码已预留RL观察与动作掩码契约，"
        "但当前未把预留接口夸大为已完成的RL成果。",
        fill=LIGHT_BLUE,
        accent=BLUE,
    )

    add_heading(doc, "6.4 Layer12：机会成本驱动的安全感知自适应微批", 2)
    add_body(
        doc,
        "Layer11采用固定2.1 min微批窗口，能够增加联合匹配选择，但较早空闲车辆会无条件等待。"
        "Layer12不改变最小费用流的任务分配主体，而是新增“何时清算当前批次”的在线决策层。"
        "设当前批次B、最后可用时刻tB、下一车辆可用时刻tj，则纳入下一车辆造成的边际等待为："
    )
    add_equation(doc, "ΔH(B,j) = |B| · max(0, tj − tB)")
    add_body(doc, "新增匹配机会的代理协调价值定义为：")
    add_equation(doc, "V(B,tB) = θ(1 + λρ(tB)) · min(1, m*/|B|)")
    add_body(
        doc,
        "当ΔH≤V时继续等待，否则立即清算。其中ρ表示挖机与换电站未来占用形成的资源压力，m*表示目标微批规模。"
        "机制同时叠加SOC紧迫提前清算和班末窗口连续收缩：低SOC车辆不应为凑批长时间等待，班末剩余时间越短，"
        "允许的最大窗口越接近最小窗口。固定2.1 min仅作为上界，因此Layer12不会放大Layer11的最坏等待上限。"
    )


def section_results(doc):
    add_heading(doc, "7 主要实验设计、最终结果与结论边界", 1)
    add_heading(doc, "7.1 实验设计与统计原则", 2)
    for item in [
        "场景与策略采用共同随机数配对；道路、能耗、装载时间、换电服务与初始SOC扰动在相同种子下对齐。",
        "参数筛选种子与正式验证种子相互独立，避免在同一场景上选择和证明参数。",
        "置信区间采用配对Student-t 95% CI，重点判断差值区间是否跨0。",
        "每次运行记录场景版本、配置哈希、随机种子、决策耗时、候选动作、数据来源与硬约束审计。",
        "正式结论优先使用多场景均值和置信区间，不使用早期单场景峰值代替稳健证据。",
    ]:
        add_bullet(doc, item)

    add_heading(doc, "7.2 KPI修正后的20场景稳健性结果", 2)
    robust_rows = [
        ("Basic Rule", "202,221", "2,393.05", "53,127.29", "16,462.51", "12.16", "0%"),
        ("Rolling", "205,710", "2,441.50", "51,116.58", "32,994.42", "18.59", "100%"),
        ("Layer9", "210,798", "2,511.60", "44,572.95", "23,435.95", "18.61", "100%"),
        ("Layer10", "211,551", "2,510.05", "45,614.57", "22,305.82", "18.18", "100%"),
        ("Layer11-b12", "212,313", "2,515.05", "45,152.09", "21,594.78", "18.18", "100%"),
        ("Layer11-b13", "212,254", "2,514.40", "44,862.82", "21,556.18", "18.24", "100%"),
    ]
    add_table(
        doc,
        ["策略", "平均运量/t", "平均趟次", "总排队/min", "换电排队/min", "最低SOC", "零低SOC率"],
        robust_rows,
        [1370, 1350, 1200, 1450, 1500, 1250, 1240],
        aligns=[WD_ALIGN_PARAGRAPH.LEFT] + [WD_ALIGN_PARAGRAPH.CENTER] * 6,
        font_size=7.8,
        header_fill=NAVY,
    )
    add_body(
        doc,
        "Layer11-b12相对Rolling平均增运6,603 t，95% CI为[4,219, 8,987] t；平均完成趟次增加73.55；"
        "平均总排队减少5,964.48 min，95% CI为[-6,853.78, -5,075.19] min；平均换电排队减少11,399.64 min。"
        "20个场景低SOC事件均为0。这一结果是Layer11优于Rolling的主要论文证据。"
    )
    add_figure(doc, "fig2_robustness_delta.png", "图2 多场景稳健性配对差值与置信区间", width=6.25)

    add_heading(doc, "7.3 组件消融：哪些机制真正有效", 2)
    ablation_rows = [
        ("去除载重奖励", "-1,138.33", "[-1,412.82, -863.85]", "+7.40", "稳定产量贡献"),
        ("去除装载均衡+重复惩罚", "+495.00", "[86.08, 903.92]", "+281.56", "当前组合存在负贡献"),
        ("去除换电站均衡", "-56.67", "[-178.43, 65.10]", "+16.84", "当前范围不显著"),
        ("去除到站SOC保护", "+6.67", "[-179.80, 193.13]", "+8.91", "常规场景不显著"),
        ("去除等待成本", "-31,003.33", "[-37,870.53, -24,136.14]", "+11,594.26", "核心机制"),
        ("退化为逐车清算", "-1,856.67", "[-2,588.04, -1,125.30]", "+3,874.63", "批量联合清算有效"),
    ]
    add_table(
        doc,
        ["消融项", "运量变化/t", "95% CI/t", "总排队变化/min", "结论"],
        ablation_rows,
        [2600, 1350, 2150, 1750, 1510],
        aligns=[WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT],
        font_size=7.9,
        header_fill=TEAL,
    )
    add_figure(doc, "fig3_ablation.png", "图3 Layer11组件消融结果", width=6.25)
    add_body(
        doc,
        "消融结果支持三项主要机制：等待成本、批量集中清算和载重奖励。换电站均衡和到站SOC保护在常规扰动范围内未表现出显著增益，"
        "但到站SOC保护仍具有安全意义，需要高能耗压力场景进一步验证。装载均衡与重复惩罚的组合产生负贡献，"
        "因此项目没有回避这一结果，而是继续进行二维因子拆分重标定。"
    )

    add_heading(doc, "7.4 装载分配权重拆分与独立留出", 2)
    add_body(
        doc,
        "项目对shovel_balance_weight和duplicate_penalty_weight进行4×4二维筛选，并用20个未参与筛选的全新配对场景验收。"
        "最终推荐shovel_balance_weight=0.04、duplicate_penalty_weight=0.0。相对原l11_batch_12，"
        "精炼策略平均增运415 t，95% CI为[68.8, 761.2] t；综合奖励增加636.2，95% CI为[287.0, 985.4]；"
        "换电排队减少3,841.3 min，但装载排队增加4,150.8 min，总排队净增加309.5 min。"
    )
    add_figure(doc, "fig4_refinement_heatmap.png", "图4 装载均衡与重复惩罚二维筛选热力图", width=6.05)
    add_figure(doc, "fig5_holdout_delta.png", "图5 精炼配置在独立留出场景中的配对差值", width=6.25)
    add_callout(
        doc,
        "重标定结论",
        "原重复任务惩罚权重过强，应删除；挖机负载均衡不应完全删除，而应以0.04的小权重保留。"
        "当前推荐配置为configs/layer11_refined_loading_objective.json。",
        fill=LIGHT_TEAL,
        accent=TEAL,
    )

    add_heading(doc, "7.5 Layer12独立留出验证", 2)
    layer12_rows = [
        ("总运量/t", "211,260.0", "217,108.0", "217,295.0", "+187.00 [3.62, 370.38]"),
        ("完成趟数", "2,511.80", "2,580.60", "2,581.85", "+1.25 [0.66, 1.84]"),
        ("设施总排队/min", "43,885.35", "41,131.44", "43,064.88", "+1,933.44"),
        ("换电排队/min", "30,121.69", "10,793.19", "11,065.29", "+272.10"),
        ("微批等待/min", "0", "2,751.37", "1,297.71", "-1,453.66"),
        ("最低SOC/%", "19.058", "19.009", "19.010", "+0.00035"),
    ]
    add_table(
        doc,
        ["指标", "Rolling", "Layer11", "Layer12", "Layer12−Layer11"],
        layer12_rows,
        [2200, 1450, 1450, 1450, 2810],
        aligns=[WD_ALIGN_PARAGRAPH.LEFT] + [WD_ALIGN_PARAGRAPH.CENTER] * 4,
        font_size=8.3,
        header_fill=NAVY,
    )
    add_body(
        doc,
        "Layer12平均每班批次数由513.60增加到856.60，平均批量由6.272降至3.750，平均实际窗口由1.690 min降至0.753 min；"
        "决策耗时P50均值由2.193 ms降至1.238 ms，P95均值由4.453 ms降至3.044 ms。"
        "20次运行共记录SOC紧迫清算8,099次、边际等待成本超过协调价值4,018次、班末窗口限制1,187次和班末回场保护7次，"
        "证明策略变化确实来自动态清算机制。"
    )
    add_body(
        doc,
        "三种策略共60次正式运行全部满足低SOC=0、硬约束违规=0、不可达=0、未回场=0、时间线重叠=0和时间闭合误差=0。"
        "按照“硬约束—产量—排队”的字典序，Layer12通过验收；但提前释放车辆把部分等待从调度端转移到装载和换电设施，"
        "设施排队与微批等待合计仍增加约479.78 min，因此不能宣称所有等待指标同时改善。"
    )

    add_heading(doc, "7.6 结论适用边界", 2)
    boundaries = [
        "当前正式结论适用于100车、21小时、正常设备运行、确定性道路查表和当前设施容量。",
        "结果不能直接外推到20/50车、故障、道路容量传播、会车冲突或移动挖机/卸载点场景。",
        "公式回退仍占约55%实际行驶里程，能耗可信度需要更多真实SOC、载重与功率数据继续提升。",
        "当前方法证明了相对Rolling的稳健改进，但不能声称达到全局最优。",
        "Layer12子组件单独对运量的五种子置信区间均跨0；子组件主要证据是等待结构控制和安全响应。",
    ]
    for item in boundaries:
        add_bullet(doc, item)


def section_innovations(doc):
    add_heading(doc, "8 核心创新点", 1)
    add_body(
        doc,
        "结合现有实现、正式实验和论文措辞边界，项目可以凝练为三个核心创新点和一个实验方法贡献。"
        "创新表述应使用“本文提出”或“针对本研究场景提出”，避免在缺少系统综述时使用“首次提出”。"
    )

    add_heading(doc, "8.1 创新点一：真实矿山路网的数据可信度可追溯建模", 2)
    add_body(
        doc,
        "研究建立了路段—方向—车型—载重状态联合索引的速度与能耗模型，不仅输出速度、时间和SOC消耗，"
        "还保留数据来源与置信度。更关键的是，实验结束后按策略实际行驶里程统计GPS直接校准、方向/载重推断和公式回退占比。"
        "这使调度结果能够同时报告性能与数据支撑强度，避免把“完整组合表可查询”误写成“全部由真实GPS标定”。"
    )
    add_callout(
        doc,
        "创新实质",
        "把数据覆盖审计嵌入调度评估，而不是只在建模阶段给出一张静态覆盖率表。",
        fill=LIGHT_BLUE,
        accent=BLUE,
    )

    add_heading(doc, "8.2 创新点二：SOC全链安全约束下的集中式异步微批联合调度", 2)
    add_body(
        doc,
        "车辆在完成卸载或换电后异步提交请求，短窗口内的请求形成微批；中央调度器通过最小费用流同时决定运输、换电、回场和等待。"
        "已派动作产生的挖机、换电工位、电池库存与任务未来占用被登记为预留。SOC安全不再只是奖励罚分，而是从当前点、"
        "挖机、重载卸载点到安全换电站/停车场的全链动作掩码，班末还叠加完成任务后回场可行性。"
    )
    add_callout(
        doc,
        "创新实质",
        "把异步车辆请求、联合匹配、未来资源预留和可验证能量安全统一到一个在线调度契约中。",
        fill=LIGHT_TEAL,
        accent=TEAL,
    )

    add_heading(doc, "8.3 创新点三：机会成本驱动的安全感知自适应微批机制", 2)
    add_body(
        doc,
        "固定窗口只表达“最多等多久”，不能根据车辆到达密度、资源压力和能量紧迫度决定“现在是否值得继续等”。"
        "Layer12用边际dispatch_hold与新增协调价值比较批次清算时机，并结合SOC紧迫和班末窗口收缩。"
        "其创新对象是清算时机决策层，而不是重新命名最小费用流模型。正式留出结果证明该机制显著缩短实际窗口和微批等待，"
        "在保持所有硬约束的同时带来小幅但统计显著的平均运量提升。"
    )
    add_callout(
        doc,
        "创新实质",
        "将动态批处理的等待—规模权衡迁移到电动矿卡调度，并用SOC、未来资源占用和班末回场对其进行场景化改造。",
        fill=LIGHT_GOLD,
        accent=GOLD,
    )

    add_heading(doc, "8.4 方法贡献：可审计、可配对、可留出的实验闭环", 2)
    add_body(
        doc,
        "项目形成了“确定性兼容基线—共同随机数配对—参数筛选—独立留出—Student-t置信区间—事件级时间审计—组件消融”的验证链。"
        "每次实验携带版本、哈希与随机种子，并检查时间重叠、闭合误差、低SOC、不可达、未回场和资源冲突。"
        "这一贡献适合放在研究方法或系统实现部分，不宜与前三个算法/建模创新并列夸大。"
    )
    add_table(
        doc,
        ["创新点", "对应实现", "主要证据"],
        [
            ("可追溯混合标定", "real_energy_model / complete table / route source audit", "5,710路段、45,680组合；按实际里程报告来源"),
            ("异步微批联合调度", "dispatch_contract + CentralizedMinCostFlowDispatcher", "20场景相对Rolling增运与降排队，硬约束为0"),
            ("自适应微批清算", "OpportunityCostAdaptiveBatchDispatcher", "20留出种子增运187 t、微批等待下降52.84%"),
            ("实验闭环", "ExperimentRunner + KPI audit + paired CI", "120稳健性运行与84消融运行时间审计全部通过"),
        ],
        [2200, 3600, 3560],
        font_size=8.7,
        header_fill=NAVY,
    )


def section_significance(doc):
    add_heading(doc, "9 理论、工程与应用意义", 1)
    add_heading(doc, "9.1 理论意义", 2)
    for item in [
        "把传统矿卡调度中的运输效率问题扩展为路网、能量、排队、资源预留和班末可行性耦合问题，丰富了无人电动矿卡调度的研究对象。",
        "说明集中式联合分配的价值不仅来自更复杂的目标函数，还来自同时观察多车请求与资源未来占用。",
        "把动态批处理的等待—规模权衡引入异步矿卡调度，为固定滚动窗口之外的在线清算机制提供了一种可解释建模方式。",
        "通过消融发现等待成本、批量清算和载重奖励是主导机制，同时识别装载均衡与重复惩罚的负贡献，增强了方法因果解释。",
    ]:
        add_bullet(doc, item)

    add_heading(doc, "9.2 工程意义", 2)
    for item in [
        "形成从2 GB级GPS数据与HD地图资源到路网、能耗表、仿真、优化和可视化的端到端工程链路。",
        "通过稳定接口和模块化调度契约，使未来替换真实能耗模型、CP-SAT、强化学习或故障模型时不必重写整个系统。",
        "KPI时间闭合与资源审计可以直接发现“利用率超过100%”“车辆时间重叠”等隐蔽错误，降低仿真结论失真风险。",
        "毫秒级P50/P95调度耗时表明当前在线策略在计算层面具有近实时部署潜力，但现场部署仍需通信、系统集成和安全认证。",
    ]:
        add_bullet(doc, item)

    add_heading(doc, "9.3 生产与管理意义", 2)
    add_body(
        doc,
        "对矿山运营而言，研究表明产量提升与等待下降并非天然一致：Rolling可能降低装载排队却把压力转移到换电站，"
        "Layer12也可能减少调度等待但增加设施排队。统一报告装载、换电、微批等待和SOC分布，有助于管理者识别真正瓶颈，"
        "并在“扩建换电站、优化派车、调整装载能力或改变班末策略”之间做更有依据的选择。"
    )
    add_body(
        doc,
        "在当前100车研究场景中，精炼Layer11与Layer12均保持零低SOC和安全回场，同时相对Rolling提高运输量。"
        "这说明安全约束并不必然与产量提升冲突；通过全局协调和更合理的等待结构，可以在风险受控的前提下改善班次产出。"
    )

    add_heading(doc, "9.4 论文与科研训练意义", 2)
    add_body(
        doc,
        "项目已经具备研究生论文所需的完整链条：真实问题定义、数据处理、数学抽象、算法设计、基准对比、统计验证、"
        "消融、结论边界和复现入口。尤其是对旧结果的主动纠错、对负消融结果的继续重标定以及对公式回退比例的披露，"
        "提升了研究的可信度，也为论文答辩中关于“数据真实吗、提升稳定吗、算法为何有效、边界在哪里”等问题提供直接回答。"
    )


def section_outputs_future(doc):
    add_heading(doc, "10 已形成成果、局限与后续研究建议", 1)
    add_heading(doc, "10.1 已形成的成果体系", 2)
    deliverables = [
        ("数据处理", "资源解析、道路切段、空间索引、全量GPS匹配、任务类型推断、速度能耗表生成。"),
        ("模型与仿真", "真实路网查询、能耗模型、事件池、车辆/资源状态、预留、回场和KPI审计。"),
        ("调度算法", "Basic、Rolling、MPC、Auction、ALNS、集中式最小费用流、CEM混合搜索、Layer12自适应微批。"),
        ("实验体系", "20/50/100车对比、100车配对实验、鲁棒性、消融、二维因子筛选、独立留出、CP-SAT基准接口。"),
        ("工程与展示", "真实GIS查看器、策略动画、配置文件、版本化JSON、测试与复现脚本。"),
        ("论文材料", "数学定义、研究生论文稿、修订稿、实验结论文档、图表和创新点说明。"),
    ]
    add_table(doc, ["成果类别", "具体内容"], deliverables, [2100, 7260], font_size=9.1, header_fill=TEAL)

    add_heading(doc, "10.2 当前局限", 2)
    limitations = [
        "实际行驶里程中公式回退仍约占55%，路段级能耗尚未全部由真实功率或细粒度SOC数据标定。",
        "task_type_id含义尚待现场业务字典确认，当前载重状态与任务语义属于证据较强的数据推断。",
        "正常场景尚未纳入道路容量传播、会车冲突、道路封闭、车辆/挖机/换电站故障等动态扰动。",
        "挖机位置和部分卸载设施仍采用静态或简化建模，未完全描述随采掘推进发生的时变位置。",
        "当前正式优势主要针对100车场景，不能把100车配置直接作为20/50车或其他矿区的通用最优参数。",
        "算法已预留RL和CP-SAT扩展接口，但正式成果仍以最小费用流与仿真优化为主，不能宣称已完成强化学习训练。",
    ]
    for item in limitations:
        add_bullet(doc, item)

    add_heading(doc, "10.3 后续研究建议", 2)
    future_rows = [
        ("数据提升", "接入更多车辆、多天GPS、真实载重、功率、电池包温度与换电记录；验证任务字典和站点能力。"),
        ("能耗模型", "构建坡度—速度—载重—温度联合回归或物理—数据混合模型，降低公式回退里程比例。"),
        ("动态路网", "加入路段容量、会车、交叉口冲突、临时封路和拥堵传播，并建立事件级安全约束。"),
        ("设备不确定性", "引入车辆、挖机和换电站故障，研究鲁棒/分布鲁棒调度和应急恢复。"),
        ("优化算法", "用5—15 min CP-SAT/MILP作为小窗口最优性基准，与自适应微批和ALNS形成混合框架。"),
        ("规模泛化", "分别为20/50/100车与不同设施能力建立策略选择或元学习机制，避免单配置外推。"),
        ("现场验证", "使用历史班次回放与影子运行，比较预测产量、SOC、等待和实际调度指令的一致性。"),
        ("可视分析", "把Layer11/12接入网页策略切换，增加SOC风险、站点负载、挖机利用率和置信区间视图。"),
    ]
    add_table(doc, ["方向", "建议内容"], future_rows, [1900, 7460], font_size=8.8)

    add_heading(doc, "10.4 建议的下一阶段优先级", 2)
    for item in [
        "第一优先：补充真实能耗与站点能力数据，降低模型输入的不确定性。",
        "第二优先：增加高能耗、故障与道路拥堵压力场景，验证SOC保护和资源均衡机制。",
        "第三优先：用CP-SAT小窗口下界/上界评估在线调度质量，再决定是否引入更复杂的RL方法。",
        "第四优先：开展多天、多车队规模和历史回放验证，使论文结论向现场可部署结论过渡。",
    ]:
        add_number(doc, item)


def section_conclusion_appendix(doc):
    add_heading(doc, "11 总结", 1)
    add_body(
        doc,
        "Boonray项目已经从一个可视化仿真原型发展为真实数据驱动、具备安全硬约束和统计验证的无人电动矿卡调度研究平台。"
        "其工作覆盖数据解析、真实矿区重建、速度能耗混合标定、事件仿真、规则基线、集中式联合分配、混合参数搜索、"
        "自适应微批、KPI时间审计、稳健性与消融验证。"
    )
    add_body(
        doc,
        "从研究结论看，Layer11相对Rolling的主要优势已在修正时间口径后的多场景实验中得到稳定支持；"
        "装载权重拆分进一步识别并修正了过强重复惩罚；Layer12则证明固定微批之外的机会成本清算能够显著减少调度等待，"
        "并在全部硬约束成立时带来统计显著的运量提升。更重要的是，项目清楚披露了设施等待转移、公式回退比例、"
        "算法适用规模和未建模动态约束，使成果既有创新性，也保留了可靠的科学边界。"
    )
    add_callout(
        doc,
        "一句话概括",
        "该项目建立了一个能够回答“数据从哪里来、车辆为何这样派、SOC是否安全、结果是否可信、"
        "算法为何有效以及结论能否外推”的完整研究闭环。",
        fill=LIGHT_TEAL,
        accent=TEAL,
    )

    add_heading(doc, "附录A 关键复现入口", 1)
    commands = [
        ("真实矿山可视化", "py -m src.server --port 8002"),
        ("100车策略对比", r"py real_mine_reconstruction\scripts\22_run_100_truck_policy_comparison.py"),
        ("重构内核配对实验", r"py real_mine_reconstruction\scripts\32_run_refactored_experiment.py --truck-count 100 --seeds 20 --policies rolling layer11_refined"),
        ("Layer12参数筛选", r"py real_mine_reconstruction\scripts\35_screen_layer12_adaptive_batch.py"),
        ("Layer12正式验证", r"py real_mine_reconstruction\scripts\34_run_layer12_validation.py"),
        ("Layer12组件消融", r"py real_mine_reconstruction\scripts\36_ablate_layer12_components.py"),
        ("自动化测试", r"py -m pytest real_mine_reconstruction\tests"),
    ]
    add_table(doc, ["任务", "命令"], commands, [2400, 6960], font_size=8.6, header_fill=NAVY)

    add_heading(doc, "附录B 本总结主要依据", 1)
    sources = [
        ("项目总览", "README.md\nPROJECT_HANDOFF.md\nproblem.md"),
        ("数据与建模", "real_mine_reconstruction/docs/technical_design.md\ndata_findings.md\nfallback_assumptions.md"),
        ("调度架构", "real_mine_reconstruction/docs/refactored_dispatch_architecture.md\nrefactored_normal_100_acceptance.md"),
        ("KPI与稳健性", "real_mine_reconstruction/docs/kpi_accounting_and_thesis_validation.md\nrobustness_analysis.md"),
        ("Layer11细化", "real_mine_reconstruction/docs/loading_assignment_weight_refinement.md\nlayer11_policy_ablation.md"),
        ("Layer12验证", "real_mine_reconstruction/docs/thesis_innovations_and_layer12.md\nlayer12_adaptive_microbatch_validation.md"),
        ("配置与测试", "real_mine_reconstruction/outputs 下对应版本化 JSON\nconfigs 下正式配置\ntests 下回归与契约测试"),
    ]
    add_table(doc, ["类别", "主要依据"], sources, [1600, 7760], font_size=8.5, header_fill=TEAL)

    add_heading(doc, "附录C 文档中的数值口径说明", 1)
    add_body(
        doc,
        "文中所有“最终”“正式”“论文级”定量结论优先采用KPI口径修正后的配对实验与独立留出结果。"
        "README和早期Layer结论文档中保留的旧单场景峰值用于说明研发演进，不作为本总结的最终性能主张。"
        "若后续代码、场景或配置发生变化，应以新的配置哈希、实验版本和对应JSON重新生成统计表。"
    )


def main():
    doc = Document()
    configure_document(doc)
    core_props = doc.core_properties
    core_props.title = "Boonray无人电动矿卡调度优化项目研究工作详细总结"
    core_props.subject = "研究思路、研究内容、创新点、成果与意义"
    core_props.author = "Boonray项目组"
    core_props.keywords = "无人电动矿卡, 真实路网, 调度优化, SOC, 换电, 自适应微批"
    core_props.comments = "基于boonray工作区当前研究材料生成"

    cover_page(doc)
    executive_summary(doc)
    section_background_and_objectives(doc)
    section_overall_route(doc)
    section_prototype(doc)
    section_data_model(doc)
    section_simulation_architecture(doc)
    section_strategy_evolution(doc)
    section_results(doc)
    section_innovations(doc)
    section_significance(doc)
    section_outputs_future(doc)
    section_conclusion_appendix(doc)

    for section in doc.sections:
        section.page_width = Inches(8.5)
        section.page_height = Inches(11)
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)
        section.header_distance = Inches(0.492)
        section.footer_distance = Inches(0.492)

    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    main()

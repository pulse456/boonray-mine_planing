"""Build the complete Elsevier-style Layer12 journal manuscript."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def clear_document(doc: Document) -> None:
    body = doc._element.body
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)


def enable_field_updates(doc: Document) -> None:
    settings = doc.settings._element
    update = settings.find(qn("w:updateFields"))
    if update is None:
        update = OxmlElement("w:updateFields")
        settings.append(update)
    update.set(qn("w:val"), "true")


def set_run_font(run, name="Times New Roman", size=10.5, bold=None, italic=None):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    run.font.size = Pt(size)
    if bold is not None: run.bold = bold
    if italic is not None: run.italic = italic


def style_paragraph(p, size=10.5, first_line=True, after=3, before=0):
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf = p.paragraph_format
    pf.space_after = Pt(after); pf.space_before = Pt(before)
    pf.line_spacing = 1.08
    pf.first_line_indent = Cm(0.55) if first_line else None
    for r in p.runs: set_run_font(r, size=size)


def add_body(doc, text, first_line=True):
    p = doc.add_paragraph(style="Els-body-text" if "Els-body-text" in [s.name for s in doc.styles] else None)
    # Preserve visible text while making in-text Figure/Table references updateable.
    cursor = 0
    for match in re.finditer(r"\b(Figure|Table)\s+(\d+)\b", text):
        if match.start() > cursor:
            p.add_run(text[cursor:match.start()])
        p.add_run(match.group(1) + " ")
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), f" REF _Ref{match.group(1)}{match.group(2)} \\h ")
        result = OxmlElement("w:r")
        result_text = OxmlElement("w:t")
        result_text.text = match.group(2)
        result.append(result_text)
        field.append(result)
        p._p.append(field)
        cursor = match.end()
    if cursor < len(text):
        p.add_run(text[cursor:])
    style_paragraph(p, first_line=first_line)
    return p


def add_heading(doc, text, level=1):
    style = "Els-1storder-head" if level == 1 else "Els-2ndorder-head"
    clean = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", text)
    p = doc.add_paragraph(style=style if style in [s.name for s in doc.styles] else None)
    r = p.add_run(clean); set_run_font(r, size=12 if level == 1 else 11, bold=True)
    p.paragraph_format.space_before = Pt(8 if level == 1 else 5)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    return p


def add_equation(doc, text, number):
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Cm(15.5)
    table.columns[1].width = Cm(1.5)
    table.cell(0, 0).width = Cm(15.5)
    table.cell(0, 1).width = Cm(1.5)
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "nil")
        borders.append(element)
    tbl_pr.append(borders)
    p = table.cell(0, 0).paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3); p.paragraph_format.space_after = Pt(3)
    math_para = OxmlElement("m:oMathPara")
    math = OxmlElement("m:oMath")
    mr = OxmlElement("m:r"); mt = OxmlElement("m:t"); mt.text = text
    mr.append(mt); math.append(mr); math_para.append(math); p._p.append(math_para)
    table.cell(0, 0).vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    table.cell(0, 1).vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    number_p = table.cell(0, 1).paragraphs[0]
    number_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = number_p.add_run(f"({number})"); set_run_font(r, name="Cambria Math", size=10)
    number_p.paragraph_format.space_before = Pt(3); number_p.paragraph_format.space_after = Pt(3)
    tc_pr = table.cell(0, 1)._tc.get_or_add_tcPr()
    margins = OxmlElement("w:tcMar")
    for side in ("top", "left", "bottom", "right"):
        margin = OxmlElement(f"w:{side}")
        margin.set(qn("w:w"), "0")
        margin.set(qn("w:type"), "dxa")
        margins.append(margin)
    tc_pr.append(margins)
    return table


def set_cell_text(cell, text, bold=False, align=WD_ALIGN_PARAGRAPH.LEFT):
    cell.text = ""
    p = cell.paragraphs[0]; p.alignment = align
    r = p.add_run(str(text)); set_run_font(r, size=8.5, bold=bold)
    p.paragraph_format.space_after = Pt(1); p.paragraph_format.space_before = Pt(1)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    tcPr = cell._tc.get_or_add_tcPr()
    mar = tcPr.first_child_found_in("w:tcMar")
    if mar is None:
        mar = OxmlElement("w:tcMar"); tcPr.append(mar)
    for side in ("top", "left", "bottom", "right"):
        el = mar.find(qn(f"w:{side}"))
        if el is None: el = OxmlElement(f"w:{side}"); mar.append(el)
        el.set(qn("w:w"), "90"); el.set(qn("w:type"), "dxa")


def shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr(); shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill); tcPr.append(shd)


def set_three_line_borders(table):
    """Apply the journal three-line convention: top, header rule, bottom."""
    tbl_pr = table._tbl.tblPr
    existing = tbl_pr.find(qn("w:tblBorders"))
    if existing is not None:
        tbl_pr.remove(existing)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        if edge in {"top", "bottom"}:
            element.set(qn("w:val"), "single")
            element.set(qn("w:sz"), "10")
            element.set(qn("w:color"), "222222")
        else:
            element.set(qn("w:val"), "nil")
        borders.append(element)
    tbl_pr.append(borders)
    for cell in table.rows[0].cells:
        tc_pr = cell._tc.get_or_add_tcPr()
        tc_borders = tc_pr.find(qn("w:tcBorders"))
        if tc_borders is None:
            tc_borders = OxmlElement("w:tcBorders")
            tc_pr.append(tc_borders)
        bottom = OxmlElement("w:bottom")
        bottom.set(qn("w:val"), "single")
        bottom.set(qn("w:sz"), "6")
        bottom.set(qn("w:color"), "444444")
        tc_borders.append(bottom)


def add_caption(doc, kind, number, text):
    style = "Els-caption" if "Els-caption" in [s.name for s in doc.styles] else None
    p = doc.add_paragraph(style=style)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    label = "Figure" if kind == "Fig." else kind
    r = p.add_run(f"{kind} "); set_run_font(r, size=8.5)
    bookmark_start = OxmlElement("w:bookmarkStart")
    bookmark_start.set(qn("w:id"), str(100 + number if label == "Figure" else 200 + number))
    bookmark_start.set(qn("w:name"), f"_Ref{label}{number}")
    p._p.append(bookmark_start)
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), f" SEQ {label} \\* ARABIC ")
    result = OxmlElement("w:r")
    result_text = OxmlElement("w:t")
    result_text.text = str(number)
    result.append(result_text)
    field.append(result)
    p._p.append(field)
    bookmark_end = OxmlElement("w:bookmarkEnd")
    bookmark_end.set(qn("w:id"), str(100 + number if label == "Figure" else 200 + number))
    p._p.append(bookmark_end)
    r = p.add_run(f". {text}"); set_run_font(r, size=8.5)
    if kind == "Table":
        p.paragraph_format.keep_with_next = True
    else:
        p.paragraph_format.keep_with_previous = True
        p.paragraph_format.keep_with_next = False
    p.paragraph_format.space_after = Pt(4)
    return p


def add_table(doc, number, caption, headers, rows, widths=None, keep_together=True):
    add_caption(doc, "Table", number, caption)
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER; table.autofit = False
    for i, h in enumerate(headers):
        set_cell_text(table.rows[0].cells[i], h, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    header_pr = table.rows[0]._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader"); repeat.set(qn("w:val"), "true"); header_pr.append(repeat)
    for row in rows:
        cells = table.add_row().cells
        for i, val in enumerate(row):
            align = WD_ALIGN_PARAGRAPH.LEFT if isinstance(val, str) and len(val) > 15 else WD_ALIGN_PARAGRAPH.CENTER
            set_cell_text(cells[i], val, align=align)
    if widths:
        for row in table.rows:
            for i, w in enumerate(widths): row.cells[i].width = Cm(w)
    set_three_line_borders(table)
    for row in table.rows:
        trPr = row._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit"); trPr.append(cant)
    # Encourage Word/LibreOffice to move short tables as a unit.
    for row_index, row in enumerate(table.rows):
        if keep_together and row_index < len(table.rows) - 1:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_with_next = True
    doc.add_paragraph().paragraph_format.space_after = Pt(1)
    return table


def add_figure(doc, image_path: Path, number: int, caption: str, width_cm=16.0):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True; p.paragraph_format.space_before = Pt(4)
    p.add_run().add_picture(str(image_path), width=Cm(width_cm))
    add_caption(doc, "Fig.", number, caption)


def fmt(v, digits=2):
    return f"{v:,.{digits}f}"


def ci_text(v, digits=2):
    return f"[{fmt(v['ci95_low'], digits)}, {fmt(v['ci95_high'], digits)}]"


def format_authors(authors: str) -> str:
    """Convert semicolon-separated full names to a compact journal style."""
    if authors == "Google OR-Tools Team":
        return authors
    formatted = []
    for raw in authors.split(";"):
        parts = raw.strip().split()
        if len(parts) < 2:
            formatted.append(raw.strip())
            continue
        particle = len(parts) >= 3 and parts[-2].lower() in {"da", "de", "del", "der", "di", "van", "von"}
        surname = " ".join(parts[-2:]) if particle else parts[-1]
        given = parts[:-2] if particle else parts[:-1]
        initials = "".join(f"{part[0]}." for part in given if part)
        formatted.append(f"{surname} {initials}")
    return ", ".join(name for name in formatted if name)


def format_reference(ref: dict) -> str:
    authors = format_authors(ref.get("authors", ""))
    title = ref.get("title", "").strip().rstrip(".")
    venue = ref.get("venue", "").strip().rstrip(".")
    year = str(ref.get("year", ""))
    volume = str(ref.get("volume") or "").strip()
    issue = str(ref.get("issue") or "").strip()
    pages = str(ref.get("pages") or "").strip().replace("-", "–")
    if venue.lower() == "arxiv":
        identifier = pages or ref.get("number", "")
        citation = f"{authors}, {title}, arXiv ({year})"
        if identifier:
            citation += f" {identifier}"
        if ref.get("doi"):
            citation += f". https://doi.org/{ref['doi'].replace('https://doi.org/','')}"
        return citation
    if ref.get("url") and not ref.get("doi"):
        access = pages if pages.lower().startswith("accessed") else ""
        citation = f"{authors}, {title}, {venue} ({year})"
        if access:
            citation += f", {access[0].lower() + access[1:]}"
        return citation + f". {ref['url']}"
    if volume:
        journal = f"{venue} {volume}" + (f" ({issue})" if issue else "")
        citation = f"{authors}, {title}, {journal} ({year})"
        if pages:
            citation += f" {pages}"
    else:
        citation = f"{authors}, {title}, {venue} ({year})"
        if pages:
            citation += f" {pages}, online first"
        elif venue.lower() != "arxiv":
            citation += ", online first"
    if ref.get("doi"):
        citation += f". https://doi.org/{ref['doi'].replace('https://doi.org/','')}"
    return citation


def body_word_count(doc: Document) -> int:
    started = False; words = 0
    for p in doc.paragraphs:
        t = p.text.strip()
        if t == "Introduction and Related Work": started = True
        if t == "References": break
        if started: words += len(re.findall(r"\b[\w'-]+\b", t))
    for table in doc.tables:
        words += sum(len(re.findall(r"\b[\w'-]+\b", c.text)) for row in table.rows for c in row.cells)
    return words


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", type=Path, required=True)
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--model-table", type=Path, required=True)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--references", type=Path, required=True)
    ap.add_argument("--figures", type=Path, required=True)
    ap.add_argument("--mcf-sensitivity", type=Path, required=True)
    ap.add_argument("--frozen-confirmation", type=Path, required=True)
    ap.add_argument("--initial-epoch-diagnostic", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    res, model, cfg_source = load(args.results), load(args.model_table), load(args.config)
    if "candidate_configs" in cfg_source and "selected" in cfg_source:
        cfg = next(
            item for item in cfg_source["candidate_configs"]
            if item["name"] == cfg_source["selected"]
        )
    else:
        cfg = cfg_source
    mcf_sensitivity = load(args.mcf_sensitivity) if args.mcf_sensitivity else None
    frozen_confirmation = load(args.frozen_confirmation)
    initial_epoch = load(args.initial_epoch_diagnostic)
    initial_epoch_records = {
        (item["graph_variant"], item["policy"]): item
        for item in initial_epoch["records"]
    }
    references = load(args.references)
    doc = Document(str(args.template)); clear_document(doc); enable_field_updates(doc)
    doc.settings.odd_and_even_pages_header_footer = False
    doc.core_properties.author = ""
    doc.core_properties.last_modified_by = ""
    full_title = "An Oracle Benchmark of Adaptive Micro-Batch Clearing and Assignment Repair in a Configured Battery-Electric Mine-Haulage Scenario"
    doc.core_properties.title = full_title
    doc.core_properties.subject = "Computational evaluation of micro-batch clearing in battery-electric mine haulage"
    doc.core_properties.keywords = "mine dispatching; battery-electric haulage; minimum-cost flow; micro-batching; discrete-event simulation"
    sec = doc.sections[0]
    sec.page_width = Cm(21.0); sec.page_height = Cm(29.7)
    sec.top_margin = Cm(1.65); sec.bottom_margin = Cm(1.65)
    sec.left_margin = Cm(1.75); sec.right_margin = Cm(1.75)
    line_numbers = OxmlElement("w:lnNumType")
    line_numbers.set(qn("w:countBy"), "5")
    line_numbers.set(qn("w:start"), "1")
    line_numbers.set(qn("w:restart"), "continuous")
    sec._sectPr.append(line_numbers)

    # Front matter
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(full_title)
    set_run_font(r, size=18, bold=True); p.paragraph_format.space_after = Pt(8)
    for line in ("[Author name(s) withheld for double-blind review]", "[Affiliation(s) withheld for double-blind review]", "[Corresponding-author details withheld for double-blind review]"):
        p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(line); set_run_font(r, size=10, italic=True)
        p.paragraph_format.space_after = Pt(1)
    p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(4)
    r = p.add_run("Abstract—"); set_run_font(r, bold=True)
    confirm_s = frozen_confirmation["summaries"]
    confirm_af = frozen_confirmation["paired_comparisons"]["adaptive_minus_fixed_0p050"]["total_tons"]
    confirm_az = frozen_confirmation["paired_comparisons"]["adaptive_minus_zero_wait"]["total_tons"]
    confirm_audit = frozen_confirmation["independent_audit"]
    abstract_formula_pct = res["main_results"]["layer12_adaptive"]["provenance_pct"]["formula_fallback"]
    confirm_fixed_pct = 100.0 * confirm_af["mean"] / confirm_s["fixed_0p050"]["total_tons_mean"]
    confirm_zero_pct = 100.0 * confirm_az["mean"] / confirm_s["zero_wait"]["total_tons_mean"]
    abstract = (
        "This study evaluates a complete dispatch policy built around guarded micro-batch waiting under centralized assignment. "
        "An oracle clearing rule releases asynchronous requests to a shared minimum-cost-flow (MCF) model after state-of-charge (SOC), return, and shift-end checks. "
        f"The simulator uses an anonymized field-derived road network reconstructed from 22,861,557 GPS observations. In the initial viewed-holdout adaptive runs, {abstract_formula_pct:.1f}% of traveled distance used formula-completed speed and SOC values. "
        "After exploratory development, a locked protocol compared the complete adaptive clearing-and-repair policy with 0.050-min fixed clearing and zero-wait clearing on 20 independent paired seeds. "
        f"The adaptive policy transported {fmt(abs(confirm_af['mean']),0)} t less than fixed clearing ({confirm_fixed_pct:.3f}%; marginal, unadjusted 95% CI {fmt(confirm_af['ci95_low'],0)} to {fmt(confirm_af['ci95_high'],0)} t) and {fmt(abs(confirm_az['mean']),0)} t less than zero-wait clearing ({confirm_zero_pct:.3f}%; marginal, unadjusted 95% CI {fmt(confirm_az['ci95_low'],0)} to {fmt(confirm_az['ci95_high'],0)} t). "
        "Holm adjustment was applied to the two tests, and both adjusted p-values were below 0.001. The adaptive policy shifted delay from swap queues toward loading queues and dispatch hold without increasing output. "
        f"A separate consistency replay of all 60 serialized logs found no specified feasibility or time-closure violation; {confirm_audit['total_post_assignment_repairs']} action replacements occurred before commitment. "
        "The result is conditional on one configured scenario and the retained assignment graph. The complete adaptive clearing-and-repair policy did not outperform short or zero-wait controls, and baseline choice can reverse an apparent benefit."
    )
    r = p.add_run(abstract); set_run_font(r); style_paragraph(p, first_line=False)
    p = doc.add_paragraph(); r = p.add_run("Keywords—"); set_run_font(r, bold=True)
    r = p.add_run("autonomous haul truck, battery-electric mining, fleet dispatching, minimum-cost flow, dynamic batching, discrete-event simulation, state of charge"); set_run_font(r)
    style_paragraph(p, first_line=False)

    add_heading(doc, "1. Introduction and Related Work")
    add_body(doc, "Haulage links extraction, loading, dumping, and energy replenishment. A productive-looking assignment can create a queue elsewhere or leave a battery-electric truck without a safe swap route. Dispatching is therefore repeated coordination among production, queues, vehicle energy, and the time remaining in the shift.")
    add_body(doc, "Classical mine fleet systems separate flow planning from real-time assignment [1]. Optimization-based policies represent target flows and queues, but detailed time-indexed models are difficult to solve at operating speed [2]. Multi-stage and multiple-objective formulations therefore use heuristics or repeated short-horizon optimization [3,4]. They commonly aggregate travel and treat each newly available vehicle as an immediate decision event.")
    add_body(doc, "Autonomous haulage permits finer coordination through joint trip-speed optimization, conflict-free scheduling, and rolling-horizon road models [5–7]. Reinforcement-learning dispatchers address uncertainty [8–10], but reward penalties alone need not guarantee energy feasibility. For a battery-electric truck, an infeasible assignment may prevent completion of the task chain.")
    add_body(doc, "The present work addresses a different but related coordination decision: when a centralized dispatcher has enough requests to solve a joint assignment. Immediate dispatch avoids batching delay but offers little opportunity to distribute trucks across competing resources. A fixed window exposes more matching combinations, but it holds early requests even when another arrival is unlikely to improve the assignment. Dynamic-batching theory identifies this waiting-versus-scale tradeoff in online services [11]. Mine dispatch research usually fixes the rolling interval or decision epoch, however, rather than adapting the clearing time to resource pressure, vehicle energy, and the shift horizon.")
    add_body(doc, "The shared assignment foundation uses OR-Tools SimpleMinCostFlow [12]. Mine-dispatch reviews cover rule-based and computer-assisted strategies [13,14]. Recent models add production targets, robust truck–shovel allocation, short-term scheduling, and stochastic predictive control [15–18]. Shift-change studies show that the remaining horizon changes assignment value [19], but these works do not resolve when to clear an asynchronous request batch.")
    add_body(doc, "Low-carbon, multi-agent, IoT, and benchmarking studies broaden dispatch objectives but retain dependence on simulator fidelity and constraint design [20–26].")
    add_body(doc, "Battery swapping adds a discrete service commitment to this literature. Recent studies address battery-swapping truck schedules and charging-station coordination [27,28]. Vehicle-level energy prediction can improve route estimates when observations are sparse [29], and state-of-charge (SOC)-dependent charging models show that station schedules interact with arrival energy [30]. These findings motivate explicit swapping resources and SOC feasibility. Direct calibration coverage is reported separately from inference and formula completion in this study.")
    add_body(doc, "We evaluate the complete implementation of a guarded adaptive clearing layer above a centralized minimum-cost-flow dispatcher. The study is an oracle benchmark in one configured scenario. Real map and GPS records support the road model, while operating semantics and facility capacities remain explicit scenario assumptions. Complete tabulation does not imply complete empirical calibration.")
    add_body(doc, "The study makes three methodological and evidential contributions. First, each segment query carries a provenance label, which is audited by simulated travel distance. Second, transport-chain and projected-return tests screen arcs before assignment; committed calendars, post-assignment rechecks, and a separate consistency replay audit the realized schedules. Third, the present contribution—a guarded oracle clearing heuristic—is evaluated against short-window, zero-wait, and two-factor assignment-graph controls. A locked 20-seed confirmation is separated from exploratory development and uses multiplicity-adjusted paired tests.")
    add_body(doc, "Figure 1 summarizes the evidence-to-audit pipeline. Figure 2 isolates the clearing decision from the shared assignment layer.")
    add_figure(doc, args.figures / "fig1_framework.png", 1, "Data-to-audit workflow. Feasibility masks precede minimum-cost-flow assignment; accepted services are then serialized on resource clocks.", width_cm=14.0)
    add_figure(doc, args.figures / "fig2_adaptive_clearing.png", 2, "Guarded clearing logic for asynchronous requests. Return, window, and SOC guards precede forced minimum-size admission; the opportunity-cost test applies thereafter.")

    add_heading(doc, "2. Data-Traceable Mine and Energy Model")
    add_heading(doc, "2.1 Road-network reconstruction and map matching", 2)
    add_body(doc, "The case-study environment uses an anonymized high-definition resource map and two batches of historical vehicle trajectories. The combined telemetry contains 13,998 tasks and 22,861,557 GPS points. Lane geometry is divided into 5,710 segments of approximately 30 m. Points below 0.5 m/s are excluded from movement matching. A 60 m spatial index supplies candidates, and the nearest segment is accepted within 25 m. Under these rules, 11,771,322 of 13,149,314 moving points match the network, giving a moving-point match rate of 89.52%. At least one point is associated with 3,353 segments. Observed trajectories provide 176,312 directed transitions. Four apparent gaps in static successor data lacked trajectory support and were not inserted as connectors.")
    add_body(doc, "Coordinates are transformed to a normalized local coordinate frame for publication. Facility names and geographic axes are suppressed. Direction and grade remain because opposite directions on the same geometric segment can have different travel and energy characteristics. Figure 3 shows the strongest available source at the segment level. Table 1 reports the finer query-row provenance used by the simulator.")
    add_heading(doc, "2.2 Segment-level travel and SOC queries", 2)
    add_body(doc, "For segment s, direction d, truck type v, and payload state ℓ, the model returns speed u, travel time τ, nonnegative SOC consumption ΔSOC, a mutually exclusive provenance source, and a categorical evidence tier. The four sources are GPS-speed/task-SOC allocation, reverse-direction inference, payload-state inference, and formula fallback. Truck-class scaling occurs inside the selected source row and therefore is not a fifth source category. The evidence tier is not a probability and is not used by the dispatcher. The ordered query is")
    add_equation(doc, "Q(s,d,v,ℓ) = (u, τ, ΔSOC, source, evidence tier)", 1)
    add_body(doc, "Direct speed calibration has first priority. GPS supplies segment speeds, while task-level telemetry supplies start-to-end SOC change per kilometer. That aggregate SOC statistic is allocated to matched segment–direction–task–payload groups with at least 20 observations and then mapped to the two truck classes. The allocation conserves the observed task-level loss across the matched chain, but it does not identify physical segment-level consumption; these rows are aggregate-derived estimates rather than independently calibrated segment SOC. Missing rows follow a fixed hierarchy: reverse-direction inference with grade adjustment, same-direction payload inference, truck-class scaling, and formula fallback. Let g⁺=max(g,0), g⁻=min(g,0), and C(x;l,u)=min(u,max(l,x)). Formula speed is C(31−1.15g⁺+0.55|g⁻|;10,42) km/h when empty and C(23−1.70g⁺+0.55|g⁻|;8,42) when loaded. Formula SOC rate is max(0.18, b+a g⁺−r|g⁻|) %/km, with (b,a,r)=(0.72,0.018,0.008) empty and (3.15,0.045,0.012) loaded; the 60-t class multiplies b by 0.92. All 5,710×2×2×2 combinations are populated, producing 45,680 rows.")
    add_body(doc, "For executable completion, let Δg be target minus source grade, aᵤ=1.2 loaded or 0.8 empty, aᵣ=0.025 loaded or 0.012 empty, and L=8 loaded or 10 empty. Reverse inference uses u=C(u₀−aᵤmax(Δg,0)+0.35max(−Δg,0);L,45) and r=max{0.15,r₀[1+aᵣmax(Δg,0)][1−min(0.006max(−Δg,0),0.12)]}.")
    add_body(doc, "Loaded-from-empty inference uses u=C[u₀(0.76−min(0.012g⁺,0.16));8,45] and r=max[0.15,r₀(4+0.08g⁺)]. Empty-from-loaded uses u=C[u₀(1.22+min(0.006|g⁻|,0.10));10,45] and r=max(0.15,0.24r₀). Truck scaling multiplies (u,r) by (1.03,0.92) for 60 t and (0.98,1.08) for 100 t, then clamps u to [8,45]. The archived builder implements this order exactly.")
    add_body(doc, "Each table row stores both the per-kilometer rate and the length-integrated segment loss. The simulator reads the latter once; route ΔSOC is the sum of segment losses, so length is not applied twice. The model records kWh/km as configured pack energy multiplied by the SOC rate and divided by 100, while state evolution uses SOC percentage points. The nonnegative floor excludes regenerative SOC gains. Reverse-direction inheritance and every formula coefficient are scenario assumptions, not validated physical laws. No held-out map-matching, travel-time, or SOC-error study is available, so policy effects remain conditional on this mixed-source table.")
    counts = model["metadata"]["source_counts"]
    add_table(doc, 1, "Data coverage and query-table provenance.",
              ["Quantity", "Value", "Interpretation"], [
                  ["Tasks", "13,998", "Combined field telemetry"],
                  ["GPS observations", "22,861,557", "Raw position records"],
                  ["Moving-point match rate", "89.52%", "11,771,322 / 13,149,314"],
                  ["Road segments", "5,710", "Approx. 30 m segmentation"],
                  ["GPS speed/task-SOC rows", f"{counts.get('gps_calibrated',0):,}", "GPS speed; aggregate-derived SOC"],
                  ["Direction-inferred rows", f"{counts.get('reverse_direction_inferred',0):,}", "Related direction"],
                  ["Payload-inferred rows", f"{counts.get('payload_state_inferred',0):,}", "Related load state"],
                  ["Formula-fallback rows", f"{counts.get('formula_fallback',0):,}", "Scenario-formula completion"]],
              widths=[4.3, 3.0, 8.0])
    add_figure(doc, args.figures / "fig3_network_support.png", 3, "Anonymized road network by strongest data source, configured facilities, and a swap-station inset.", width_cm=17.0)
    add_body(doc, "The two segment counts describe different filters. A total of 3,353 segments receive at least one moving-point match. Calibration then retains only segment–direction–task–payload groups with at least 20 observations; those retained groups cover 2,800 segments. Inferred rows occur only on a segment that already has a calibrated state, so Figure 3 needs no separate inference-only class. The other 2,910 segments are formula-only. Table 2 separates these field-derived inputs from scenario assumptions.")
    add_table(doc, 2, "Boundary between field-derived evidence and scenario assumptions.",
              ["Model element", "Basis", "Claim boundary"], [
                  ["Road geometry", "Anonymized resource map", "Field-derived topology and grade"],
                  ["Travel and SOC states", "GPS, aggregate allocation, inference, formula", "Mixed support; no held-out error claim"],
                  ["Task and payload semantics", "Route direction and facility proximity", "Inferred scenario semantics"],
                  ["Fleet and facilities", "100 trucks; modeled loaders and swap stations", "Experimental capacities, not field census"],
                  ["Service times and inventory", "Configured distributions and battery clocks", "Scenario assumptions"],
                  ["Historical validation", "Not performed", "No dispatch replay or deployment claim"]],
              widths=[4.2, 6.0, 5.2])

    add_heading(doc, "3. Dispatching Problem Formulation")
    add_heading(doc, "3.1 State, actions, and event evolution", 2)
    add_body(doc, "The simulated shift lasts 1,260 min. The fleet contains 60 100-t trucks and 40 60-t trucks. All trucks start parked and available at time zero. Initial SOC follows a repeating 94.0%, 95.5%, 97.0%, and 98.5% pattern with no jitter. The four coal loaders have nominal service times 4.20, 4.55, 4.90, and 5.25 min. The six spoil loaders use 4.45, 4.80, 5.15, 5.50, 4.45, and 4.80 min. Each single-server loader starts with an empty calendar, and each service draw is triangular within ±10% of its nominal value. Coal and spoil loads go to their respective parallel-service dumps; unloading takes 3.0 and 2.3 min. Five single-bay swap stations start available, each with five full packs; a swap takes 9 min and a discharged pack becomes available after 60 min. Parking is the common return destination. A trip contributes its truck's nominal 100- or 60-t payload only when dumping finishes by 1,260 min.")
    add_body(doc, "The scenario is an unconstrained cyclic-throughput problem. Every truck may serve every loader, loader material fixes the coal or spoil dump, and loaders remain productive throughout the shift apart from their service calendars. There are no blending constraints, production targets, material depletion, or demand balance. These semantics and capacities are experimental assumptions rather than a field census.")
    add_body(doc, "Trucks move through dispatch waiting, empty travel, loading queue, loading, loaded travel, unloading, swapping queue, swapping, and return states. Routes are shortest-time paths for the truck type and load state. Road time and SOC consumption are deterministic table lookups. Waiting, loading, unloading, and swapping consume no SOC in this configured model; a completed swap resets SOC to 100%. Dump service is parallel and therefore has zero queueing, although the inherited objective retains a dump-wait term that is inactive here. Loading time is the only stochastic factor.")
    add_body(doc, "When truck i becomes available at time t, a transport candidate specifies a loader and its material-specific dump; a swap candidate specifies a reachable station slot. Return and hold are fallback outcomes rather than general production competitors. A private direct-return task is exposed only when the candidate-generation rules in Section 3.3 permit it. Hold has no MCF arc and is used only when no feasible swap or return remains. The dispatcher sees current vehicle state and previously committed work. It cannot see draws for uncommitted services. Positive-window clearing nevertheless reads sampled completion times for committed chains; this is oracle information.")
    add_heading(doc, "3.2 Projected energy and shift-end feasibility", 2)
    add_body(doc, "A transport candidate is admitted only if the truck can reach the loader, complete the loaded trip, and has a projected post-dump route to parking, directly or through swapping. Let P(a) contain the empty route to the loader and the loaded route to the dump. For current charge SOC(i,t), the transport-chain test is")
    add_equation(doc, "SOC(i,t) − ∑ e∈P(a) ΔSOC(e) ≥ 21.581%,   ΔSOC(e)≥0", 2)
    add_body(doc, "The transport reserve is applied after the loader-to-dump chain; return energy is tested separately. A direct return to parking must finish by 1,260 min, with arrival SOC of at least 21.581%. Otherwise, the snapshot test requires arrival at a swap station with at least 19% SOC, a bay and pack predicted to be available, and parking after swapping by 1,260 min. A direct swap action uses the same 19% arrival and shift-end tests. Preventive swapping begins below 50%, and forced swapping below 31.264%. The displayed precision reproduces inherited configuration values; these thresholds are scenario parameters, not measured battery-health limits.")
    add_body(doc, "A projected swap used only to certify a transport candidate is not reserved at transport commitment. Another truck can change that future calendar. Feasibility is therefore checked again whenever the truck next becomes eligible, and an infeasible assigned action is replaced before commitment. The 60-run consistency replay found no unsafe or late final trajectory, but this empirical result is not a structural guarantee for an unmodeled scenario. Same-batch resource serialization is not re-optimized jointly.")
    add_body(doc, "All SOC and time checks use double-precision route-table values without intermediate rounding. Segment SOC losses are summed in route order. A margin is feasible when value+10⁻⁹ is at least its threshold; a completion is on time when finish≤1,260+10⁻⁹ min. Reported margins are rounded only after the check. This numerical tolerance explains why the minimum replayed swap-arrival margin can be close to zero.")
    add_heading(doc, "3.3 Committed resource calendars and joint assignment", 2)
    add_body(doc, "Loader availability, swap-bay availability, and full-battery ready times form committed resource calendars. Candidate costs use the predicted wait implied by these clocks. Realized scheduling enforces start time as the later of arrival and resource availability, which prevents double booking. A separate reservation list supports snapshots and audits; it is not itself a constraint, and the model does not reserve road capacity.")
    add_body(doc, "All assignment costs are minute-equivalent scores before multiplication by 1,000. For transport slot j at loader ℓ and swap slot q at station s, the implemented costs are")
    add_equation(doc, "C[H] = T[H] + 1.009L + 1.150D + 0.040I[L] − 0.045S − 0.038p + jκ", 3)
    add_equation(doc, "C[B] = T[B] + W[B] + 1.621I[B] + 4 + 9q + 461.848h", 4)
    add_body(doc, "Here j and q are zero-based slot indices; bracketed H, B, and L label haul, battery-swap, and loader terms. T[H] is empty travel + L + loading + loaded travel + D + unloading; L and D then add queue prices. Loading is the 1.10-times-nominal feasibility bound; the triangular draw occurs only after commitment. L=max(0, loader availability−arrival), while D=0 because dumps are parallel. I[L]=max(0,nℓ−mean(nℓ)) at the decision epoch. S=min(SOCrem,50), where SOCrem is projected post-dump SOC after both route losses; p is payload; and κ is loader-slot price. T[B] is station travel; W[B]=max[0,max(bay availability, earliest full-pack ready)−arrival]; I[B]=max(0,ns−mean(ns)); and h=max(0,19−arrival SOC). Means span ten loaders or five stations. Hard screening makes h zero. The main graph sets κ=0; the priced sensitivity uses nominal loader service time. Times are minutes, p is tonnes, I is jobs, and SOC terms are percentage points. The negative terms are minute-equivalent rewards; 4 is an inherited intercept, and 9q also equals bay occupation. These values were not retuned.")
    add_body(doc, "For chunk B, Jp(i) contains retained feasible haul and swap keys plus any permitted private return key; U is their union. Let d=max(0,b−|U|), D={d1,…,dd} be shared unit-capacity dummy keys, and A(i)=Jp(i)∪D. Binary x(i,k) exists only for k∈A(i). The integer cost c(i,k) is CPython round(1000C[H]) for haul, round(1000C[B]) for swap, round(1000Treturn) for a private return, and round(1000M) for a dummy, where M=10⁶. The joint assignment solves")
    add_equation(doc, "minₓ  ∑ i∈B ∑ k∈A(i)  c(i,k) x(i,k)", 5)
    add_equation(doc, "∑ k∈A(i) x(i,k)=1 (i∈B);  ∑ i:k∈A(i) x(i,k)≤1 (k∈U∪D)", 6)
    add_body(doc, "The collector can accumulate 100 simultaneous requests, but configured MCF chunks contain at most 20. Active-until is zero initially and thereafter equals completion of the latest committed transport, swap, or return. Requests are sorted by (SOC, active-until, truck identifier). Consecutive chunks are committed at the same timestamp, so later chunks see updated resource clocks. A b-truck chunk gives each loader min(8, ceiling(b/10)+2) indexed tasks and each station ceiling(b/5)+2 tasks. At b=20, these rules can generate up to 40 transport and 30 swap nodes when both action classes are eligible. Stable sorting ranks unrounded float cost, preserving scenario loader or station order and then ascending slot index; the main graph retains at most 12 transport and eight swap arcs per truck. Loader slot position has no added cost.")
    add_body(doc, "The network has a source with supply b, truck nodes, unit-capacity keys, and a sink with demand b. Absent arcs encode infeasibility. Every truck connects to every dummy; M=10⁶ is the pre-scaling minute-equivalent penalty, hence solver cost 10⁹. If d=0 but Hall's condition fails, OR-Tools is non-OPTIMAL and invalidates the run; this did not occur. OPTIMAL applies only to one retained chunk graph, including dummies, not to all requests, the unpruned graph, or the shift.")
    add_body(doc, "A dummy-selected truck is resolved outside the MCF objective. The dispatcher recomputes the cheapest feasible slot-zero swap across stations. If none exists, it tests direct return; if that is infeasible, it records safe-stop hold. Swap bids reapply route, 19% arrival-SOC, bay/pack, and shift-end return tests. Dummy resolution bypasses the preventive and forced SOC triggers but not these checks. It is logged as an ordinary physical action, not a solver-backend fallback or post-assignment replacement; a later failed commitment recheck is counted as a replacement. The retained-graph MCF cost therefore is not the objective value of the realized dummy-resolution policy.")
    add_body(doc, "Return is not a general competing production arc. Below the forced-swap threshold, only feasible swap arcs are generated; a private return node with direct-travel-time cost is exposed only if no swap survives. Otherwise, return is exposed only when no transport candidate survives. At time zero, feasible transport arcs therefore prevent a zero-duration parking return from entering the graph. Hold has no MCF cost because it is absent from the graph.")
    t0_pruned = initial_epoch_records[("pruned", "adaptive")]["time_zero_action_counts"]
    t0_expanded = initial_epoch_records[("expanded", "adaptive")]["time_zero_action_counts"]
    add_body(doc, f"A post-review diagnostic used seed {initial_epoch['seed_label']} to inspect the initial epoch; it was not inferential. All policies formed five 20-request chunks. In the retained graph, each assigned {t0_pruned.get('transport', 0)} trucks to transport and dummy-resolved {t0_pruned.get('swap', 0)} high-SOC trucks to swaps, eight per chunk, because only 12 transport keys survived the common top-k lists. The swaps were outside the SOC-triggered candidate set; trucks re-entered service afterward. With top-k=1,000, every policy assigned {t0_expanded.get('transport', 0)} trucks to transport and none to swap. This artifact motivates Section 6.5 and is not an operational recommendation.")
    add_body(doc, "The indexed task nodes are assignment placeholders, not advance reservations. With κ=0, same-loader slots have equal candidate cost; station slots differ by 9q. After the MCF solution, trucks are processed in the order described below. The current loader clock determines actual within-batch arrival and queueing. At a station, the later of the bay clock and the earliest full-pack-ready time determines service; the selected pack is then removed and its discharged replacement receives a 60-min ready time. These updates are visible to every later commitment in the batch.")
    add_body(doc, "Accepted assignments are committed sequentially in ascending (SOC, active-until time, truck identifier) order. Before each transport or swap commitment, feasibility is recomputed against clocks updated by earlier commitments. On failure, the dispatcher chooses the lowest-cost currently feasible swap; if none exists, it chooses a feasible direct return; if neither exists, it records a hard-constraint violation and places the truck in a safe-stop state. The remaining MCF assignments are not recomputed. The replacement can therefore change the realized action relative to the MCF solution and alter later truck states.")
    add_body(doc, "This serial replacement is part of the realized policy. Differences among clearing rules cannot be attributed to batch waiting alone when replacement rates differ. The confirmation therefore reports replacements by policy and transition type. Reported queues are realized from the committed schedule, not read from the objective.")
    add_body(doc, "OR-Tools SimpleMinCostFlow receives the integer costs above. Any non-OPTIMAL status invokes an instrumented alternative backend and invalidates the result package. Across all reported experimental artifacts, 1,199,736 OR-Tools calls and zero backend-fallback calls were recorded. This counter excludes dummy resolution. Truck nodes follow chunk order; task nodes follow first-seen bid order. Equal scaled costs inherit arc-insertion order, with no tie perturbation. Equal dummy-resolution bids select the first station in scenario order using unrounded cost. Policies share the assignment model within each graph variant; only clearing timing differs.")

    add_heading(doc, "4. Opportunity-Cost-Based Adaptive Micro-Batching")
    add_heading(doc, "4.1 Event-calendar clearing decision", 2)
    add_body(doc, "The heap contains only dispatch-eligibility events, not intermediate travel or service events. When an assignment is executed, its complete travel/service chain is immediately committed to trace and resource calendars. The job-indexed loading draw is sampled at that commitment, the truck's projected end state is stored, and one next-eligibility event is inserted at the committed completion time. Thus every heap timestamp and projected truck state are known before that event is processed. A field dispatcher would not know a stochastic service completion this early; the look-ahead is oracle information.")
    add_body(doc, "Let t1 be the earliest eligibility time and t(B) the latest admitted time. The collector pops the first event, peeks at the next (time, insertion-sequence) pair, and discards only events beyond 1,260 min. An admitted candidate is popped once; a rejected candidate remains at the heap head for the next batch. No intervening physical transition is skipped because those activities were already committed when their eligibility events were created. Earlier batch members receive dispatch-hold traces from their own eligibility time to t(B). The solver then uses their stored projected locations and SOC at t(B), commits new chains, and inserts new eligibility events. Simultaneous events retain insertion order. The fixed horizon is therefore an admission bound, not a timer-only delay.")
    add_body(doc, "If scheduled request j becomes available at t(j), admitting it adds the following hold to trucks already in the batch:")
    add_equation(doc, "ΔH(B,j) = |B| max(0, t(j) − t(B))", 7)
    add_body(doc, "The units are truck-minutes. The expression measures the cost of waiting, not solver runtime. Solver time, facility queues, explicit hold actions, and dispatch hold remain separate accounting categories.")
    add_heading(doc, "4.2 Bounded coordination-value proxy", 2)
    add_body(doc, "The rule compares marginal hold with a bounded coordination-value proxy. The proxy is constant up to the target batch size and decreases only after that size is exceeded. It is not a candidate-specific estimate of assignment improvement:")
    add_equation(doc, "V(B,t) = θ [1 + λρ(t)] min(1, m*/|B|)", 8)
    add_body(doc, f"Here θ is the base value, λ scales resource pressure ρ(t), and m* is the target size. At current batch time t(B), each loader delay is max(0, available−t(B)); each station delay is max[0, max(bay available, earliest full-pack ready)−t(B)]. Their mean is divided by 10 min and capped at 2. The three screened (minimum size, target size, θ) vectors were (3,7,1.2), (4,8,1.2), and (2,6,0.6), with five-seed mean tonnages 214,340, 214,468, and 215,000 t. The selected vector uses W₁={cfg['batch_window_min']:.1f} min, minimum size {cfg['adaptive_min_batch_size']}, m*={cfg['adaptive_target_batch_size']}, θ={cfg['coordination_value_truck_min']:.1f} truck-min, and λ={cfg['congestion_value_weight']:.2f}. Selection was lexicographic: internal feasibility, mean tonnage, facility queue, then dispatch hold. The three-vector screen limits inference to this selected rule.")
    add_heading(doc, "4.3 Urgent and end-of-shift clearing", 2)
    add_body(doc, f"If a truck already in the batch is within {cfg['urgent_soc_margin_pct']:.0f} percentage points of the forced-swap threshold, additional wait is limited to {cfg['urgent_max_wait_min']:.1f} min. Near shift end, the permitted window contracts from W₁={cfg['batch_window_min']:.1f} min to W₀={cfg['endgame_min_window_min']:.2f} min as remaining time enters horizon H:")
    add_equation(doc, "W(t) = W₀ + (W₁ − W₀) min[1, (T − t)/H]", 9)
    add_body(doc, f"Here W₀={cfg['endgame_min_window_min']:.2f} min is the minimum window, W₁={cfg['batch_window_min']:.2f} min is the maximum window, and H={cfg['endgame_horizon_min']:.0f} min is the endgame horizon. The permitted wait therefore decreases linearly near shift end. Return feasibility is checked at every proposed admission. A singleton may clear when no scheduled completion lies in the window or when an urgency, return, or endgame guard rejects the next request; otherwise requests are admitted until the selected minimum size of {cfg['adaptive_min_batch_size']} is reached.")
    add_body(doc, "The collector first pops the earliest eligibility event and initializes B. It then peeks at the next committed request j. The request is rejected if, at t(j), any member of B∪{j} lacks a feasible return plan or would violate the effective-window or SOC-waiting guard. Simultaneous events are admitted. Requests are also admitted without the proxy test while |B| remains below the minimum size. Thereafter, admission requires ΔH≤V.")
    add_body(doc, "On rejection or exhaustion, the dispatcher closes B, solves the common assignment, updates resource clocks, and resumes at the same heap head. The method is therefore a guarded minimum-size heuristic rather than a pure marginal-cost stopping rule.")

    add_heading(doc, "4.4 Feasibility boundary", 2)
    add_body(doc, "The clearing rule changes only when the shared assignment is called. A return action commits direct travel to parking; a truck already parked becomes terminal only through the fallback conditions above. An emergency hold is not temporal waiting. It records a hard-constraint failure, places the truck in a safe-stop state, and creates no new eligibility event. These semantics prevent zero-duration event loops. No learned model is trained, and the consistency replay does not establish field safety.")

    add_heading(doc, "5. Experimental Design")
    add_body(doc, "The initial exploratory comparison uses rolling dispatch, 2.1-min fixed-window MCF, and adaptive micro-batch clearing. The implementation labels are Rolling, Layer11, and Layer12; scientific labels are used in the paper. The principal locked confirmation instead compares adaptive, 0.050-min fixed, and zero-wait clearing. The centralized policies share the OR-Tools backend and road/energy table. Seeds 20260801–20260820 are independent pseudorandom Monte Carlo replicates of one fixed modeled scenario, not independent mines or operating regimes. Policies share each base seed, so pairing is at the seeded-scenario level rather than by physical trip.")
    add_body(doc, "Rolling dispatch is an immediate per-truck heuristic, not a zero-wait use of the common MCF graph. For each feasible loader it scores estimated cycle time plus 1.4 times predicted loader wait, 0.9 times dump wait, and 0.12 times positive loader-job imbalance; it selects the smallest score with construction-order tie handling. Its swap score is travel plus 1.4 times predicted station wait and 0.9 times positive station-service imbalance. It uses the same route table and projected feasibility functions but does not form a joint assignment. Rolling comparisons therefore measure both decentralized choice and batching/assignment differences; only comparisons among the MCF controls isolate clearing timing.")
    add_body(doc, "The inherited MCF coefficients and safety thresholds are stored in the versioned configuration identified by SHA-256 477f4411224ec5b734646c8136831f8f751821b493de99aa4de93ab745606d7e. Their earlier safety-first search space, stopping rule, and seed lineage are not reconstructed here, and no optimality claim is made. The adaptive configuration (SHA-256 9dc029751185482973d80d471793153cde075c6b73d3f30c4a5d8fc4d3855e7b) and the 0.050-min fixed control were selected only on seeds 20260708–20260712. Present inference is conditional on this inherited dispatcher.")
    add_body(doc, "Loading draws use CPython 3.12 random.Random, whose core generator is MT19937. The UTF-8 key 'seed:loading:loader_id:service_index' is hashed with SHA-256; the first eight digest bytes, interpreted as a big-endian integer, seed a fresh generator. Python's random.triangular(low, high, mode) then uses bounds ±10% around the loader nominal and the nominal as the mode. This construction makes a loader's indexed service stream invariant to policy execution order.")
    add_body(doc, "The initial primary contrast was adaptive versus 2.1-min fixed tonnage. That comparator later proved slow and is retained as protocol history. Marginal paired Student's t intervals use 20 seed-wise differences and 19 degrees of freedom; they are not simultaneous. Cohen's paired dz divides the mean by the difference SD. Only loading time varies.")
    add_body(doc, "A descriptive component experiment uses 20 seeds (20260901–20260920) and removes SOC urgency, resource pressure, endgame contraction, or all adaptive timing. Variants share seeds with the full rule. Nominal paired-t intervals summarize local changes, not component significance or interactions.")
    add_body(doc, "A fixed-horizon development screen evaluates 15 settings from 0 to 2.10 min on five seeds. The lexicographic rule selects 0.050 min; neighboring short windows form a broad plateau. That setting was frozen before the exploratory holdout. A separate 0.464-min comparator was chosen after observing the adaptive realized-window mean and is explicitly post hoc. Full development values remain in the result workbook.")
    add_body(doc, "A zero-wait MCF control sets W=0 in the fixed-control configuration on the same 20 holdout seeds. No parameter is fitted, but the control was motivated after viewing initial comparisons and remains exploratory.")
    add_body(doc, "Two development diagnostics probe headroom. The fixed-horizon curve has no interval because its five seeds selected the horizon. A nonimplementable best-of-two envelope takes the larger adaptive or 0.050-min tonnage for each viewed holdout seed.")
    add_body(doc, "After the exploratory analyses, a versioned confirmation protocol was locked internally at 2026-07-24T00:00:00Z. Its full SHA-256 appears in the supplementary manifest. This is an internal prospective record, not an externally timestamped preregistration. Seed labels 20261101–20261120 compare adaptive, 0.050-min fixed, and zero-wait clearing on the retained graph without tuning; the labels are identifiers rather than execution dates. The two tonnage contrasts use marginal paired 95% t intervals. Holm adjustment applies to the two-sided tests, not the intervals. The 600-t half-width target was chosen as a practical precision bound before execution.")
    execution_manifest = frozen_confirmation.get("execution_manifest", {})
    add_body(doc, f"All {execution_manifest.get('planned_runs',60)} planned runs completed without failure, substitution, or exclusion. A second deterministic execution supplied repair instrumentation; non-timing KPIs matched, and only solver wall-clock values changed. No outcome-driven analysis change was made.")
    add_body(doc, "Execution used fixed seed-major order: 0.050-min fixed, zero-wait, then adaptive. Each call created a new simulator, fleet, heap, and calendars. The route network was read-only; loading streams were indexed by seed, loader, and service number, so order cannot alter non-timing outputs.")
    add_body(doc, "Every confirmation run exports initial and final truck states, untruncated trace segments, committed reservations, and production, swap, return, and violation events. A separately implemented replay module consumes those records without calling the simulator's admission predicates. It reconstructs truck location and SOC from route queries; checks route time, transport, swap-arrival, return, and shift-end margins; tests loader and swap-bay overlap; replays five-pack station inventories with 60-min recharge; and reconciles production and swap events. The confirmation fails closed if any replay check fails. This is an internal consistency audit of serialized outputs, not a field-safety validation or an independent energy model.")
    protocol_table = add_table(doc, 3, "Experimental protocol and inference boundaries.",
              ["Item", "Setting", "Status"], [
                  ["Fleet and shift", "100 trucks; 1,260 min", "Scenario setting"],
                  ["Road input", "5,710 anonymized field-derived segments", "Field-derived geometry"],
                  ["Travel and SOC", "Frozen 45,680-row lookup table", "Mixed calibration/inference/fallback"],
                  ["Loading time", "Triangular 0.9/1.0/1.1 × baseline", "Only stochastic factor"],
                  ["Fixed-horizon screen", "15 settings from 0 to 2.10 min", "Selected 0.050 min on development seeds"],
                  ["Confirmation seed labels", "20261101–20261120", "New after internal protocol lock"],
                  ["Protocol record", "layer12_frozen_control_confirmation_202611.json", "Full SHA-256 in supplement"],
                  ["Confirmation inference", "Two marginal paired t CIs; Holm across two contrasts", "α=0.05 family; 600-t precision target"],
                  ["Serialized-log replay", "Truck, resource, battery inventory, event closure", "Separate internal implementation; not field validation"],
                  ["Solver", "OR-Tools 9.15.6755 minimum-cost flow", "Actual backend logged; fail closed"],
                  ["Excluded claims", "Deployment, global optimality, failures, congestion propagation", "Outside scope"]],
              widths=[3.5, 6.6, 5.2], keep_together=False)

    add_heading(doc, "6. Results and Discussion")
    mainr = res["main_results"]; deltas = res["paired_deltas"]
    r0, r11, r12 = mainr["rolling"], mainr["layer11_refined"], mainr["layer12_adaptive"]
    d12r = deltas["layer12_adaptive_vs_rolling"]
    d12f = deltas["layer12_adaptive_vs_layer11_refined"]
    combined_wait = res["derived"]["layer12_vs_layer11_combined_wait_min"]
    matched = res.get("matched_control")
    zero_wait = res.get("zero_wait_control")
    confirm_s = frozen_confirmation["summaries"]
    confirm_p = frozen_confirmation["paired_comparisons"]
    confirm_i = frozen_confirmation["frozen_contrast_inference"]
    confirm_r = frozen_confirmation.get("robust_confirmation_diagnostics", {})
    confirm_a = frozen_confirmation["independent_audit"]
    headroom = res.get("optimization_headroom", {})
    complexity = res.get("model_complexity_examples", {})
    diagnostics = res.get("statistical_diagnostics", {})
    throughput_diag = diagnostics.get("throughput", {})
    swap_delta = d12f["swap_queue_min"]["mean"]
    swap_change_text = (
        f"increased by {fmt(swap_delta,0)} min"
        if swap_delta >= 0
        else f"decreased by {fmt(abs(swap_delta),0)} min"
    )
    add_heading(doc, "6.1 Locked-protocol confirmation", 2)
    caf = confirm_p["adaptive_minus_fixed_0p050"]["total_tons"]
    caz = confirm_p["adaptive_minus_zero_wait"]["total_tons"]
    cwait_f = confirm_p["adaptive_minus_fixed_0p050"]
    cwait_z = confirm_p["adaptive_minus_zero_wait"]
    add_body(doc, f"The locked-protocol experiment completed all 60 planned runs without tuning. Mean transported tonnage was {fmt(confirm_s['fixed_0p050']['total_tons_mean'],0)} t for fixed 0.050-min clearing, {fmt(confirm_s['zero_wait']['total_tons_mean'],0)} t for zero-wait clearing, and {fmt(confirm_s['adaptive']['total_tons_mean'],0)} t for adaptive clearing. Adaptive minus fixed was {fmt(caf['mean'],0)} t (marginal 95% CI {ci_text(caf)} t; Monte Carlo standard error, MCSE={fmt(caf['mcse'],1)} t; paired standardized effect={fmt(caf['paired_standardized_effect_dz'],2)}). Adaptive minus zero-wait was {fmt(caz['mean'],0)} t (marginal 95% CI {ci_text(caz)} t; MCSE={fmt(caz['mcse'],1)} t; paired standardized effect={fmt(caz['paired_standardized_effect_dz'],2)}). Both interval half-widths met the 600-t precision target.")
    add_body(doc, f"The two-sided Holm-adjusted p-values were {confirm_i['adaptive_minus_fixed_0p050']['holm_adjusted_p']:.6f} and {confirm_i['adaptive_minus_zero_wait']['holm_adjusted_p']:.6f}, respectively. Relative to the respective control mean, the estimated losses were {100*caf['mean']/confirm_s['fixed_0p050']['total_tons_mean']:.3f}% and {100*caz['mean']/confirm_s['zero_wait']['total_tons_mean']:.3f}%. These tests address Monte Carlo loading-time variation in one configured scenario; they do not average over mines, demand regimes, or input-model uncertainty.")
    if confirm_r:
        rf = confirm_r["adaptive_minus_fixed_0p050"]
        rz = confirm_r["adaptive_minus_zero_wait"]
        add_body(doc, f"Paired-difference checks resampled the 20 seed-wise differences with replacement. Percentile intervals from {rf['bootstrap_replicates']:,} MT19937 replicates, using seeds {rf['bootstrap_seed']} and {rz['bootstrap_seed']}, were [{fmt(rf['bootstrap_percentile_ci95_low'],0)}, {fmt(rf['bootstrap_percentile_ci95_high'],0)}] t and [{fmt(rz['bootstrap_percentile_ci95_low'],0)}, {fmt(rz['bootstrap_percentile_ci95_high'],0)}] t. Exhaustive two-sided sign-flip enumeration gave p-values {rf['exact_sign_flip_two_sided_p']:.6f} and {rz['exact_sign_flip_two_sided_p']:.6f} under a symmetry and sign-exchangeability assumption. The computation is exact conditional on that assumption. The paired standard deviations were {fmt(rf['paired_sd'],1)} and {fmt(rz['paired_sd'],1)} t.")
    add_body(doc, f"Relative to fixed clearing, adaptive clearing added {fmt(cwait_f['load_queue_min']['mean'],0)} loading-queue truck-min, reduced swap queue by {fmt(abs(cwait_f['swap_queue_min']['mean']),0)} truck-min, and added {fmt(cwait_f['dispatch_hold_min']['mean'],0)} dispatch-hold truck-min. Combined facility queue and hold changed by {fmt(cwait_f['combined_wait_min']['mean'],0)} truck-min with interval {ci_text(cwait_f['combined_wait_min'])}. Relative to zero-wait clearing, loading queue increased by {fmt(cwait_z['load_queue_min']['mean'],0)} truck-min, swap queue decreased by {fmt(abs(cwait_z['swap_queue_min']['mean']),0)} truck-min, and dispatch hold increased by {fmt(cwait_z['dispatch_hold_min']['mean'],0)} truck-min. The rule redistributed waiting but did not produce a net throughput gain.")
    margins = confirm_a["minimum_margins_across_runs"]
    repair_diag = confirm_a.get("repair_breakdown_by_policy", frozen_confirmation.get("repair_diagnostics", {}))
    add_body(doc, f"The separate consistency replay passed all 60 serialized logs. The minimum replayed SOC was {fmt(margins['minimum_soc_pct'],5)}%; the minimum transport-reserve, swap-arrival, and return margins were {fmt(margins['minimum_transport_reserve_margin_pct'],5)}, {fmt(margins['minimum_swap_arrival_margin_pct'],5)}, and {fmt(margins['minimum_return_margin_pct'],5)} percentage points. The replay detected no violations in truck timelines, loader or swap-bay calendars, battery inventories, event closure, or shift-end returns.")
    add_body(doc, f"The dispatcher performed {confirm_a['total_post_assignment_rechecks']:,} post-assignment checks and made {confirm_a['total_post_assignment_repairs']} replacements. Counts were {repair_diag['fixed_0p050']['repairs']} for fixed, {repair_diag['zero_wait']['repairs']} for zero-wait, and {repair_diag['adaptive']['repairs']} for adaptive clearing. Of the adaptive replacements, {repair_diag['adaptive']['breakdown'].get('transport_recheck_infeasible->return',0)} changed a transport assignment to return. This imbalance is material because return terminates production for that truck. The confirmed throughput differences therefore describe the complete clearing-and-serialization policies; they do not identify a causal effect of waiting alone.")

    add_heading(doc, "6.2 Initial comparison and exploratory diagnostics", 2)
    add_body(doc, f"In the initial 20-seed comparison, rolling dispatch transported a mean of {fmt(r0['total_tons'],0)} t per shift, fixed 2.1-min MCF transported {fmt(r11['total_tons'],0)} t, and adaptive clearing transported {fmt(r12['total_tons'],0)} t. Adaptive clearing exceeded the 2.1-min setting by {fmt(d12f['total_tons']['mean'],0)} t (95% CI {ci_text(d12f['total_tons'])} t). This result motivated a stricter comparison against short fixed horizons rather than supporting a benefit from adaptive waiting.")
    if matched:
        tuned = matched["paired_comparisons"]["layer12_vs_tuned_fixed"]["metrics"]
        meanmatched = matched["paired_comparisons"]["layer12_vs_matched_0p464_fixed"]["metrics"]
        tuned_summary = matched["holdout_summaries"]["tuned_fixed"]
        nominal_summary = matched["holdout_summaries"]["matched_0p464_fixed"]
        add_body(doc, f"Development screening selected a {matched['selected_window_min']:.3f}-min horizon. On the viewed holdout seeds, adaptive clearing transported {fmt(abs(tuned['total_tons']['mean']),0)} t less than this control (95% CI {ci_text(tuned['total_tons'])} t) and {fmt(abs(meanmatched['total_tons']['mean']),0)} t less than the post-hoc nominal 0.464-min comparator (95% CI {ci_text(meanmatched['total_tons'])} t). These exploratory results show that the earlier gain depended on an overly long fixed baseline.")
    if zero_wait:
        zero_summary = zero_wait["holdout_summary"]
        zero_delta = zero_wait["paired_vs_adaptive"]["metrics"]
        fixed_zero = zero_wait.get("fixed_0p050_minus_zero_wait", {})
        fixed_zero_text = f" The selected 0.050-min control differed from zero-wait by {fmt(fixed_zero['mean'],0)} t (nominal 95% CI {ci_text(fixed_zero)} t)." if fixed_zero else ""
        add_body(doc, f"A post-analysis shared-backend zero-wait control transported {fmt(zero_summary['total_tons_mean'],0)} t per shift. Adaptive clearing transported {fmt(abs(zero_delta['total_tons']['mean']),0)} t less (nominal 95% CI {ci_text(zero_delta['total_tons'])} t).{fixed_zero_text} Because these outcomes were already viewed, they are descriptive only.")
    add_body(doc, f"Against the 2.1-min baseline, adaptive clearing reduced dispatch hold by {fmt(abs(d12f['dispatch_hold_min']['mean']),0)} truck-min but increased loading queue by {fmt(d12f['load_queue_min']['mean'],0)} truck-min; swap queue {swap_change_text.replace(' min', ' truck-min')}. The mechanism therefore shifted waiting between the dispatcher and facilities rather than uniformly removing it.")
    add_body(doc, "Table 4 and Figure 4 report the locked-protocol experiment. Figure 5 separates physical queues from dispatch hold. Table 5 retains the initial and exploratory comparisons to show how the apparent conclusion changed with the baseline.")
    main_rows = []
    for key, label in (("fixed_0p050", "Fixed 0.050 min"), ("zero_wait", "Zero-wait MCF"), ("adaptive", "Adaptive")):
        v = confirm_s[key]
        main_rows.append([label, fmt(v["total_tons_mean"],0), fmt(v["completed_trips_mean"],2), fmt(v["load_queue_min_mean"],1), fmt(v["swap_queue_min_mean"],1), fmt(v["dispatch_hold_min_mean"],1), fmt(v["minimum_soc_pct_mean"],3)])
    add_table(doc, 4, "Seed means from the locked-protocol experiment (20 paired seeds). Queue and hold values are truck-min per shift.",
              ["Policy", "Tonnage (t)", "Trips", "Load queue (truck-min)", "Swap queue (truck-min)", "Dispatch hold (truck-min)", "Minimum SOC (%)"], main_rows,
              widths=[2.6,2.1,2.1,2.45,2.45,2.4,2.0])
    add_figure(doc, args.figures / "fig4_main_results.png", 4, "Locked-protocol throughput means and 20 seed-wise paired differences. Lines show marginal paired-t 95% confidence intervals. Holm adjustment applies to the two tests; positive differences favor adaptive clearing.", width_cm=17.0)
    add_figure(doc, args.figures / "fig5_waiting_and_batching.png", 5, "Locked-protocol waiting-time decomposition and observed micro-batch behavior.", width_cm=17.0)

    add_heading(doc, "6.3 Clearing behavior, computation, and provenance", 2)
    add_body(doc, f"The initial 2.1-min fixed policy formed batches with mean size {fmt(r11['mean_batch_size'],3)} and mean realized window {fmt(r11['mean_batch_window_min'],3)} min. Adaptive clearing produced {fmt(r12['mean_batch_size'],3)} requests per batch and a realized window of {fmt(r12['mean_batch_window_min'],3)} min. Median and 95th-percentile assignment times were {fmt(r12['decision_time_p50_ms'],3)} and {fmt(r12['decision_time_p95_ms'],3)} ms. These measurements exclude feature construction and event processing, so they do not establish end-to-end deployment latency.")
    add_body(doc, "Table 6 uses viewed seeds 20260801–20260820: fixed 2.1-min and adaptive are initial validation runs; selected 0.050-min and post-hoc 0.464-min are matched-control reruns. Figure 5 uses locked seeds 20261101–20261120, hence the small differences.")
    prov = r12["provenance_pct"]
    add_body(doc, f"In the initial adaptive viewed-holdout runs, {fmt(prov['gps_calibrated'],3)}% of traveled distance used GPS-supported segment speed with task-aggregate SOC allocation, {fmt(prov['inferred'],3)}% used same-segment inference, and {fmt(prov['formula_fallback'],3)}% used formula completion. These distance-weighted shares differ from table-row counts because policies traverse states unevenly.")
    paired_rows = [
                  ["Confirmation seeds: adaptive − fixed 0.050 min (t)", fmt(caf["mean"]), ci_text(caf), "Holm-adjusted p<0.001"],
                  ["Confirmation seeds: adaptive − zero-wait MCF (t)", fmt(caz["mean"]), ci_text(caz), "Holm-adjusted p<0.001"],
                  ["Initial seeds: adaptive − fixed 2.1 min (t)", fmt(d12f["total_tons"]["mean"]), ci_text(d12f["total_tons"]), "Protocol history; positive favors adaptive"],
                  ["Initial seeds: queue + hold, adaptive − fixed 2.1 min (truck-min)", fmt(combined_wait["mean"]), ci_text(combined_wait), "Exploratory; negative favors adaptive"]]
    if matched:
        paired_rows.append([f"Viewed holdout: adaptive − selected {matched['selected_window_min']:.3f}-min fixed (t)", fmt(tuned["total_tons"]["mean"]), ci_text(tuned["total_tons"]), "Exploratory; observed negative, adaptive worse"])
    if zero_wait:
        paired_rows.append(["Viewed holdout: adaptive − zero-wait MCF (t)", fmt(zero_delta["total_tons"]["mean"]), ci_text(zero_delta["total_tons"]), "Exploratory; observed negative, adaptive worse"])
    add_table(doc, 5, "Paired effects for adaptive clearing and MCF timing controls. Only the first two rows form the locked Holm-adjusted test family; later intervals are descriptive.",
              ["Explicit paired contrast", "Mean difference", "95% CI", "Evidence status and direction"], paired_rows,
              widths=[6.0,2.4,3.5,4.2])
    mechanism_headers = ["Metric", "Fixed 2.1", "Adaptive", "Unit"]
    mechanism_rows = [
        ["Mean realized window", fmt(r11["mean_batch_window_min"],3), fmt(r12["mean_batch_window_min"],3), "min"],
        ["Mean batch size", fmt(r11["mean_batch_size"],3), fmt(r12["mean_batch_size"],3), "requests"],
        ["Median assignment time", fmt(r11["decision_time_p50_ms"],3), fmt(r12["decision_time_p50_ms"],3), "ms/call"],
        ["95th-percentile assignment time", fmt(r11["decision_time_p95_ms"],3), fmt(r12["decision_time_p95_ms"],3), "ms/call"]]
    if matched:
        mechanism_headers = ["Metric", "Fixed 2.1 min", "Adaptive", f"Selected {matched['selected_window_min']:.3f} min", "Nominal 0.464 min"]
        mechanism_rows = [
            ["Realized window (min)", fmt(r11["mean_batch_window_min"],3), fmt(r12["mean_batch_window_min"],3), fmt(tuned_summary["mean_batch_window_min_mean"],3), fmt(nominal_summary["mean_batch_window_min_mean"],3)],
            ["Batch size (requests)", fmt(r11["mean_batch_size"],3), fmt(r12["mean_batch_size"],3), fmt(tuned_summary["mean_batch_size_mean"],3), fmt(nominal_summary["mean_batch_size_mean"],3)],
            ["Median assignment (ms)", fmt(r11["decision_time_p50_ms"],3), fmt(r12["decision_time_p50_ms"],3), fmt(tuned_summary["decision_time_p50_ms_mean"],3), fmt(nominal_summary["decision_time_p50_ms_mean"],3)],
            ["P95 assignment (ms)", fmt(r11["decision_time_p95_ms"],3), fmt(r12["decision_time_p95_ms"],3), fmt(tuned_summary["decision_time_p95_ms_mean"],3), fmt(nominal_summary["decision_time_p95_ms_mean"],3)]]
    add_table(doc, 6, "Viewed-holdout mechanism metrics, seeds 20260801–20260820. The first two columns are initial runs; the last two are matched-control reruns.",
              mechanism_headers, mechanism_rows,
              widths=[4.5,2.7,2.7,2.7,3.1] if matched else [5.2,3.7,3.7,2.5])
    add_heading(doc, "6.4 Constraint audits and component ablation", 2)
    add_body(doc, "The initial and ablation artifacts report internal counters. Their trace intervals are clipped to the 1,260-min shift, and their time-accounting residual closes algebraically because unclassified idle is the remainder. Those fields establish internal consistency only. Across rolling, 2.1-min fixed, and adaptive runs, mean unclassified idle was 7.399%, 4.528%, and 5.093% of fleet time, respectively.")
    add_body(doc, "The locked-protocol experiment adds untruncated serialized logs and a separate replay implementation. Its zero violations provide stronger implementation evidence than the earlier counters, but the replay uses the same route table and thresholds. It is not an independent physical-energy validation. The below-15% counter is distinct from the 19% swap-arrival limit, 21.581% transport/parking reserve, and 31.264% forced-swap trigger. Minimum SOC near 19% is not a battery-health recommendation.")
    repair_rows = []
    for key, label in (("fixed_0p050", "Fixed 0.050 min"), ("zero_wait", "Zero-wait"), ("adaptive", "Adaptive")):
        item = repair_diag[key]
        transition_labels = {
            "transport_recheck_infeasible->return": "T→R",
            "transport_recheck_infeasible->swap": "T→S",
            "swap_recheck_infeasible->return": "S→R",
            "swap_recheck_infeasible->swap": "S→S",
        }
        transition_order = [
            "transport_recheck_infeasible->return",
            "transport_recheck_infeasible->swap",
            "swap_recheck_infeasible->return",
            "swap_recheck_infeasible->swap",
        ]
        parts = [
            f"{transition_labels[name]} {item['breakdown'][name]}"
            for name in transition_order
            if item.get("breakdown", {}).get(name, 0)
        ]
        breakdown = "; ".join(parts) or "None"
        repair_rows.append([label, f"{item['rechecks']:,}", str(item['repairs']), f"{100*item['repair_rate']:.4f}%", breakdown, "20/20"])
    add_table(doc, 7, "Confirmation replacement and consistency-replay audit by policy. T=transport, S=swap, and R=return.",
              ["Policy", "Rechecks", "Replacements", "Rate", "Transition counts", "Replay passed"],
              repair_rows, widths=[2.7,2.1,1.8,1.8,5.6,1.8])
    abl = res["ablation"]
    rows=[]
    for name, v in abl.items():
        if name == "full":
            rows.append(["Full adaptive", fmt(v["total_tons_mean"],0), "Reference", "Reference", "20/20"])
        else:
            td=v["paired_vs_full"]["total_tons"]; hd=v["paired_vs_full"]["dispatch_hold_min"]
            label=name.replace("no_","No ").replace("_"," ").title().replace("Soc", "SOC").replace("Fixed Window Timing", "Fixed 2.1-min timing")
            rows.append([label, fmt(v["total_tons_mean"],0), f"{fmt(td['mean'],0)}\n{ci_text(td,0)}", f"{fmt(hd['mean'],1)}\n{ci_text(hd,1)}", "20/20"])
    add_table(doc, 8, "Descriptive component ablation on Monte Carlo seeds 20260901–20260920; intervals are nominal and unadjusted.",
              ["Variant", "Mean tonnage (t)", "Δ tonnage (t) [95% CI]", "Δ hold (truck-min) [95% CI]", "Internally checked"], rows,
              widths=[3.4,2.1,4.4,4.4,1.5])
    fig6_lead = add_body(doc, "Figure 6 visualizes the same paired ablation intervals; positive values denote an increase relative to the full adaptive policy.")
    fig6_lead.paragraph_format.keep_with_next = True
    add_figure(doc, args.figures / "fig6_ablation.png", 6, "Paired component-ablation differences on 20 Monte Carlo seeds. Lines are nominal, unadjusted paired-t 95% confidence intervals; zero denotes the full adaptive rule.", width_cm=17.0)
    nr = abl["no_resource_pressure"]["paired_vs_full"]
    add_body(doc, f"The component intervals are exploratory and do not identify interactions. Removing resource pressure produced signed differences of {fmt(nr['total_tons']['mean'],1)} t in throughput and {fmt(nr['dispatch_hold_min']['mean'],1)} truck-min in dispatch hold relative to the full rule; neither interval supports a production benefit from retaining that term. SOC urgency and endgame contraction are therefore treated as response guards, not individually production-improving components. The fixed 2.1-min timing variant provides the direct bundle-level test of adaptive timing.")

    add_body(doc, "The full 15-point development curve and the post-hoc best-of-two envelope are retained in the result workbook. They show a broad short-window plateau and little seed-level selector headroom. These are development diagnostics, not confirmatory evidence.")

    add_heading(doc, "6.5 Assignment-graph sensitivity and inference boundary", 2)
    if mcf_sensitivity:
        factor_s = mcf_sensitivity["factorial_summaries"]
        factor_p = mcf_sensitivity["factorial_paired_comparisons"]
        factor_e = mcf_sensitivity.get("factorial_effects_on_adaptive_minus_fixed_gap", {})
        order = ["pruned_unpriced", "expanded_unpriced", "pruned_priced", "expanded_priced"]
        labels = {
            "pruned_unpriced": "Pruned / zero price",
            "expanded_unpriced": "Expanded / zero price",
            "pruned_priced": "Pruned / slot price",
            "expanded_priced": "Expanded / slot price",
        }
        add_body(doc, "Independent seeds 20261001–20261020 form a 2×2 sensitivity: retained top-k versus all generated arcs, crossed with zero versus one nominal loading duration for each successive loader slot. A maximum 20-request chunk generates at most 40 transport and 30 swap candidates per truck before top-k retention, so top-k=1,000 retains every generated arc. No coefficient was tuned on these seeds. All cell contrasts and factorial effects use paired Student's t intervals with 19 degrees of freedom.")
        sensitivity_rows = []
        for variant in order:
            summaries = factor_s[variant]
            contrasts = factor_p[variant]
            af = contrasts["adaptive_minus_fixed_0p050"]["total_tons"]
            az = contrasts["adaptive_minus_zero_wait"]["total_tons"]
            adaptive_repairs = sum(
                run["kpi"]["post_assignment_repairs"]
                for run in mcf_sensitivity["runs"]
                if run["graph_variant"] == variant and run["policy"] == "adaptive"
            )
            sensitivity_rows.append([
                labels[variant],
                fmt(summaries["fixed_0p050"]["total_tons_mean"],0),
                fmt(summaries["zero_wait"]["total_tons_mean"],0),
                fmt(summaries["adaptive"]["total_tons_mean"],0),
                f"{fmt(af['mean'],0)}\n{ci_text(af,0)}",
                f"{fmt(az['mean'],0)}\n{ci_text(az,0)}",
                str(adaptive_repairs),
            ])
        add_table(doc, 9, "Two-factor assignment-graph sensitivity on 20 independent paired seeds. Contrasts are adaptive minus fixed (A−F) or zero-wait (A−Z), in t; intervals are nominal and unadjusted.",
                  ["Graph / slot cost", "Fixed mean (t)", "Zero mean (t)", "Adaptive mean (t)", "A−F (t; 95% CI)", "A−Z (t; 95% CI)", "Adaptive repairs (20 runs)"],
                  sensitivity_rows, widths=[2.7,2.05,2.05,2.05,3.1,3.1,1.5])
        add_body(doc, f"The initial-epoch diagnostic clarifies the absolute graph effect. At time zero, the retained graph produced {t0_pruned.get('transport', 0)} transport and {t0_pruned.get('swap', 0)} dummy-resolved swap actions for each policy; the expanded graph produced {t0_expanded.get('transport', 0)} transports and no swaps. Policies share the initial composition within each cell, so paired timing contrasts remain balanced. The different actions still alter queues and later states, making graph sensitivity substantive.")
        pu_af = factor_p["pruned_unpriced"]["adaptive_minus_fixed_0p050"]["total_tons"]
        eu_af = factor_p["expanded_unpriced"]["adaptive_minus_fixed_0p050"]["total_tons"]
        pp_af = factor_p["pruned_priced"]["adaptive_minus_fixed_0p050"]["total_tons"]
        ep_af = factor_p["expanded_priced"]["adaptive_minus_fixed_0p050"]["total_tons"]
        saf = ep_af
        add_body(doc, f"Without slot pricing, adaptive minus fixed was {fmt(pu_af['mean'],0)} t on the pruned graph and {fmt(eu_af['mean'],0)} t on the expanded graph. The priced cells gave {fmt(pp_af['mean'],0)} and {fmt(ep_af['mean'],0)} t. These are descriptive cell means; they do not by themselves identify a causal factor effect.")
        if factor_e:
            pe = factor_e["slot_pricing_effect_when_expanded"]
            inter = factor_e["expansion_by_pricing_interaction"]
            add_body(doc, f"All four cells used the same seeds. On the adaptive-minus-fixed gap, the paired pricing effect under expanded arcs was {fmt(pe['mean'],0)} t (nominal 95% CI {ci_text(pe)} t), and the expansion-by-pricing difference-in-differences was {fmt(inter['mean'],0)} t (nominal 95% CI {ci_text(inter)} t). This nominal exploratory result is consistent with an interaction between arc retention and slot pricing; it does not support attributing the near-zero cell to either factor alone.")
        add_body(doc, "No cell shows a positive mean throughput benefit for the complete adaptive clearing-and-repair policy.")
        add_body(doc, f"All {mcf_sensitivity['independent_audit']['runs_total']} runs passed the separately implemented consistency replay. The four cells used {mcf_sensitivity['solver_backend_proof']['backend_call_counts']['ortools_min_cost_flow']:,} OR-Tools calls and no backend fallback. Absolute tonnage and replacement counts vary across cells because added arcs alter the sequentially committed solution. Comparisons are therefore valid within a cell, and the sensitivity remains conditional on deterministic travel, SOC, and service assumptions.")
    else:
        add_body(doc, "No assignment-graph sensitivity artifact was supplied; all clearing comparisons remain conditional on the retained graph.")

    add_heading(doc, "6.6 Practical meaning and limitations", 2)
    add_body(doc, f"The principal result concerns benchmark design. The complete adaptive clearing-and-repair policy removes hold imposed by the 2.1-min horizon, but the locked-protocol experiment places it {fmt(abs(caf['mean']),0)} t below 0.050-min fixed clearing and {fmt(abs(caz['mean']),0)} t below zero-wait clearing on the retained graph. The fixed-policy advantage is near zero only in the expanded, queue-priced cell, where adaptive minus fixed is {fmt(saf['mean'],0)} t with interval {ci_text(saf)} t. The evidence does not establish a production benefit for the tested policy or a general ranking of adaptive and short fixed clearing.")
    add_body(doc, "The original long-window comparator made adaptive clearing appear productive because it imposed avoidable hold. Short and zero-wait controls, followed by the graph sensitivity, show that both the timing comparator and assignment approximation govern that appearance. The present coordination proxy does not estimate whether the next request will change the optimal matching; resource pressure, SOC urgency, and endgame contraction are only coarse guards.")
    add_body(doc, "A short fixed horizon is easier to monitor because it has one admission bound. The adaptive rule requires logging the trigger for every admission or rejection, the estimated value of waiting, the active SOC/endgame guard, and the assignment change produced by the final request. Those diagnostics should precede any learned extension.")
    add_body(doc, f"Several limitations bound the result. The positive-window policies inspect exact future eligibility events; this is an oracle benchmark, not a deployable predictor. Task semantics are inferred because payload is not directly observed. Facility roles, swapping capacity, truck mix, payload, and service times include scenario assumptions. Road travel is deterministic; spillback and failures are absent. In the initial viewed-holdout adaptive runs, formula completion supplied {fmt(prov['formula_fallback'],3)}% of traveled distance. In the retained graph, dummy resolution sends some high-SOC trucks to swap at the initial epoch; this is a configured implementation artifact, not an operational recommendation. The 2×2 sensitivity separates pruning from slot pricing but does not perturb the route or SOC model. The consistency replay uses the same route table and therefore cannot detect error in that table.")
    add_body(doc, "All seed sets quantify loading-time variation within one fixed 100-truck scenario. They do not sample route/SOC error, fleet composition, outages, or demand regimes. The fixed-horizon screen has five development seeds, so another sample could select a neighboring short horizon. The zero-wait and best-of-two analyses reuse viewed holdout outcomes. Secondary intervals are unadjusted. The study is not a historical replay, independent safety validation, global optimum, or deployment claim.")

    add_heading(doc, "7. Conclusions")
    add_body(doc, "This study separates micro-batch clearing from a common minimum-cost-flow assignment model. A traceable road table distinguishes GPS-speed/task-SOC allocation, direction inference, payload inference, and formula completion. Feasibility masks screen arcs before assignment; resource clocks and post-assignment rechecks serialize accepted services. The tested policy is a guarded minimum-size heuristic with an opportunity-cost test.")
    add_body(doc, f"In the locked-protocol experiment, the complete adaptive clearing-and-repair policy trailed 0.050-min fixed clearing by {fmt(abs(caf['mean']),0)} t (marginal 95% CI {ci_text(caf)}) and zero-wait clearing by {fmt(abs(caz['mean']),0)} t (marginal 95% CI {ci_text(caz)}). Both multiplicity-adjusted tests rejected zero difference. The consistency replay passed all 60 logs. In the 2×2 sensitivity, adaptive minus fixed ranged from {fmt(min(factor_p[v]['adaptive_minus_fixed_0p050']['total_tons']['mean'] for v in order),0)} to {fmt(max(factor_p[v]['adaptive_minus_fixed_0p050']['total_tons']['mean'] for v in order),0)} t. The paired factorial contrast provides nominal exploratory evidence consistent with an arc-retention-by-slot-pricing interaction. No tested cell shows a positive mean production benefit for the complete adaptive policy.")
    add_body(doc, "A next step is to test whether a forecast of the next request changes assignment value while retaining deterministic SOC and resource checks. That proposal remains untested.")
    add_body(doc, "Future work should replace oracle events with causal forecasts, perturb travel and SOC inputs by provenance class, use nested regime-level selection, and retain serialized-log consistency replay for every graph variant. No field-safety or deployment claim is warranted before external model validation.")

    add_heading(doc, "Data Availability")
    add_body(doc, "Raw operational GPS data, identifiable mine geometry, and the field-derived query table are withheld for commercial sensitivity and require data-owner permission. Qualified reviewers may request restricted access through the journal's confidential channel, subject to data-owner approval. The supplementary archive contains run-level JSON, an audited result workbook, frozen configurations, scripts, environment metadata, and SHA-256 fields sufficient to regenerate tables and figures from the archived runs. A complete simulation rerun requires the withheld query table and therefore cannot be reproduced from the archive alone. Synthetic fixtures permit reproduction of software tests but not of the private-data simulations.", first_line=False)
    add_heading(doc, "Funding")
    add_body(doc, "[Blinded statement supplied on the separate title page.]", first_line=False)
    add_heading(doc, "Conflict of Interest")
    add_body(doc, "[Blinded statement supplied on the separate title page.]", first_line=False)
    add_heading(doc, "Author Contributions")
    add_body(doc, "[Blinded statement supplied on the separate title page.]", first_line=False)
    add_heading(doc, "References")
    for i, ref in enumerate(references, 1):
        p = doc.add_paragraph(); r=p.add_run(f"[{i}] {format_reference(ref)}"); set_run_font(r,size=9.0)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.left_indent=Cm(0.6); p.paragraph_format.first_line_indent=Cm(-0.6); p.paragraph_format.space_after=Pt(4)

    for section in doc.sections:
        section.different_first_page_header_footer = False
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        footer_ppr = footer._p.get_or_add_pPr()
        footer_ppr.append(OxmlElement("w:suppressLineNumbers"))
        fld = OxmlElement("w:fldSimple"); fld.set(qn("w:instr"), "PAGE")
        footer._p.append(fld)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(args.output)
    count = body_word_count(doc)
    print(json.dumps({"output": str(args.output), "body_word_count": count, "references": len(references)}, indent=2))
    if count >= 8000: raise RuntimeError(f"body word count {count} exceeds limit")


if __name__ == "__main__":
    main()

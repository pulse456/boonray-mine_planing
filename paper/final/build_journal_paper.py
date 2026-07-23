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
    return json.loads(path.read_text(encoding="utf-8"))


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
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3); p.paragraph_format.space_after = Pt(3)
    math_para = OxmlElement("m:oMathPara")
    math = OxmlElement("m:oMath")
    mr = OxmlElement("m:r"); mt = OxmlElement("m:t"); mt.text = text
    mr.append(mt); math.append(mr); math_para.append(math); p._p.append(math_para)
    r = p.add_run(f"    ({number})"); set_run_font(r, name="Cambria Math", size=10)
    return p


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
    p.paragraph_format.space_after = Pt(4)
    return p


def add_table(doc, number, caption, headers, rows, widths=None):
    add_caption(doc, "Table", number, caption)
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER; table.autofit = False
    for i, h in enumerate(headers):
        set_cell_text(table.rows[0].cells[i], h, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        shade(table.rows[0].cells[i], "D9EAF7")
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
    for row in table.rows:
        trPr = row._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit"); trPr.append(cant)
    # Encourage Word/LibreOffice to move short tables as a unit.
    for row_index, row in enumerate(table.rows):
        if row_index < len(table.rows) - 1:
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
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    res, model, cfg = load(args.results), load(args.model_table), load(args.config)
    references = load(args.references)
    doc = Document(str(args.template)); clear_document(doc); enable_field_updates(doc)
    doc.settings.odd_and_even_pages_header_footer = False
    doc.core_properties.author = ""
    doc.core_properties.last_modified_by = ""
    full_title = "Oracle-Informed Evaluation of Adaptive Micro-Batch Clearing for Battery-Electric Mine Haulage"
    doc.core_properties.title = full_title
    doc.core_properties.subject = "Computational evaluation of micro-batch clearing in battery-electric mine haulage"
    doc.core_properties.keywords = "mine dispatching; battery-electric haulage; minimum-cost flow; micro-batching; discrete-event simulation"
    sec = doc.sections[0]
    sec.page_width = Cm(21.0); sec.page_height = Cm(29.7)
    sec.top_margin = Cm(1.65); sec.bottom_margin = Cm(1.65)
    sec.left_margin = Cm(1.75); sec.right_margin = Cm(1.75)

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
    abs_delta = res["paired_deltas"]["layer12_adaptive_vs_layer11_refined"]
    abs_tons = abs_delta["total_tons"]
    abs_hold = abs_delta["dispatch_hold_min"]
    abs_fixed_tons = res["main_results"]["layer11_refined"]["total_tons"]
    abs_pct = 100.0 * abs_tons["mean"] / abs_fixed_tons
    abs_matched = res.get("matched_control", {})
    abs_tuned = abs_matched.get("paired_comparisons", {}).get("layer12_vs_tuned_fixed", {}).get("metrics", {}).get("total_tons")
    tuned_sentence = ""
    if abs_tuned:
        tuned_sentence = (
            f" An exploratory comparison with the screening-selected {abs_matched['selected_window_min']:.2f}-min fixed horizon exceeded adaptive throughput by "
            f"{fmt(abs(abs_tuned['mean']),0)} t; the adaptive-minus-fixed interval was "
            f"{ci_text(abs_tuned)} t."
        )
    abstract = (
        "Joint assignment can improve fleet coordination, but batching delays trucks that are already available. "
        "This study evaluates a marginal-wait-cost clearing rule for autonomous battery-electric haul trucks. "
        "The rule sits above a common minimum-cost-flow assignment model and decides when a pending micro-batch is released. "
        "The simulation uses an anonymized field-derived road network reconstructed from 22,861,557 GPS observations. "
        "Every travel and state-of-charge query is labeled as GPS-speed/task-SOC calibrated, same-segment inferred, or formula based. "
        "Full-chain energy masks, resource clocks, and shift-end return checks remove infeasible actions. "
        "The clearing rule compares additional truck waiting with a bounded coordination proxy, then responds to resource pressure, low SOC, and remaining shift time. "
        "Clearing uses exact future completion events committed to the simulator calendar and is therefore evaluated as an oracle-information benchmark, not an operational predictor. "
        "Twenty holdout seed scenarios are evaluated once per policy and compared pairwise across rolling dispatch, a 2.1-min fixed window, and adaptive clearing. "
        f"Relative to the 2.1-min horizon, adaptive clearing increased simulated throughput by {fmt(abs_tons['mean'],0)} t "
        f"({abs_pct:.3f}%; 95% CI, {fmt(abs_tons['ci95_low'],0)} to {fmt(abs_tons['ci95_high'],0)} t) "
        f"and reduced dispatch hold by {fmt(abs(abs_hold['mean']),0)} truck-min."
        f"{tuned_sentence} "
        "The specified deterministic SOC and temporal audits detected no violation. "
        "The study therefore provides a traceable computational clearing-time evaluation and identifies a normal-operation case in which added state dependence did not outperform a screening-selected short fixed horizon."
    )
    r = p.add_run(abstract); set_run_font(r); style_paragraph(p, first_line=False)
    p = doc.add_paragraph(); r = p.add_run("Keywords—"); set_run_font(r, bold=True)
    r = p.add_run("autonomous haul truck, battery-electric mining, fleet dispatching, minimum-cost flow, dynamic batching, discrete-event simulation, state of charge"); set_run_font(r)
    style_paragraph(p, first_line=False)

    add_heading(doc, "1. Introduction and Related Work")
    add_body(doc, "Haulage links extraction, loading, dumping, and energy replenishment in an open-pit mine. Local decisions accumulate quickly: a short queue at one shovel can coexist with idle capacity elsewhere, and an assignment that appears productive can leave a battery-electric truck without a safe route to a swapping facility. Fleet dispatching is therefore not simply a destination choice. It is a repeated coordination problem in which production, queues, vehicle energy, and the time remaining in the shift interact.")
    add_body(doc, "Classical mine fleet systems separate flow planning from real-time truck assignment. Reviews describe this architecture through route selection, production allocation, and dispatching [1]. Optimization-based policies improve system-wide coordination by representing target flows and queue effects, but detailed time-indexed models become difficult to solve at operating speed [2]. Multi-stage and multiple-objective formulations consequently rely on fast heuristics or repeated short-horizon optimization [3,4]. These methods establish the value of centralized information, yet they commonly represent travel through aggregate cycle times and treat each newly available vehicle as an immediate decision event.")
    add_body(doc, "Autonomous haulage permits finer coordination. Joint trip and speed optimization, conflict-free intersection scheduling, and rolling-horizon models with time-extended road resources have shown that vehicle movements can be controlled more precisely than in manually operated fleets [5–7]. Reinforcement-learning dispatchers have also been evaluated under operational uncertainty [8–10]. Their flexibility is useful, but hard energy feasibility can be difficult to guarantee through reward penalties alone. This distinction matters for battery-electric trucks. An infeasible diesel assignment is costly; an infeasible electric assignment may prevent the vehicle from completing its task chain.")
    add_body(doc, "The present work addresses a different but related coordination decision: when a centralized dispatcher has enough requests to solve a joint assignment. Immediate dispatch avoids batching delay but offers little opportunity to distribute trucks across competing resources. A fixed window exposes more matching combinations, but it holds early requests even when another arrival is unlikely to improve the assignment. Dynamic-batching theory identifies this waiting-versus-scale tradeoff in online services [11]. Mine dispatch research usually fixes the rolling interval or decision epoch, however, rather than adapting the clearing time to resource pressure, vehicle energy, and the shift horizon.")
    add_body(doc, "The common assignment foundation is implemented with the OR-Tools SimpleMinCostFlow assignment construction [12]. Mine-dispatch reviews catalog rule-based and computer-assisted strategies [13,14]. More recent models coordinate real-time allocation with production targets [15], robust truck–shovel allocation [16], joint short-term production scheduling [17], and stochastic model-predictive control [18]. Shift-change studies further show that the remaining horizon changes the value of another assignment [19]. These studies motivate centralized decisions but do not resolve the clearing time of an asynchronous request batch.")
    add_body(doc, "Low-carbon fleet studies increasingly couple dispatching with energy or emissions. Reviews connect fleet management with decarbonization [20], while deep reinforcement learning, simulation-based robust optimization, and Q-learning-assisted evolutionary methods report production–emission tradeoffs [21–23]. Multi-agent and IoT-enabled approaches extend the decision state but still depend on simulator fidelity and constraint design [24,25]. Mining-Gym provides a configurable benchmarking environment rather than evidence of field deployment [26].")
    add_body(doc, "Battery swapping adds a discrete service commitment to this literature. Recent studies address battery-swapping truck schedules and charging-station coordination [27,28]. Vehicle-level energy prediction can improve route estimates when observations are sparse [29], and SOC-dependent charging models show that station schedules interact with arrival energy [30]. These findings motivate explicit swapping resources and SOC feasibility. Direct calibration coverage is reported separately from inference and formula completion in this study.")
    add_body(doc, "We develop an adaptive clearing layer for a centralized minimum-cost-flow dispatcher. Its contribution is not a new flow solver. It is a state-dependent rule for deciding when the existing solver should be called. The method is evaluated within a traceable simulation pipeline. Real map and GPS records support the road model, while incomplete operating semantics and facility capacities are identified explicitly as scenario assumptions. This separation prevents a complete lookup table from being misrepresented as complete field calibration.")
    add_body(doc, "The study makes three contributions. First, it couples each segment query with a provenance label and audits provenance by simulated travel distance. Second, it applies full-chain SOC masks, shift-end return checks, and committed resource calendars before or after assignment as appropriate. Third, it introduces a clearing rule that compares marginal batch delay with a bounded coordination-value proxy and contracts the window under low-SOC or end-of-shift conditions. Evaluation uses per-loader job-indexed random streams, disjoint screening and holdout seeds, paired confidence intervals, component ablation, and event-level temporal audits.")
    add_body(doc, "Figure 1 summarizes the evidence-to-audit pipeline. Figure 2 isolates the clearing decision from the shared assignment layer.")
    add_figure(doc, args.figures / "fig1_framework.png", 1, "Data, dispatching, and audit workflow used in this study.")
    add_figure(doc, args.figures / "fig2_adaptive_clearing.png", 2, "Opportunity-cost clearing logic for asynchronous truck requests.")

    add_heading(doc, "2. Data-Traceable Mine and Energy Model")
    add_heading(doc, "2.1 Road-network reconstruction and map matching", 2)
    add_body(doc, "The case-study environment uses an anonymized high-definition resource map and two batches of historical vehicle trajectories. The combined telemetry contains 13,998 tasks and 22,861,557 GPS points. Lane geometry is divided into 5,710 segments of approximately 30 m. Points below 0.5 m/s are excluded from movement matching. A 60 m spatial index supplies candidates, and the nearest segment is accepted within 25 m. Under these rules, 11,771,322 of 13,149,314 moving points match the network, giving a moving-point match rate of 89.52%. At least one point is associated with 3,353 segments. Observed trajectories provide 176,312 directed transitions. Four apparent gaps in static successor data lacked trajectory support and were not inserted as connectors.")
    add_body(doc, "Coordinates are transformed to a local normalized frame for publication. Facility names and geographic axes are suppressed. Direction and grade remain because opposite directions on the same geometric segment can have different travel and energy characteristics. Figure 3 shows the strongest available source at segment level. Table 1 reports the finer query-row provenance used by the simulator.")
    add_heading(doc, "2.2 Segment-level travel and SOC queries", 2)
    add_body(doc, "For segment s, direction d, truck type v, and payload state ℓ, the model returns speed u, travel time τ, nonnegative SOC consumption ΔSOC, a provenance source, and a categorical confidence label. The label is high when segment speed is GPS supported and SOC is allocated from a matched task-level aggregate, medium for reverse-direction or truck-class inference, medium-low for payload-state inference, and low for formula fallback. It is not a probability and is not used by the dispatcher. The ordered query is")
    add_equation(doc, "Q(s,d,v,ℓ) = (u, τ, ΔSOC, source, confidence)", 1)
    add_body(doc, "Direct calibration has first priority. GPS supplies segment speeds, while task-level telemetry supplies start-to-end SOC change per kilometre. Task-level SOC statistics are allocated to matched segment–direction–task–payload groups with at least 20 observations and then mapped to the two truck classes. Missing rows follow a fixed hierarchy: reverse-direction inference with grade adjustment, same-direction payload inference, truck-class scaling, and formula fallback. Let gup=max(g,0) and gdown=min(g,0), where g is signed grade in percentage points. Formula speed is clip(31−1.15gup+0.55|gdown|,10,42) km/h when empty and clip(23−1.70gup+0.55|gdown|,8,42) when loaded. Formula SOC loss is max[0.18,b+a·gup−r|gdown|] %/km, with (b,a,r)=(0.72,0.018,0.008) empty and (3.15,0.045,0.012) loaded; the 60-t class multiplies b by 0.92. All 5,710×2×2×2 combinations are populated, producing 45,680 rows.")
    add_body(doc, "Table completion is distinct from measurement coverage. The model records kWh/km as configured pack energy multiplied by SOC loss in percentage points per kilometre and divided by 100; the simulation propagates SOC percentage. The nonnegative floor excludes regenerative SOC gains. Reverse-direction inheritance and every formula coefficient are scenario assumptions, not validated physical laws. No held-out map-matching, travel-time, or SOC-error study is available, so policy effects remain conditional on this mixed-source table.")
    counts = model["metadata"]["source_counts"]
    add_table(doc, 1, "Data coverage and query-table provenance.",
              ["Quantity", "Value", "Interpretation"], [
                  ["Tasks", "13,998", "Combined field telemetry"],
                  ["GPS observations", "22,861,557", "Raw position records"],
                  ["Moving-point match rate", "89.52%", "11,771,322 / 13,149,314"],
                  ["Road segments", "5,710", "Approx. 30 m segmentation"],
                  ["GPS speed/task-SOC rows", f"{counts.get('gps_calibrated',0):,}", "GPS segment speed; task-aggregate SOC"],
                  ["Direction-inferred rows", f"{counts.get('reverse_direction_inferred',0):,}", "Related direction"],
                  ["Payload-inferred rows", f"{counts.get('payload_state_inferred',0):,}", "Related load state"],
                  ["Formula-fallback rows", f"{counts.get('formula_fallback',0):,}", "Scenario-formula completion"]],
              widths=[4.3, 3.0, 8.0])
    add_figure(doc, args.figures / "fig3_network_support.png", 3, "Anonymized road network classified by the strongest available data source.", width_cm=17.0)
    add_body(doc, "The two segment counts describe different filters. A total of 3,353 segments receive at least one moving-point match. Calibration then retains only segment–direction–task–payload groups with at least 20 observations; those retained groups cover 2,800 segments. Inferred rows occur only on a segment that already has a calibrated state, so Figure 3 needs no separate inference-only class. The other 2,910 segments are formula-only. Table 2 separates these field-derived inputs from scenario assumptions.")
    add_table(doc, 2, "Boundary between field-derived evidence and scenario assumptions.",
              ["Model element", "Basis", "Claim boundary"], [
                  ["Road geometry", "Anonymized resource map", "Field-derived topology and grade"],
                  ["Travel and SOC states", "GPS, same-segment inference, formula", "Partially calibrated; no held-out error claim"],
                  ["Task and payload semantics", "Route direction and facility proximity", "Inferred scenario semantics"],
                  ["Fleet and facilities", "100 trucks; modeled loaders and swap stations", "Experimental capacities, not field census"],
                  ["Service times and inventory", "Configured distributions and battery clocks", "Scenario assumptions"],
                  ["Historical validation", "Not performed", "No dispatch replay or deployment claim"]],
              widths=[4.2, 6.0, 5.2])

    add_heading(doc, "3. Dispatching Problem Formulation")
    add_heading(doc, "3.1 State, actions, and event evolution", 2)
    add_body(doc, "The simulated shift lasts 1,260 min. The fleet contains 60 100-t trucks and 40 60-t trucks. Initial SOC follows a repeating 94.0%, 95.5%, 97.0%, and 98.5% pattern with no jitter. Ten single-server loaders have nominal service times from 4.20 to 5.50 min. Each service draw is triangular within ±10% of its nominal value. Five single-bay swap stations start with five full packs each; a swap takes 9 min and a discharged pack becomes available after 60 min. Dumping is parallel service. These values define the experiment and are not a census of field operations.")
    add_body(doc, "Trucks move through dispatch waiting, empty travel, loading queue, loading, loaded travel, unloading, swapping queue, swapping, and return states. Routes are shortest-time paths for the truck type and load state. Road time and SOC consumption are deterministic table lookups. Loading time is the only stochastic factor in the main experiment.")
    add_body(doc, "When truck i becomes available at time t, the action set contains transport, swap, return, and hold. A transport action specifies a loading resource and the subsequent dumping task. A swap action specifies a reachable service position. The dispatcher sees current vehicle state and previously committed work. It does not anticipate future random loading times beyond the common distribution used by all policies.")
    add_heading(doc, "3.2 Full-chain energy and shift-end feasibility", 2)
    add_body(doc, "A transport candidate is admitted only if the truck can reach the loader, complete the loaded trip, and then reach a swapping or parking facility with the required reserve. Let P(a) denote the ordered segment path induced by action a and let SOC(i,t) be the current charge. Feasibility requires")
    add_equation(doc, "SOC(i,t) − ∑ e∈P(a) ΔSOC(e) ≥ SOCmin(a,t),   ΔSOC(e)≥0", 2)
    add_body(doc, "The right-hand side includes the 21.5808% transport/parking reserve and, near shift end, the charge needed for return. Swap arrival requires at least 19% SOC. Preventive swapping begins below 50%, and forced swapping begins below 31.2643%. These unusually precise values are inherited scenario parameters from the preceding safety-first dispatch search; they are optimizer outputs, not measured physiological or battery-health limits, and the holdout results did not tune them. The validator evaluates the complete action chain before optimization and removes candidates that fail. The simulator separately records SOC below 15%, failed return, hard-constraint events, and temporal inconsistencies.")
    add_heading(doc, "3.3 Committed resource calendars and joint assignment", 2)
    add_body(doc, "Loader availability, swap-bay availability, and full-battery ready times form committed resource calendars. Candidate costs use the predicted wait implied by these clocks. Realized scheduling enforces start time as the later of arrival and resource availability, which prevents double booking. A separate reservation list supports snapshots and audits; it is not itself a constraint, and the model does not reserve road capacity.")
    add_body(doc, "For a transport option, the cost is cycle time + 1.009(load wait) + 1.15(dump wait) + 0.04 max(0, loader jobs − mean loader jobs) − 0.0452 min(remaining SOC, 50) − 0.038(payload t). The duplicate-slot coefficient is zero. For swap slot q, the cost is travel + 1.815(predicted wait) + 1.6208 max(0, station services − mean station services) + 4 + 9q + 461.8479(safety shortfall). The shortfall is zero on every admitted hard-feasible swap arc. Return cost is return duration; an emergency hold uses a cost of 10⁶.")
    add_body(doc, "For a request batch B and candidate task slots J, binary flow x(i,j) indicates whether truck i receives slot j. Feasible arcs are created only after the full-chain action mask is applied. The joint assignment solves")
    add_equation(doc, "minₓ  ∑ i∈B ∑ j∈J(i)  c(i,j) x(i,j)", 3)
    add_equation(doc, "∑ j∈J(i) x(i,j)=1;  ∑ i∈B x(i,j)≤cap(j);  x(i,j)∈{0,1}", 4)
    add_body(doc, "The set J(i) contains feasible transport, swap, return, and hold alternatives for truck i. Each loader contributes up to eight indexed transport slots; each station contributes indexed swap slots through ceiling(|B|/5)+1. Per truck, the 12 lowest-cost transport and eight lowest-cost swap arcs are retained. Every truck and task-slot arc has unit capacity. Loader slot position has no added cost because the duplicate-slot coefficient is zero; realized loader and swap clocks serialize accepted commitments after assignment. The model therefore coordinates resource choice but does not anticipate every within-batch service delay. Arc truncation also means OPTIMAL refers to the retained graph, not the unpruned assignment graph or the full shift.")
    add_body(doc, "OR-Tools SimpleMinCostFlow receives integer arc costs round(1000c). A run requires OPTIMAL status; any other status invokes an instrumented fallback and invalidates the result package. Across adaptive screening, main validation, component ablation, and the expanded fixed-control experiment, 382,145 OR-Tools calls and zero fallback calls were recorded. Equal integer costs retain deterministic construction order; no additional tie perturbation is used. The fixed-horizon and adaptive policies share this assignment model; only clearing timing differs.")

    add_heading(doc, "4. Opportunity-Cost-Based Adaptive Micro-Batching")
    add_heading(doc, "4.1 Event-calendar clearing decision", 2)
    add_body(doc, "Let t₁ denote the first request time, and define t(B)=maxᵢ∈B tᵢ as the availability time of the latest admitted request. The simulator exposes the exact next completion already committed to its event calendar. Loading duration is sampled when service starts, and deterministic travel is known. A field dispatcher would not observe the realized stochastic duration before service completion. Thus t(j) is oracle information. Both centralized comparators use the same oracle-information rule and job-indexed random-number construction, but policy-dependent routes and commitments create different event calendars. Only their computational behavior under oracle information is identified. The experiment does not establish causal forecasting performance or operational implementability.")
    add_body(doc, "The fixed comparator is an event-gated horizon, not a timer that always waits for its nominal duration. It removes the earliest request at t₁, inspects future events in time and insertion order, and admits each event with t(j)≤t₁+W if shift-return guards remain feasible. It closes at the latest admitted request; if no later event qualifies, it clears immediately. Simultaneous events retain insertion order. Hence realized windows can be much shorter than W. The adaptive rule uses the same event inspection and adds the following opportunity-cost and urgency tests. A conventional timer-only policy and a noisy completion-time forecast are outside this experiment.")
    add_body(doc, "If scheduled request j becomes available at t(j), admitting it adds the following hold to trucks already in the batch:")
    add_equation(doc, "ΔH(B,j) = |B| max(0, t(j) − t(B))", 5)
    add_body(doc, "The units are truck-minutes. The expression measures the cost of waiting, not solver runtime. Solver time, facility queues, explicit hold actions, and dispatch hold remain separate accounting categories.")
    add_heading(doc, "4.2 Bounded coordination-value proxy", 2)
    add_body(doc, "The rule compares marginal hold with a bounded coordination-value proxy. The proxy is constant up to the target batch size and decreases only after that size is exceeded. It is not a candidate-specific estimate of assignment improvement:")
    add_equation(doc, "V(B,t) = θ [1 + λρ(t)] min(1, m*/|B|)", 6)
    add_body(doc, f"Here θ is the base value, λ scales resource pressure ρ(t), and m* is the target size. Pressure is the mean nonnegative booked delay across 10 loaders and five swap stations, divided by 10 min and capped at 2. Hence ρ(t) lies in [0,2]. The three screened vectors (minimum size, target size, θ) were (3,7,1.2), (4,8,1.2), and (2,6,0.6); their five-seed mean tonnages were 214,340, 214,468, and 215,000 t. The selected third vector therefore uses a {cfg['batch_window_min']:.1f} min maximum window, minimum size {cfg['adaptive_min_batch_size']}, target size m*={cfg['adaptive_target_batch_size']}, θ={cfg['coordination_value_truck_min']:.1f} truck-min, and λ={cfg['congestion_value_weight']:.2f}. Selection was lexicographic: all runs feasible, maximum mean tonnage, minimum facility queue, then minimum dispatch hold. Exact ties retain configuration-list order. The five screening seeds (20260708–20260712) are disjoint from holdout seeds.")
    add_heading(doc, "4.3 Urgent and end-of-shift clearing", 2)
    add_body(doc, f"If a truck already in the batch is within {cfg['urgent_soc_margin_pct']:.0f} percentage points of the forced-swap threshold, additional wait is limited to {cfg['urgent_max_wait_min']:.1f} min. Near shift end, the maximum window contracts from Wmax={cfg['batch_window_min']:.1f} min to Wmin as remaining time enters horizon Hend:")
    add_equation(doc, "W(t) = Wmin + (Wmax − Wmin) min[1, (T − t)/Hend]", 7)
    add_body(doc, f"With Wmin={cfg['endgame_min_window_min']:.2f} min and Hend={cfg['endgame_horizon_min']:.0f} min, the permitted wait decreases linearly near shift end. Return feasibility is checked at every proposed admission. A singleton may clear when no scheduled completion lies in the window or when an urgency, return, or endgame guard rejects the next request; otherwise requests are admitted until the selected minimum size of {cfg['adaptive_min_batch_size']} is reached.")
    add_body(doc, "The event procedure is: initialize a batch with the current request; inspect the next committed completion; apply return, window, and SOC guards; admit requests below the minimum size; then admit only while marginal hold does not exceed the coordination proxy. Freeze the batch, solve the common assignment, and repeat at the next event. This layer changes clearing timing, not the assignment objective.")

    add_heading(doc, "5. Experimental Design")
    add_body(doc, "The main experiment compares rolling dispatch, 2.1-min fixed-window MCF, and adaptive micro-batch clearing. The internal implementation labels are Rolling, Layer11, and Layer12, respectively; scientific labels are used below. The two centralized policies share the same OR-Tools assignment backend. All policies use the same road and energy table. Twenty independent holdout seeds from 20260801 to 20260820 drive per-loader, job-indexed triangular service streams. The draw key is the seed, loader identifier, and service index. Policy-dependent routing can change which truck receives a draw, so pairing is at the seeded-scenario level rather than by physical trip.")
    add_body(doc, "The primary outcome and confirmatory contrast are transported tonnage for adaptive clearing versus the prespecified 2.1-min fixed horizon. Completed trips, waiting components, SOC, timing, rolling comparisons, fixed-horizon screening, the screening-selected fixed control, and component removals are unadjusted exploratory summaries. Paired Student t confidence intervals use the 20 seed-wise differences and 19 degrees of freedom. Cohen's paired dz is the mean seed-wise difference divided by its sample standard deviation. The percentile bootstrap resamples the 20 paired differences with replacement 20,000 times. A separate 50,000-draw symmetry diagnostic randomly changes the signs of mean-centered paired residuals and adds each resampled mean to the observed mean; its percentile envelope assumes sign symmetry and is not a second confirmatory confidence interval. Generator seeds are 20260724 for throughput and 20260725 for combined waiting. The study varies loading time only; it does not test stochastic road travel, failures, prediction error, or facility-capacity uncertainty.")
    add_body(doc, "A second experiment uses 20 independent seeds from 20260901 to 20260920. It removes SOC urgency, resource-pressure adjustment, endgame window contraction, or all adaptive timing through a fixed-window variant. Each ablation uses the same seeds as the full adaptive configuration. The experiment identifies the contribution of clearing components but does not attribute significance to a component whose paired confidence interval crosses zero.")
    add_body(doc, "An expanded fixed-horizon control experiment screens nominal horizons of 0, 0.025, 0.050, 0.075, 0.100, 0.125, 0.150, 0.300, 0.450, 0.600, 0.900, 1.200, 1.500, 1.800, and 2.100 min on the five development seeds. Mean tonnages were 215,832, 215,872, 215,944, 215,804, 215,684, 215,628, 215,896, 215,484, 215,420, 215,336, 214,344, 214,072, 213,932, 214,140, and 214,000 t. All were internally feasible; the same lexicographic rule selected the interior 0.050-min setting. That setting was frozen before the 20-seed exploratory holdout comparison. A separate nominal 0.464-min comparator was chosen after observing an earlier adaptive realized-window mean, so it is explicitly post hoc. It is not an achieved-duration match: its holdout realized mean was 0.186 min, versus 0.462 min for adaptive clearing.")
    add_table(doc, 3, "Experimental protocol and inference boundaries.",
              ["Item", "Setting", "Status"], [
                  ["Fleet and shift", "100 trucks; 1,260 min", "Scenario setting"],
                  ["Road input", "5,710 anonymized field-derived segments", "Field-derived geometry"],
                  ["Travel and SOC", "Deterministic latest lookup table", "Mixed calibration/inference/fallback"],
                  ["Loading time", "Triangular 0.9/1.0/1.1 × baseline", "Only stochastic factor"],
                  ["Adaptive screen", "(minimum, target, θ): (3,7,1.2), (4,8,1.2), (2,6,0.6)", "Selected (2,6,0.6) on development seeds"],
                  ["Fixed-horizon screen", "15 settings from 0 to 2.10 min", "Selected 0.050 min on development seeds"],
                  ["Main seeds", "20260801–20260820", "Independent holdout"],
                  ["Ablation seeds", "20260901–20260920", "Independent paired ablation"],
                  ["Inference", "Paired t CI; percentile bootstrap; centered sign-resampling", "Primary contrast plus sensitivity"],
                  ["Solver", "OR-Tools 9.15.6755 minimum-cost flow", "Actual backend logged; fail closed"],
                  ["Excluded claims", "Deployment, global optimality, failures, congestion propagation", "Outside scope"]],
              widths=[3.5, 7.3, 4.5])

    add_heading(doc, "6. Results and Discussion")
    mainr = res["main_results"]; deltas = res["paired_deltas"]
    r0, r11, r12 = mainr["rolling"], mainr["layer11_refined"], mainr["layer12_adaptive"]
    d12r = deltas["layer12_adaptive_vs_rolling"]
    d12f = deltas["layer12_adaptive_vs_layer11_refined"]
    combined_wait = res["derived"]["layer12_vs_layer11_combined_wait_min"]
    matched = res.get("matched_control")
    diagnostics = res.get("statistical_diagnostics", {})
    throughput_diag = diagnostics.get("throughput", {})
    swap_delta = d12f["swap_queue_min"]["mean"]
    swap_change_text = (
        f"increased by {fmt(swap_delta,0)} min"
        if swap_delta >= 0
        else f"decreased by {fmt(abs(swap_delta),0)} min"
    )
    add_heading(doc, "6.1 Main paired comparison", 2)
    add_body(doc, f"Across the 20 holdout seeds, rolling dispatch transported a mean {fmt(r0['total_tons'],0)} t per shift. Fixed-horizon MCF transported {fmt(r11['total_tons'],0)} t, and adaptive clearing transported {fmt(r12['total_tons'],0)} t. Relative to rolling dispatch, adaptive clearing increased mean simulated throughput by {fmt(d12r['total_tons']['mean'],0)} t with paired 95% CI {ci_text(d12r['total_tons'])} t. The prespecified adaptive-versus-2.1-min difference was an increase of {fmt(d12f['total_tons']['mean'],0)} t ({fmt(throughput_diag.get('effect_pct', 100*d12f['total_tons']['mean']/r11['total_tons']),3)}%; paired dz={fmt(throughput_diag.get('paired_dz',0),3)}), with CI {ci_text(d12f['total_tons'])} t.")
    if throughput_diag:
        boot = throughput_diag["bootstrap_ci95"]; sign = throughput_diag["signflip_ci95"]
        add_body(doc, f"The adaptive-minus-fixed difference was positive in {throughput_diag['positive_pairs']} of {throughput_diag['n']} seed pairs. A paired bootstrap gave 95% interval [{fmt(boot[0])}, {fmt(boot[1])}] t, and a centered sign-flip sensitivity interval was [{fmt(sign[0])}, {fmt(sign[1])}] t. These checks address the difference distribution but do not remove simulator-model uncertainty.")
    combined_diag = diagnostics.get("combined_wait", {})
    if combined_diag:
        cboot = combined_diag["bootstrap_ci95"]; csign = combined_diag["signflip_ci95"]
        add_body(doc, f"For facility queue plus dispatch hold, the paired bootstrap interval was [{fmt(cboot[0])}, {fmt(cboot[1])}] truck-min and the centered sign-resampling interval was [{fmt(csign[0])}, {fmt(csign[1])}] truck-min.")
    if matched:
        tuned = matched["paired_comparisons"]["layer12_vs_tuned_fixed"]["metrics"]
        meanmatched = matched["paired_comparisons"]["layer12_vs_matched_0p464_fixed"]["metrics"]
        tuned_summary = matched["holdout_summaries"]["tuned_fixed"]
        nominal_summary = matched["holdout_summaries"]["matched_0p464_fixed"]
        add_body(doc, f"The expanded development screen selected a {matched['selected_window_min']:.3f}-min horizon. On holdout seeds, that policy transported a mean {fmt(tuned_summary['total_tons_mean'],0)} t and completed a mean {fmt(tuned_summary['completed_trips_mean'],2)} trips, with {fmt(tuned_summary['truck_queue_min_mean'],1)} facility-queue min, {fmt(tuned_summary['dispatch_hold_min_mean'],1)} hold min, and minimum SOC {fmt(tuned_summary['minimum_soc_pct_mean'],3)}%. In this exploratory contrast, adaptive clearing transported {fmt(abs(tuned['total_tons']['mean']),0)} t less (adaptive-minus-fixed 95% CI {ci_text(tuned['total_tons'])} t). The post-hoc nominal 0.464-min comparator transported {fmt(nominal_summary['total_tons_mean'],0)} t; adaptive clearing transported {fmt(abs(meanmatched['total_tons']['mean']),0)} t less (95% CI {ci_text(meanmatched['total_tons'])} t). Thus adaptive clearing improves on the original 2.1-min setting but does not outperform a screening-selected short fixed horizon in this oracle-information scenario.")
    add_body(doc, f"Adaptive clearing reduced dispatch hold by {fmt(abs(d12f['dispatch_hold_min']['mean']),0)} truck-min relative to the 2.1-min horizon, with a 95% interval of {ci_text(d12f['dispatch_hold_min'])} min for the signed difference. Loading queueing increased by {fmt(d12f['load_queue_min']['mean'],0)} min, whereas swapping queueing {swap_change_text}. Their net facility-queue difference was an increase of {fmt(d12f['truck_queue_min']['mean'],0)} min with interval {ci_text(d12f['truck_queue_min'])}. Facility queue plus dispatch hold decreased by {fmt(abs(combined_wait['mean']),0)} truck-min; the signed adaptive-minus-fixed interval was {ci_text(combined_wait)}.")
    add_body(doc, "Table 4 reports policy means. Figure 4 compares the three principal outcomes, and Figure 5 separates physical queues from dispatch hold. Table 5 then reports seed-wise paired effects.")
    main_rows = [
        ["Rolling", fmt(r0["total_tons"],0), fmt(r0["completed_trips"],2), fmt(r0["truck_queue_min"],1), fmt(r0["dispatch_hold_min"],1), fmt(r0["minimum_soc_pct"],3)],
        ["Fixed 2.1 min", fmt(r11["total_tons"],0), fmt(r11["completed_trips"],2), fmt(r11["truck_queue_min"],1), fmt(r11["dispatch_hold_min"],1), fmt(r11["minimum_soc_pct"],3)],
        ["Adaptive", fmt(r12["total_tons"],0), fmt(r12["completed_trips"],2), fmt(r12["truck_queue_min"],1), fmt(r12["dispatch_hold_min"],1), fmt(r12["minimum_soc_pct"],3)]]
    if matched:
        main_rows.extend([
            [f"Selected fixed {matched['selected_window_min']:.3f} min", fmt(tuned_summary["total_tons_mean"],0), fmt(tuned_summary["completed_trips_mean"],2), fmt(tuned_summary["truck_queue_min_mean"],1), fmt(tuned_summary["dispatch_hold_min_mean"],1), fmt(tuned_summary["minimum_soc_pct_mean"],3)],
            ["Post-hoc nominal 0.464 min", fmt(nominal_summary["total_tons_mean"],0), fmt(nominal_summary["completed_trips_mean"],2), fmt(nominal_summary["truck_queue_min_mean"],1), fmt(nominal_summary["dispatch_hold_min_mean"],1), fmt(nominal_summary["minimum_soc_pct_mean"],3)]])
    add_table(doc, 4, "Mean holdout performance over 20 paired seeds.",
              ["Policy", "Tonnage (t)", "Trips", "Facility queue (min)", "Dispatch hold (min)", "Minimum SOC (%)"], main_rows,
              widths=[3.2,2.5,2.0,3.2,3.0,2.4])
    add_figure(doc, args.figures / "fig4_main_results.png", 4, "Mean throughput, dispatch hold, and facility queueing; annotations give paired tonnage intervals against the 2.1-min and screening-selected fixed controls.", width_cm=17.0)
    add_figure(doc, args.figures / "fig5_waiting_and_batching.png", 5, "Waiting-time decomposition and directly tabulated micro-batch behavior.", width_cm=17.0)

    add_heading(doc, "6.2 Clearing behavior, computation, and provenance", 2)
    add_body(doc, f"The fixed-window policy formed batches with mean size {fmt(r11['mean_batch_size'],3)} and mean realized window {fmt(r11['mean_batch_window_min'],3)} min. Adaptive clearing produced {fmt(r12['mean_batch_size'],3)} requests per batch and a {fmt(r12['mean_batch_window_min'],3)} min realized window. Median and 95th-percentile assignment times were {fmt(r12['decision_time_p50_ms'],3)} and {fmt(r12['decision_time_p95_ms'],3)} ms. These measurements exclude feature construction and event processing, so they do not establish end-to-end deployment latency.")
    prov = r12["provenance_pct"]
    add_body(doc, f"During adaptive runs, {fmt(prov['gps_calibrated'],3)}% of traveled distance used GPS-supported segment speed with task-aggregate SOC allocation, {fmt(prov['inferred'],3)}% used same-segment inference, and {fmt(prov['formula_fallback'],3)}% used formula completion. These distance-weighted shares differ from table-row counts because policies traverse states unevenly.")
    paired_rows = [
                  ["Throughput (t)", fmt(d12f["total_tons"]["mean"]), ci_text(d12f["total_tons"]), "Positive favors adaptive"],
                  ["Completed trips", fmt(d12f["completed_trips"]["mean"]), ci_text(d12f["completed_trips"]), "Positive favors adaptive"],
                  ["Facility queue (min)", fmt(d12f["truck_queue_min"]["mean"]), ci_text(d12f["truck_queue_min"]), "Waiting transfer if positive"],
                  ["Dispatch hold (min)", fmt(d12f["dispatch_hold_min"]["mean"]), ci_text(d12f["dispatch_hold_min"]), "Negative favors adaptive"],
                  ["Facility queue + hold (min)", fmt(combined_wait["mean"]), ci_text(combined_wait), "Negative favors adaptive"],
                  ["Minimum SOC (points)", fmt(d12f["minimum_soc_pct"]["mean"],5), f"[{fmt(d12f['minimum_soc_pct']['ci95_low'],5)}, {fmt(d12f['minimum_soc_pct']['ci95_high'],5)}]", "Mean difference; not a safety bound"]]
    if matched:
        paired_rows.extend([
            [f"Tonnage vs selected {matched['selected_window_min']:.3f}", fmt(tuned["total_tons"]["mean"]), ci_text(tuned["total_tons"]), "Exploratory; positive favors adaptive"],
            ["Post-hoc tonnage vs 0.464", fmt(meanmatched["total_tons"]["mean"]), ci_text(meanmatched["total_tons"]), "Post-hoc; positive favors adaptive"]])
    add_table(doc, 5, "Paired effects for adaptive clearing and fixed-window controls.",
              ["Adaptive minus comparator", "Mean difference", "95% CI", "Interpretation"], paired_rows,
              widths=[4.2,2.8,4.0,4.6])
    mechanism_headers = ["Metric", "Fixed 2.1", "Adaptive", "Unit"]
    mechanism_rows = [
        ["Mean realized window", fmt(r11["mean_batch_window_min"],3), fmt(r12["mean_batch_window_min"],3), "min"],
        ["Mean batch size", fmt(r11["mean_batch_size"],3), fmt(r12["mean_batch_size"],3), "requests"],
        ["Median assignment time", fmt(r11["decision_time_p50_ms"],3), fmt(r12["decision_time_p50_ms"],3), "ms/call"],
        ["95th-percentile assignment time", fmt(r11["decision_time_p95_ms"],3), fmt(r12["decision_time_p95_ms"],3), "ms/call"]]
    if matched:
        mechanism_headers = ["Metric", "Fixed 2.1", "Adaptive", f"Selected {matched['selected_window_min']:.3f}", "Nominal 0.464"]
        mechanism_rows = [
            ["Realized window (min)", fmt(r11["mean_batch_window_min"],3), fmt(r12["mean_batch_window_min"],3), fmt(tuned_summary["mean_batch_window_min_mean"],3), fmt(nominal_summary["mean_batch_window_min_mean"],3)],
            ["Batch size (requests)", fmt(r11["mean_batch_size"],3), fmt(r12["mean_batch_size"],3), fmt(tuned_summary["mean_batch_size_mean"],3), fmt(nominal_summary["mean_batch_size_mean"],3)],
            ["Median assignment (ms)", fmt(r11["decision_time_p50_ms"],3), fmt(r12["decision_time_p50_ms"],3), fmt(tuned_summary["decision_time_p50_ms_mean"],3), fmt(nominal_summary["decision_time_p50_ms_mean"],3)],
            ["P95 assignment (ms)", fmt(r11["decision_time_p95_ms"],3), fmt(r12["decision_time_p95_ms"],3), fmt(tuned_summary["decision_time_p95_ms_mean"],3), fmt(nominal_summary["decision_time_p95_ms_mean"],3)]]
    add_table(doc, 6, "Observed micro-batch mechanism and computation metrics.",
              mechanism_headers, mechanism_rows,
              widths=[4.5,2.7,2.7,2.7,3.1] if matched else [5.2,3.7,3.7,2.5])
    add_heading(doc, "6.3 Internal constraint checks and component ablation", 2)
    add_body(doc, "Trace intervals are clipped to the 1,260 min shift. Per-truck overlap is total interval duration minus merged union duration and is recomputed from immutable trace intervals. The reported time-accounting residual is not treated as an independent audit: unclassified idle is defined as the remaining fleet capacity, so the closure identity is algebraic. Across rolling, 2.1-min fixed, and adaptive runs, mean unclassified idle was 7.399%, 4.528%, and 5.093% of fleet time, respectively. It remains a disclosed residual category rather than evidence of temporal validity.")
    add_body(doc, "Hard-constraint, below-15% SOC, and unreturned-truck counts are emitted by the same simulator that enforces admission. They are internal consistency counters, not an independent energy replay or field-safety validation. The 15% counter is distinct from the 19% swap-arrival limit, 21.5808% transport/parking reserve, and 31.2643% forced-swap trigger. All 60 main-policy runs, 40 additional fixed-control runs, and 100 ablation runs reported zero such counters and zero trace overlap. Minimum SOC clusters near 19% and is not a battery-health recommendation.")
    add_table(doc, 7, "Internal constraint and trace-overlap checks.",
              ["Experiment", "Runs", "Hard/low-SOC/unreturned", "Trace overlap"], [
                  ["Main policies", "60", "0 / 0 / 0", "0 min"],
                  ["Additional fixed controls", "40", "0 / 0 / 0", "0 min"],
                  ["Component ablation", "100", "0 / 0 / 0", "0 min"]],
              widths=[4.3,2.0,6.3,3.0])
    abl = res["ablation"]
    rows=[]
    for name, v in abl.items():
        if name == "full":
            rows.append(["Full adaptive", fmt(v["total_tons_mean"],0), "Reference", "Reference", "20/20"])
        else:
            td=v["paired_vs_full"]["total_tons"]; hd=v["paired_vs_full"]["dispatch_hold_min"]
            label=name.replace("no_","No ").replace("_"," ").title().replace("Soc", "SOC").replace("Fixed Window Timing", "Fixed 2.1-min timing")
            rows.append([label, fmt(v["total_tons_mean"],0), f"{fmt(td['mean'],0)}\n{ci_text(td,0)}", f"{fmt(hd['mean'],1)}\n{ci_text(hd,1)}", "20/20"])
    add_table(doc, 8, "Exploratory component ablation on independent seeds 20260901–20260920.",
              ["Variant", "Mean tons", "Δ tons [95% CI]", "Δ hold [95% CI]", "Audited"], rows,
              widths=[3.4,2.1,4.4,4.4,1.5])
    add_body(doc, "Figure 6 visualizes the same paired ablation intervals; positive values denote an increase relative to the full adaptive policy.")
    add_figure(doc, args.figures / "fig6_ablation.png", 6, "Paired component-ablation effects with 95% confidence intervals.", width_cm=17.0)
    nr = abl["no_resource_pressure"]["paired_vs_full"]
    add_body(doc, f"The component intervals are exploratory and do not identify interactions. Removing resource pressure produced signed differences of {fmt(nr['total_tons']['mean'],1)} t in throughput and {fmt(nr['dispatch_hold_min']['mean'],1)} truck-min in dispatch hold relative to the full rule; neither interval supports a production benefit from retaining that term. SOC urgency and endgame contraction are therefore treated as response guards, not individually production-improving components. The fixed 2.1-min timing variant provides the direct bundle-level test of adaptive timing.")

    add_heading(doc, "6.4 Practical meaning and limitations", 2)
    add_body(doc, f"The principal result concerns benchmark design. The 2.1-min horizon pays a visible hold cost, and adaptive clearing reduces that cost. However, the development-screened {matched['selected_window_min']:.3f}-min horizon transports more material than the adaptive rule. The present evidence therefore does not justify adaptive state logic on production grounds. Its useful elements are the explicit SOC/shift guards and the auditable decomposition of where waiting moves. The short fixed horizon is the higher-tonnage option in this modeled oracle-information scenario; operational selection still requires a causal forecast and disturbance tests.")
    add_body(doc, f"Several limitations bound the result. Both centralized policies inspect exact future completion events; this is an oracle benchmark, not a deployable clearing implementation. Task semantics are inferred from route direction and facility proximity because payload is not observed directly. Loader roles, swapping capacity, truck mix, payload, and service times include scenario assumptions awaiting business confirmation. Dumping is parallel service. Road travel is deterministic, road-capacity spillback and failures are absent, and {fmt(prov['formula_fallback'],3)}% of adaptive traveled distance relies on formula completion. Arc truncation and zero loader-slot-position cost further limit the assignment optimum. The configuration is a single 100-truck normal-operation computational case, not a historical replay, independent safety validation, global optimum, or claim for smaller fleets and disrupted conditions.")

    add_heading(doc, "7. Conclusions")
    add_body(doc, "This study treats micro-batch clearing as a separate decision above a common minimum-cost-flow assignment model. A traceable road table separates direct calibration, same-segment inference, and formula completion. Full-chain SOC masks, shift-end return checks, and committed resource calendars define simulated feasibility. The adaptive rule then compares marginal hold with a bounded coordination proxy and contracts the window for urgent or end-of-shift requests.")
    add_body(doc, f"Against the original 2.1-min horizon, adaptive clearing increased simulated throughput by {fmt(d12f['total_tons']['mean'],0)} t and reduced dispatch hold by {fmt(abs(d12f['dispatch_hold_min']['mean']),0)} truck-min. All specified internal simulator counters and trace-overlap checks were zero. The exploratory fixed-control experiment changes the interpretation: the screening-selected {matched['selected_window_min']:.3f}-min horizon exceeded adaptive throughput by {fmt(abs(tuned['total_tons']['mean']),0) if matched else 'N/A'} t. The contribution is therefore a traceable oracle-information clearing-time evaluation with publicly reproducible tabulation from released run outputs, and a negative result for added state dependence in one normal-operation case, rather than evidence that the adaptive rule is generally superior.")
    add_body(doc, "Future work should replace oracle events with a recalibrated causal completion-time forecast, test forecast error, validate task semantics and service parameters, replay historical dispatch decisions, and model stochastic road travel, capacity propagation, fleet sizes, and failures. Independent event and energy replay is also required before any field-safety or deployment claim.")

    add_heading(doc, "Data Availability")
    add_body(doc, "Raw operational GPS data, identifiable mine geometry, and the private field-derived query table are withheld because of commercial sensitivity; access requires permission from the data owner. For double-blind review, the repository locator and immutable commit identifier are withheld in this manuscript and will be supplied through the journal's confidential submission channel. The archived paper/final/results directory contains run-level JSON sufficient to reproduce all reported tables and figures from released outputs, while Layer12_Results.xlsx provides the audited tabulation. Frozen configurations, scripts, environment metadata, and SHA-256 fields are included. The distributed synthetic fixtures reproduce software tests but cannot reproduce the private-data simulations.", first_line=False)
    add_heading(doc, "Funding")
    add_body(doc, "[Withheld for double-blind review; to be completed by the authors before submission.]", first_line=False)
    add_heading(doc, "Conflict of Interest")
    add_body(doc, "[Withheld for double-blind review; to be completed by the authors before submission.]", first_line=False)
    add_heading(doc, "Author Contributions")
    add_body(doc, "[Withheld for double-blind review; to be completed by the authors before submission.]", first_line=False)
    add_heading(doc, "References")
    for i, ref in enumerate(references, 1):
        parts = [format_authors(ref.get("authors", "")), ref.get("title", ""), ref.get("venue", "")]
        tail = ", ".join(str(x) for x in [ref.get("year"), ref.get("volume"), ref.get("issue"), ref.get("pages")] if x)
        text = f"[{i}] " + ". ".join(x.strip(" .") for x in parts if x).strip() + (f", {tail}" if tail else "")
        if ref.get("doi"): text += f". https://doi.org/{ref['doi'].replace('https://doi.org/','')}"
        elif ref.get("url"): text += f". {ref['url']}"
        p = doc.add_paragraph(); r=p.add_run(text); set_run_font(r,size=8.5)
        p.paragraph_format.left_indent=Cm(0.6); p.paragraph_format.first_line_indent=Cm(-0.6); p.paragraph_format.space_after=Pt(2)

    for section in doc.sections:
        section.different_first_page_header_footer = False
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fld = OxmlElement("w:fldSimple"); fld.set(qn("w:instr"), "PAGE")
        footer._p.append(fld)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(args.output)
    count = body_word_count(doc)
    print(json.dumps({"output": str(args.output), "body_word_count": count, "references": len(references)}, indent=2))
    if count >= 8000: raise RuntimeError(f"body word count {count} exceeds limit")


if __name__ == "__main__":
    main()

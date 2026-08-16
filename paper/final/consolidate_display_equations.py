"""Consolidate formula-dense prose into reviewer-friendly display blocks.

The input is the equation-normalized manuscript.  This patch changes only
formula-dense paragraphs and preserves the remaining DOCX package members.
New mathematical blocks are native, editable Word equations (OMML).
"""

from __future__ import annotations

import argparse
import copy
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree

from normalize_word_equations import M, NS, W, omml_from_latex


XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


REPLACEMENTS: dict[str, list[tuple[str, str]]] = {
    "Direct speed calibration has first priority.": [
        ("text", "Direct speed calibration has first priority. GPS supplies segment speeds, while task-level telemetry supplies start-to-end SOC change per kilometer. The task-level loss is allocated to matched segment-direction-task-payload groups with at least 20 observations and then mapped to the two truck classes. This preserves the observed loss over each matched task chain. Missing states follow a fixed hierarchy: reverse-direction inference, payload inference, truck-class scaling, and formula completion. The clipping and grade operators are"),
        ("math", r"g^{+}=\max(g,0),\qquad g^{-}=\min(g,0),\qquad C(x;l,u)=\min\!\left(u,\max(l,x)\right)"),
        ("text", "The formula-completed speeds are"),
        ("math", r"u_{\mathrm{empty}}=C\!\left(31-1.15g^{+}+0.55\lvert g^{-}\rvert;10,42\right),\qquad u_{\mathrm{loaded}}=C\!\left(23-1.70g^{+}+0.55\lvert g^{-}\rvert;8,42\right)"),
        ("text", "The corresponding SOC-rate model and coefficient sets are"),
        ("math", r"r_{\mathrm{SOC}}=\max\!\left(0.18,b+ag^{+}-r\lvert g^{-}\rvert\right)"),
        ("math", r"(b,a,r)_{\mathrm{empty}}=(0.72,0.018,0.008),\qquad (b,a,r)_{\mathrm{loaded}}=(3.15,0.045,0.012)"),
        ("text", "Speed is expressed in km/h and the SOC rate in percentage points per kilometer. For the 60-t class, the coefficient b is multiplied by 0.92. All 5,710 by 2 by 2 by 2 combinations are populated, producing 45,680 rows."),
    ],
    "For executable completion,": [
        ("text", "Reverse-direction completion uses the following parameter sets and transformations:"),
        ("math", r"(a_{u},a_{r},L)_{\mathrm{loaded}}=(1.2,0.025,8),\qquad (a_{u},a_{r},L)_{\mathrm{empty}}=(0.8,0.012,10)"),
        ("math", r"u=C\!\left(u_{0}-a_{u}\max(\Delta g,0)+0.35\max(-\Delta g,0);L,45\right)"),
        ("math", r"r=\max\!\left\{0.15,r_{0}\left[1+a_{r}\max(\Delta g,0)\right]\left[1-\min\!\left(0.006\max(-\Delta g,0),0.12\right)\right]\right\}"),
        ("text", "Here, the grade difference is the target grade minus the source grade. The parameter sets apply to loaded and empty states, respectively."),
    ],
    "Loaded-from-empty inference uses": [
        ("text", "Payload-state completion applies the following transformations:"),
        ("math", r"u_{\mathrm{L\leftarrow E}}=C\!\left[u_{0}\left(0.76-\min(0.012g^{+},0.16)\right);8,45\right],\qquad r_{\mathrm{L\leftarrow E}}=\max\!\left[0.15,r_{0}(4+0.08g^{+})\right]"),
        ("math", r"u_{\mathrm{E\leftarrow L}}=C\!\left[u_{0}\left(1.22+\min(0.006\lvert g^{-}\rvert,0.10)\right);10,45\right],\qquad r_{\mathrm{E\leftarrow L}}=\max(0.15,0.24r_{0})"),
        ("math", r"(u,r)_{60\,\mathrm{t}}=(1.03u,0.92r),\qquad (u,r)_{100\,\mathrm{t}}=(0.98u,1.08r),\qquad u\leftarrow C(u;8,45)"),
        ("text", "The first line infers a loaded state from an empty state; the second performs the reverse inference. Truck-class scaling is applied last, followed by the speed clamp. The archived builder implements this order exactly."),
    ],
    "Here j and q are zero-based slot indices;": [
        ("text", "The haul-cost components are defined as"),
        ("math", r"T[\mathrm{H}]=t_{\mathrm{empty}}+L+t_{\mathrm{load}}+t_{\mathrm{loaded}}+D+t_{\mathrm{unload}},\qquad L=\max\!\left(0,t_{\mathrm{loader\ ready}}-t_{\mathrm{arrival}}\right),\qquad D=0"),
        ("math", r"I[\mathrm{L}]=\max\!\left(0,n_{\ell}-\operatorname{mean}(n_{\ell})\right),\qquad S=\min(\mathrm{SOC}_{\mathrm{rem}},50)"),
        ("text", "The battery-swap components are"),
        ("math", r"T[\mathrm{B}]=t_{\mathrm{station}},\qquad W[\mathrm{B}]=\max\!\left[0,\max(t_{\mathrm{bay\ ready}},t_{\mathrm{pack\ ready}})-t_{\mathrm{arrival}}\right]"),
        ("math", r"I[\mathrm{B}]=\max\!\left(0,n_{s}-\operatorname{mean}(n_{s})\right),\qquad h=\max\!\left(0,19-\mathrm{SOC}_{\mathrm{arrival}}\right)"),
        ("text", "Indices j and q are zero-based. The symbols H, B, and L denote haul, battery-swap, and loader terms. Loading uses the 1.10-times-nominal feasibility bound, whereas the triangular service draw occurs only after commitment. The remaining SOC term is evaluated after both route losses. The payload is measured in tonnes, imbalance terms in jobs, and SOC terms in percentage points. Hard screening makes the arrival deficit h zero. The main graph uses zero loader-slot price; the priced sensitivity uses nominal loader service time. The negative terms are minute-equivalent rewards. The intercept and bay-occupation coefficient are inherited values and were not retuned."),
    ],
    "For chunk B,": [
        ("text", "For a request chunk, the feasible-key and dummy-key sets are"),
        ("math", r"d=\max(0,b-\lvert U\rvert),\qquad D=\{d_{1},\ldots,d_{d}\},\qquad A(i)=J_{p}(i)\cup D"),
        ("text", "The integer arc costs are"),
        ("math", r"c(i,k)=\begin{cases}\operatorname{round}(1000C[\mathrm{H}]),&k\ \mathrm{is\ haul}\\\operatorname{round}(1000C[\mathrm{B}]),&k\ \mathrm{is\ swap}\\\operatorname{round}(1000T_{\mathrm{return}}),&k\ \mathrm{is\ private\ return}\\\operatorname{round}(1000M),&k\in D\end{cases},\qquad M=10^{6}"),
        ("text", "Here, Jp(i) contains the retained feasible haul and swap keys and any permitted private-return key; U is their union. Each dummy key has unit capacity. A binary assignment variable exists only for a key in A(i). The joint assignment then solves"),
    ],
    "The collector can accumulate 100 simultaneous requests,": [
        ("text", "The collector can accumulate 100 simultaneous requests, but each MCF chunk contains at most 20. Candidate-node limits for a chunk of size b are"),
        ("math", r"N_{\mathrm{loader}}(b)=\min\!\left(8,\lceil b/10\rceil+2\right),\qquad N_{\mathrm{station}}(b)=\lceil b/5\rceil+2"),
        ("text", "Active-until is zero initially and thereafter equals completion of the latest committed transport, swap, or return. Requests are sorted by SOC, active-until, and truck identifier. Consecutive chunks share a timestamp, so later chunks observe updated resource clocks. At the maximum chunk size, the rules generate at most 40 transport and 30 swap nodes when both action classes are eligible. Stable sorting ranks unrounded costs and preserves scenario order before slot index. The retained graph keeps at most 12 transport and eight swap arcs per truck. Loader-slot position has no added cost."),
    ],
    "The network has a source with supply b,": [
        ("text", "The flow network contains a source with supply b, truck nodes, unit-capacity task keys, and a sink with demand b. Absent arcs encode infeasibility. The dummy penalty is"),
        ("math", r"M=10^{6},\qquad c_{\mathrm{dummy}}=1000M=10^{9}"),
        ("text", "Every truck connects to every dummy. If no dummy is needed but Hall's condition fails, OR-Tools returns a non-OPTIMAL status and invalidates the run; this did not occur. OPTIMAL applies only to one retained chunk graph, including dummies, rather than to the unpruned graph or the full shift."),
    ],
    "The indexed task nodes are assignment placeholders,": [
        ("text", "The indexed task nodes are assignment placeholders rather than advance reservations. Their within-resource slot prices are"),
        ("math", r"\kappa=0,\qquad \Delta c_{\mathrm{station}}(q)=9q"),
        ("text", "Thus, slots at the same loader have equal candidate cost, whereas station slots differ by bay occupation. After the MCF solution, trucks are processed in the stated order. Current loader and station clocks determine realized arrival, queueing, and pack selection. Each discharged replacement receives a 60-min ready time, and the updated clocks are visible to later commitments in the batch."),
    ],
    "Here θ is the base value,": [
        ("text", "The resource-pressure inputs are computed from loader and station delays:"),
        ("math", r"d_{\ell}(t)=\max\!\left(0,t_{\ell,\mathrm{available}}-t(B)\right),\qquad d_{s}(t)=\max\!\left[0,\max(t_{s,\mathrm{bay}} ,t_{s,\mathrm{pack}})-t(B)\right]"),
        ("text", "Their mean is divided by 10 min and capped at 2 to obtain the pressure term. The screened parameter vectors and the selected configuration are"),
        ("math", r"(b_{\min},m^{\ast},\theta)\in\{(3,7,1.2),(4,8,1.2),(2,6,0.6)\}"),
        ("math", r"(W_{1},b_{\min},m^{\ast},\theta,\lambda)=(2.1\ \mathrm{min},2,6,0.6\ \mathrm{truck\!\mbox{-}\!min},0.35)"),
        ("text", "The corresponding five-seed mean tonnages were 214,340, 214,468, and 215,000 t. Selection was lexicographic: internal feasibility, mean tonnage, facility queue, and dispatch hold. In the coordination proxy, theta is the base value, lambda scales resource pressure, and the target size is six. Inference is limited to this selected rule."),
    ],
    "If a truck already in the batch is within": [
        ("text", "If a truck already in the batch is within 4 percentage points of the forced-swap threshold, additional wait is limited to 0.2 min. Near shift end, the permitted window contracts as remaining time enters the endgame horizon:"),
    ],
    "Here W0=0.15 min is the minimum window,": [
        ("math", r"W_{0}=0.15\ \mathrm{min},\qquad W_{1}=2.10\ \mathrm{min},\qquad H=120\ \mathrm{min}"),
        ("text", "The permitted wait therefore decreases linearly near shift end. Return feasibility is checked at every proposed admission. A singleton may clear when no scheduled completion lies in the window or when an urgency, return, or endgame guard rejects the next request. Otherwise, requests are admitted until the minimum size of two is reached."),
    ],
    "The collector first pops the earliest eligibility event": [
        ("text", "The collector first pops the earliest eligibility event and initializes the batch. It then peeks at the next committed request. A request is rejected if any member of the enlarged batch lacks a feasible return plan or violates the effective-window or SOC-waiting guard. Simultaneous events are admitted. The admission rule is"),
        ("math", r"\lvert B\rvert<2\quad \mathrm{or}\quad \Delta H(B,j)\leq V(B,t)"),
        ("text", "Below the minimum size, admission does not use the proxy test. Thereafter, marginal holding cost must not exceed the coordination-value proxy."),
    ],
    "A zero-wait MCF control sets": [
        ("text", "A zero-wait MCF control uses a fixed clearing window of 0 min on the same 20 holdout seeds. No parameter is fitted, but this control was motivated after viewing initial comparisons and remains exploratory."),
    ],
    "The locked-protocol experiment completed": [
        ("text", "The locked-protocol experiment completed all 60 planned runs without tuning. Mean transported tonnage was 215,763 t for fixed 0.050-min clearing, 215,730 t for zero-wait clearing, and 214,723 t for adaptive clearing. The paired contrasts were"),
        ("math", r"\Delta_{\mathrm{A-F}}=-1040\ \mathrm{t},\quad 95\%\ \mathrm{CI}=[-1483.64,-596.36]\ \mathrm{t},\quad \mathrm{MCSE}=212.0\ \mathrm{t},\quad d_{z}=-1.10"),
        ("math", r"\Delta_{\mathrm{A-Z}}=-1007\ \mathrm{t},\quad 95\%\ \mathrm{CI}=[-1406.74,-607.26]\ \mathrm{t},\quad \mathrm{MCSE}=191.0\ \mathrm{t},\quad d_{z}=-1.18"),
        ("text", "Here, A-F and A-Z denote adaptive minus fixed and adaptive minus zero-wait, respectively; dz is the paired standardized effect. Both interval half-widths met the 600-t precision target."),
    ],
    "Independent seeds 20261001": [
        ("text", "Independent seeds 20261001-20261020 form a two-by-two sensitivity: retained versus fully expanded arcs are crossed with zero versus one nominal loading duration for each successive loader slot. A 20-request chunk generates at most 40 transport and 30 swap candidates per truck before arc retention. Setting top-k to 1,000 therefore retains every generated arc. No coefficient was tuned on these seeds. All cell contrasts and factorial effects use paired Student's t intervals with 19 degrees of freedom."),
    ],
}


def paragraph_text(paragraph: etree._Element) -> str:
    return "".join(paragraph.xpath(".//w:t/text() | .//m:t/text()", namespaces=NS))


def base_ppr(template: etree._Element) -> etree._Element | None:
    ppr = template.find("w:pPr", namespaces=NS)
    return copy.deepcopy(ppr) if ppr is not None else None


def base_rpr(template: etree._Element) -> etree._Element | None:
    rpr = template.find(".//w:r/w:rPr", namespaces=NS)
    return copy.deepcopy(rpr) if rpr is not None else None


def text_paragraph(template: etree._Element, text: str) -> etree._Element:
    paragraph = etree.Element(f"{W}p")
    ppr = base_ppr(template)
    if ppr is not None:
        paragraph.append(ppr)
    run = etree.SubElement(paragraph, f"{W}r")
    rpr = base_rpr(template)
    if rpr is not None:
        run.append(rpr)
    node = etree.SubElement(run, f"{W}t")
    if text.startswith(" ") or text.endswith(" "):
        node.set(XML_SPACE, "preserve")
    node.text = text
    return paragraph


def set_child_value(parent: etree._Element, tag: str, value: str) -> None:
    child = parent.find(tag, namespaces=NS)
    if child is None:
        child = etree.SubElement(parent, f"{W}{tag.split(':')[-1]}")
    child.set(f"{W}val", value)


def keep_with_next(paragraph: etree._Element) -> None:
    ppr = paragraph.find("w:pPr", namespaces=NS)
    if ppr is None:
        ppr = etree.Element(f"{W}pPr")
        paragraph.insert(0, ppr)
    if ppr.find("w:keepNext", namespaces=NS) is None:
        etree.SubElement(ppr, f"{W}keepNext")


def display_paragraph(template: etree._Element, latex: str, transform: etree.XSLT) -> etree._Element:
    paragraph = etree.Element(f"{W}p")
    ppr = base_ppr(template)
    if ppr is None:
        ppr = etree.Element(f"{W}pPr")
    ind = ppr.find("w:ind", namespaces=NS)
    if ind is not None:
        ppr.remove(ind)
    set_child_value(ppr, "w:jc", "center")
    spacing = ppr.find("w:spacing", namespaces=NS)
    if spacing is None:
        spacing = etree.SubElement(ppr, f"{W}spacing")
    spacing.set(f"{W}before", "60")
    spacing.set(f"{W}after", "60")
    paragraph.append(ppr)

    math_para = etree.SubElement(paragraph, f"{M}oMathPara")
    math_para_pr = etree.SubElement(math_para, f"{M}oMathParaPr")
    math_jc = etree.SubElement(math_para_pr, f"{M}jc")
    math_jc.set(f"{M}val", "center")
    math_para.append(omml_from_latex(latex, transform))
    return paragraph


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--mml2omml",
        type=Path,
        default=Path(r"C:\Program Files\Microsoft Office\root\Office16\MML2OMML.XSL"),
    )
    args = parser.parse_args()
    transform = etree.XSLT(etree.parse(str(args.mml2omml)))

    with ZipFile(args.input, "r") as source_zip:
        members = {name: source_zip.read(name) for name in source_zip.namelist()}
    root = etree.fromstring(members["word/document.xml"])

    targets: dict[str, etree._Element] = {}
    for paragraph in root.xpath(".//w:body//w:p", namespaces=NS):
        visible = paragraph_text(paragraph)
        for prefix in REPLACEMENTS:
            if visible.startswith(prefix):
                if prefix in targets:
                    raise RuntimeError(f"Duplicate paragraph prefix: {prefix}")
                targets[prefix] = paragraph
                break

    missing = sorted(set(REPLACEMENTS) - set(targets))
    if missing:
        raise RuntimeError(f"Target paragraphs not found: {missing}")

    added_math = 0
    for prefix, blocks in REPLACEMENTS.items():
        target = targets[prefix]
        parent = target.getparent()
        position = parent.index(target)
        new_nodes: list[etree._Element] = []
        for kind, payload in blocks:
            if kind == "text":
                node = text_paragraph(target, payload)
            elif kind == "math":
                node = display_paragraph(target, payload, transform)
                added_math += 1
            else:
                raise RuntimeError(f"Unknown block kind: {kind}")
            new_nodes.append(node)

        for index, node in enumerate(new_nodes[:-1]):
            current_kind = blocks[index][0]
            next_kind = blocks[index + 1][0]
            if next_kind == "math" or (current_kind == "math" and next_kind == "math"):
                keep_with_next(node)

        for offset, node in enumerate(new_nodes):
            parent.insert(position + offset, node)
        parent.remove(target)

    members["word/document.xml"] = etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.output, "w", ZIP_DEFLATED) as output_zip:
        for name, payload in members.items():
            output_zip.writestr(name, payload)

    print({"output": str(args.output), "paragraph_groups": len(targets), "new_display_equations": added_math})


if __name__ == "__main__":
    main()

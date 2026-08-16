"""Add the post-hoc Basic Rule weak baseline to the revised manuscript."""

from __future__ import annotations

import argparse
import copy
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt


XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def replace_paragraph_text(paragraph, text: str) -> None:
    first_rpr = paragraph._p.find(".//" + qn("w:rPr"))
    saved_rpr = copy.deepcopy(first_rpr) if first_rpr is not None else None
    for child in list(paragraph._p):
        if child.tag != qn("w:pPr"):
            paragraph._p.remove(child)
    run = OxmlElement("w:r")
    if saved_rpr is not None:
        run.append(saved_rpr)
    node = OxmlElement("w:t")
    if text.startswith(" ") or text.endswith(" "):
        node.set(XML_SPACE, "preserve")
    node.text = text
    run.append(node)
    paragraph._p.append(run)


def replace_by_prefix(document: Document, prefix: str, text: str) -> None:
    matches = [p for p in document.paragraphs if p.text.strip().startswith(prefix)]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one paragraph for {prefix!r}, found {len(matches)}")
    replace_paragraph_text(matches[0], text)


def set_cell_text(cell, text: str) -> None:
    paragraph = cell.paragraphs[0]
    replace_paragraph_text(paragraph, text)
    for extra in list(cell.paragraphs[1:]):
        cell._tc.remove(extra._p)


def set_table_widths(table, widths: list[int]) -> None:
    if len(table.columns) != len(widths):
        raise RuntimeError((len(table.columns), len(widths)))
    table.autofit = False
    grid_cols = table._tbl.tblGrid.gridCol_lst
    for grid_col, width in zip(grid_cols, widths):
        grid_col.set(qn("w:w"), str(width))
    for row in table.rows:
        for cell, width in zip(row.cells, widths):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:type"), "dxa")
            tc_w.set(qn("w:w"), str(width))
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.insert(0, tbl_w)
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(sum(widths)))


def set_table_cell_margins(table, margin: int) -> None:
    """Use compact cell padding so numerical values are not split across lines."""
    tbl_pr = table._tbl.tblPr
    tbl_cell_mar = tbl_pr.find(qn("w:tblCellMar"))
    if tbl_cell_mar is None:
        tbl_cell_mar = OxmlElement("w:tblCellMar")
        tbl_pr.append(tbl_cell_mar)
    for side in ("top", "left", "bottom", "right"):
        node = tbl_cell_mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            tbl_cell_mar.append(node)
        node.set(qn("w:w"), str(margin))
        node.set(qn("w:type"), "dxa")


def set_table_font_size(table, size_pt: float) -> None:
    for row in table.rows:
        tr_pr = row._tr.get_or_add_trPr()
        if tr_pr.find(qn("w:cantSplit")) is None:
            tr_pr.append(OxmlElement("w:cantSplit"))
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(size_pt)


def add_basic_contrast_row(table) -> None:
    if [c.text.strip() for c in table.rows[0].cells] != [
        "Contrast", "Mean difference", "95% CI", "Evidence status"
    ]:
        raise RuntimeError("Unexpected Table 5 structure")
    new_tr = copy.deepcopy(table.rows[-1]._tr)
    table._tbl.append(new_tr)
    values = [
        "Adaptive - Basic Rule*",
        "24,977 t",
        "[24,595, 25,359]",
        "Post-hoc; 0/20 Basic runs passed all configured checks",
    ]
    for cell, value in zip(table.rows[-1].cells, values):
        set_cell_text(cell, value)


def add_basic_stress_column(table) -> None:
    headers = [c.text.strip() for c in table.rows[0].cells]
    if headers != [
        "Regime", "Rolling", "Fixed 2.1", "Fixed 0.050", "Adaptive",
        "A - F0.050 (95% CI)",
    ]:
        raise RuntimeError(f"Unexpected Table 7 structure: {headers}")

    grid_cols = table._tbl.tblGrid.gridCol_lst
    grid_cols[0].addnext(copy.deepcopy(grid_cols[1]))
    for row in table.rows:
        cells = list(row._tr.tc_lst)
        cells[0].addnext(copy.deepcopy(cells[1]))

    basic_values = ["Basic Rule*", "189,478", "188,914", "186,388", "164,727"]
    for row, value in zip(table.rows, basic_values):
        set_cell_text(row.cells[1], value)

    set_table_widths(table, [1450, 1100, 1100, 1100, 1200, 1250, 2376])
    set_table_cell_margins(table, 45)
    set_table_font_size(table, 8.5)


def stabilize_result_table_layout(document: Document) -> None:
    """Prevent decimal values in the locked-result table from wrapping mid-number."""
    locked_results = document.tables[10]
    set_table_widths(locked_results, [1800, 1300, 1400, 1300, 1300, 1200, 1276])
    set_table_cell_margins(locked_results, 50)
    set_table_font_size(locked_results, 8.5)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    document = Document(args.input)

    replace_by_prefix(
        document,
        "The study distinguishes comparisons",
        "The study distinguishes comparisons that change both assignment logic and clearing time from comparisons that isolate clearing. A post-hoc Basic Rule weak reference uses fixed shovel territories, fixed home swap stations, and threshold-based swapping; it does not optimize current queues or form a joint assignment graph. Rolling is an immediate per-truck heuristic. It scores feasible shovel choices using estimated cycle time, predicted loader and dump wait, and workload imbalance; swap choices use travel time, predicted station wait, and station imbalance. Both rule policies share the road table and seeded scenario with the MCF policies.",
    )
    replace_by_prefix(
        document,
        "The centralized policies use the same candidate generation",
        "The centralized policies use the same candidate generation, feasibility masks, retained MCF graph, assignment coefficients, commitment order, and repair logic. They differ only in request-release timing. The initial exploratory comparison uses Rolling, 2.1-min fixed-window MCF, and adaptive clearing. The locked nominal confirmation compares adaptive clearing with 0.050-min fixed clearing and zero-wait MCF. Comparisons involving Rolling combine decentralized assignment and timing effects; comparisons among the MCF policies more directly isolate clearing timing. Basic Rule was added only as a post-hoc weak reference and is outside the locked test family.",
    )
    replace_by_prefix(
        document,
        "The stress test compares Rolling",
        "The original stress protocol compares Rolling, 2.1-min fixed MCF, 0.050-min fixed MCF, and adaptive clearing. Each regime contains 20 paired random scenarios, giving 320 protocol-policy runs. Basic Rule was subsequently evaluated on the same 80 regime-seed cells as a post-hoc weak reference, giving 400 runs in the expanded descriptive comparison. Within each paired scenario, all policies receive the same failure entities, start times, and durations. Stress-test intervals are descriptive, paired, and unadjusted; no familywise claim is made. The events and degradation factors are stress-test settings rather than estimates from a field reliability database. Exact event manifests and seed-wise outputs are assigned to the supplementary data package.",
    )
    replace_by_prefix(
        document,
        "The initial comparison gives a different impression",
        "The initial comparison gives a different impression because the 2.1-min fixed window is a weak timing baseline. Across 20 exploratory seeds, Basic Rule averaged 189,583 t, Rolling averaged 203,802 t, fixed 2.1-min MCF averaged 213,744 t, and adaptive clearing averaged 214,560 t. Adaptive minus Basic Rule was 24,977 t (95% CI: 24,595 to 25,359 t). Basic Rule had a minimum SOC of 15.43%, with means of 1.6 hard-constraint events and 9.35 unreturned trucks per run; none of its 20 runs passed all configured checks. It is therefore an operationally inadmissible lower reference, not a feasible competitor. Adaptive exceeded the long-window policy and reduced dispatch hold substantially. Once the comparator was shortened, however, the apparent advantage reversed. On the viewed holdout seeds, adaptive trailed the selected 0.050-min control and a separately added zero-wait control.",
    )
    replace_by_prefix(
        document,
        "Adaptive clearing nevertheless retained higher mean tonnage",
        "Adaptive clearing nevertheless retained higher mean tonnage than Basic Rule, Rolling, and the inherited 2.1-min policy in every regime. Under compound-severe stress, it exceeded Basic Rule by 16,359 t (95% CI: 14,686 to 18,032 t), the long-window policy by 3,954 t (95% CI: 1,886 to 6,022 t), and Rolling by 1,786 t (95% CI: 655 to 2,917 t). All 320 originally specified Rolling and MCF runs completed with no observed low-SOC event, hard-constraint violation, unreturned truck, or timeline overlap under the configured checks. In contrast, none of the 80 post-hoc Basic Rule stress runs passed all configured checks, so its tonnage is reported only as an inadmissible weak reference. These are finite-sample consistency results, not evidence that the corresponding event probabilities are zero.",
    )
    replace_by_prefix(
        document,
        "These results refine rather than reverse",
        "These results refine rather than reverse the nominal conclusion. Adaptive clearing remained safe and productive across the tested disruptions and outperformed Basic Rule, Rolling, and the slow fixed-window baseline, but it did not surpass the strong 0.050-min control. The wider compound-severe interval reflects greater paired variability, not demonstrated convergence. The stress test is exploratory because its outage rates, durations, and degradation factors have not been calibrated from field failure records.",
    )
    replace_by_prefix(
        document,
        "In the locked nominal experiment, adaptive clearing trailed",
        "In the locked nominal experiment, adaptive clearing trailed both 0.050-min fixed clearing and zero-wait MCF by about 0.5% of shift tonnage. It shifted waiting among dispatch hold, shovel queues, and swapping queues without producing a throughput gain. The stress test extended the comparison to four disruption levels and a strong short-window baseline. Adaptive clearing remained below the 0.050-min policy in nominal, mild, and moderate conditions; the compound-severe difference was negative but inconclusive. It nevertheless outperformed Basic Rule, Rolling, and the inherited 2.1-min policy. All 320 protocol-policy stress runs passed the configured feasibility and timeline checks, whereas the 100 post-hoc Basic Rule runs across the nominal and stress evaluations did not pass the configured SOC/return checks and are retained only as a weak diagnostic reference.",
    )
    replace_by_prefix(
        document,
        "Table 5. Main paired throughput contrasts.",
        "Table 5. Main paired throughput contrasts. *Basic Rule is a post-hoc weak reference and is outside the locked test family.",
    )
    replace_by_prefix(
        document,
        "Table 7. Mean transported tonnage",
        "Table 7. Mean transported tonnage and paired adaptive-minus-0.050-min contrasts in the stress-test seed set. *Basic Rule is post-hoc and failed the configured safety/return checks in all 80 stress runs.",
    )

    add_basic_contrast_row(document.tables[11])
    add_basic_stress_column(document.tables[13])
    stabilize_result_table_layout(document)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    document.save(args.output)
    print({"output": str(args.output), "tables": len(document.tables)})


if __name__ == "__main__":
    main()

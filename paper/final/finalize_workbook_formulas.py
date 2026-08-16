"""Restore auditable Excel formulas after artifact-tool export.

The artifact renderer materializes calculated values in its XLSX export.  This
small post-processing step retains the rendered values elsewhere while making
the five explicitly derived cells inspectable in Excel-compatible software.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.workbook.properties import CalcProperties


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("workbook", type=Path)
    args = parser.parse_args()

    workbook = load_workbook(args.workbook)
    main_results = workbook["Main Results"]
    main_results["K4"] = "=0"
    main_results["K5"] = "=(B5-$B$4)/$B$4"
    main_results["K6"] = "=(B6-$B$4)/$B$4"

    headroom = workbook["Headroom"]
    headroom["B15"] = "=B14+1"
    headroom["B18"] = "=(B14+1)*B16+(B16+1)*B17+(B17+1)"

    if workbook.calculation is None:
        workbook.calculation = CalcProperties()
    workbook.calculation.calcMode = "auto"
    workbook.calculation.fullCalcOnLoad = True
    workbook.calculation.forceFullCalc = True
    workbook.save(args.workbook)


if __name__ == "__main__":
    main()

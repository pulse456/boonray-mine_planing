"""Synchronize factual text corrections in draw.io SVG/PNG exports.

Geometry remains editable in ``layer12_diagrams.drawio``.  This helper keeps
the checked-in vector and raster publication exports aligned when the draw.io
desktop application is unavailable in the reproduction environment.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import tempfile
from pathlib import Path


REPLACEMENTS = {
    "fig1_framework.svg": {
        "Layer12 adaptive micro-batch clearing": "Adaptive micro-batch clearing",
        "FEASIBILITY CONTROL": "POST-ASSIGNMENT COMMIT",
        "Centralized vehicle–task matching for each cleared batch": "Feasibility-masked arcs; centralized matching",
        "SOC + resource clocks": "Resource-clock commitment",
        "Task-chain feasibility, return reserve, and capacity consistency": "Serialize accepted services; update SOC and calendars",
        "SOC + resource reservations": "SOC + resource clocks",
        ">reservations</tspan>": ">clocks</tspan>",
        "KPI, safety, and time audit": "KPI and internal checks",
        "Throughput, waits, violations, overlap, and time closure": "Throughput, waits, counters, and trace overlap",
        "KPI, safety, and time": "KPI and internal",
        ">audit</tspan>": ">checks</tspan>",
        "violations, overlap, and": "counters, and trace",
        ">time closure</tspan>": ">overlap</tspan>",
        "calibrated edge attributes": "mixed-source edge attributes",
        "audited event log": "checked event log",
    },
    "fig2_adaptive_clearing.svg": {
        "Layer12 releases an asynchronous batch when waiting is no longer justified or a feasibility trigger becomes active.": "A guarded heuristic releases a batch after feasibility, urgency, and minimum-size precedence checks.",
        "<b>Clear when ΔH &gt; V</b>": "<b>After minimum-size admission:<br />clear when ΔH &gt; V</b>",
        "Joint vehicle–task assignment": "Pre-screened feasible arcs",
        "Feasible dispatch": "Clock commitment",
        "Commit SOC and resource clocks": "Serialize service; update SOC and calendars",
        "Commit SOC and resource reservations": "Commit SOC and resource clocks",
        ">reservations</tspan>": ">clocks</tspan>",
        "V = expected coordination value of waiting": "V = bounded coordination proxy",
        "V = expected coordination value of": "V = bounded coordination proxy",
        "Feasibility overrides": "Clearing guards",
        "Batch age reaches 2.1 min": "Current permitted window W(t) expires",
        "Clear when ΔH ≥ V": "Clear when ΔH &gt; V",
    },
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--figures", type=Path, required=True)
    args = parser.parse_args()
    for name, replacements in REPLACEMENTS.items():
        svg_path = args.figures / name
        content = svg_path.read_text(encoding="utf-8")
        for old, new in replacements.items():
            content = content.replace(old, new)
        svg_path.write_text(content, encoding="utf-8")
        match = re.search(r'<svg[^>]+width="(\d+)px"[^>]+height="(\d+)px"', content)
        if not match:
            raise RuntimeError(f"Cannot determine SVG viewport: {svg_path}")
        width, height = map(int, match.groups())
        edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
        png_path = svg_path.with_suffix(".png").resolve()
        with tempfile.TemporaryDirectory(prefix="layer12_edge_") as profile:
            subprocess.run(
                [
                    str(edge), "--headless", "--disable-gpu", "--hide-scrollbars",
                    "--force-device-scale-factor=2", f"--window-size={width},{height}",
                    f"--user-data-dir={profile}", f"--screenshot={png_path}",
                    svg_path.resolve().as_uri(),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )


if __name__ == "__main__":
    main()

"""Build the curated SHA-256 manifest for the Layer12 paper package."""

from __future__ import annotations

import hashlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]

PATHS = [
    "paper/final/README.md",
    "paper/final/build_manifest.py",
    "paper/final/Layer12_Adaptive_Microbatch_Journal_Manuscript.docx",
    "paper/final/Layer12_Adaptive_Microbatch_Journal_Manuscript.pdf",
    "paper/final/Layer12_Results.xlsx",
    "paper/final/build_compact_results.py",
    "paper/final/build_journal_paper.py",
    "paper/final/build_results_workbook.mjs",
    "paper/final/finalize_workbook_formulas.py",
    "paper/final/postprocess_confirmation_statistics.py",
    "paper/final/generate_paper_assets.py",
    "paper/final/sync_diagram_exports.py",
    "paper/final/references.json",
    "paper/final/reference_notes.md",
    "paper/final/figures/ablation_results.csv",
    "paper/final/figures/main_results.csv",
    "paper/final/figures/layer12_diagrams.drawio",
    "paper/final/figures/fig1_framework.png",
    "paper/final/figures/fig1_framework.svg",
    "paper/final/figures/fig2_adaptive_clearing.png",
    "paper/final/figures/fig2_adaptive_clearing.svg",
    "paper/final/figures/fig3_network_support.png",
    "paper/final/figures/fig4_main_results.png",
    "paper/final/figures/fig5_waiting_and_batching.png",
    "paper/final/figures/fig6_ablation.png",
    "paper/final/figures/paper_results.json",
    "paper/final/results/layer12_screening_20260724.json",
    "paper/final/results/layer12_validation_20260801_20260820.json",
    "paper/final/results/layer12_matched_fixed_window_control_20260801_20260820.json",
    "paper/final/results/layer12_zero_wait_control_20260801_20260820.json",
    "paper/final/results/layer12_ablation_20260901_20260920.json",
    "paper/final/results/layer12_mcf_approximation_sensitivity_20261001_20261020.json",
    "paper/final/results/layer12_frozen_control_confirmation_20261101_20261120.json",
    "paper/final/results/layer12_initial_epoch_diagnostic_20261101.json",
    "paper/final/results/layer12_paper_results_compact.json",
    "real_mine_reconstruction/configs/layer12_frozen_control_confirmation_202611.json",
    "real_mine_reconstruction/scripts/36_ablate_layer12_components.py",
    "real_mine_reconstruction/scripts/39_run_mcf_approximation_sensitivity.py",
    "real_mine_reconstruction/scripts/40_run_frozen_control_confirmation.py",
    "real_mine_reconstruction/scripts/41_diagnose_initial_epoch.py",
    "real_mine_reconstruction/src/centralized_dispatcher.py",
    "real_mine_reconstruction/src/experiment_runner.py",
    "real_mine_reconstruction/src/independent_audit.py",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    selected = list(PATHS)
    selected.extend(
        path.relative_to(ROOT).as_posix()
        for path in sorted((ROOT / "paper/final").glob("review_round_*.md"))
    )
    missing = [relative for relative in selected if not (ROOT / relative).is_file()]
    if missing:
        raise FileNotFoundError(f"manifest inputs missing: {missing}")
    lines = [f"{sha256(ROOT / relative)}  {relative}" for relative in sorted(set(selected))]
    output = ROOT / "paper/final/MANIFEST.sha256"
    output.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(lines)} entries to {output}")


if __name__ == "__main__":
    main()

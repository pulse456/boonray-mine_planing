# Layer12 journal-paper reproducibility package

This directory contains the submitted manuscript artifact, the result workbook, figure sources, compact experiment records, and the scripts used to derive every reported table and plot. The manuscript intentionally distinguishes field-derived road/GPS evidence from scenario assumptions. Raw GPS traces, identifiable mine geometry, reference PDFs, and large intermediate tables are not distributed.

## Principal artifacts

- `Layer12_Adaptive_Microbatch_Journal_Manuscript.docx`: editable manuscript with Word captions, cross-references, tables, and equations.
- `Layer12_Results.xlsx`: auditable workbook with protocol, screening, run-level, paired-difference, ablation, provenance, and paper-table sheets.
- `figures/layer12_diagrams.drawio`: editable source for Figs. 1 and 2; SVG and high-resolution PNG exports are stored beside it.
- `results/layer12_paper_results_compact.json`: compact provenance record linking screening, holdout, ablation, and test execution.
- `results/layer12_validation_20260801_20260820.json` and `results/layer12_ablation_20260901_20260920.json`: complete run-level holdout and ablation results used for inference.

## Environment and verification

The Python package metadata is in the repository-root `pyproject.toml`. Formal runs used OR-Tools 9.15.6755. From the repository root, the test suite is:

```powershell
$env:PYTHONPATH = (Resolve-Path real_mine_reconstruction).Path
python -m unittest discover -s real_mine_reconstruction/tests -v
```

The verified state is 24 tests run, 24 passed, and no skipped test. Formal result artifacts require all min-cost-flow calls to return `OPTIMAL`; their provenance records 382,145 primary calls and zero fallbacks across the paper experiments. The expanded fixed-horizon development grid contains 15 settings from 0 to 2.10 min and selects 0.050 min before the independent 20-seed exploratory comparison.

## Regenerating derived artifacts

After supplying the private field-derived model table at the path used by the experiment configuration, run the screening, validation, fixed-control, and ablation entry points under `real_mine_reconstruction/scripts/`. Each accepts explicit seed and output arguments; `36_ablate_layer12_components.py` supports `--seed-start`, `--seeds`, and `--output`.

Figures and the paper-level statistics are regenerated from experiment JSON rather than copied manually:

```powershell
python paper/final/generate_paper_assets.py --help
python paper/final/sync_diagram_exports.py
```

The workbook is generated with the repository's artifact-tool script:

```powershell
node paper/final/build_results_workbook.mjs `
  paper/final/results/layer12_validation_20260801_20260820.json `
  paper/final/results/layer12_ablation_20260901_20260920.json `
  paper/final/figures/paper_results.json `
  paper/final/Layer12_Results.xlsx
```

The manuscript builder takes explicit template, results, model-table, configuration, reference, figure, and output paths; use `python paper/final/build_journal_paper.py --help` for the full interface. The original draft and external reference papers are intentionally excluded from this package.

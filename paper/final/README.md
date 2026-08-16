# Layer12 journal-paper reproducibility package

This directory contains the submitted manuscript artifact, the result workbook, figure sources, compact experiment records, and the scripts used to derive every reported table and plot. The manuscript intentionally distinguishes field-derived road/GPS evidence from scenario assumptions. Raw GPS traces, identifiable mine geometry, reference PDFs, and large intermediate tables are not distributed.

## Principal artifacts

- `Layer12_Adaptive_Microbatch_Journal_Manuscript.docx` and `.pdf`: 7,991-word manuscript with Word captions, cross-references, nine three-line tables, and editable equations.
- `Layer12_Results.xlsx`: auditable eleven-sheet workbook with protocol, screening, run-level, paired-difference, main-result, ablation, provenance, paper-table, optimization-headroom, MCF-sensitivity, and frozen-confirmation sheets.
- `figures/layer12_diagrams.drawio`: editable source for Figs. 1 and 2; SVG and high-resolution PNG exports are stored beside it.
- `figures/fig3_network_support.png` through `figures/fig6_ablation.png`: data-derived network, main-result, waiting, and ablation figures used in the manuscript. Fixed-horizon/headroom values remain in the workbook.
- `results/layer12_paper_results_compact.json`: compact provenance record linking screening, holdout, ablation, and test execution.
- `results/layer12_validation_20260801_20260820.json`, `results/layer12_ablation_20260901_20260920.json`, `results/layer12_zero_wait_control_20260801_20260820.json`, `results/layer12_mcf_approximation_sensitivity_20261001_20261020.json`, and `results/layer12_frozen_control_confirmation_20261101_20261120.json`: complete run-level holdout, ablation, zero-wait, graph-sensitivity, and locked-protocol confirmation results used for inference.
- `results/layer12_initial_epoch_diagnostic_20261101.json`: post-review deterministic audit of the five 20-request chunks at the simultaneous initial epoch. It is implementation evidence, not an additional inferential experiment.

## Environment and verification

The Python package metadata is in the repository-root `pyproject.toml`. Formal runs used OR-Tools 9.15.6755. From the repository root, the test suite is:

```powershell
$env:PYTHONPATH = (Resolve-Path real_mine_reconstruction).Path
python -m unittest discover -s real_mine_reconstruction/tests -v
```

The verified state is 24 tests run, 24 passed, and no skipped test. Formal result artifacts require all min-cost-flow calls to return `OPTIMAL`; their provenance records 1,199,736 primary calls and zero backend fallbacks across the paper experiments. The expanded fixed-horizon grid contains 15 settings and selects 0.050 min on five development seeds. A post-analysis zero-wait control reuses the main holdout seeds. A second post-analysis sensitivity crosses arc pruning with loader-slot pricing on 20 independent seeds. All 240 serialized sensitivity logs pass the separately implemented consistency replay. The final confirmation freezes the two control contrasts before running 20 new seeds (20261101–20261120), applies Holm correction, and replays all 60 serialized event logs. It also reports post-assignment replacements by policy, seed, and transition type. A separate initial-epoch diagnostic shows 60 transport plus 40 dummy-resolved swap actions in every retained-graph policy and 100 transport actions in every expanded-graph policy. The `Headroom`, `MCF Sensitivity`, and `Confirmation` sheets preserve the inferential diagnostics.

## Regenerating derived artifacts

After supplying the private field-derived model table at the path used by the experiment configuration, run the screening, validation, fixed-control, and ablation entry points under `real_mine_reconstruction/scripts/`. Each accepts explicit seed and output arguments; `36_ablate_layer12_components.py` supports `--seed-start`, `--seeds`, and `--output`.

Figures and the paper-level statistics are regenerated from experiment JSON rather than copied manually:

```powershell
python paper/final/postprocess_confirmation_statistics.py `
  --confirmation paper/final/results/layer12_frozen_control_confirmation_20261101_20261120.json `
  --sensitivity paper/final/results/layer12_mcf_approximation_sensitivity_20261001_20261020.json
python paper/final/generate_paper_assets.py --help
python paper/final/sync_diagram_exports.py
python real_mine_reconstruction/scripts/41_diagnose_initial_epoch.py `
  --output paper/final/results/layer12_initial_epoch_diagnostic_20261101.json
```

The workbook is generated with the repository's artifact-tool script:

```powershell
node paper/final/build_results_workbook.mjs `
  paper/final/results/layer12_validation_20260801_20260820.json `
  paper/final/results/layer12_ablation_20260901_20260920.json `
  paper/final/figures/paper_results.json `
  paper/final/results/layer12_mcf_approximation_sensitivity_20261001_20261020.json `
  paper/final/results/layer12_frozen_control_confirmation_20261101_20261120.json `
  paper/final/Layer12_Results.xlsx
python paper/final/finalize_workbook_formulas.py paper/final/Layer12_Results.xlsx
```

The manuscript builder takes explicit template, results, model-table, selected-screening configuration, reference, figure, graph-sensitivity, frozen-confirmation, initial-epoch-diagnostic, and output paths; use `python paper/final/build_journal_paper.py --help` for the full interface. The original draft and external reference papers are intentionally excluded from this package.

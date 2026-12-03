# Spoil-only simplification diagnostic

## Question

Does disabling the mixed-case planning package explain why the deployed spoil-only gate chooses CLEAR? Separate the planning package from the release configuration, rather than changing both and attributing the change to D3QN.

## Frozen four cells

| Cell | Allocation | Release configuration | Data |
| --- | --- | --- | --- |
| S_S | Archived short-horizon S1 | Original spoil gate settings | Reuse 20 S1 records |
| F_S | Existing full planning package | Original spoil gate settings | 20 new records |
| S_M | Archived short-horizon S1 | Existing mixed release settings | 20 new records |
| F_M | Existing full planning package | Existing mixed release settings | 20 new records |

All cells hold the spoil S1 neural weights and other S1 dispatch parameters fixed. The archived mixed and spoil configurations have different weight arrays; no cross-case weight substitution is performed. The two release configurations differ in maximum window, effective-window rule and the existing public-cohort WAIT bias. The full planning package includes its existing objective, preview, intent and exchange dependencies, so this is not a separate causal test of each planning subcomponent.

No training, parameter search, baseline execution, physical protection repair, SOC observation error, outage event, charging noise or manuscript editing is included. Use 100 trucks, 10 shovels, five stations, five turnover slots per station, 1260 min and joint-routine.v1. All fixed20 seeds are reused diagnostic comparisons, not new independent confirmation.

## Engineering and runtime

Use the frozen experiment runtime via `py -3.12`, not the document renderer's Python. The runtime preflight requires NumPy 2.2.6, SciPy 1.14.1 and OR-Tools 9.15.6755. Three 120-min engineering checks use seed 20880091. One repeated full-planning check verifies event-replay determinism. Exact score-cache arithmetic is checked in engineering. The accepted archive is 实验归档_同源运行时. A dependency failure in the initial document-runtime check is preserved separately and excluded.

## Analysis

Five production contrasts form one diagnostic Holm family: full minus short at each release setting; mixed-release minus original-release at each allocation setting; their interaction. Other outcome intervals are descriptive. Means from Basic, ALNS, GA and fixed-1min-MCF are reused as context, not rerun or treated as additional primary tests.

Record raw CLEAR-minus-WAIT Q margins, post-bias choices, guard overrides, actual batching, throughput, queueing, swap demand, arrival SOC, empty distance, returns, late unproductive swaps and conditional unit expense. A change caused by the configured WAIT bonus must not be described as new neural learning. CPU timings do not support an archive-wide strict speed ranking.

## Commands

`py -3.12 mine_operations_v28_spoil_diagnostic_20261028/study.py check`

`py -3.12 mine_operations_v28_spoil_diagnostic_20261028/study.py formal --workers 8`

`py -3.12 mine_operations_v28_spoil_diagnostic_20261028/analyze.py`

The formal command is resumable and validates existing records without executing them again. Do not edit frozen source files after formal start; use a new version for scientific changes.

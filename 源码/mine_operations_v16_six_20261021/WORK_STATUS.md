# Six-method experiment continuation

User approved implementation of six strategies and detailed Word report.
Do not spawn subagents. Do not change frozen scientific source.

## Running jobs

- Unified exec session27657: `py -3.12 mine_operations_v16_six_20261021/uniform512.py all --workers 6`
- Unified exec session68131: `py -3.12 mine_operations_v16_six_20261021/finalize.py --wait`

Read live progress JSON under the archive, not this note, for current counts.
COMPLETE: both maps fully tuned; all240 formal runs and all240 fresh independent
audits passed. Report authored with bundled Python, rendered via packaged renderer,
all15 final pages inspected (qa_v3). No experimental workers remain. Actual512
formal selections and all large-budget supplements preserved. Original study.py
all parent44048 and its exact workers
were stopped after mixed selection saved, before any formal seed opened.

## Approved formal-budget amendment

User explicitly chose: 三种元启发式正式统一512次预算，大预算验证结果保留为补充.
Original study.py and meta_search.py are unchanged. New uniform512.py records
budget_amendment.json before any formal runs, selects only best stage=validate
512-budget hyperparameters per map/algorithm, writes formal_selection/ separately,
then hashes both in formal_freeze.json before running240 formal trials.
Original selection/ and all2048/4096 results remain supplementary, not overwritten.
Do not use study.py formal/all directly for this amended protocol.
analyze.py and build_report.py now read formal_selection/ for actual configs and
retain full original tuning history for supplementary curves.

Mixed selected512 validation: ALNS candidate8 199960t; GA candidate2 198300t;
VNS candidate8 198520t; each5/5 audited. These are validation, NOT formal results.
Supplementary mixed2048:201260/200560/200500t; GA4096:201100t.
No formal files existed when amendment saved, UTC2026-10-21T08:54:27.

## Paths

Source: current directory. Frozen `study.py` and `meta_search.py` hashes are in
`D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/六策略独立元启发式比较_20261021/实验归档/design.json`.

Results live in that `实验归档` folder, Word/images/ZIP in its parent.
Parent V12 source/maps/models/selection are read-only and hashed.

## Completed checks

- Independent ALNS/GA/VNS implemented without MCF bids/costs/solver/teacher.
- Borrow only public causal event clock and unchanged execution/recheck method.
- Short120min runs both maps passed all3 algorithms, future execution/service
  draws poisoned during search, live resource state unchanged.
- Search deterministic;512-evaluation incumbent >=128 on same snapshot/seed.
- Full1260min engineering runs all6 policies both maps passed audit.
- MCF call counts0 for independent metaheuristics, nonzero fixed/B.
- Basic unchanged; fixed1min explicit20-truck cap; B explicitly loads V12
  results/selection.json per-case selected `ss_d3qn_b` config.
- Direct-task D3QN already finished/absent as process; final recovery mixed640,
  spoil600 preserved on D. Do not resume it.

## Experiment protocol

Two maps,100/10/5/5,DN145800kWh,1260min. All V12 joint routine fluctuations
active in every stage. No SOC sensor noise, charge noise, faults or closures.
No return-protection repair.

Each algorithm/case12 candidates*3 exploration seeds20883001..3 at budget128;
top3*5 validation seeds20884001..5 at512; selected2048 and4096 if gain>1%; one
local refinement if still below Basic. Basic5 validation references. Selection
audit rate, production, illustrative cost, evaluations. All failures retained.
Both selections freeze before opening tests. Formal6*2*20=240, new test seeds
20885001..20. Holm family16 primary throughput tests across maps.

Common independent decoder120min, max2 productive jobs/truck plus swaps,
first action only, public conservative travel/energy/service bounds. First job
genes and priority permutation; second preference gene guides future jobs.
MCF internals are never used as objective/ranking/repair. Whole100t job
dominates bounded secondary finish/queue/energy terms. No claim of SOTA-paper
reproduction. Shared preview is a system-level difference from one-step MCF.

## Completion pipeline

`finalize.py` waits both formal case files, calls analyze.py in scientific
Python3.12 for fresh replay/perturbation verification, paired t statistics and
scientific plots. Then invokes marker exactly once and build_report.py with
the bundled document Python. Bundled Python has docx/pdf2image/Pillow but no
matplotlib; plotting intentionally runs in science environment first.

Finalize only produces a Word awaiting QA, NOT a final delivery gate.
Must render using packaged documents renderer, inspect EVERY PNG and fix any
layout defects, then publish completion manually. Read documents skill was
completed this turn (including create_edit,verify_render,writing_quality and
template-elicitation). No artifact template tools were available.

Bundled document Python:
`C:/Users/pulse/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe`
Renderer:
`C:/Users/pulse/.codex/plugins/cache/openai-primary-runtime/documents/26.1015.12040/skills/documents/render_docx.py`
Windows renderer already uses `Path(profile).resolve().as_uri()`. Prefer it.
Native Poppler executables directory:
`C:/Users/pulse/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin`
If pdf2image cannot find binaries, inject this directory as `poppler_path`, not
the neighboring .cmd wrappers. `soffice.exe` resolves to installed Windows
LibreOffice; packaged renderer explicitly supports that Windows-native path.

Scientific packages: Python3.12,matplotlib3.9.2,numpy2.2.6,scipy1.14.1,ortools9.15.6755.

Final delivery should link verified Word once (document skill output citation),
plus implementation/protocol ZIP if useful. Do not deliver page PNG/PDF QA.
Do not claim completion before240 records, replay/statistical verification and
all-page render inspection. No favorable-result fabrication or test tuning.

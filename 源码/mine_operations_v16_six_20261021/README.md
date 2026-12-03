# Six strategies under common routine uncertainty

Frozen scientific source: `study.py` and `meta_search.py`. Do not edit these
after `实验归档/design.json` is published. The V12 parent is read-only.

## Scope

- Mixed coal/spoil and all-spoil cases, each100/10/5/5,1260minutes.
- Basic, fixed1-minute MCF, frozen selected SS-AMBC-B, independent ALNS/GA/VNS.
- V12 joint routine uncertainty throughout engineering, tuning and formal runs.
- No direct-task D3QN training and no return-guard repair.
- Metaheuristics use no MCF candidate costs, ranking, teacher, matching or repair.
  They borrow only the shared physical execution/recheck routine and causal clock.
-120-minute public-calendar preview, up to two productive jobs and necessary
  swaps per ready truck, execute first action only. Planning uses declared
  upper bounds, not sampled future durations. This is an engineering adaptation
  of classical algorithms, not a reproduction or SOTA claim.

## Commands

Scientific environment: the existing Python3.12 with numpy/scipy/ortools.

```powershell
py -3.12 mine_operations_v16_six_20261021/engineering.py
py -3.12 mine_operations_v16_six_20261021/uniform512.py all --workers 6
py -3.12 mine_operations_v16_six_20261021/finalize.py --wait
```

Results live on D: under
`大论文/六策略独立元启发式比较_20261021/实验归档`.
Case-specific module imports require separate processes. Pool initializers
always bind one case and never alternate maps within a worker.

The driver reuses complete same-source runs by content hash. Failed or partial
runs are not published as completed. All audit-failed completed runs remain in
statistics.12 configurations/algorithm/case are screened on3 exploration seeds;
top3 use5 validation seeds and512 evaluations/batch, then2048/4096 budgets are
checked as frozen in design.json. One local refinement is allowed for methods
still below Basic. Formal240-run tests use20 new paired seeds, after both case
selections are frozen. Primary throughput tests use Holm across16 comparisons.

The user-approved budget amendment supersedes ONLY the formal budget selection:
ALNS, GA and VNS all use512 evaluations per batch in formal testing. Hyperparameters
are the best stage=validate (512-budget) candidates, independently for each map.
Higher-budget checks stay supplementary. The original design and selection files
are preserved; budget_amendment.json records approval before any formal seed opened,
formal_selection/ contains actual512 configs, and formal_freeze.json hashes them.
Do not use the historical study.py formal/all entry point for this amended protocol.

`finalize.py` uses the bundled document runtime and operation marker. Rendering
and visual inspection of every final Word page are still a required manual gate.
The generated source ZIP depends on the read-only adjacent V12 directory;
it is not falsely presented as a standalone simulation installation.

## Archival status of abandoned direct-task D3QN

No V15 trainer/watcher processes were running when this version began. Existing
full checkpoints remain mixed640/spoil600 in the separate LR-decay archive.
This project does not restart, alter or delete them.

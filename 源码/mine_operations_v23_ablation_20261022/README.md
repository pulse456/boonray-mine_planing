# SS AMBC B frozen factorial ablation

Completed scope: mixed coal/spoil and spoil-only, each 100/10/5/5, 1260 minutes.
Seeds 20485001 through 20485020. No training and no parameter selection.

- M00 and M11 reuse 80 protected V12 records.
- M10 disables alpha and beta only; enhanced state and selected B network stay fixed.
- M01 sets the effective waiting window to zero only; B task costs remain fixed.
- Exactly 80 new formal runs and four 120-minute engineering runs were made.
- V12 physical model, routine joint uncertainty, safety and return constraints stay unchanged.
- All 160 formal replays were independently audited.

The scientific source freeze is `study.py` plus `controller.py`, with separate
case design manifests in the delivery archive. Do not edit these frozen files.
Historical C path identities are maintained by the existing relocation shim;
physical storage is D. Old source and result files were not rewritten.

Commands from D:

```powershell
py -3.12 D:/boonray_codex_worktrees/5931/boonray/mine_operations_v23_ablation_20261022/study.py check
py -3.12 D:/boonray_codex_worktrees/5931/boonray/mine_operations_v23_ablation_20261022/analyze.py
py -3.12 D:/boonray_codex_worktrees/5931/boonray/mine_operations_v23_ablation_20261022/verify_delivery.py
```

The formal command resumes exact same-source results rather than launching
another scientific version. For document authoring use the bundled Python;
simulation/analysis use the established Python 3.12 scientific environment.
The bundled document renderer uses native Poppler and a read-only Word PDF
export fallback because no LibreOffice executable is bundled on Windows.
It does not use desktop LibreOffice. Every final page must be visually reviewed.

Interpretation: M10 and M00 have identical physical trajectories for all 40
case-seed pairs; M11 and M01 do too. The selected trigger produces no waiting
in this experiment. Mean price effects are -2330 t in mixed and -860 t in
spoil-only. Neither provides an established positive throughput effect.
The predeclared ten-test Holm correction is retained. This is deployed-policy
component analysis on reused seeds, not fresh confirmation of an optimized model.

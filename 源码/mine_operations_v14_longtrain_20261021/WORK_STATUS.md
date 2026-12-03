# Active continuation notes

User explicitly asked to extend the SAME direct-action D3QN until basic empirical stability, only100/10/5/5, no return-protection repair; compare same seeds against immediate MCF. Do not change the reward, action masks, LR, epsilon or simulator to chase results.

## Active processes

- Unified exec session `80103`: `py -3.12 mine_operations_v14_longtrain_20261021/extend.py all`.
- Unified exec session `98458`: `py -3.12 mine_operations_v14_longtrain_20261021/finish.py --wait`.
- Unified exec session `11681`: `py -3.12 mine_operations_v14_longtrain_20261021/diagnostics.py --wait` (read-only behavior diagnostics after main delivery gate).
- Do not start duplicate training or duplicate finish workers while these are alive.

## Paths

- Cwd/source: `C:/Users/pulse/.codex/worktrees/5931/boonray`.
- V14 orchestration: this directory.
- V12 frozen environment: sibling `mine_operations_v12_joint_20261021`.
- V13 SAME unchanged agent: sibling `mine_operations_v13_direct_20261021/direct_policy.py`.
- Runtime outputs on D (C has only4.6GB free): `D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/直接任务D3QN延长训练_20261021/实验归档`.

## Protocol

- Both mixed and spoil, 100/10/5/5,1260min.
- Exactly reconstruct original12 episodes using original seeds20602001..12, compare tons/actions/audits/steps/updates and ALL exported weights. Both cases passed reconstruction already.
- Continue with fresh seed20710000+episode, same model initialization20601001.
- Preserve online/target/optimizer/replay/RNG. Recovery .pt files save every20 episodes (and12); SHA manifest. Load only self-produced verified files.
- Every20 episodes evaluate greedy policy on fixed validation20603001,20603002,20703003 (not training/test).
- Minimum100 episodes. Recent4 validation checkpoints: production range/mean<=5%, absolute linear slope per20/mean<=1%, queue-per-trip range/mean<=15%. Audits separate, not stopping criterion.
- Operational guard600 episodes: if not plateau, MUST say not stable, not claim convergence.
- Select maximum validation mean production among every20 checkpoints, cost tie-break; all failures kept. This differs from old audit-first selector, so finish.py includes a fixed12-episode reference.
- Final paired tests20485001..5, reused immediateMCF baseline from V12; five per case.
- finish.py waits for test_completion.json, then adds mixed12-episode reference5runs (spoil12 reused old5), fresh-verifies all validation/test/reference replays, generates JSON/Markdown/PNG report and source ZIP; no Word request this turn.
- Final artifact gate: parent D-folder `交付完成.json`; its stable fields must also be checked.

## Progress when notes written

- Mixed around186 episodes, spoil160. Read actual progress JSON for fresh state. Neither stable yet.
- Mixed validation20:62066.67t,143.67min queue/trip,3/3 audit.
- Mixed validation40:47800t,140.04min queue/trip,3/3 audit.
- Spoil validation20:61266.67t,100.98min queue/trip,3/3 audit.
- Mixed validation100:76200t;120:88400t;140:64166.67t;160:68366.67t;180:63400t. All3/3 except80(2/3).
- Spoil validation40:75366.67t;60:64100t;80:51700t;100:51066.67t;120:51600t;140:80433.33t. All3/3.
- One already-existing mixed140 validation replay had37 trucks return before630min, mean return873min. This was read-only inspection, not new simulation. Early production exit is distinct from late return failure; do not fix it during this duration-only study. diagnostics.py will compare SAME test seeds after completion.
- No early conclusion; performance not monotonic. Keep going.

## Remaining after processes finish

1. Check completion/stability/independent verification, run fresh final parent/model-hash checks.
2. View PNG learning curves at original resolution for visualQA.
   diagnostics.py also produces behavior_diagnostics.json and 延长训练后的行为诊断.md; wait for 行为诊断完成.json before final if that process is still running.
3. Read selected episodes, compare long versus fixed12 and immediateMCF using SAME5 seeds. Do not mix20seed means.
4. Add clear actual-conclusion prose if generic report needs strengthening; do not edit frozen extend.py or parent V12/V13.
5. Final Chinese answer with main table, actual stable/train episodes and audits, link Markdown report/curve. Never claim global RL convergence, superiority or complete safety from empirical plateau. If guard hit, explicitly not stable.

## Response behavior

Continue work to outcome, do not end with only plan/status. Send concise updates at most60sec apart while active. No agents spawned/allowed. No scientific kernel edits. No old files overwritten.

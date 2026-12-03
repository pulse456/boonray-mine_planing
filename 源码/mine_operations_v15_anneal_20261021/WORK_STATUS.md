# Active experiment handover

User approved late learning-rate decay, prioritizing stable direct-action
D3QN training. Do not repair return protection. Configuration100/10/5/5 only.

Active unified-exec sessions:

- 15534: `py -3.12 mine_operations_v15_anneal_20261021/anneal.py`
- 32234: `py -3.12 mine_operations_v15_anneal_20261021/complete.py --wait`

Do not edit the two running Python source files: their hashes are frozen.

Outputs are under:

`D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/直接任务D3QN延长训练_20261021/学习率衰减归档`

Fixed-LR V14 training/watchers were stopped after user approval. Snapshot
metrics reached mixed297/spoil253, but complete recovery was mixed280/spoil240.
Those complete checkpoints are the continuation starting points, with all
optimizer/replay/target/RNG states restored. Unsaved tail metrics remain in the
fixed-phase archive, not silently counted as recovered weights.

Current annealed process writes atomic progress JSON after every episode and
full recovery/checkpoints every20. See progress/{mixed,spoil}.json and
progress/*_plateau.json for LIVE status; this note is not the live progress.

Schedule:3e-4 ->3e-6 over120 additional episodes, then hold. At least180 and at
most360 additional episodes. Same four-check plateau criteria as fixed phase.
Validation3 fixed seeds; test5 paired seeds. No test-driven tuning.

The completion watcher evaluates fixed12 reference and terminal model, checks
independent replays and parent hashes, produces JSON, Markdown, PNG, and a
delivery gate `学习率衰减交付完成.json` in the parent folder.

First annealed validations:

- Mixed300:99633.33t, queue55.56min/trip, audit2/3.
- Mixed320:87566.67t, queue82.99, audit2/3.
- Spoil260:52000t, queue179.69, audit3/3.
- Spoil280:63900t, queue111.58, audit3/3.

Old best fixed validation means: mixed12088400t; spoil14080433.33t.
Same5-seed immediate-MCF test means: mixed173380t; spoil208800t. Do not mix
these with original20-seed baseline means.

Final response should be based on completed files, not these interim values.

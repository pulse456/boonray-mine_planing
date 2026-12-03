# Direct-task D3QN: approved late learning-rate decay

This driver continues trusted, complete V14 recovery checkpoints. It does not
edit V12, V13 or V14 and does not repair the inherited return protection.

## Commands

From the repository root, with the same Python 3.12 environment as V13/V14:

```powershell
py -3.12 mine_operations_v15_anneal_20261021/anneal.py
py -3.12 mine_operations_v15_anneal_20261021/complete.py --wait
```

Each map runs in a separate process; its case-specific imported modules must
not be reused for the other map. Recovery files are trusted local PyTorch
artifacts, validated by their SHA-256 manifest before loading.

## Frozen protocol

- Resources: 100 trucks, 10 shovels, 5 stations, 5 turnover packs/station.
- Resume mixed episode 280 and spoil episode 240, including optimizer,
  replay buffer, target network and RNG state.
- Fixed-LR metrics beyond those checkpoints are preserved separately; no
  claim is made that their unsaved weights were recovered.
- Only learning rate changes: `3e-4 * 10**(-min(extra,120)/60)`; floor `3e-6`.
- Minimum 180, maximum 360 additional episodes, checks every 20 episodes.
- Four-check validation plateau: production span/mean <= 5%, absolute linear
  trend/checkpoint/mean <= 1%, queue/trip span/mean <= 15%.
- Network, reward, action catalog, masks, epsilon, simulator, and return
  protection remain unchanged.
- Validation seeds: 20603001, 20603002, 20703003.
- Test seeds: 20485001 through 20485005; reuse the same immediate-MCF runs.
- Select by validation production first, illustrative unit cost second.
  Include both fixed and annealed candidates; report the phase explicitly.
- Evaluate the final checkpoint independently of that selection. Neither test
  evaluation is used to tune or restart training.
- Audit failures are retained. Production stability is not safety feasibility.

Outputs are on D:, beside the V14 fixed-LR archive. `design.json` freezes the
source and parent hashes. `complete.py` verifies replay audits, compares fixed
12-episode weights and immediate MCF, writes JSON/Markdown and PNG curves,
and publishes a delivery gate only after all checks complete.

The experiment has one training initialization per map and five previously
used paired test seeds. It is not a new sealed confirmatory experiment and
does not establish global RL convergence or a physical capacity ceiling.

# Experiment comparison rules

Follow the user's Windows LibreOffice profile-URI and Poppler rendering instructions when handling documents.

## Frozen comparison protocol (2026-10-23)

- Read `experiment_protocol_20261023/README.md` and `protocol.json` before training, scheduling experiments, or comparisons.
- Mixed and spoil-only 100/10/5/5 comparisons use seeds 20885001 through 20885020. Run new methods only.
- Reuse ALNS, GA and fixed-1min-MCF archived records through `experiment_protocol_20261023/archived_comparison.py`. Do not automatically rerun baselines or allocate a new test set.
- A missing/incompatible archive is a blocker to explain, not permission to regenerate baselines. Changes to physical conditions, noise or execution protection require compatibility review and user direction.
- Tune only on distinct exploration/validation seeds. Reused, previously viewed test seeds are not a fresh independent confirmation.
- Use full `joint-routine.v1` uncertainty throughout training, validation and evaluation; no hidden future execution draws as policy inputs.
- Preserve unsuccessful full-noise results. Do not select or delete records based on favorable performance.
- Pre-joint-noise results were removed from active archives by user request. Do not recover/use them as current evidence without explicit user direction. Preserve raw data, maps, models, code, frozen weights and manuscripts.

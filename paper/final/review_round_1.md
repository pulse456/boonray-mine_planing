# Independent review round 1

The first complete manuscript was reviewed as an anonymous PDF by three independent reviewers with no access to the development history.

| Reviewer perspective | Score / 100 | Principal mandatory revisions |
|---|---:|---|
| Mine dispatch and method | 59 | Remove possible future-information ambiguity; define the opportunity proxy and feasibility logic from code; distinguish resource clocks from audit-only reservations; add a matched fixed-window control. |
| Statistics and reproducibility | 66 | Prove that the configured OR-Tools backend actually ran; extend ablation to 20 seeds; report paired intervals and robustness checks; reconcile provenance counts and audit outcomes. |
| Academic writing and presentation | 76 | Reorder citations by first appearance; shorten claims; improve captions, tables, references, metadata, and figure legibility. |

Mean score: **67.0 / 100**. The manuscript did not pass the required threshold.

The revision replaced results that had been produced after a silent greedy-backend fallback. All formal experiments were rerun with fail-closed OR-Tools provenance. It also added a tuned and duration-matched fixed-window experiment. That control reversed the broad performance interpretation: adaptive clearing outperformed the original 2.1-min setting but did not outperform the tuned 0.15-min fixed rule. The abstract, title, discussion, and conclusion were rewritten around this boundary result. The method description now follows the implemented event calendar, resource clocks, SOC thresholds, and simulator audits.

# Independent Review Round 13

Artifact reviewed: `Layer12_Adaptive_Microbatch_Journal_Manuscript.pdf` (anonymous 17-page manuscript).

## Scores

| Reviewer scope | Score | Decision |
|---|---:|---|
| Mine dispatch and method | 94/100 | Minor revision |
| Statistics, experimental design, and reproducibility | 92/100 | Minor revision |
| American-English scientific writing and journal presentation | 97/100 | Accept |
| **Mean** | **94.33/100** | Threshold exceeded |

## Mandatory issues and disposition

The method and statistics reviewers independently identified the same formal issue: Equations (5)–(6) did not explicitly include the shared dummy task nodes that are present in the implemented minimum-cost-flow graph. The revised manuscript now:

- defines the retained physical/private-return key set, its union, the dummy set, and each truck's augmented eligible set before the optimization problem;
- defines a binary variable only on eligible arcs and imposes unit capacity over physical, return, and shared dummy keys;
- maps haul, swap, return, and dummy costs to the integer solver cost, including rounding and the pre-scaling dummy penalty;
- states that dummy nodes are shared unit-capacity nodes and explains the subsequent deterministic dummy resolution;
- defines the loading-time feasibility bound, the evaluation point for projected post-dump SOC, and the battery-swap SOC-shortfall term.

The writing reviewer found no mandatory language or presentation correction. Optional wording and accessibility suggestions were considered; no change was required for correctness.

Because the formal model changed after this review, a new independent review round was required on the revised PDF.

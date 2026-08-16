# Independent review round 8

Anonymous PDF supplied to three reviewers with no manuscript-history context.

| Review perspective | Score / 100 | Mandatory issue |
|---|---:|---|
| Mine dispatch and method | 82 | Explain how 100 simultaneous requests interact with the 20-request MCF limit, candidate-node capacity, dummy columns, and fallback swaps. |
| Statistics and reproducibility | 96 | Reviewer reported incorrect page numbers on pages 12, 14, and 16. |
| Academic writing and presentation | 95 | Correct four local constructions concerning replacement semantics, mean tonnage, the next-request forecast, and synthetic fixtures. |

Mean score: **91.0/100**.

## Resolution

The method concern was valid and required a substantive correction. A new deterministic diagnostic (`layer12_initial_epoch_diagnostic_20261101.json`) ran all three policies under the retained and expanded graphs. At time zero, every retained-graph policy formed five 20-request chunks and produced 60 transport plus 40 fallback-swap actions. Every expanded-graph policy produced 100 transport actions. The revised manuscript now specifies chunk construction, generated-node maxima, top-k retention, dummy semantics, sequential commitment, and the high-SOC fallback artifact. It also links the diagnostic directly to the independent 2×2 graph sensitivity and states that the artifact is not an operational recommendation.

The four writing edits were implemented.

The pagination report was checked against the original 150-dpi page renders. Pages 12, 14, and 16 visibly carry footers 12, 14, and 16. No pagination change was made because the reported defect was not present.

The revised manuscript was rebuilt at 7,974 body words and rendered to 17 A4 pages. A fresh reviewer round is required because the method section changed materially.

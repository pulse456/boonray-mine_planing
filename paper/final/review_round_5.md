# Independent review round 5

Anonymous manuscript reviewed: `Layer12_Adaptive_Microbatch_Journal_Manuscript.pdf`

## Scores

| Reviewer perspective | Score / 100 |
|---|---:|
| Mine dispatch and methodology | 69 |
| Statistics, experimental design, and reproducibility | 77 |
| Academic English, narrative, and presentation | 86 |
| **Mean** | **77.33** |

Decision: threshold not met. A mean strictly greater than 80 was required.

## Mandatory issues raised

- Define the min-cost-flow network and the sequential commit/recheck semantics precisely enough to distinguish the assignment model from the Layer12 clearing trigger.
- Separate the configured-case oracle interpretation from claims about production deployment or universal superiority.
- Add a truly fresh, frozen control comparison. Report precision, multiplicity handling, solver provenance, and an external event-log replay rather than relying only on simulator counters.
- Make the negative control result central: adaptive clearing loses throughput to the strongest shared-backend fixed and zero-wait controls in this configured case.
- Improve the traceability of SOC integration, resource reservations, return feasibility, and post-assignment repair behavior.
- Reduce equation and table crowding and remove residual overstatement from the title, abstract, and conclusion.

## Revision response

The manuscript was rebuilt around a configured-case oracle benchmark. A protocol was frozen before running 20 new seeds (20261101–20261120) for the 0.050-min fixed, zero-wait, and adaptive policies. The two frozen contrasts use paired Student-t intervals and Holm-adjusted p-values. All 60 serialized event logs were independently replayed for timeline continuity, route SOC, resource non-overlap, battery inventory, event closure, and shift-end return. The methods now define the network, integer costs, event order, reservation commits, rechecks, repairs, and Layer12 contribution boundary. The title, abstract, discussion, and conclusion state the unfavorable adaptive-throughput result directly. Equations and tables were reformatted, and the complete 16-page document was rendered and visually checked.

Round 6 uses three new reviewers with access only to the revised anonymous PDF.

# Layer12 ML and capacity exploration report

## Executive result

The original analytical Layer12 is not supported as a production-dominant policy at 100 trucks. A genuine learned clearing policy, however, removes most of the observed production gap while preserving a smaller number of optimization epochs. The defensible contribution is therefore a safety-shielded learned accuracy–computation trade-off, not universal superiority in tonnage.

## Experiment 1: ML-assisted parameter calibration

- Training seeds: 20261201–20261204.
- Selection seeds: 20261221–20261225.
- Independent paired-test seeds: 20270101–20270120.
- All final runs and independent audits passed.

The surrogate-assisted calibration did not pass the predeclared improvement gate. It produced 214,983 t on average, compared with 215,032 t for analytical Layer12 and 215,653 t for the 0.05 min fixed policy. The paired difference relative to fixed was -670 t (95% CI -1,223 to -117 t). Although cumulative decision time was 41.9 ms lower than fixed (95% CI -62.3 to -21.6 ms), the significant tonnage loss prevents this configuration from being used as the final method.

## Experiment 2: learned contextual clearing

The online decision is a linear wait/clear score trained by cross-entropy policy search. Its features are marginal holding cost, arrival gap, resource pressure, batch underfill, SOC margin, and remaining shift time. Deterministic SOC, return-to-base, shift-end, and resource guards remain outside the learner.

- Training seeds: 20270301–20270306.
- Selection seeds: 20270321–20270326.
- Independent paired-test seeds: 20270401–20270420.
- All 80 final policy runs and independent audits passed.

| Policy | Mean production (t) | Cumulative decision time (ms) | Clearing epochs | Wall time (s) |
|---|---:|---:|---:|---:|
| Fixed 0.05 min | 215,429 | 1,434.2 | 2,770.4 | 6.813 |
| Zero wait | 215,672 | 1,448.5 | 3,092.3 | 6.954 |
| Analytical Layer12 | 214,729 | 1,349.9 | 1,087.0 | 5.999 |
| Learned Layer12 | 215,155 | 1,408.2 | 2,049.5 | 6.500 |

Key paired results:

- Learned minus analytical Layer12: +426 t (+0.198%); 95% CI -79 to +931 t. The learned policy completed 6.7 more trips (95% CI 4.75 to 8.65), reduced loading wait by 1,148.6 truck-min, and reduced dispatch hold by 639.1 truck-min. Its cumulative decision time was 58.3 ms higher because it cleared more often.
- Learned minus fixed 0.05 min: -274 t (-0.127%); 95% CI -740 to +192 t. The production difference is not statistically resolved. Learned clearing used 720.9 fewer epochs (-26.0%), 26.0 ms less cumulative decision time (CI crosses zero), and 4.6% less measured wall time.
- Learned minus zero wait: -517 t (-0.240%); 95% CI -1,054 to +20 t. It used 1,042.8 fewer epochs (-33.7%), reduced swap waiting by 1,521.0 truck-min, and reduced measured wall time by 6.5%. Loading waiting increased, so the queue transfer must be reported.

Recommended claim: the learned policy statistically closes the tonnage gap to the 0.05 min policy while reducing the number of optimization epochs by about one quarter. This is an accuracy–computation trade-off. Do not claim that it yields higher production or lower latency in every metric: its per-epoch p50 and p95 latency remain higher than the fixed baseline, and cumulative decision-time confidence intervals overlap zero.

## Experiment 3: fleet and battery saturation

The coarse design used fleets of 60, 80, 100, 120, 140, and 160 trucks; 3, 5, or 8 full-battery packs per station; five stations; and three paired seeds (20270501–20270503). It is a sensitivity analysis, not an economic optimum.

- Three packs per station were all-safe only at 60 trucks. At 80 trucks and above, at least one seed produced unreturned trucks. Those points are infeasible and are excluded from knee and Pareto calculations.
- Five packs per station were all-safe through 120 trucks for all policies. At 140 trucks, at least one seed failed the return constraint. The learned policy happened to be safe again at 160 trucks, so the result is non-monotone and should not be described as a hard capacity threshold.
- Eight packs per station were all-safe for every tested fleet and policy.
- With five packs, the observed 95% production knee was 80 trucks for fixed and learned clearing, and 100 trucks for analytical Layer12. With eight packs, it was 80 trucks for all policies.
- Production plateaued around 217–218 kt from roughly 120 trucks onward. More trucks did not create more road topology or congestion in this simulator; they only increased asynchronous dispatch demand. The plateau is therefore a modeled loader/facility saturation result, not evidence about physical road congestion.

Selected all-safe points illustrate the trade-off:

| Fleet / packs per station | Fixed production (t) | Learned production (t) | Fixed epochs | Learned epochs | Learned decision-time change |
|---|---:|---:|---:|---:|---:|
| 100 / 5 | 215,260 | 216,000 | 2,754 | 2,044 | -3.3% |
| 120 / 8 | 217,327 | 217,767 | 2,881 | 2,155 | -2.5% |
| 140 / 8 | 217,680 | 218,000 | 2,902 | 2,120 | +0.2% |
| 160 / 8 | 216,853 | 217,147 | 2,901 | 2,147 | -1.0% |

These cells use only three seeds. They are suitable for motivating a larger confirmation experiment, not for a confirmatory superiority claim.

## Paper direction

1. Keep the deterministic analytical Layer12 as an interpretable reference mechanism.
2. Add a subsection titled “Safety-shielded learned clearing policy.” State exactly which features are learned and which constraints remain deterministic.
3. Make the learned policy the accuracy–computation variant, not a cosmetic “AI” label. Report the disjoint train/selection/test seed design.
4. Add fixed 0.05 min and zero-wait policies as strong computational baselines. Use clearing epochs, cumulative decision time, per-epoch p50/p95, and wall time together.
5. Present fleet–battery exploration as a boundary study. The strongest operational finding is that battery inventory changes feasibility and that production reaches a plateau; it is not that larger fleets automatically favor Layer12.
6. Before using the high-fleet table as a main paper result, confirm the most informative all-safe cells with 20 seeds: 100/5, 120/5, 120/8, 140/8, and 160/8.

## Reproducibility artifacts

- ML calibration script: `real_mine_reconstruction/scripts/43_ml_calibrate_layer12.py`
- Learned policy training script: `real_mine_reconstruction/scripts/44_train_learned_layer12.py`
- Capacity exploration script: `real_mine_reconstruction/scripts/45_explore_capacity_pareto.py`
- Learned policy configuration: `real_mine_reconstruction/configs/layer12_learned_cem.json`
- ML calibration result: `paper/final/results/layer12_ml_calibration_20261201_20270120.json`
- Learned clearing result: `paper/final/results/layer12_learned_clearing_20270301_20270420.json`
- Capacity result: `paper/final/results/layer12_capacity_pareto_20270501_20270503.json`

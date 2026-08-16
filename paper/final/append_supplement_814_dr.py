"""Append DR-SS-AMBC sections to 补充材料_814.docx.

Adds: revised-policy confirmation table, the re-run Table-8 with six policy
columns, the module ablation, the family-headroom probe, the robust
convergence control, the MCF weight-exploration note, and the extended seed
registry. Numbers are read from the outputs of scripts 42/50/51/53/54/55/57
and the v2/v3 training runs.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from docx import Document
from docx.shared import Pt

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
OUT = REPO / "real_mine_reconstruction" / "outputs"


def load(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def fmt(value: float) -> str:
    return f"{value:,.0f}"


def signed(value: float) -> str:
    return f"{value:+,.0f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docx", type=Path, default=HERE / "补充材料_814.docx")
    args = parser.parse_args()

    conf = load(OUT / "layer12_robust_confirmation_20272901_20272920_v2.json")
    t8 = load(OUT / "layer12_table8_robust_rerun_20260901_20260920_v2.json")
    legacy = load(OUT / "layer12_table8_legacy_learned_rerun_20260901_20260920.json")
    abl = load(OUT / "layer12_robust_ablation_20273001_20273020_v2.json")
    head = load(OUT / "layer12_headroom_probe_20260901_20260920.json")
    train_v2 = load(OUT / "layer12_robust_training_20272701_v2.json")
    train_v3 = load(OUT / "layer12_robust_training_20272701_v3.json")
    mcf = load(OUT / "layer12_mcf_objective_exploration_20273101.json")
    weak = load(OUT / "non_mcf_weak_baselines_20272901_20272920.json")

    backup = args.docx.with_name(args.docx.stem + "_backup_pre_dr.docx")
    if not backup.exists():
        shutil.copy2(args.docx, backup)

    doc = Document(str(args.docx))

    def heading(text: str) -> None:
        paragraph = doc.add_paragraph()
        run = paragraph.add_run(text)
        run.bold = True
        run.font.size = Pt(12)

    def body(text: str) -> None:
        doc.add_paragraph(text)

    def table(header: list[str], rows: list[list[str]]) -> None:
        table = doc.add_table(rows=1 + len(rows), cols=len(header))
        table.style = "Table Grid"
        for col, text in enumerate(header):
            cell = table.rows[0].cells[col]
            cell.text = text
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.bold = True
        for r, row in enumerate(rows, start=1):
            for col, text in enumerate(row):
                table.rows[r].cells[col].text = text

    profiles = ("nominal", "mild", "moderate", "compound_severe")
    regime_label = {
        "nominal": "Nominal", "mild": "Mild", "moderate": "Moderate",
        "compound_severe": "Compound severe",
    }

    heading("S9. DR-SS-AMBC: revised learning layer (layer12_robust)")
    body(
        "DR-SS-AMBC replaces the legacy linear scorer with a nonlinear contextual "
        "wait/clear policy (19 features, two hidden layers), a causal arrival-time "
        "predictor (16 features, quantile outputs trained with pinball loss), and a "
        "bounded MCF cost-shaping head penalized toward the identity map in nominal "
        "operation. Training mixes the four disruption regimes with a "
        "worst-regime-plus-mean objective over the fixed 0.050-min reference; all "
        "deterministic safety guards and feasibility masks are inherited unchanged. "
        "Seed families: training 20272701-20272712, selection 20272801-20272816, "
        "behavioral gate 20272821-20272828, confirmation 20272901-20272920, module "
        "ablation 20273001-20273020, MCF exploration 20273101-20273208; the stress "
        "seeds 20260901-20260920 are used only for reporting."
    )
    body(
        "Arrival-predictor quality: held-out median-gap MAE "
        f"{train_v2['eta_report']['val_median_gap_mae_min']:.3f} min versus "
        f"{train_v2['eta_report']['ema_feature_baseline_mae_min']:.3f} min for the "
        "inter-arrival EMA feature baseline "
        f"({train_v2['eta_report']['train_rows']:,} training rows)."
    )

    sums = conf["final_summaries"]
    comp = conf["final_paired_comparisons"]
    table(
        ["Policy", "Mean tonnage (t)", "Clearing epochs", "Mean batch", "Decision ms"],
        [
            ["Fixed 0.050-min MCF", fmt(sums["fixed_0p050"]["total_tons_mean"]),
             fmt(sums["fixed_0p050"]["batch_count_mean"]),
             f"{sums['fixed_0p050']['mean_batch_size_mean']:.2f}",
             fmt(sums["fixed_0p050"]["decision_time_total_ms_mean"])],
            ["Zero-wait MCF", fmt(sums["zero_wait"]["total_tons_mean"]),
             fmt(sums["zero_wait"]["batch_count_mean"]),
             f"{sums['zero_wait']['mean_batch_size_mean']:.2f}",
             fmt(sums["zero_wait"]["decision_time_total_ms_mean"])],
            ["Analytical SS-AMBC", fmt(sums["adaptive_analytic"]["total_tons_mean"]),
             fmt(sums["adaptive_analytic"]["batch_count_mean"]),
             f"{sums['adaptive_analytic']['mean_batch_size_mean']:.2f}",
             fmt(sums["adaptive_analytic"]["decision_time_total_ms_mean"])],
            ["DR-SS-AMBC", fmt(sums["robust_trained"]["total_tons_mean"]),
             fmt(sums["robust_trained"]["batch_count_mean"]),
             f"{sums['robust_trained']['mean_batch_size_mean']:.2f}",
             fmt(sums["robust_trained"]["decision_time_total_ms_mean"])],
        ],
    )
    body(
        "Table S9-1. Nominal confirmation on 20 fresh seeds (20272901-20272920); "
        "every run passed the independent serialized-log replay audit. Paired "
        "differences, DR-SS-AMBC minus control (95% CI): fixed 0.050-min MCF "
        f"{signed(comp['robust_minus_fixed_0p050']['total_tons']['mean'])} "
        f"({fmt(comp['robust_minus_fixed_0p050']['total_tons']['ci95_low'])} to "
        f"{fmt(comp['robust_minus_fixed_0p050']['total_tons']['ci95_high'])}); "
        "zero-wait MCF "
        f"{signed(comp['robust_minus_zero_wait']['total_tons']['mean'])} "
        f"({fmt(comp['robust_minus_zero_wait']['total_tons']['ci95_low'])} to "
        f"{fmt(comp['robust_minus_zero_wait']['total_tons']['ci95_high'])}); "
        "analytical SS-AMBC "
        f"{signed(comp['robust_minus_analytic']['total_tons']['mean'])} "
        f"({fmt(comp['robust_minus_analytic']['total_tons']['ci95_low'])} to "
        f"{fmt(comp['robust_minus_analytic']['total_tons']['ci95_high'])})."
    )

    rows = []
    for profile in profiles:
        block = t8["summaries"][profile]
        delta = block["delta_vs_fixed_0p050"]["layer12_robust"]
        rows.append(
            [
                regime_label[profile],
                fmt(block["policies"]["rolling"]["tons"]["mean"]),
                fmt(block["policies"]["layer11_refined"]["tons"]["mean"]),
                fmt(block["policies"]["fixed_0p050"]["tons"]["mean"]),
                fmt(block["policies"]["fixed_0p430"]["tons"]["mean"]),
                fmt(legacy["summaries"][profile]["layer12_adaptive"]["metrics"]["total_tons"]["mean"]),
                fmt(block["policies"]["layer12_robust"]["tons"]["mean"]),
                f"{signed(delta['mean'])} [{fmt(delta['ci95_low'])}, {fmt(delta['ci95_high'])}]",
            ]
        )
    table(
        ["Regime", "Rolling", "Fixed 2.1", "Fixed 0.050", "Fixed 0.430",
         "Legacy learned", "DR-SS-AMBC", "DR - F0.050 (95% CI)"],
        rows,
    )
    body(
        "Table S9-2. Stress-test re-run on the original Table-8 seeds "
        "(20260901-20260920), all columns from one frozen simulator version. The "
        "legacy learned column is the nominal-only trained linear scorer; its "
        "paired deficits against fixed 0.050-min MCF are "
        + ", ".join(
            f"{regime_label[p]} {signed(legacy['paired_policy_deltas'][p]['layer12_adaptive_vs_fixed_0p050']['total_tons']['mean'])} t"
            for p in profiles
        )
        + "."
    )

    abl_nom = abl["summaries"]["nominal"]["delta_vs_full"]
    abl_sev = abl["summaries"]["compound_severe"]["delta_vs_full"]
    table(
        ["Variant", "Nominal delta (t)", "Compound-severe delta (t)"],
        [
            [name,
             f"{signed(abl_nom[key]['mean'])} [{fmt(abl_nom[key]['ci95_low'])}, {fmt(abl_nom[key]['ci95_high'])}]",
             f"{signed(abl_sev[key]['mean'])} [{fmt(abl_sev[key]['ci95_low'])}, {fmt(abl_sev[key]['ci95_high'])}]"]
            for name, key in (
                ("Oracle arrival gap (no causal ETA)", "oracle_gap"),
                ("No cost shaping", "no_shaping"),
                ("Oracle + no shaping", "oracle_no_shape"),
            )
        ],
    )
    body(
        "Table S9-3. Module ablation on 20 fresh seeds per regime. The oracle "
        "variant is identical to the deployed causal policy because the short "
        "release window rarely consults the scorer; cost shaping has no "
        "statistically resolved effect in either regime."
    )

    heading("S10. Family headroom probe and robust convergence control")

    def headroom_row(profile: str) -> list[str]:
        block = head["summaries"][profile]
        stat = block["headroom_oracle_minus_fixed_050"]
        return [
            regime_label[profile],
            fmt(block["policy_means"]["fixed_050"]["tons"]["mean"]),
            fmt(block["family_oracle"]["tons"]["mean"]),
            f"{signed(stat['mean'])} [{fmt(stat['ci95_low'])}, {fmt(stat['ci95_high'])}]",
        ]

    table(
        ["Regime", "Fixed 0.050 (t)", "Per-seed best-of-family (t)",
         "Oracle headroom (95% CI, t)"],
        [headroom_row(p) for p in profiles],
    )
    body(
        "Table S10-1. Policy-family headroom on the Table-8 seeds: the best of "
        "nine timing policies selected per seed (fixed windows 0-2.1 min, "
        "analytical SS-AMBC, legacy learned) exceeds the 0.050-min control only "
        "within the bands shown, bounding what any release-timing policy can "
        "recover."
    )
    body(
        "Robust convergence control: an independent cross-entropy search that "
        "additionally learns a contextual release window (sigmoid output in "
        "0.01-0.60 min) under the same worst-regime objective, with 16 selection "
        "seeds, selected the fixed 0.050-min window anchor itself (paired deltas "
        "exactly 0.0 t in all four regimes). Candidates that gained under "
        "compound-severe stress on training seeds reversed sign on selection "
        "seeds (for example +1,387 t to -5,345 t), identifying seed-level "
        "stochasticity rather than learnable context as the dominant residual."
    )
    body(
        "MCF bid-weight exploration: retuning the eleven shared bid-cost weights "
        "under the same robust objective produced candidates that improved on "
        "training seeds (best: +1,487/+273/+194/+1,813 t) but failed to improve "
        "every regime on the selection seeds (+310/-120/+450/+340 t); the "
        "incumbent frozen weights were therefore retained for all policies."
    )
    body(
        "Weak baselines on the DR confirmation seeds (20272901-20272920, common "
        "safety layer): Basic rule "
        f"{fmt(weak['summaries'][0]['total_tons']['mean'])} t, Greedy dispatch "
        f"{fmt(weak['summaries'][1]['total_tons']['mean'])} t; paired Greedy minus "
        "Basic "
        f"{signed(weak['paired_common_safety']['total_tons']['mean'])} t "
        f"({fmt(weak['paired_common_safety']['total_tons']['ci95_low'])} to "
        f"{fmt(weak['paired_common_safety']['total_tons']['ci95_high'])})."
    )

    doc.save(str(args.docx))
    print(json.dumps({"saved": str(args.docx), "backup": backup.name}, ensure_ascii=False))


if __name__ == "__main__":
    main()

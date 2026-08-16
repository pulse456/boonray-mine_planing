"""Fold the DR-SS-AMBC (layer12_robust) results into figures/paper_results.json.

Reads the confirmation, Table-8 re-run, module ablation, training report,
headroom probe, and MCF-exploration JSONs produced by scripts 51-56, appends a
``robust_policy`` section to the existing paper results payload (backup kept),
and renders two new figures plus a summary CSV.

Usage:
  py -3.12 append_robust_results.py \
    --repo ../.. \
    --confirmation <outputs/layer12_robust_confirmation_20272901_20272920_v2.json> \
    --table8 <outputs/layer12_table8_robust_rerun_20260901_20260920_v2.json> \
    --ablation <outputs/layer12_robust_ablation_20273001_20273020_v2.json> \
    --training <outputs/layer12_robust_training_20272701_v2.json> \
    --headroom <outputs/layer12_headroom_probe_20260901_20260920.json> \
    --mcf-exploration <outputs/layer12_mcf_objective_exploration_20273101.json> \
    --results-json figures/paper_results.json
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


PROFILE_ORDER = ("nominal", "mild", "moderate", "compound_severe")
PROFILE_LABELS = {
    "nominal": "Nominal",
    "mild": "Mild",
    "moderate": "Moderate",
    "compound_severe": "Compound severe",
}


def load(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _selected_eval(training: dict) -> dict:
    name = training["selected_config"]["name"]
    for item in training["selection_results"]:
        if item["config"]["name"] == name:
            return item
    return training["selection_results"][0]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--confirmation", type=Path, required=True)
    parser.add_argument("--table8", type=Path, required=True)
    parser.add_argument("--ablation", type=Path, required=True)
    parser.add_argument("--training", type=Path, required=True)
    parser.add_argument("--training-control", type=Path, default=None)
    parser.add_argument("--headroom", type=Path, required=True)
    parser.add_argument("--mcf-exploration", type=Path, required=True)
    parser.add_argument("--results-json", type=Path, default=Path("figures/paper_results.json"))
    parser.add_argument("--fig-dir", type=Path, default=Path("figures"))
    args = parser.parse_args()

    repo = args.repo.resolve()
    confirmation = load(args.confirmation)
    table8 = load(args.table8)
    ablation = load(args.ablation)
    training = load(args.training)
    headroom = load(args.headroom)
    mcf = load(args.mcf_exploration)
    control = load(args.training_control) if args.training_control else None

    robust_section = {
        "protocol": {
            "policy": "layer12_robust (DR-SS-AMBC)",
            "config": confirmation["protocol"]["config_path"],
            "config_hash": confirmation["protocol"]["config_hash"],
            "confirmation_seeds": confirmation["protocol"]["test_seeds"],
            "table8_seeds": table8["metadata"]["seeds"],
            "ablation_seeds": ablation["protocol"]["seeds"],
            "training_seeds": training["protocol"]["train_seeds"],
            "selection_seeds": training["protocol"]["selection_seeds"],
            "solver_backend": "ortools_min_cost_flow",
        },
        "confirmation": {
            "summaries": confirmation["final_summaries"],
            "paired_comparisons": confirmation["final_paired_comparisons"],
            "behavior_gate": {
                key: value
                for key, value in confirmation["behavior_gate"].items()
                if key != "runs"
            },
            "all_safe": confirmation["all_final_runs_safe"],
            "all_audits_passed": confirmation["all_final_audits_passed"],
        },
        "table8_rerun": {
            "policy_means": {
                profile: {
                    policy: block["tons"]
                    for policy, block in table8["summaries"][profile]["policies"].items()
                }
                for profile in PROFILE_ORDER
            },
            "robust_minus_fixed_0p050": {
                profile: table8["summaries"][profile]["delta_vs_fixed_0p050"]["layer12_robust"]
                for profile in PROFILE_ORDER
            },
            "robust_minus_fixed_0p430": {
                profile: table8["summaries"][profile]["delta_vs_fixed_0p050"]["fixed_0p430"]
                for profile in PROFILE_ORDER
            },
            "safe_rates": {
                profile: {
                    policy: block["safe_rate"]
                    for policy, block in table8["summaries"][profile]["policies"].items()
                }
                for profile in PROFILE_ORDER
            },
        },
        "ablation": {
            profile: {
                "variants": ablation["summaries"][profile]["variants"],
                "delta_vs_full": ablation["summaries"][profile]["delta_vs_full"],
            }
            for profile in ablation["summaries"]
        },
        "training": {
            "selected_candidate": training["selected_config"]["name"],
            "eta_val_median_gap_mae_min": training["eta_report"]["val_median_gap_mae_min"],
            "eta_baseline_mae_min": training["eta_report"]["ema_feature_baseline_mae_min"],
            "eta_train_rows": training["eta_report"]["train_rows"],
            "selection_deltas": {
                profile: _selected_eval(training)["per_profile"][profile][
                    "delta_vs_fixed_0p050"
                ]
                for profile in PROFILE_ORDER
            },
            "reference_fixed_0p050_train_tons": training["protocol"][
                "reference_fixed_0p050_train_tons"
            ],
        },
        "training_control": (
            {
                "description": (
                    "Robust-convergence control: with a learned contextual-window "
                    "head and 16 selection seeds, the distributionally robust CEM "
                    "converges to the fixed 0.050-min window anchor itself."
                ),
                "selected_candidate": control["selected_config"]["name"],
                "selection_deltas": {
                    profile: _selected_eval(control)["per_profile"][profile][
                        "delta_vs_fixed_0p050"
                    ]
                    for profile in PROFILE_ORDER
                },
            }
            if control
            else None
        ),
        "headroom_probe": {
            profile: {
                "fixed_050_tons": headroom["summaries"][profile]["policy_means"]["fixed_050"][
                    "tons"
                ]["mean"],
                "oracle_headroom": headroom["summaries"][profile][
                    "headroom_oracle_minus_fixed_050"
                ],
            }
            for profile in PROFILE_ORDER
        },
        "mcf_exploration": {
            "keep_decision": mcf["keep_decision"],
            "best_selection_deltas": mcf["best_selection_deltas"],
            "note": (
                "Distributionally robust retuning of the shared MCF bid weights was "
                "explored but not retained: no candidate improved every regime on the "
                "selection seeds, so the incumbent weights remain the shared baseline."
            ),
        },
    }

    results_path = args.results_json
    payload = load(results_path)
    backup = results_path.with_suffix(".json.bak_robust")
    if not backup.exists():
        shutil.copy2(results_path, backup)
    payload["robust_policy"] = robust_section
    with results_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)

    fig_dir = args.fig_dir
    fig_dir.mkdir(parents=True, exist_ok=True)

    # Figure 13: paired robust-vs-fixed-0.050 deltas across regimes.
    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.2))
    ax = axes[0]
    delta = confirmation["final_paired_comparisons"]["robust_minus_fixed_0p050"]["total_tons"]
    ax.bar(
        ["Robust - Fixed 0.050\n(nominal, 20 seeds)"],
        [delta["mean"]],
        yerr=[[delta["mean"] - delta["ci95_low"]], [delta["ci95_high"] - delta["mean"]]],
        capsize=6,
        color="#2b6cb0",
    )
    ax.axhline(0.0, color="black", linewidth=0.8)
    ax.set_ylabel("Paired tonnage difference (t)")
    ax.set_title("Nominal confirmation")

    ax = axes[1]
    means = [
        table8["summaries"][profile]["delta_vs_fixed_0p050"]["layer12_robust"]["mean"]
        for profile in PROFILE_ORDER
    ]
    lows = [
        table8["summaries"][profile]["delta_vs_fixed_0p050"]["layer12_robust"]["ci95_low"]
        for profile in PROFILE_ORDER
    ]
    highs = [
        table8["summaries"][profile]["delta_vs_fixed_0p050"]["layer12_robust"]["ci95_high"]
        for profile in PROFILE_ORDER
    ]
    positions = range(len(PROFILE_ORDER))
    ax.bar(
        list(positions),
        means,
        yerr=[[m - lo for m, lo in zip(means, lows)], [hi - m for m, hi in zip(means, highs)]],
        capsize=5,
        color="#2f855a",
    )
    ax.axhline(0.0, color="black", linewidth=0.8)
    ax.set_xticks(list(positions))
    ax.set_xticklabels([PROFILE_LABELS[p] for p in PROFILE_ORDER], fontsize=9)
    ax.set_title("Stress regimes (Table-8 seeds)")
    fig.suptitle("DR-SS-AMBC vs fixed 0.050-min MCF: paired tonnage differences", fontsize=11)
    fig.tight_layout()
    fig.savefig(fig_dir / "fig13_robust_stress.png", dpi=300)
    plt.close(fig)

    # Figure 14: module ablation.
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    variant_labels = {
        "full": "Full policy",
        "oracle_gap": "Oracle gap (no ETA)",
        "no_shaping": "No cost shaping",
        "oracle_no_shape": "Oracle + no shaping",
    }
    width = 0.35
    for offset, (profile_key, color) in enumerate(
        (("nominal", "#2b6cb0"), ("compound_severe", "#c05621"))
    ):
        variants = ablation["summaries"][profile_key]["delta_vs_full"]
        names = [name for name in variant_labels if name != "full"]
        means = [variants[name]["mean"] for name in names]
        lows = [variants[name]["mean"] - variants[name]["ci95_low"] for name in names]
        highs = [variants[name]["ci95_high"] - variants[name]["mean"] for name in names]
        positions = [index + offset * width for index in range(len(names))]
        ax.bar(
            positions,
            means,
            width=width,
            yerr=[lows, highs],
            capsize=4,
            color=color,
            label=f"{PROFILE_LABELS[profile_key]} regime",
        )
    ax.axhline(0.0, color="black", linewidth=0.8)
    ax.set_xticks([index + width / 2 for index in range(len(variant_labels) - 1)])
    ax.set_xticklabels(
        [variant_labels[name] for name in variant_labels if name != "full"], fontsize=9
    )
    ax.set_ylabel("Tonnage vs full policy (t)")
    ax.set_title("DR-SS-AMBC module ablation (20 paired seeds per regime)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(fig_dir / "fig14_robust_ablation.png", dpi=300)
    plt.close(fig)

    summary_rows = [
        "section,metric,value_low,value_mean,value_high",
    ]
    delta = confirmation["final_paired_comparisons"]["robust_minus_fixed_0p050"]["total_tons"]
    summary_rows.append(
        f"confirmation_nominal,robust_minus_fixed_0p050,{delta['ci95_low']},{delta['mean']},{delta['ci95_high']}"
    )
    for profile in PROFILE_ORDER:
        block = table8["summaries"][profile]["delta_vs_fixed_0p050"]["layer12_robust"]
        summary_rows.append(
            f"table8_{profile},robust_minus_fixed_0p050,{block['ci95_low']},{block['mean']},{block['ci95_high']}"
        )
    csv_path = fig_dir / "robust_results_summary.csv"
    csv_path.write_text("\n".join(summary_rows) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "results_json": str(results_path),
                "figures": ["fig13_robust_stress.png", "fig14_robust_ablation.png"],
                "csv": str(csv_path),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

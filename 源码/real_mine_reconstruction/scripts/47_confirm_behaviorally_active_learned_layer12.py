"""Select and confirm a behaviorally active learned clearing policy.

The development artifact is screened for non-degenerate wait/clear behavior
before any new test seed is run.  This prevents a maximum-window policy that
merely evaluates an unused score from being labeled as learned clearing.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.centralized_dispatcher import LearnedBatchConfig  # noqa: E402
from src.experiment_runner import (  # noqa: E402
    ExperimentRunner,
    ScenarioConfig,
    canonical_hash,
    mean_ci95,
    save_result,
)
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.stream_json import load_json, write_json  # noqa: E402


TEST_SEEDS = tuple(range(20270701, 20270721))
FEATURE_WEIGHTS = (
    "learned_hold_weight",
    "learned_gap_weight",
    "learned_pressure_weight",
    "learned_underfill_weight",
    "learned_soc_margin_weight",
    "learned_remaining_shift_weight",
)
METRICS = (
    "total_tons", "completed_trips", "truck_queue_min", "load_queue_min",
    "swap_queue_min", "dispatch_hold_min", "minimum_soc_pct",
    "decision_time_total_ms", "decision_time_p50_ms", "decision_time_p95_ms",
    "mean_batch_size", "mean_batch_window_min", "batch_count",
    "post_assignment_repairs", "hard_constraint_violations", "low_soc_events",
    "unreturned_trucks", "timeline_overlap_min", "time_accounting_error_min",
)


def safe(kpi: Mapping[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def compact(kpi: Mapping[str, Any]) -> dict[str, Any]:
    result = {key: kpi[key] for key in METRICS}
    for key in (
        "learned_score_mean", "learned_score_count",
        "learned_wait_count", "learned_clear_count",
    ):
        result[key] = kpi.get(key, 0)
    return result


def behavior(selection_item: Mapping[str, Any]) -> dict[str, Any]:
    clear = statistics.mean(
        float(row["kpi"].get("learned_clear_count", 0))
        for row in selection_item["runs"]
    )
    wait = statistics.mean(
        float(row["kpi"].get("learned_wait_count", 0))
        for row in selection_item["runs"]
    )
    denominator = clear + wait
    nonzero = sum(
        abs(float(selection_item["config"].get(key, 0.0))) >= 0.05
        for key in FEATURE_WEIGHTS
    )
    return {
        "learned_clear_count_mean": clear,
        "learned_wait_count_mean": wait,
        "learned_clear_fraction": clear / denominator if denominator else 0.0,
        "active_feature_weight_count": nonzero,
    }


def select_active(development: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    eligible = []
    diagnostics = []
    for item in development["selection_results"]:
        stats = behavior(item)
        accepted = (
            item["summary"]["all_safe"]
            and 0.20 <= stats["learned_clear_fraction"] <= 0.80
            and stats["active_feature_weight_count"] >= 4
        )
        diagnostics.append(
            {
                "candidate": item["candidate"],
                **stats,
                "selection_tons_mean": item["summary"]["total_tons_mean"],
                "selection_decision_time_total_ms_mean": item["summary"]["decision_time_total_ms_mean"],
                "eligible": accepted,
            }
        )
        if accepted:
            eligible.append(item)
    if not eligible:
        raise RuntimeError("no behaviorally active safe selection candidate")
    selected = max(
        eligible,
        key=lambda item: (
            item["summary"]["total_tons_mean"]
            - 0.15 * item["summary"]["decision_time_total_ms_mean"],
            item["summary"]["total_tons_mean"],
        ),
    )
    config = dict(selected["config"])
    config.pop("_config_hash", None)
    config.pop("_config_hash_scope", None)
    config["name"] = "layer12_learned_behaviorally_active"
    config["learned_use_return_guard"] = True
    config["learned_use_soc_urgency_guard"] = True
    config["learned_use_endgame_guard"] = True
    config["selection_reason"] = (
        "Safe selection candidate with 20-80% learned clear fraction and at least "
        "four non-negligible feature weights; maximize tonnage minus 0.15 times "
        "cumulative decision milliseconds."
    )
    config_hash = canonical_hash(asdict(LearnedBatchConfig.from_mapping(config)))
    config["_config_hash"] = config_hash
    config["_config_hash_scope"] = "normalized LearnedBatchConfig"
    return config, {"candidates": diagnostics, "selected_candidate": selected["candidate"]}


def worker(
    payload: tuple[int, list[tuple[str, str, dict[str, Any], bool]]],
) -> list[dict[str, Any]]:
    seed, specs = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    offset = seed % len(specs)
    ordered = specs[offset:] + specs[:offset]
    rows = []
    for label, policy, config, learned in ordered:
        started = time.perf_counter()
        output = runner.run(
            policy,
            truck_count=100,
            seed=seed,
            scenario=scenario,
            dispatch_config=config,
            include_audit_log=True,
        )
        audit = audit_serialized_log(
            output["audit_log"],
            runner.route_network,
            transport_reserve_soc_pct=float(config["safety_soc"]),
            swap_arrival_soc_pct=float(scenario.swap_arrival_safety_soc_pct),
        )
        rows.append(
            {
                "policy": label,
                "seed": seed,
                "config_hash": (
                    canonical_hash(asdict(LearnedBatchConfig.from_mapping(config)))
                    if learned else canonical_hash(config)
                ),
                "elapsed_sec": round(time.perf_counter() - started, 6),
                "kpi": compact(output["kpi"]),
                "safe": safe(output["kpi"]),
                "audit_passed": bool(audit["passed"]),
            }
        )
    return rows


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    result = {"run_count": len(rows)}
    for metric in METRICS:
        result[f"{metric}_mean"] = round(
            statistics.mean(float(row["kpi"][metric]) for row in rows), 6
        )
    result["elapsed_sec_mean"] = round(
        statistics.mean(row["elapsed_sec"] for row in rows), 6
    )
    for metric in (
        "learned_score_count", "learned_wait_count", "learned_clear_count"
    ):
        result[f"{metric}_mean"] = round(
            statistics.mean(float(row["kpi"].get(metric, 0)) for row in rows), 6
        )
    result["all_safe"] = all(row["safe"] for row in rows)
    result["all_audits_passed"] = all(row["audit_passed"] for row in rows)
    return result


def paired(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> dict[str, Any]:
    other = {row["seed"]: row for row in second}
    fields = (
        "total_tons", "completed_trips", "truck_queue_min", "load_queue_min",
        "swap_queue_min", "dispatch_hold_min", "minimum_soc_pct",
        "decision_time_total_ms", "decision_time_p50_ms", "decision_time_p95_ms",
        "mean_batch_size", "mean_batch_window_min", "batch_count",
        "post_assignment_repairs",
    )
    return {
        key: mean_ci95(
            float(row["kpi"][key]) - float(other[row["seed"]]["kpi"][key])
            for row in first
        )
        for key in fields
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-result", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config-output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--seed-start", type=int)
    parser.add_argument("--seeds", type=int)
    args = parser.parse_args()
    if args.seed_start is None and args.seeds is None:
        test_seeds = TEST_SEEDS
    elif args.seed_start is not None and args.seeds is not None and args.seeds >= 2:
        test_seeds = tuple(args.seed_start + index for index in range(args.seeds))
    else:
        parser.error("provide both --seed-start and --seeds (at least 2), or neither")
    # Worker processes must use a fixed hash seed so tied candidate iteration is
    # reproducible across independent launches on Windows spawn workers.
    os.environ["PYTHONHASHSEED"] = "0"
    development = load_json(args.development_result)
    learned_config, selection_audit = select_active(development)
    base = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    analytic = load_json(TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json")
    fixed = {**base, "name": "active_test_fixed_0p050", "batch_window_min": 0.05}
    zero = {**base, "name": "active_test_zero_wait", "batch_window_min": 0.0}
    specs = [
        ("fixed_0p050", "layer11_refined", fixed, False),
        ("zero_wait", "layer11_refined", zero, False),
        ("adaptive_analytic", "layer12_adaptive", analytic, False),
        ("adaptive_learned_active", "layer12_learned", learned_config, True),
    ]
    started = time.perf_counter()
    runs = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(worker, (seed, specs)): seed for seed in test_seeds}
        for future in as_completed(futures):
            rows = future.result()
            runs.extend(rows)
            print(json.dumps({
                "seed": futures[future],
                "tons": {row["policy"]: row["kpi"]["total_tons"] for row in rows},
                "active_behavior": {
                    row["policy"]: {
                        "wait": row["kpi"].get("learned_wait_count", 0),
                        "clear": row["kpi"].get("learned_clear_count", 0),
                    }
                    for row in rows if row["policy"] == "adaptive_learned_active"
                },
            }), flush=True)
    runs.sort(key=lambda row: (row["seed"], row["policy"]))
    grouped = {
        label: [row for row in runs if row["policy"] == label]
        for label, *_rest in specs
    }
    summaries = {label: summarize(rows) for label, rows in grouped.items()}
    comparisons = {
        "learned_active_minus_fixed_0p050": paired(
            grouped["adaptive_learned_active"], grouped["fixed_0p050"]
        ),
        "learned_active_minus_zero_wait": paired(
            grouped["adaptive_learned_active"], grouped["zero_wait"]
        ),
        "learned_active_minus_analytic": paired(
            grouped["adaptive_learned_active"], grouped["adaptive_analytic"]
        ),
    }
    args.config_output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.config_output, learned_config)
    result = {
        "_schema_version": "layer12-learned-active-confirmation.v1",
        "description": "Independent confirmation of a behaviorally active learned wait/clear policy.",
        "protocol": {
            "truck_count": 100,
            "test_seeds": list(test_seeds),
            "development_seeds": {
                "training": development["protocol"]["training_seeds"],
                "selection": development["protocol"]["selection_seeds"],
            },
            "behavior_gate": (
                "selection clear fraction in [0.20, 0.80] and at least four "
                "feature weights with absolute magnitude >= 0.05"
            ),
            "python_hash_seed": 0,
        },
        "selection_audit": selection_audit,
        "selected_config": learned_config,
        "selected_config_hash": learned_config["_config_hash"],
        "summaries": summaries,
        "paired_comparisons": comparisons,
        "runs": runs,
        "all_runs_safe": all(row["safe"] for row in runs),
        "all_audits_passed": all(row["audit_passed"] for row in runs),
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    print(json.dumps({
        "selected": selection_audit["selected_candidate"],
        "summaries": summaries,
        "comparisons": comparisons,
        "output": str(args.output),
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()

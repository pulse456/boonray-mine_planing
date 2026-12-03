"""Train and validate a safety-shielded learned micro-batch clearing policy.

The online policy is a contextual linear wait/clear scorer.  Cross-entropy
policy search learns its weights from simulation reward, while deterministic
SOC, return, end-of-shift, and resource guards remain outside the learner.
Training, selection, and final paired-test seeds are disjoint.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping

import numpy as np


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.centralized_dispatcher import (  # noqa: E402
    LearnedBatchConfig,
    ortools_min_cost_flow,
)
from src.experiment_runner import (  # noqa: E402
    ExperimentRunner,
    ScenarioConfig,
    canonical_hash,
    mean_ci95,
    save_result,
)
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.stream_json import load_json, write_json  # noqa: E402


TRAIN_SEEDS = tuple(range(20270301, 20270307))
SELECTION_SEEDS = tuple(range(20270321, 20270327))
TEST_SEEDS = tuple(range(20270401, 20270421))

PARAM_SPECS: dict[str, dict[str, Any]] = {
    "batch_window_min": {"lo": 0.10, "hi": 2.10, "kind": "float"},
    "adaptive_min_batch_size": {"lo": 1, "hi": 3, "kind": "int"},
    "adaptive_target_batch_size": {"lo": 3, "hi": 8, "kind": "int"},
    "learned_bias": {"lo": -0.50, "hi": 2.50, "kind": "float"},
    "learned_hold_weight": {"lo": 0.10, "hi": 3.50, "kind": "float"},
    "learned_gap_weight": {"lo": 0.0, "hi": 2.50, "kind": "float"},
    "learned_pressure_weight": {"lo": -1.50, "hi": 2.50, "kind": "float"},
    "learned_underfill_weight": {"lo": -1.50, "hi": 2.50, "kind": "float"},
    "learned_soc_margin_weight": {"lo": -1.50, "hi": 1.50, "kind": "float"},
    "learned_remaining_shift_weight": {"lo": -1.50, "hi": 1.50, "kind": "float"},
}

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
    for key in ("learned_score_mean", "learned_score_count", "learned_wait_count", "learned_clear_count"):
        result[key] = kpi.get(key, 0)
    return result


def clamp(key: str, value: float) -> float | int:
    spec = PARAM_SPECS[key]
    value = min(float(spec["hi"]), max(float(spec["lo"]), float(value)))
    return int(round(value)) if spec["kind"] == "int" else round(value, 6)


def vector(config: Mapping[str, Any]) -> np.ndarray:
    return np.asarray([float(config[key]) for key in PARAM_SPECS], dtype=float)


def make_config(base: Mapping[str, Any], values: np.ndarray, name: str) -> dict[str, Any]:
    config = dict(base)
    config["name"] = name
    for index, key in enumerate(PARAM_SPECS):
        config[key] = clamp(key, float(values[index]))
    config["adaptive_target_batch_size"] = max(
        int(config["adaptive_min_batch_size"]),
        int(config["adaptive_target_batch_size"]),
    )
    config["endgame_min_window_min"] = min(
        float(config["batch_window_min"]),
        float(config.get("endgame_min_window_min", 0.15)),
    )
    return config


def signature(config: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(
        int(config[key]) if PARAM_SPECS[key]["kind"] == "int" else round(float(config[key]), 5)
        for key in PARAM_SPECS
    )


def summarize(runs: list[dict[str, Any]]) -> dict[str, Any]:
    result = {
        f"{key}_mean": round(statistics.mean(float(item["kpi"][key]) for item in runs), 6)
        for key in METRICS
    }
    result["total_tons_sd"] = round(statistics.stdev(float(item["kpi"]["total_tons"]) for item in runs), 6)
    result["all_safe"] = all(safe(item["kpi"]) for item in runs)
    result["unsafe_run_count"] = sum(not safe(item["kpi"]) for item in runs)
    if result["all_safe"]:
        result["robust_score"] = round(
            result["total_tons_mean"]
            - 0.20 * result["total_tons_sd"]
            - 0.16 * result["decision_time_total_ms_mean"],
            6,
        )
    else:
        result["robust_score"] = -1_000_000_000.0 - result["unsafe_run_count"]
    return result


def candidate_worker(payload: tuple[dict[str, Any], tuple[int, ...]]) -> dict[str, Any]:
    config, seeds = payload
    runner = ExperimentRunner(TASK_ROOT)
    runs = []
    for seed in seeds:
        output = runner.run(
            "layer12_learned",
            truck_count=100,
            seed=seed,
            scenario=ScenarioConfig(),
            dispatch_config=config,
        )
        runs.append({"seed": seed, "kpi": compact(output["kpi"])})
    return {
        "candidate": config["name"],
        "config": config,
        "config_hash": canonical_hash(asdict(LearnedBatchConfig.from_mapping(config))),
        "summary": summarize(runs),
        "runs": runs,
    }


def evaluate(configs: list[dict[str, Any]], seeds: tuple[int, ...], workers: int) -> list[dict[str, Any]]:
    results = []
    with ProcessPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(candidate_worker, (config, seeds)): config["name"] for config in configs}
        for future in as_completed(futures):
            item = future.result()
            results.append(item)
            print(json.dumps({
                "candidate": item["candidate"],
                "tons": item["summary"]["total_tons_mean"],
                "tons_sd": item["summary"]["total_tons_sd"],
                "decision_ms": item["summary"]["decision_time_total_ms_mean"],
                "batch": item["summary"]["mean_batch_size_mean"],
                "safe": item["summary"]["all_safe"],
                "score": item["summary"]["robust_score"],
            }), flush=True)
    return sorted(results, key=lambda item: item["candidate"])


def initial_population(base: Mapping[str, Any], count: int, rng: random.Random) -> list[dict[str, Any]]:
    anchors = [
        # Approximate short thresholds but retain contextual terms for learning.
        [0.40, 1, 4, 0.10, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        [0.80, 1, 5, 0.25, 1.0, 0.4, 0.5, 0.5, 0.0, 0.0],
        [1.20, 2, 5, 0.60, 1.0, 0.2, 0.7, 0.8, 0.2, 0.1],
        [2.10, 2, 6, 0.60, 1.0, 0.0, 0.35, 0.6, 0.0, 0.0],
    ]
    configs = [make_config(base, np.asarray(item, dtype=float), f"learn_anchor_{idx}") for idx, item in enumerate(anchors)]
    while len(configs) < count:
        values = [rng.uniform(float(spec["lo"]), float(spec["hi"])) for spec in PARAM_SPECS.values()]
        configs.append(make_config(base, np.asarray(values), f"learn_g0_{len(configs):02d}"))
    return configs


def next_population(
    base: Mapping[str, Any],
    observations: list[dict[str, Any]],
    generation: int,
    count: int,
    rng: random.Random,
) -> list[dict[str, Any]]:
    ranked = sorted(observations, key=lambda item: item["summary"]["robust_score"], reverse=True)
    elite = np.vstack([vector(item["config"]) for item in ranked[: min(8, len(ranked))]])
    mean, std = elite.mean(axis=0), elite.std(axis=0)
    used = {signature(item["config"]) for item in observations}
    configs = []
    attempts = 0
    while len(configs) < count and attempts < 5000:
        attempts += 1
        values = []
        for index, (key, spec) in enumerate(PARAM_SPECS.items()):
            span = float(spec["hi"]) - float(spec["lo"])
            sigma = max(float(std[index]), span * (0.13 if generation == 1 else 0.08))
            value = rng.gauss(float(mean[index]), sigma)
            values.append(float(clamp(key, value)))
        config = make_config(base, np.asarray(values), f"learn_g{generation}_{len(configs):02d}")
        if signature(config) in used:
            continue
        used.add(signature(config))
        configs.append(config)
    return configs


def paired(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> dict[str, Any]:
    other = {item["seed"]: item for item in second}
    fields = (
        "total_tons", "completed_trips", "truck_queue_min", "load_queue_min",
        "swap_queue_min", "dispatch_hold_min", "minimum_soc_pct",
        "decision_time_total_ms", "decision_time_p50_ms", "decision_time_p95_ms",
        "mean_batch_size", "mean_batch_window_min", "batch_count", "post_assignment_repairs",
    )
    return {
        key: mean_ci95(
            float(item["kpi"][key]) - float(other[item["seed"]]["kpi"][key])
            for item in first
        )
        for key in fields
    }


def final_worker(payload: tuple[int, list[tuple[str, str, dict[str, Any], bool]]]) -> list[dict[str, Any]]:
    seed, specs = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    offset = seed % len(specs)
    ordered = specs[offset:] + specs[:offset]
    results = []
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
        if not audit["passed"]:
            raise RuntimeError(f"audit failed for {label} seed {seed}: {audit['violations'][:3]}")
        results.append({
            "policy": label,
            "seed": seed,
            "config_hash": canonical_hash(
                asdict(LearnedBatchConfig.from_mapping(config)) if learned else config
            ),
            "elapsed_sec": round(time.perf_counter() - started, 6),
            "kpi": compact(output["kpi"]),
            "audit": {key: value for key, value in audit.items() if key != "violations"},
        })
    return results


def final_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    result = {"run_count": len(items)}
    for key in METRICS:
        result[f"{key}_mean"] = round(statistics.mean(float(item["kpi"][key]) for item in items), 6)
    result["elapsed_sec_mean"] = round(statistics.mean(item["elapsed_sec"] for item in items), 6)
    result["all_safe"] = all(safe(item["kpi"]) for item in items)
    result["all_audits_passed"] = all(item["audit"]["passed"] for item in items)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config-output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--initial", type=int, default=20)
    parser.add_argument("--generation1", type=int, default=16)
    parser.add_argument("--generation2", type=int, default=12)
    args = parser.parse_args()
    if ortools_min_cost_flow is None:
        raise RuntimeError("OR-Tools min-cost-flow is required")
    if set(TRAIN_SEEDS) & set(SELECTION_SEEDS) or set(TRAIN_SEEDS) & set(TEST_SEEDS) or set(SELECTION_SEEDS) & set(TEST_SEEDS):
        raise RuntimeError("seed partitions overlap")

    base_path = TASK_ROOT / "configs" / "layer11_refined_loading_objective.json"
    analytic_path = TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json"
    base = load_json(base_path)
    analytic = load_json(analytic_path)
    learned_base = {
        **analytic,
        "name": "learned_base",
        "learned_bias": 0.6,
        "learned_hold_weight": 1.0,
        "learned_gap_weight": 0.0,
        "learned_pressure_weight": 0.2,
        "learned_underfill_weight": 0.3,
        "learned_soc_margin_weight": 0.0,
        "learned_remaining_shift_weight": 0.0,
    }
    rng = random.Random(20260730)
    started = time.perf_counter()
    observations = evaluate(initial_population(learned_base, args.initial, rng), TRAIN_SEEDS, args.workers)
    for generation, count in ((1, args.generation1), (2, args.generation2)):
        observations.extend(evaluate(next_population(learned_base, observations, generation, count, rng), TRAIN_SEEDS, args.workers))

    ranked = sorted(observations, key=lambda item: item["summary"]["robust_score"], reverse=True)
    selection = evaluate([dict(item["config"]) for item in ranked[:8]], SELECTION_SEEDS, args.workers)
    safe_selection = [item for item in selection if item["summary"]["all_safe"]]
    best_tons = max(item["summary"]["total_tons_mean"] for item in safe_selection)
    near_best = [
        item for item in safe_selection
        if item["summary"]["total_tons_mean"] >= best_tons - 0.0025 * best_tons
    ]
    selected = min(
        near_best,
        key=lambda item: (
            item["summary"]["decision_time_total_ms_mean"],
            -item["summary"]["total_tons_mean"],
        ),
    )
    config = dict(selected["config"])
    config.pop("_config_hash", None)
    config.pop("_config_hash_scope", None)
    config["name"] = "layer12_learned_cem"
    config["selection_reason"] = (
        "CEM-trained contextual wait/clear policy; among safe selection candidates "
        "within 0.25% of the best tonnage, choose minimum cumulative decision time."
    )
    learned_config_hash = canonical_hash(asdict(LearnedBatchConfig.from_mapping(config)))
    config["_config_hash"] = learned_config_hash
    config["_config_hash_scope"] = "normalized LearnedBatchConfig"
    fixed = {**base, "name": "learned_test_fixed_0p050", "batch_window_min": 0.05}
    zero = {**base, "name": "learned_test_zero_wait", "batch_window_min": 0.0}
    specs = [
        ("fixed_0p050", "layer11_refined", fixed, False),
        ("zero_wait", "layer11_refined", zero, False),
        ("adaptive_analytic", "layer12_adaptive", analytic, False),
        ("adaptive_learned", "layer12_learned", config, True),
    ]
    final_runs = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(final_worker, (seed, specs)): seed for seed in TEST_SEEDS}
        for future in as_completed(futures):
            items = future.result()
            final_runs.extend(items)
            print(json.dumps({
                "test_seed": futures[future],
                "tons": {item["policy"]: item["kpi"]["total_tons"] for item in items},
            }), flush=True)
    final_runs.sort(key=lambda item: (item["seed"], item["policy"]))
    grouped = {label: [item for item in final_runs if item["policy"] == label] for label, *_ in specs}
    summaries = {label: final_summary(items) for label, items in grouped.items()}
    comparisons = {
        "learned_minus_analytic": paired(grouped["adaptive_learned"], grouped["adaptive_analytic"]),
        "learned_minus_fixed_0p050": paired(grouped["adaptive_learned"], grouped["fixed_0p050"]),
        "learned_minus_zero_wait": paired(grouped["adaptive_learned"], grouped["zero_wait"]),
    }
    args.config_output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.config_output, config)
    result = {
        "_schema_version": "layer12-learned-clearing.v1",
        "description": "Safety-shielded contextual clearing policy trained by cross-entropy policy search.",
        "protocol": {
            "truck_count": 100,
            "training_seeds": list(TRAIN_SEEDS),
            "selection_seeds": list(SELECTION_SEEDS),
            "test_seeds": list(TEST_SEEDS),
            "feature_names": [
                "marginal_hold", "arrival_gap", "resource_pressure", "underfill",
                "soc_margin", "remaining_shift",
            ],
            "selection_rule": "safe; within 0.25% of best selection tonnage; minimum cumulative decision time",
        },
        "parameter_specs": PARAM_SPECS,
        "selected_config": config,
        "selected_config_hash": learned_config_hash,
        "training_observations": ranked,
        "selection_results": selection,
        "final_summaries": summaries,
        "final_paired_comparisons": comparisons,
        "final_runs": final_runs,
        "all_final_runs_safe": all(safe(item["kpi"]) for item in final_runs),
        "all_final_audits_passed": all(item["audit"]["passed"] for item in final_runs),
        "solver_backend": "ortools_min_cost_flow",
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    print(json.dumps({
        "selected_config": config,
        "summaries": summaries,
        "comparisons": comparisons,
        "output": str(args.output),
        "config_output": str(args.config_output),
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()

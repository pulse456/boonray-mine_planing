"""ML-assisted offline calibration of the final Layer12 policy.

The calibration uses a ridge surrogate inside a cross-entropy search.  Search,
selection, and final paired-test seeds are disjoint.  Hard feasibility is never
learned: every candidate is still filtered by the simulator's SOC, return, and
resource checks, and final runs are replayed by the independent audit.
"""

from __future__ import annotations

import argparse
import hashlib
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
from typing import Any, Iterable, Mapping

import numpy as np


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.centralized_dispatcher import (  # noqa: E402
    OpportunityCostBatchConfig,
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


TRAIN_SEEDS = tuple(range(20261201, 20261205))
SELECTION_SEEDS = tuple(range(20261221, 20261226))
TEST_SEEDS = tuple(range(20270101, 20270121))

PARAM_SPECS: dict[str, dict[str, Any]] = {
    "batch_window_min": {"lo": 0.20, "hi": 2.10, "kind": "float"},
    "adaptive_min_batch_size": {"lo": 1, "hi": 4, "kind": "int"},
    "adaptive_target_batch_size": {"lo": 3, "hi": 9, "kind": "int"},
    "coordination_value_truck_min": {"lo": 0.05, "hi": 1.50, "kind": "float"},
    "congestion_value_weight": {"lo": 0.0, "hi": 0.90, "kind": "float"},
    "urgent_soc_margin_pct": {"lo": 1.0, "hi": 8.0, "kind": "float"},
    "urgent_max_wait_min": {"lo": 0.05, "hi": 0.40, "kind": "float"},
    "endgame_horizon_min": {"lo": 30.0, "hi": 180.0, "kind": "float"},
    "endgame_min_window_min": {"lo": 0.02, "hi": 0.30, "kind": "float"},
    "load_wait_weight": {"lo": 0.80, "hi": 1.30, "kind": "float"},
    "shovel_balance_weight": {"lo": 0.0, "hi": 0.14, "kind": "float"},
    "duplicate_penalty_weight": {"lo": 0.0, "hi": 0.60, "kind": "float"},
    "swap_wait_weight": {"lo": 1.35, "hi": 2.25, "kind": "float"},
    "station_balance_weight": {"lo": 1.10, "hi": 2.15, "kind": "float"},
    "payload_reward_weight": {"lo": 0.0, "hi": 0.09, "kind": "float"},
    "top_k_transport": {"lo": 10, "hi": 16, "kind": "int"},
    "top_k_swap": {"lo": 6, "hi": 12, "kind": "int"},
}

SEARCH_METRICS = (
    "total_tons",
    "completed_trips",
    "truck_queue_min",
    "load_queue_min",
    "swap_queue_min",
    "dispatch_hold_min",
    "minimum_soc_pct",
    "decision_time_total_ms",
    "decision_time_p50_ms",
    "decision_time_p95_ms",
    "mean_batch_size",
    "mean_batch_window_min",
    "batch_count",
    "post_assignment_repairs",
    "hard_constraint_violations",
    "low_soc_events",
    "unreturned_trucks",
    "timeline_overlap_min",
    "time_accounting_error_min",
)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe(kpi: Mapping[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def compact_kpi(kpi: Mapping[str, Any]) -> dict[str, Any]:
    return {key: kpi[key] for key in SEARCH_METRICS}


def clamp(key: str, value: float) -> float | int:
    spec = PARAM_SPECS[key]
    bounded = min(float(spec["hi"]), max(float(spec["lo"]), float(value)))
    if spec["kind"] == "int":
        return int(round(bounded))
    return round(bounded, 5)


def config_vector(config: Mapping[str, Any]) -> np.ndarray:
    return np.array([float(config[key]) for key in PARAM_SPECS], dtype=float)


def vector_config(base: Mapping[str, Any], vector: np.ndarray, name: str) -> dict[str, Any]:
    result = dict(base)
    result["name"] = name
    for index, key in enumerate(PARAM_SPECS):
        result[key] = clamp(key, float(vector[index]))
    result["adaptive_target_batch_size"] = max(
        int(result["adaptive_min_batch_size"]),
        int(result["adaptive_target_batch_size"]),
    )
    result["endgame_min_window_min"] = min(
        float(result["batch_window_min"]),
        float(result["endgame_min_window_min"]),
    )
    return result


def normalized_matrix(vectors: np.ndarray) -> np.ndarray:
    cols = []
    for index, key in enumerate(PARAM_SPECS):
        spec = PARAM_SPECS[key]
        lo, hi = float(spec["lo"]), float(spec["hi"])
        cols.append((vectors[:, index] - lo) / max(1e-12, hi - lo))
    x = np.column_stack(cols)
    return np.column_stack([np.ones(len(x)), x, x * x])


def fit_ridge(vectors: list[np.ndarray], rewards: list[float], alpha: float = 0.35) -> np.ndarray:
    x = normalized_matrix(np.vstack(vectors))
    y = np.asarray(rewards, dtype=float)
    reg = alpha * np.eye(x.shape[1])
    reg[0, 0] = 0.0
    return np.linalg.solve(x.T @ x + reg, x.T @ y)


def config_signature(config: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(
        round(float(config[key]), 4) if PARAM_SPECS[key]["kind"] == "float" else int(config[key])
        for key in PARAM_SPECS
    )


def score_summary(summary: Mapping[str, Any]) -> float:
    if not summary["all_safe"]:
        return -1_000_000_000.0 - float(summary["unsafe_run_count"])
    # Tonnage remains dominant.  The 0.18 coefficient makes a 100 ms change in
    # cumulative decision time worth 18 t, enough to break near-production ties
    # without selecting a materially lower-throughput candidate.
    return (
        float(summary["total_tons_mean"])
        - 0.18 * float(summary["decision_time_total_ms_mean"])
        - 0.01 * float(summary["dispatch_hold_min_mean"])
    )


def summarize_candidate(runs: list[dict[str, Any]]) -> dict[str, Any]:
    summary = {
        f"{key}_mean": round(statistics.mean(float(run["kpi"][key]) for run in runs), 6)
        for key in SEARCH_METRICS
    }
    summary["unsafe_run_count"] = sum(not safe(run["kpi"]) for run in runs)
    summary["all_safe"] = summary["unsafe_run_count"] == 0
    summary["score"] = round(score_summary(summary), 6)
    return summary


def evaluate_candidate_worker(payload: tuple[dict[str, Any], tuple[int, ...]]) -> dict[str, Any]:
    config, seeds = payload
    runner = ExperimentRunner(TASK_ROOT)
    runs = []
    for seed in seeds:
        result = runner.run(
            "layer12_adaptive",
            truck_count=100,
            seed=int(seed),
            scenario=ScenarioConfig(),
            dispatch_config=config,
        )
        runs.append({"seed": int(seed), "kpi": compact_kpi(result["kpi"])})
    return {
        "candidate": config["name"],
        "config": config,
        "config_hash": canonical_hash(asdict(OpportunityCostBatchConfig.from_mapping(config))),
        "summary": summarize_candidate(runs),
        "runs": runs,
    }


def evaluate_candidates(
    configs: list[dict[str, Any]],
    seeds: tuple[int, ...],
    workers: int,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=max(1, workers)) as executor:
        future_map = {
            executor.submit(evaluate_candidate_worker, (config, seeds)): config["name"]
            for config in configs
        }
        for future in as_completed(future_map):
            item = future.result()
            results.append(item)
            print(json.dumps({
                "candidate": item["candidate"],
                "tons": item["summary"]["total_tons_mean"],
                "decision_ms": item["summary"]["decision_time_total_ms_mean"],
                "hold": item["summary"]["dispatch_hold_min_mean"],
                "safe": item["summary"]["all_safe"],
                "score": item["summary"]["score"],
            }), flush=True)
    return sorted(results, key=lambda item: item["candidate"])


def initial_candidates(base: Mapping[str, Any], count: int, rng: random.Random) -> list[dict[str, Any]]:
    configs = [vector_config(base, config_vector(base), "ml_current")]
    anchors = [
        {"batch_window_min": 0.60, "adaptive_min_batch_size": 1, "adaptive_target_batch_size": 4,
         "coordination_value_truck_min": 0.20, "congestion_value_weight": 0.25},
        {"batch_window_min": 1.00, "adaptive_min_batch_size": 2, "adaptive_target_batch_size": 4,
         "coordination_value_truck_min": 0.30, "congestion_value_weight": 0.50},
        {"batch_window_min": 1.50, "adaptive_min_batch_size": 2, "adaptive_target_batch_size": 5,
         "coordination_value_truck_min": 0.45, "congestion_value_weight": 0.65},
    ]
    for idx, overrides in enumerate(anchors):
        cfg = dict(base)
        cfg.update(overrides)
        configs.append(vector_config(base, config_vector(cfg), f"ml_anchor_{idx}"))
    current = config_vector(base)
    while len(configs) < count:
        values = []
        for index, key in enumerate(PARAM_SPECS):
            spec = PARAM_SPECS[key]
            span = float(spec["hi"]) - float(spec["lo"])
            if rng.random() < 0.22:
                value = rng.uniform(float(spec["lo"]), float(spec["hi"]))
            else:
                value = rng.gauss(float(current[index]), 0.22 * span)
            values.append(float(clamp(key, value)))
        configs.append(vector_config(base, np.asarray(values), f"ml_g0_{len(configs):02d}"))
    unique: dict[tuple[Any, ...], dict[str, Any]] = {}
    for config in configs:
        unique.setdefault(config_signature(config), config)
    return list(unique.values())


def surrogate_candidates(
    base: Mapping[str, Any],
    observations: list[dict[str, Any]],
    generation: int,
    count: int,
    rng: random.Random,
) -> list[dict[str, Any]]:
    vectors = [config_vector(item["config"]) for item in observations]
    rewards = [float(item["summary"]["score"]) for item in observations]
    model = fit_ridge(vectors, rewards)
    ranked = sorted(observations, key=lambda item: item["summary"]["score"], reverse=True)
    elites = np.vstack([config_vector(item["config"]) for item in ranked[: min(7, len(ranked))]])
    mean = elites.mean(axis=0)
    std = elites.std(axis=0)
    pool = []
    for _ in range(2500):
        vector = []
        for index, key in enumerate(PARAM_SPECS):
            spec = PARAM_SPECS[key]
            span = float(spec["hi"]) - float(spec["lo"])
            sigma = max(float(std[index]), span * (0.10 if generation == 1 else 0.06))
            if rng.random() < 0.12:
                value = rng.uniform(float(spec["lo"]), float(spec["hi"]))
            else:
                value = rng.gauss(float(mean[index]), sigma)
            vector.append(float(clamp(key, value)))
        pool.append(np.asarray(vector))
    matrix = np.vstack(pool)
    predictions = normalized_matrix(matrix) @ model
    used = {config_signature(item["config"]) for item in observations}
    selected = []
    for index in np.argsort(-predictions):
        config = vector_config(base, matrix[int(index)], f"ml_g{generation}_{len(selected):02d}")
        signature = config_signature(config)
        if signature in used:
            continue
        used.add(signature)
        config["surrogate_predicted_score"] = round(float(predictions[int(index)]), 6)
        selected.append(config)
        if len(selected) >= count:
            break
    return selected


def paired_metrics(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> dict[str, Any]:
    second_by_seed = {item["seed"]: item for item in second}
    metrics = (
        "total_tons", "completed_trips", "truck_queue_min", "load_queue_min",
        "swap_queue_min", "dispatch_hold_min", "minimum_soc_pct",
        "decision_time_total_ms", "decision_time_p50_ms", "decision_time_p95_ms",
        "mean_batch_size", "mean_batch_window_min", "batch_count",
        "post_assignment_repairs",
    )
    return {
        key: mean_ci95(
            float(item["kpi"][key]) - float(second_by_seed[item["seed"]]["kpi"][key])
            for item in first
        )
        for key in metrics
    }


def final_seed_worker(payload: tuple[int, list[tuple[str, str, dict[str, Any], bool]]]) -> list[dict[str, Any]]:
    seed, policies = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    results = []
    # Rotate order deterministically to avoid assigning the warm-cache position
    # to one policy on every seed.
    offset = seed % len(policies)
    ordered = policies[offset:] + policies[:offset]
    for label, policy, config, adaptive in ordered:
        started = time.perf_counter()
        result = runner.run(
            policy,
            truck_count=100,
            seed=seed,
            scenario=scenario,
            dispatch_config=config,
            include_audit_log=True,
        )
        audit = audit_serialized_log(
            result["audit_log"],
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
                asdict(OpportunityCostBatchConfig.from_mapping(config))
                if adaptive else config
            ),
            "elapsed_sec": round(time.perf_counter() - started, 6),
            "kpi": compact_kpi(result["kpi"]),
            "audit": {key: value for key, value in audit.items() if key != "violations"},
        })
    return results


def summarize_final(runs: list[dict[str, Any]]) -> dict[str, Any]:
    summary = {"run_count": len(runs)}
    for key in SEARCH_METRICS:
        summary[f"{key}_mean"] = round(statistics.mean(float(item["kpi"][key]) for item in runs), 6)
    summary["elapsed_sec_mean"] = round(statistics.mean(float(item["elapsed_sec"]) for item in runs), 6)
    summary["all_safe"] = all(safe(item["kpi"]) for item in runs)
    summary["all_independent_audits_passed"] = all(item["audit"]["passed"] for item in runs)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config-output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--initial-candidates", type=int, default=18)
    parser.add_argument("--generation1-candidates", type=int, default=12)
    parser.add_argument("--generation2-candidates", type=int, default=8)
    args = parser.parse_args()
    if ortools_min_cost_flow is None:
        raise RuntimeError("OR-Tools min-cost-flow is required")
    if set(TRAIN_SEEDS) & set(SELECTION_SEEDS) or set(TRAIN_SEEDS) & set(TEST_SEEDS) or set(SELECTION_SEEDS) & set(TEST_SEEDS):
        raise RuntimeError("seed partitions overlap")

    base_path = TASK_ROOT / "configs" / "layer11_refined_loading_objective.json"
    current_path = TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json"
    base = load_json(base_path)
    current = load_json(current_path)
    rng = random.Random(20260729)
    started = time.perf_counter()

    observations = evaluate_candidates(
        initial_candidates(current, args.initial_candidates, rng),
        TRAIN_SEEDS,
        args.workers,
    )
    generation_sizes = [args.generation1_candidates, args.generation2_candidates]
    for generation, count in enumerate(generation_sizes, start=1):
        candidates = surrogate_candidates(current, observations, generation, count, rng)
        observations.extend(evaluate_candidates(candidates, TRAIN_SEEDS, args.workers))

    ranked = sorted(observations, key=lambda item: item["summary"]["score"], reverse=True)
    shortlist_configs = [dict(item["config"]) for item in ranked[:6]]
    if not any(config_signature(config) == config_signature(current) for config in shortlist_configs):
        shortlist_configs.append(vector_config(current, config_vector(current), "ml_current_selection"))
    selection = evaluate_candidates(shortlist_configs, SELECTION_SEEDS, args.workers)
    current_selection = next(
        item for item in selection
        if config_signature(item["config"]) == config_signature(current)
    )
    admissible = [
        item for item in selection
        if item["summary"]["all_safe"]
        and item["summary"]["decision_time_total_ms_mean"]
        <= 1.05 * current_selection["summary"]["decision_time_total_ms_mean"]
    ]
    if not admissible:
        admissible = [item for item in selection if item["summary"]["all_safe"]]
    selected = max(
        admissible,
        key=lambda item: (
            item["summary"]["total_tons_mean"],
            -item["summary"]["decision_time_total_ms_mean"],
            -item["summary"]["dispatch_hold_min_mean"],
        ),
    )
    selected_config = dict(selected["config"])
    selected_config.pop("surrogate_predicted_score", None)
    selected_config["name"] = "layer12_ml_calibrated"
    selected_config["selection_reason"] = (
        "Surrogate-assisted CEM on disjoint training seeds, followed by safe "
        "selection-seed maximization of tonnage subject to <=5% cumulative-decision-time regression."
    )

    fixed = {**base, "name": "ml_test_fixed_0p050", "batch_window_min": 0.05}
    zero = {**base, "name": "ml_test_zero_wait", "batch_window_min": 0.0}
    policy_specs = [
        ("fixed_0p050", "layer11_refined", fixed, False),
        ("zero_wait", "layer11_refined", zero, False),
        ("adaptive_current", "layer12_adaptive", current, True),
        ("adaptive_ml", "layer12_adaptive", selected_config, True),
    ]
    final_runs: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=max(1, args.workers)) as executor:
        future_map = {
            executor.submit(final_seed_worker, (seed, policy_specs)): seed
            for seed in TEST_SEEDS
        }
        for future in as_completed(future_map):
            items = future.result()
            final_runs.extend(items)
            print(json.dumps({
                "test_seed": future_map[future],
                "tons": {item["policy"]: item["kpi"]["total_tons"] for item in items},
            }), flush=True)
    final_runs.sort(key=lambda item: (item["seed"], item["policy"]))
    grouped = {
        label: [item for item in final_runs if item["policy"] == label]
        for label, *_rest in policy_specs
    }
    comparisons = {
        "ml_minus_current": paired_metrics(grouped["adaptive_ml"], grouped["adaptive_current"]),
        "ml_minus_fixed_0p050": paired_metrics(grouped["adaptive_ml"], grouped["fixed_0p050"]),
        "ml_minus_zero_wait": paired_metrics(grouped["adaptive_ml"], grouped["zero_wait"]),
        "current_minus_fixed_0p050": paired_metrics(grouped["adaptive_current"], grouped["fixed_0p050"]),
    }
    summaries = {label: summarize_final(items) for label, items in grouped.items()}
    gain = comparisons["ml_minus_current"]["total_tons"]
    fixed_gap = comparisons["ml_minus_fixed_0p050"]["total_tons"]
    compute_gap = comparisons["ml_minus_fixed_0p050"]["decision_time_total_ms"]
    current_mean = summaries["adaptive_current"]["total_tons_mean"]
    fixed_mean = summaries["fixed_0p050"]["total_tons_mean"]
    clear_gain = (
        gain["ci95_low"] > 0.0
        and gain["mean"] >= 0.0025 * current_mean
        and summaries["adaptive_ml"]["decision_time_total_ms_mean"]
        <= 1.05 * summaries["adaptive_current"]["decision_time_total_ms_mean"]
    )
    near_fixed_and_faster = (
        abs(fixed_gap["mean"]) <= 0.0025 * fixed_mean
        and compute_gap["mean"] <= -0.05 * summaries["fixed_0p050"]["decision_time_total_ms_mean"]
        and compute_gap["ci95_high"] < 0.0
    )
    decision = {
        "clear_improvement": bool(clear_gain or near_fixed_and_faster),
        "rule_1_significant_tonnage_gain_vs_current": bool(clear_gain),
        "rule_2_near_fixed_with_compute_superiority": bool(near_fixed_and_faster),
        "action": "stop_after_ml_calibration" if (clear_gain or near_fixed_and_faster) else "continue_to_learned_clearing",
    }

    args.config_output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.config_output, selected_config)
    output = {
        "_schema_version": "layer12-ml-calibration.v1",
        "description": "ML-assisted offline calibration with disjoint training, selection, and final paired-test seeds.",
        "protocol": {
            "truck_count": 100,
            "training_seeds": list(TRAIN_SEEDS),
            "selection_seeds": list(SELECTION_SEEDS),
            "test_seeds": list(TEST_SEEDS),
            "workers": args.workers,
            "search_metric": "tonnage-dominant reward with modest cumulative decision-time and hold penalties",
            "selection_constraint": "all selection runs safe and cumulative decision time <= 105% of current adaptive",
            "improvement_gate": decision,
        },
        "parameter_specs": PARAM_SPECS,
        "input_sha256": {
            base_path.name: file_sha256(base_path),
            current_path.name: file_sha256(current_path),
        },
        "selected_config": selected_config,
        "selected_config_hash": canonical_hash(asdict(OpportunityCostBatchConfig.from_mapping(selected_config))),
        "training_observations": ranked,
        "selection_results": selection,
        "final_summaries": summaries,
        "final_paired_comparisons": comparisons,
        "decision": decision,
        "final_runs": final_runs,
        "all_final_runs_safe": all(safe(item["kpi"]) for item in final_runs),
        "all_final_independent_audits_passed": all(item["audit"]["passed"] for item in final_runs),
        "solver_backend": "ortools_min_cost_flow",
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, output)
    print(json.dumps({
        "selected": selected_config,
        "summaries": summaries,
        "comparisons": comparisons,
        "decision": decision,
        "output": str(args.output),
        "config_output": str(args.config_output),
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()

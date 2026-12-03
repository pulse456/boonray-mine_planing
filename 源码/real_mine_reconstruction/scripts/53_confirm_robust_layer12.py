"""Confirm the trained DR-SS-AMBC policy (layer12_robust) on fresh seeds.

Protocol (mirrors scripts 44/47): a behavioral-activity gate screens the
deployed configuration, then a 20-seed paired confirmation on nominal
operation compares the robust policy against fixed 0.050-min MCF, zero-wait
MCF, and the analytical SS-AMBC, with an independent serialized-log audit for
every run.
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
from typing import Any

import numpy as np


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.centralized_dispatcher import (  # noqa: E402
    RobustLearnedBatchConfig,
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
from src.stream_json import load_json  # noqa: E402


def _load_stress_module():
    import importlib.util

    path = TASK_ROOT / "scripts" / "42_run_random_event_stress_test.py"
    spec = importlib.util.spec_from_file_location("stress42", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_stress = _load_stress_module()


GATE_SEEDS = tuple(range(20272821, 20272829))
GATE_PROFILES = ("nominal", "compound_severe")
TEST_SEEDS = tuple(range(20272901, 20272921))

METRICS = (
    "total_tons", "completed_trips", "truck_queue_min", "load_queue_min",
    "swap_queue_min", "dispatch_hold_min", "minimum_soc_pct",
    "decision_time_total_ms", "decision_time_p50_ms", "decision_time_p95_ms",
    "mean_batch_size", "mean_batch_window_min", "batch_count",
    "post_assignment_repairs", "hard_constraint_violations", "low_soc_events",
    "unreturned_trucks", "timeline_overlap_min", "time_accounting_error_min",
)


def safe(kpi: dict[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def compact(kpi: dict[str, Any]) -> dict[str, Any]:
    result = {key: kpi[key] for key in METRICS}
    for key in (
        "robust_wait_count", "robust_clear_count", "robust_score_mean",
        "robust_eta_pred_mean_min",
    ):
        result[key] = kpi.get(key, 0)
    return result


def gate_worker(payload: tuple[str, int, dict[str, Any]]) -> dict[str, Any]:
    profile, seed, config = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    if profile != "nominal":
        scenario = _stress.generate_risk_scenario(
            profile, replicate=1, seed=seed, truck_count=100
        )
    output = runner.run(
        "layer12_robust",
        truck_count=100,
        seed=seed,
        scenario=scenario,
        dispatch_config=config,
    )
    kpi = output["kpi"]
    waits = int(kpi.get("robust_wait_count", 0))
    clears = int(kpi.get("robust_clear_count", 0))
    return {
        "profile": profile,
        "seed": seed,
        "total_tons": float(kpi["total_tons"]),
        "decision_time_total_ms": float(kpi["decision_time_total_ms"]),
        "robust_wait_count": waits,
        "robust_clear_count": clears,
        "robust_score_count": waits + clears,
        "robust_eta_pred_mean_min": float(kpi.get("robust_eta_pred_mean_min", 0.0)),
        "shape_log_mult_mean": list(kpi.get("robust_shape_log_mult_mean", [0.0, 0.0, 0.0])),
        "shape_surcharge_mean": list(kpi.get("robust_shape_surcharge_mean", [0.0, 0.0])),
        "safe": safe(kpi),
    }


def final_worker(
    payload: tuple[int, list[tuple[str, str, dict[str, Any], bool]]],
) -> list[dict[str, Any]]:
    seed, specs = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    offset = seed % len(specs)
    ordered = specs[offset:] + specs[:offset]
    results = []
    for label, policy, config, robust in ordered:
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
        results.append(
            {
                "policy": label,
                "seed": seed,
                "config_hash": canonical_hash(
                    asdict(RobustLearnedBatchConfig.from_mapping(config))
                    if robust
                    else config
                ),
                "elapsed_sec": round(time.perf_counter() - started, 6),
                "kpi": compact(output["kpi"]),
                "audit": {key: value for key, value in audit.items() if key != "violations"},
            }
        )
    return results


def paired(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> dict[str, Any]:
    other = {item["seed"]: item for item in second}
    fields = (
        "total_tons", "completed_trips", "truck_queue_min", "dispatch_hold_min",
        "minimum_soc_pct", "decision_time_total_ms", "decision_time_p50_ms",
        "decision_time_p95_ms", "mean_batch_size", "batch_count",
    )
    return {
        key: mean_ci95(
            float(item["kpi"][key]) - float(other[item["seed"]]["kpi"][key])
            for item in first
        )
        for key in fields
    }


def final_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    result = {"run_count": len(items)}
    for key in METRICS:
        result[f"{key}_mean"] = round(
            statistics.mean(float(item["kpi"][key]) for item in items), 6
        )
    result["elapsed_sec_mean"] = round(statistics.mean(item["elapsed_sec"] for item in items), 6)
    result["all_safe"] = all(safe(item["kpi"]) for item in items)
    result["all_audits_passed"] = all(item["audit"]["passed"] for item in items)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/layer12_robust_trained.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    args = parser.parse_args()
    if ortools_min_cost_flow is None:
        raise RuntimeError("OR-Tools min-cost-flow is required")

    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = TASK_ROOT / config_path
    robust_config = load_json(config_path)
    layer11 = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    analytical = load_json(TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json")
    fixed = {**layer11, "name": "robust_confirm_fixed_0p050", "batch_window_min": 0.05}
    zero = {**layer11, "name": "robust_confirm_zero_wait", "batch_window_min": 0.0}

    started = time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        gate_jobs = [
            (profile, seed, robust_config)
            for profile in GATE_PROFILES
            for seed in GATE_SEEDS[: 5 if profile == "nominal" else 3]
        ]
        gate_futures = [executor.submit(gate_worker, job) for job in gate_jobs]
        gate_runs = [future.result() for future in as_completed(gate_futures)]
    gate_runs.sort(key=lambda item: (item["profile"], item["seed"]))
    total_waits = sum(item["robust_wait_count"] for item in gate_runs)
    total_clears = sum(item["robust_clear_count"] for item in gate_runs)

    def _profile_shape(profile: str, key: str) -> list[float]:
        rows = [item[key] for item in gate_runs if item["profile"] == profile]
        if not rows:
            return [0.0] * 3
        length = len(rows[0])
        return [sum(row[i] for row in rows) / len(rows) for i in range(length)]

    nominal_mult = _profile_shape("nominal", "shape_log_mult_mean")
    severe_mult = _profile_shape("compound_severe", "shape_log_mult_mean")
    nominal_surcharge = _profile_shape("nominal", "shape_surcharge_mean")
    severe_surcharge = _profile_shape("compound_severe", "shape_surcharge_mean")
    shaping_context_dev = (
        sum(abs(a - b) for a, b in zip(nominal_mult, severe_mult)) / 3.0
        + sum(abs(a - b) for a, b in zip(nominal_surcharge, severe_surcharge)) / 2.0
    )
    shaping_identity_dev = (
        sum(abs(v) for v in nominal_mult) / 3.0
        + sum(max(0.0, v) for v in nominal_surcharge) / 2.0
    )
    score_activity = total_waits + total_clears >= 5
    contextual_activity = shaping_context_dev >= 0.03
    identity_activity = shaping_identity_dev >= 0.05
    gate = {
        "runs": gate_runs,
        "all_safe": all(item["safe"] for item in gate_runs),
        "score_event_total": total_waits + total_clears,
        "score_activity": score_activity,
        "shaping_context_deviation": round(shaping_context_dev, 6),
        "shaping_identity_deviation": round(shaping_identity_dev, 6),
        "contextual_activity": contextual_activity,
        "identity_activity": identity_activity,
        "nominal_shape_mean": [round(v, 6) for v in nominal_mult],
        "severe_shape_mean": [round(v, 6) for v in severe_mult],
        "eta_pred_mean_min": round(
            statistics.mean(item["robust_eta_pred_mean_min"] for item in gate_runs), 6
        ),
        "passed": (
            all(item["safe"] for item in gate_runs)
            and (score_activity or contextual_activity or identity_activity)
        ),
    }
    print(
        json.dumps(
            {
                "stage": "gate",
                "passed": gate["passed"],
                "score_events": gate["score_event_total"],
                "shaping_dev": gate["shaping_context_deviation"],
                "identity_dev": gate["shaping_identity_deviation"],
            }
        ),
        flush=True,
    )
    if not gate["passed"]:
        raise RuntimeError(f"behavioral gate failed: {gate}")

    specs = [
        ("fixed_0p050", "layer11_refined", fixed, False),
        ("zero_wait", "layer11_refined", zero, False),
        ("adaptive_analytic", "layer12_adaptive", analytical, False),
        ("robust_trained", "layer12_robust", robust_config, True),
    ]
    final_runs: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(final_worker, (seed, specs)): seed for seed in TEST_SEEDS
        }
        for future in as_completed(futures):
            items = future.result()
            final_runs.extend(items)
            print(
                json.dumps(
                    {
                        "test_seed": futures[future],
                        "tons": {item["policy"]: item["kpi"]["total_tons"] for item in items},
                    }
                ),
                flush=True,
            )
    final_runs.sort(key=lambda item: (item["seed"], item["policy"]))
    grouped = {
        label: [item for item in final_runs if item["policy"] == label]
        for label, *_ in specs
    }
    summaries = {label: final_summary(items) for label, items in grouped.items()}
    comparisons = {
        "robust_minus_fixed_0p050": paired(grouped["robust_trained"], grouped["fixed_0p050"]),
        "robust_minus_zero_wait": paired(grouped["robust_trained"], grouped["zero_wait"]),
        "robust_minus_analytic": paired(grouped["robust_trained"], grouped["adaptive_analytic"]),
        "fixed_0p050_minus_zero_wait": paired(grouped["fixed_0p050"], grouped["zero_wait"]),
    }

    result = {
        "_schema_version": "layer12-robust-confirmation.v1",
        "description": "Paired 20-seed confirmation of DR-SS-AMBC on nominal operation.",
        "protocol": {
            "truck_count": 100,
            "gate_seeds": list(GATE_SEEDS),
            "test_seeds": list(TEST_SEEDS),
            "config_path": str(config_path),
            "config_hash": canonical_hash(asdict(RobustLearnedBatchConfig.from_mapping(robust_config))),
            "policies": [label for label, *_ in specs],
        },
        "behavior_gate": gate,
        "final_summaries": summaries,
        "final_paired_comparisons": comparisons,
        "final_runs": final_runs,
        "all_final_runs_safe": all(safe(item["kpi"]) for item in final_runs),
        "all_final_audits_passed": all(item["audit"]["passed"] for item in final_runs),
        "elapsed_sec": round(time.perf_counter() - started, 3),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "summaries": {
                    label: {
                        "tons": value["total_tons_mean"],
                        "batches": value["batch_count_mean"],
                        "decision_ms": value["decision_time_total_ms_mean"],
                    }
                    for label, value in summaries.items()
                },
                "comparisons": {
                    key: value["total_tons"] for key, value in comparisons.items()
                },
                "elapsed_sec": result["elapsed_sec"],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()

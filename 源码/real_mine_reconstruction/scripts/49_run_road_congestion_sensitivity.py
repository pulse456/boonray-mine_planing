"""Paired road-congestion sensitivity for learned Layer12 versus fixed 0.050 min.

The first-stage congestion model adds a bounded travel-time penalty when an
actual trip starts while other committed trips occupy shared road segments.
It deliberately leaves route SOC loss unchanged.  The experiment is fixed at
100 trucks, five stations, and five packs per station.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Iterable, Mapping


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import (  # noqa: E402
    ExperimentRunner,
    ScenarioConfig,
    canonical_hash,
    mean_ci95,
    save_result,
)
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.stream_json import load_json  # noqa: E402


POLICIES = ("fixed_0p050", "learned_active")
METRICS = (
    "total_tons",
    "completed_trips",
    "truck_queue_min",
    "load_queue_min",
    "swap_queue_min",
    "dispatch_hold_min",
    "decision_time_total_ms",
    "decision_time_p95_ms",
    "batch_count",
    "mean_batch_size",
    "mean_batch_window_min",
    "minimum_soc_pct",
    "road_travel_count",
    "road_delayed_travel_count",
    "road_congestion_delay_min",
    "road_mean_delay_min_per_travel",
    "road_peak_overlap_equivalent",
    "hard_constraint_violations",
    "low_soc_events",
    "unreturned_trucks",
    "timeline_overlap_min",
    "time_accounting_error_min",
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
    return {metric: kpi[metric] for metric in METRICS}


def worker(
    payload: tuple[
        float,
        int,
        float,
        list[tuple[str, str, dict[str, Any]]],
    ],
) -> list[dict[str, Any]]:
    max_delay_pct, seed, congestion_scale, specs = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig(
        name=f"road_congestion_{max_delay_pct:.3f}",
        scenario_version="road-congestion-sensitivity-v1",
        battery_packs_per_station=5,
        road_congestion_enabled=max_delay_pct > 0.0,
        road_congestion_max_delay_pct=max_delay_pct,
        road_congestion_scale=congestion_scale,
    )
    ordered = specs[seed % len(specs):] + specs[:seed % len(specs)]
    rows = []
    for label, policy, config in ordered:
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
        kpi = output["kpi"]
        rows.append(
            {
                "max_delay_pct": max_delay_pct,
                "seed": seed,
                "policy": label,
                "scenario_hash": canonical_hash(scenario.as_payload()),
                "config_hash": canonical_hash(config),
                "elapsed_sec": round(time.perf_counter() - started, 6),
                "kpi": compact(kpi),
                "safe": safe(kpi),
                "audit_passed": bool(audit["passed"]),
                "audit_violation_count": int(audit["violation_count"]),
                "audit_violation_kinds": sorted(
                    {str(item["kind"]) for item in audit.get("violations", [])}
                ),
            }
        )
    return rows


def groups(
    runs: Iterable[dict[str, Any]],
) -> dict[tuple[float, str], list[dict[str, Any]]]:
    result: dict[tuple[float, str], list[dict[str, Any]]] = {}
    for row in runs:
        result.setdefault((float(row["max_delay_pct"]), row["policy"]), []).append(row)
    return result


def summaries(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for (level, policy), items in sorted(groups(runs).items()):
        row: dict[str, Any] = {
            "max_delay_pct": level,
            "policy": policy,
            "run_count": len(items),
            "all_safe": all(item["safe"] for item in items),
            "all_audits_passed": all(item["audit_passed"] for item in items),
            "elapsed_sec_mean": round(
                statistics.mean(item["elapsed_sec"] for item in items), 6
            ),
        }
        for metric in METRICS:
            row[metric] = mean_ci95(float(item["kpi"][metric]) for item in items)
        result.append(row)
    return result


def paired_by_level(
    runs: list[dict[str, Any]], levels: tuple[float, ...]
) -> list[dict[str, Any]]:
    grouped = groups(runs)
    result = []
    for level in levels:
        learned = {item["seed"]: item for item in grouped[(level, "learned_active")]}
        fixed = {item["seed"]: item for item in grouped[(level, "fixed_0p050")]}
        row: dict[str, Any] = {
            "max_delay_pct": level,
            "contrast": "learned_active_minus_fixed_0p050",
        }
        for metric in METRICS:
            row[metric] = mean_ci95(
                float(learned[seed]["kpi"][metric])
                - float(fixed[seed]["kpi"][metric])
                for seed in sorted(learned)
            )
        result.append(row)
    return result


def difference_in_differences(
    runs: list[dict[str, Any]], levels: tuple[float, ...]
) -> list[dict[str, Any]]:
    grouped = groups(runs)
    baseline_l = {item["seed"]: item for item in grouped[(0.0, "learned_active")]}
    baseline_f = {item["seed"]: item for item in grouped[(0.0, "fixed_0p050")]}
    result = []
    for level in levels:
        if level == 0.0:
            continue
        learned = {item["seed"]: item for item in grouped[(level, "learned_active")]}
        fixed = {item["seed"]: item for item in grouped[(level, "fixed_0p050")]}
        row: dict[str, Any] = {
            "max_delay_pct": level,
            "estimand": "(learned-fixed)_congested - (learned-fixed)_no_congestion",
        }
        for metric in (
            "total_tons",
            "completed_trips",
            "road_congestion_delay_min",
            "truck_queue_min",
            "decision_time_total_ms",
        ):
            row[metric] = mean_ci95(
                (
                    float(learned[seed]["kpi"][metric])
                    - float(fixed[seed]["kpi"][metric])
                )
                - (
                    float(baseline_l[seed]["kpi"][metric])
                    - float(baseline_f[seed]["kpi"][metric])
                )
                for seed in sorted(learned)
            )
        result.append(row)
    return result


def evaluate_gate(did: list[dict[str, Any]]) -> dict[str, Any]:
    positive_levels = [
        row for row in did if float(row["total_tons"]["mean"]) > 0.0
    ]
    conclusive_levels = [
        row for row in did if float(row["total_tons"]["ci95_low"]) > 0.0
    ]
    # For an exploratory follow-on, require either a positive paired CI or
    # positive mean gap changes at two consecutive nonzero intensities.
    consecutive = any(
        first in positive_levels and second in positive_levels
        for first, second in zip(did, did[1:])
    )
    proceed = bool(conclusive_levels) or consecutive
    return {
        "proceed_to_road_resource_reservation": proceed,
        "criterion": (
            "At least one positive 95% paired CI for the production-gap change, "
            "or positive mean gap changes at two consecutive nonzero delay levels."
        ),
        "positive_mean_levels": [row["max_delay_pct"] for row in positive_levels],
        "positive_ci_levels": [row["max_delay_pct"] for row in conclusive_levels],
    }


def parse_levels(raw: str) -> tuple[float, ...]:
    levels = tuple(sorted({round(float(item), 6) for item in raw.split(",")}))
    if not levels or levels[0] != 0.0 or any(item < 0.0 for item in levels):
        raise ValueError("levels must be nonnegative and include 0")
    return levels


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-start", type=int, default=20271201)
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--levels", default="0,0.10,0.25,0.40")
    parser.add_argument("--congestion-scale", type=float, default=3.0)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.seeds < 2:
        parser.error("--seeds must be at least 2")
    if args.congestion_scale <= 0.0:
        parser.error("--congestion-scale must be positive")
    levels = parse_levels(args.levels)

    learned = load_json(TASK_ROOT / "configs" / "layer12_learned_active.json")
    base = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    fixed = {**base, "name": "road_sensitivity_fixed_0p050", "batch_window_min": 0.05}
    specs = [
        ("fixed_0p050", "layer11_refined", fixed),
        ("learned_active", "layer12_learned", learned),
    ]
    seeds = tuple(args.seed_start + index for index in range(args.seeds))
    jobs = [
        (level, seed, args.congestion_scale, specs)
        for level in levels
        for seed in seeds
    ]
    started = time.perf_counter()
    runs: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(worker, job): job[:2] for job in jobs}
        for future in as_completed(futures):
            rows = future.result()
            runs.extend(rows)
            level, seed = futures[future]
            print(
                json.dumps(
                    {
                        "max_delay_pct": level,
                        "seed": seed,
                        "tons": {row["policy"]: row["kpi"]["total_tons"] for row in rows},
                        "road_delay_min": {
                            row["policy"]: row["kpi"]["road_congestion_delay_min"]
                            for row in rows
                        },
                        "safe": {row["policy"]: row["safe"] for row in rows},
                        "audit": {row["policy"]: row["audit_passed"] for row in rows},
                    }
                ),
                flush=True,
            )

    runs.sort(key=lambda row: (row["max_delay_pct"], row["seed"], row["policy"]))
    paired = paired_by_level(runs, levels)
    did = difference_in_differences(runs, levels)
    gate = evaluate_gate(did)
    result = {
        "_schema_version": "road-congestion-sensitivity.v1",
        "description": (
            "Paired sensitivity of learned Layer12 versus fixed 0.050-min MCF "
            "under bounded shared-segment travel delay."
        ),
        "protocol": {
            "truck_count": 100,
            "station_count": 5,
            "battery_packs_per_station": 5,
            "seeds": list(seeds),
            "max_delay_pct_levels": list(levels),
            "congestion_scale": args.congestion_scale,
            "paired_design": True,
            "model": (
                "At trip departure, equivalent occupancy is the sum of the "
                "candidate-route fractions shared with active committed trips. "
                "Delay fraction = max_delay_pct*(1-exp(-occupancy/scale))."
            ),
            "claim_boundary": (
                "Exploratory simulation sensitivity, not a field-calibrated "
                "speed-density or bidirectional meeting model. Route SOC is unchanged."
            ),
        },
        "learned_config_hash": canonical_hash(learned),
        "fixed_config_hash": canonical_hash(fixed),
        "summaries": summaries(runs),
        "paired_comparisons": paired,
        "difference_in_differences": did,
        "gate": gate,
        "all_runs_safe": all(row["safe"] for row in runs),
        "all_audits_passed": all(row["audit_passed"] for row in runs),
        "runs": runs,
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "paired_total_tons": [
                    {"level": row["max_delay_pct"], **row["total_tons"]}
                    for row in paired
                ],
                "gap_change_total_tons": [
                    {"level": row["max_delay_pct"], **row["total_tons"]}
                    for row in did
                ],
                "gate": gate,
                "all_runs_safe": result["all_runs_safe"],
                "all_audits_passed": result["all_audits_passed"],
                "elapsed_sec": result["elapsed_sec"],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()

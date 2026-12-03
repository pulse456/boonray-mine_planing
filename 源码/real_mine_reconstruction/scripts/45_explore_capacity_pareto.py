"""Explore fleet-size and battery-inventory saturation for Layer12 policies.

This is a deliberately small paired-seed design.  It estimates a production
knee and a two-resource Pareto frontier; it does not attach monetary costs to
trucks or batteries.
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
from typing import Any, Mapping


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import (  # noqa: E402
    ExperimentRunner,
    ScenarioConfig,
    mean_ci95,
    save_result,
)
from src.stream_json import load_json  # noqa: E402


FLEET_SIZES = (60, 80, 100, 120, 140, 160)
PACKS_PER_STATION = (3, 5, 8)
SEEDS = (20270501, 20270502, 20270503)
POLICY_LABELS = ("fixed_0p050", "adaptive_analytic", "adaptive_learned")


def safe(kpi: Mapping[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def worker(
    payload: tuple[int, int, int, list[tuple[str, str, dict[str, Any]]]],
) -> list[dict[str, Any]]:
    fleet, packs, seed, specs = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig(battery_packs_per_station=packs)
    offset = seed % len(specs)
    ordered = specs[offset:] + specs[:offset]
    rows = []
    for label, policy, config in ordered:
        started = time.perf_counter()
        output = runner.run(
            policy,
            truck_count=fleet,
            seed=seed,
            scenario=scenario,
            dispatch_config=config,
        )
        kpi = output["kpi"]
        rows.append(
            {
                "policy": label,
                "fleet_size": fleet,
                "packs_per_station": packs,
                "total_packs": packs * 5,
                "seed": seed,
                "total_tons": float(kpi["total_tons"]),
                "completed_trips": int(kpi["completed_trips"]),
                "truck_queue_min": float(kpi["truck_queue_min"]),
                "load_queue_min": float(kpi["load_queue_min"]),
                "swap_queue_min": float(kpi["swap_queue_min"]),
                "dispatch_hold_min": float(kpi["dispatch_hold_min"]),
                "decision_time_total_ms": float(kpi["decision_time_total_ms"]),
                "batch_count": int(kpi["batch_count"]),
                "minimum_soc_pct": float(kpi["minimum_soc_pct"]),
                "hard_constraint_violations": int(kpi["hard_constraint_violations"]),
                "low_soc_events": int(kpi["low_soc_events"]),
                "unreturned_trucks": int(kpi["unreturned_trucks"]),
                "timeline_overlap_min": float(kpi["timeline_overlap_min"]),
                "time_accounting_error_min": float(kpi["time_accounting_error_min"]),
                "elapsed_sec": round(time.perf_counter() - started, 6),
                "safe": safe(kpi),
            }
        )
    return rows


def aggregate(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, int, int], list[dict[str, Any]]] = {}
    for row in runs:
        key = (row["policy"], row["fleet_size"], row["packs_per_station"])
        groups.setdefault(key, []).append(row)
    summary = []
    for (policy, fleet, packs), rows in sorted(groups.items()):
        tons = [row["total_tons"] for row in rows]
        summary.append(
            {
                "policy": policy,
                "fleet_size": fleet,
                "packs_per_station": packs,
                "total_packs": packs * 5,
                "run_count": len(rows),
                "total_tons_mean": round(statistics.mean(tons), 6),
                "total_tons_ci95": mean_ci95(tons),
                "tons_per_truck": round(statistics.mean(tons) / fleet, 6),
                "swap_queue_min_mean": round(statistics.mean(row["swap_queue_min"] for row in rows), 6),
                "load_queue_min_mean": round(statistics.mean(row["load_queue_min"] for row in rows), 6),
                "decision_time_total_ms_mean": round(statistics.mean(row["decision_time_total_ms"] for row in rows), 6),
                "batch_count_mean": round(statistics.mean(row["batch_count"] for row in rows), 6),
                "elapsed_sec_mean": round(statistics.mean(row["elapsed_sec"] for row in rows), 6),
                "all_safe": all(row["safe"] for row in rows),
                "unsafe_run_count": sum(not row["safe"] for row in rows),
                "unreturned_trucks_max": max(row["unreturned_trucks"] for row in rows),
            }
        )
    return summary


def marginal_fleet(summary: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for policy in POLICY_LABELS:
        for packs in PACKS_PER_STATION:
            points = sorted(
                (
                    row for row in summary
                    if row["policy"] == policy
                    and row["packs_per_station"] == packs
                    and row["all_safe"]
                ),
                key=lambda row: row["fleet_size"],
            )
            if not points:
                continue
            for left, right in zip(points, points[1:]):
                rows.append(
                    {
                        "policy": policy,
                        "packs_per_station": packs,
                        "fleet_from": left["fleet_size"],
                        "fleet_to": right["fleet_size"],
                        "delta_tons_mean": round(right["total_tons_mean"] - left["total_tons_mean"], 6),
                        "delta_tons_per_added_truck": round(
                            (right["total_tons_mean"] - left["total_tons_mean"])
                            / (right["fleet_size"] - left["fleet_size"]),
                            6,
                        ),
                    }
                )
    return rows


def knees(summary: list[dict[str, Any]], fraction: float = 0.95) -> list[dict[str, Any]]:
    result = []
    for policy in POLICY_LABELS:
        for packs in PACKS_PER_STATION:
            points = sorted(
                (
                    row for row in summary
                    if row["policy"] == policy
                    and row["packs_per_station"] == packs
                    and row["all_safe"]
                ),
                key=lambda row: row["fleet_size"],
            )
            if not points:
                continue
            maximum = max(row["total_tons_mean"] for row in points)
            knee = next(row for row in points if row["total_tons_mean"] >= fraction * maximum)
            result.append(
                {
                    "policy": policy,
                    "packs_per_station": packs,
                    "criterion": f"smallest fleet reaching {fraction:.0%} of observed maximum",
                    "knee_fleet_size": knee["fleet_size"],
                    "knee_total_tons_mean": knee["total_tons_mean"],
                    "observed_max_tons_mean": maximum,
                }
            )
    return result


def pareto(summary: list[dict[str, Any]]) -> list[dict[str, Any]]:
    frontier = []
    feasible = [row for row in summary if row["all_safe"]]
    for candidate in feasible:
        dominated = any(
            other["policy"] == candidate["policy"]
            and other["fleet_size"] <= candidate["fleet_size"]
            and other["total_packs"] <= candidate["total_packs"]
            and other["total_tons_mean"] >= candidate["total_tons_mean"]
            and (
                other["fleet_size"] < candidate["fleet_size"]
                or other["total_packs"] < candidate["total_packs"]
                or other["total_tons_mean"] > candidate["total_tons_mean"]
            )
            for other in feasible
        )
        if not dominated:
            frontier.append(candidate)
    return sorted(frontier, key=lambda row: (row["policy"], row["fleet_size"], row["packs_per_station"]))


def feasibility_boundaries(summary: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for policy in POLICY_LABELS:
        for packs in PACKS_PER_STATION:
            points = sorted(
                (
                    row for row in summary
                    if row["policy"] == policy and row["packs_per_station"] == packs
                ),
                key=lambda row: row["fleet_size"],
            )
            safe_fleets = [row["fleet_size"] for row in points if row["all_safe"]]
            unsafe_fleets = [row["fleet_size"] for row in points if not row["all_safe"]]
            safe_through = None
            for row in points:
                if not row["all_safe"]:
                    break
                safe_through = row["fleet_size"]
            result.append(
                {
                    "policy": policy,
                    "packs_per_station": packs,
                    "all-safe_tested_fleets": safe_fleets,
                    "unsafe_tested_fleets": unsafe_fleets,
                    "safe_through_tested_fleet": safe_through,
                    "first_unsafe_tested_fleet": min(unsafe_fleets) if unsafe_fleets else None,
                }
            )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args()

    base = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    analytic = load_json(TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json")
    learned = load_json(TASK_ROOT / "configs" / "layer12_learned_cem.json")
    fixed = {**base, "name": "capacity_fixed_0p050", "batch_window_min": 0.05}
    specs = [
        ("fixed_0p050", "layer11_refined", fixed),
        ("adaptive_analytic", "layer12_adaptive", analytic),
        ("adaptive_learned", "layer12_learned", learned),
    ]
    jobs = [
        (fleet, packs, seed, specs)
        for fleet in FLEET_SIZES
        for packs in PACKS_PER_STATION
        for seed in SEEDS
    ]
    started = time.perf_counter()
    runs = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(worker, job): job[:3] for job in jobs}
        for future in as_completed(futures):
            rows = future.result()
            runs.extend(rows)
            fleet, packs, seed = futures[future]
            print(
                json.dumps(
                    {
                        "fleet": fleet,
                        "packs_per_station": packs,
                        "seed": seed,
                        "tons": {row["policy"]: row["total_tons"] for row in rows},
                    }
                ),
                flush=True,
            )
    runs.sort(key=lambda row: (row["fleet_size"], row["packs_per_station"], row["seed"], row["policy"]))
    summary = aggregate(runs)
    result = {
        "_schema_version": "layer12-capacity-pareto.v1",
        "description": "Paired-seed fleet and battery-inventory saturation exploration without monetary costs.",
        "protocol": {
            "fleet_sizes": list(FLEET_SIZES),
            "packs_per_station": list(PACKS_PER_STATION),
            "station_count": 5,
            "seeds": list(SEEDS),
            "policies": list(POLICY_LABELS),
            "knee_definition": "smallest tested fleet reaching 95% of the maximum observed mean production for the same policy and pack count",
            "claim_boundary": "coarse simulation sensitivity; not an economic optimum or field capacity guarantee",
        },
        "summaries": summary,
        "fleet_marginal_effects": marginal_fleet(summary),
        "saturation_knees": knees(summary),
        "feasibility_boundaries": feasibility_boundaries(summary),
        "pareto_frontier": pareto(summary),
        "runs": runs,
        "all_runs_safe": all(row["safe"] for row in runs),
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    print(json.dumps({
        "output": str(args.output),
        "all_runs_safe": result["all_runs_safe"],
        "knees": result["saturation_knees"],
        "pareto_count": len(result["pareto_frontier"]),
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()

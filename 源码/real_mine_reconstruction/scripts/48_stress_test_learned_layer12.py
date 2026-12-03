"""Stress-test the final learned Layer12 policy under scale and disruptions.

The paired design compares the behaviorally active learned policy with the
0.050-min fixed-window MCF baseline.  It varies fleet size and station battery
inventory, then adds travel/energy degradation and compound random outages.
Every run is checked both by simulator KPIs and by the serialized-log auditor.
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


FLEET_SIZES = (100, 140, 180, 220)
PACKS_PER_STATION = (2, 5, 8)
PROFILE_ORDER = ("nominal", "travel_energy", "compound_disruption")
POLICY_ORDER = ("fixed_0p050", "learned_active")
METRICS = (
    "total_tons",
    "completed_trips",
    "tons_per_truck",
    "load_queue_min",
    "swap_queue_min",
    "dispatch_hold_min",
    "truck_queue_min",
    "decision_time_total_ms",
    "decision_time_p50_ms",
    "decision_time_p95_ms",
    "batch_count",
    "mean_batch_size",
    "mean_batch_window_min",
    "minimum_soc_pct",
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


def _risk_event(
    profile: str,
    seed: int,
    index: int,
    event_type: str,
    resource_id: str,
    start: float,
    duration: float,
) -> dict[str, Any]:
    return {
        "event_id": f"{profile}-{seed}-{index:02d}",
        "type": event_type,
        "resource_id": resource_id,
        "start_min": round(start, 3),
        "duration_min": round(duration, 3),
    }


def scenario_payload(
    profile: str,
    *,
    fleet_size: int,
    packs_per_station: int,
    seed: int,
) -> dict[str, Any]:
    base = ScenarioConfig(
        name=f"learned_stress_{profile}",
        scenario_version="learned-stress-v1",
        battery_packs_per_station=packs_per_station,
    ).as_payload()
    if profile == "nominal":
        return base
    if profile == "travel_energy":
        base.update(
            travel_time_factor=1.15,
            energy_factor=1.12,
            loading_time_factor=1.10,
            swap_service_factor=1.10,
            initial_soc_offset=-2.0,
            initial_soc_jitter=1.5,
            risk_events=[],
        )
        return base
    if profile != "compound_disruption":
        raise KeyError(profile)

    base.update(
        travel_time_factor=1.20,
        energy_factor=1.15,
        loading_time_factor=1.12,
        swap_service_factor=1.15,
        initial_soc_offset=-4.0,
        initial_soc_jitter=2.0,
    )
    rng = random.Random(f"learned-stress:{profile}:{fleet_size}:{packs_per_station}:{seed}")
    events: list[dict[str, Any]] = []
    index = 0
    truck_ids = [f"T{idx + 1:02d}" for idx in range(fleet_size)]
    breakdown_count = min(len(truck_ids), max(8, math.ceil(fleet_size * 0.08)))
    for truck_id in rng.sample(truck_ids, breakdown_count):
        index += 1
        events.append(
            _risk_event(
                profile, seed, index, "truck_breakdown", truck_id,
                rng.uniform(100.0, 1080.0), rng.uniform(45.0, 100.0),
            )
        )
    for shovel_id in rng.sample([f"EX{idx + 1:02d}" for idx in range(10)], 3):
        index += 1
        events.append(
            _risk_event(
                profile, seed, index, "shovel_outage", shovel_id,
                rng.uniform(100.0, 1080.0), rng.uniform(60.0, 130.0),
            )
        )
    for station_id in rng.sample([f"BS{idx + 1}" for idx in range(5)], 2):
        index += 1
        events.append(
            _risk_event(
                profile, seed, index, "station_outage", station_id,
                rng.uniform(100.0, 1080.0), rng.uniform(60.0, 130.0),
            )
        )
    base["risk_events"] = sorted(events, key=lambda item: (item["start_min"], item["event_id"]))
    return base


def matrix(mode: str = "full") -> list[tuple[str, int, int]]:
    if mode == "single":
        return [("nominal", 100, 5)]
    if mode == "high_capacity":
        return [
            ("nominal", 120, 5),
            ("nominal", 140, 5),
            ("nominal", 160, 8),
        ]
    if mode == "reference":
        return [
            ("nominal", 100, 5),
            ("travel_energy", 100, 5),
            ("compound_disruption", 100, 5),
        ]
    if mode == "capacity":
        return [
            ("nominal", 100, 5),
            ("nominal", 120, 5),
            ("nominal", 140, 5),
            ("nominal", 160, 8),
        ]
    if mode != "full":
        raise KeyError(mode)
    cells = [
        ("nominal", fleet, packs)
        for fleet in FLEET_SIZES
        for packs in PACKS_PER_STATION
    ]
    cells.extend(("travel_energy", fleet, 5) for fleet in (100, 180, 220))
    cells.extend(
        ("compound_disruption", fleet, packs)
        for fleet in (100, 180, 220)
        for packs in (2, 5)
    )
    return cells


def compact(kpi: Mapping[str, Any]) -> dict[str, Any]:
    return {metric: kpi[metric] for metric in METRICS}


def worker(
    payload: tuple[
        str,
        int,
        int,
        int,
        list[tuple[str, str, dict[str, Any]]],
    ],
) -> list[dict[str, Any]]:
    profile, fleet, packs, seed, specs = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = scenario_payload(
        profile,
        fleet_size=fleet,
        packs_per_station=packs,
        seed=seed,
    )
    ordered = specs[seed % len(specs):] + specs[:seed % len(specs)]
    rows = []
    for label, policy, config in ordered:
        started = time.perf_counter()
        output = runner.run(
            policy,
            truck_count=fleet,
            seed=seed,
            scenario=scenario,
            dispatch_config=config,
            include_audit_log=True,
        )
        audit = audit_serialized_log(
            output["audit_log"],
            runner.route_network,
            transport_reserve_soc_pct=float(config["safety_soc"]),
            swap_arrival_soc_pct=float(scenario["swap_arrival_safety_soc_pct"]),
        )
        kpi = output["kpi"]
        rows.append(
            {
                "profile": profile,
                "fleet_size": fleet,
                "packs_per_station": packs,
                "total_packs": packs * 5,
                "seed": seed,
                "policy": label,
                "scenario_hash": canonical_hash(scenario),
                "config_hash": canonical_hash(config),
                "elapsed_sec": round(time.perf_counter() - started, 6),
                "kpi": compact(kpi),
                "safe": safe(kpi),
                "audit_passed": bool(audit["passed"]),
                "audit_violation_count": int(audit["violation_count"]),
                "audit_violation_kinds": sorted(
                    {str(item["kind"]) for item in audit.get("violations", [])}
                ),
                "audit_margins": audit["margins"],
            }
        )
    return rows


def grouped(
    runs: Iterable[dict[str, Any]],
) -> dict[tuple[str, int, int, str], list[dict[str, Any]]]:
    result: dict[tuple[str, int, int, str], list[dict[str, Any]]] = {}
    for row in runs:
        key = (
            row["profile"], row["fleet_size"], row["packs_per_station"], row["policy"]
        )
        result.setdefault(key, []).append(row)
    return result


def summarize(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for (profile, fleet, packs, policy), items in sorted(grouped(runs).items()):
        row: dict[str, Any] = {
            "profile": profile,
            "fleet_size": fleet,
            "packs_per_station": packs,
            "policy": policy,
            "run_count": len(items),
            "all_safe": all(item["safe"] for item in items),
            "all_audits_passed": all(item["audit_passed"] for item in items),
            "unsafe_run_count": sum(not item["safe"] for item in items),
            "audit_failure_count": sum(not item["audit_passed"] for item in items),
            "elapsed_sec_mean": round(statistics.mean(item["elapsed_sec"] for item in items), 6),
        }
        for metric in METRICS:
            values = [float(item["kpi"][metric]) for item in items]
            row[f"{metric}_mean"] = round(statistics.mean(values), 6)
            if metric in {
                "total_tons", "truck_queue_min", "dispatch_hold_min",
                "decision_time_total_ms", "decision_time_p95_ms",
            }:
                row[f"{metric}_ci95"] = mean_ci95(values)
        rows.append(row)
    return rows


def paired_comparisons(
    runs: list[dict[str, Any]],
    cells: Iterable[tuple[str, int, int]],
) -> list[dict[str, Any]]:
    groups = grouped(runs)
    rows = []
    for profile, fleet, packs in cells:
        learned = {
            row["seed"]: row
            for row in groups[(profile, fleet, packs, "learned_active")]
        }
        fixed = {
            row["seed"]: row
            for row in groups[(profile, fleet, packs, "fixed_0p050")]
        }
        row: dict[str, Any] = {
            "profile": profile,
            "fleet_size": fleet,
            "packs_per_station": packs,
            "contrast": "learned_active_minus_fixed_0p050",
        }
        for metric in (
            "total_tons", "truck_queue_min", "load_queue_min", "swap_queue_min",
            "dispatch_hold_min", "decision_time_total_ms", "decision_time_p95_ms",
            "batch_count", "minimum_soc_pct",
        ):
            row[metric] = mean_ci95(
                float(learned[seed]["kpi"][metric]) - float(fixed[seed]["kpi"][metric])
                for seed in sorted(learned)
            )
        row["elapsed_sec"] = mean_ci95(
            learned[seed]["elapsed_sec"] - fixed[seed]["elapsed_sec"]
            for seed in sorted(learned)
        )
        rows.append(row)
    return rows


def retention_vs_nominal(
    runs: list[dict[str, Any]],
    cells: Iterable[tuple[str, int, int]],
) -> list[dict[str, Any]]:
    by_key = {
        (row["profile"], row["fleet_size"], row["packs_per_station"], row["policy"], row["seed"]): row
        for row in runs
    }
    result = []
    for profile, fleet, packs in cells:
        if profile == "nominal":
            continue
        for policy in POLICY_ORDER:
            values = []
            for seed in sorted({row["seed"] for row in runs}):
                stressed = by_key[(profile, fleet, packs, policy, seed)]
                nominal = by_key[("nominal", fleet, packs, policy, seed)]
                values.append(
                    100.0 * float(stressed["kpi"]["total_tons"])
                    / max(1.0, float(nominal["kpi"]["total_tons"]))
                )
            result.append(
                {
                    "profile": profile,
                    "fleet_size": fleet,
                    "packs_per_station": packs,
                    "policy": policy,
                    "production_retention_pct": mean_ci95(values),
                }
            )
    return result


def compute_scaling(summaries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for policy in POLICY_ORDER:
        points = [
            row for row in summaries
            if row["profile"] == "nominal"
            and row["packs_per_station"] == 5
            and row["policy"] == policy
        ]
        points.sort(key=lambda row: row["fleet_size"])
        base = points[0]
        for row in points:
            result.append(
                {
                    "policy": policy,
                    "fleet_size": row["fleet_size"],
                    "decision_time_total_ms_mean": row["decision_time_total_ms_mean"],
                    "elapsed_sec_mean": row["elapsed_sec_mean"],
                    "decision_growth_vs_100": round(
                        row["decision_time_total_ms_mean"]
                        / max(base["decision_time_total_ms_mean"], 1e-12), 6
                    ),
                    "elapsed_growth_vs_100": round(
                        row["elapsed_sec_mean"] / max(base["elapsed_sec_mean"], 1e-12), 6
                    ),
                    "fleet_growth_vs_100": round(row["fleet_size"] / 100.0, 6),
                }
            )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-start", type=int, default=20271001)
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument(
        "--seed-values",
        type=str,
        help="Comma-separated explicit seeds; overrides --seed-start and --seeds.",
    )
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument(
        "--matrix-mode",
        choices=("full", "reference", "capacity", "single", "high_capacity"),
        default="full",
    )
    args = parser.parse_args()
    if args.seed_values:
        seeds = tuple(int(value.strip()) for value in args.seed_values.split(",") if value.strip())
        if len(seeds) < 2 or len(set(seeds)) != len(seeds):
            parser.error("--seed-values must contain at least two distinct integers")
        seed_selection = "explicit preselected seed list"
    else:
        if args.seeds < 2:
            parser.error("--seeds must be at least 2 for paired confidence intervals")
        seeds = tuple(args.seed_start + index for index in range(args.seeds))
        seed_selection = "contiguous range"
    os.environ["PYTHONHASHSEED"] = "0"

    learned = load_json(TASK_ROOT / "configs" / "layer12_learned_active.json")
    base = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    fixed = {**base, "name": "stress_fixed_0p050", "batch_window_min": 0.05}
    specs = [
        ("fixed_0p050", "layer11_refined", fixed),
        ("learned_active", "layer12_learned", learned),
    ]
    cells = matrix(args.matrix_mode)
    jobs = [
        (profile, fleet, packs, seed, specs)
        for profile, fleet, packs in cells
        for seed in seeds
    ]
    started = time.perf_counter()
    runs: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(worker, job): job[:4] for job in jobs}
        for future in as_completed(futures):
            rows = future.result()
            runs.extend(rows)
            profile, fleet, packs, seed = futures[future]
            print(
                json.dumps(
                    {
                        "profile": profile,
                        "fleet": fleet,
                        "packs": packs,
                        "seed": seed,
                        "tons": {row["policy"]: row["kpi"]["total_tons"] for row in rows},
                        "safe": {row["policy"]: row["safe"] for row in rows},
                        "audit": {row["policy"]: row["audit_passed"] for row in rows},
                    }
                ),
                flush=True,
            )

    runs.sort(
        key=lambda row: (
            PROFILE_ORDER.index(row["profile"]), row["fleet_size"],
            row["packs_per_station"], row["seed"], POLICY_ORDER.index(row["policy"]),
        )
    )
    summaries = summarize(runs)
    paired = paired_comparisons(runs, cells)
    retention = retention_vs_nominal(runs, cells)
    learned_runs = [row for row in runs if row["policy"] == "learned_active"]
    result = {
        "_schema_version": "layer12-learned-stress-test.v1",
        "description": "Paired scale, battery-inventory and disruption stress test of the final behaviorally active learned Layer12 policy.",
        "protocol": {
            "seeds": list(seeds),
            "seed_selection": seed_selection,
            "matrix": [
                {"profile": profile, "fleet_size": fleet, "packs_per_station": packs}
                for profile, fleet, packs in cells
            ],
            "matrix_mode": args.matrix_mode,
            "policies": list(POLICY_ORDER),
            "station_count": 5,
            "paired_design": True,
            "python_hash_seed": 0,
            "independent_audit": "src.independent_audit.audit_serialized_log",
            "claim_boundary": (
                "Simulation stress test outside the 100-truck calibration scope; "
                "not a field capacity guarantee or an economic optimum. Road topology is fixed, "
                "while travel, energy, service capacity and random availability are stressed."
            ),
        },
        "learned_config_path": str(TASK_ROOT / "configs" / "layer12_learned_active.json"),
        "learned_config_hash": canonical_hash(learned),
        "fixed_config_hash": canonical_hash(fixed),
        "summaries": summaries,
        "paired_comparisons": paired,
        "retention_vs_nominal": retention,
        "compute_scaling": compute_scaling(summaries),
        "runs": runs,
        "learned_all_safe": all(row["safe"] for row in learned_runs),
        "learned_all_audits_passed": all(row["audit_passed"] for row in learned_runs),
        "learned_unsafe_run_count": sum(not row["safe"] for row in learned_runs),
        "learned_audit_failure_count": sum(not row["audit_passed"] for row in learned_runs),
        "all_runs_safe": all(row["safe"] for row in runs),
        "all_audits_passed": all(row["audit_passed"] for row in runs),
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "run_count": len(runs),
                "learned_all_safe": result["learned_all_safe"],
                "learned_all_audits_passed": result["learned_all_audits_passed"],
                "elapsed_sec": result["elapsed_sec"],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()

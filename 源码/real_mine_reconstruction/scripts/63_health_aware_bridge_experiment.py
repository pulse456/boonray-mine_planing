"""Run the SOH-to-capacity bridge experiment used by the master thesis.

The MCF dispatcher observes ``estimated_soh_pct`` only.  State execution and
the serialized-log replay use ``true_soh_pct``.  The seven unique scenarios
below yield 280 independent runs for two policies and twenty paired seeds.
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

from src.experiment_runner import ExperimentRunner, mean_ci95  # noqa: E402
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.stream_json import load_json, write_json  # noqa: E402


SEEDS = tuple(range(20271441, 20271461))
METRICS = (
    "total_tons",
    "completed_trips",
    "swap_count",
    "load_queue_min",
    "swap_queue_min",
    "dispatch_hold_min",
    "batch_count",
    "minimum_soc_pct",
    "low_soc_events",
    "false_feasible_candidates",
    "false_infeasible_candidates",
    "post_assignment_repairs",
    "health_guard_rechecks",
    "health_guard_repairs",
    "hard_constraint_violations",
    "unreturned_trucks",
    "timeline_overlap_min",
    "time_accounting_error_min",
)


SCENARIOS = (
    ("H100_E0", 100.0, 0.0, "health_level"),
    ("H90_E0", 90.0, 0.0, "health_level_error_reference"),
    ("H80_E0", 80.0, 0.0, "health_level"),
    ("H90_Ep2p093", 90.0, 2.093, "tclstm_rmse_stress"),
    ("H90_Em2p093", 90.0, -2.093, "tclstm_rmse_stress"),
    ("H90_Ep3p279", 90.0, 3.279, "lstm_rmse_stress"),
    ("H90_Em3p279", 90.0, -3.279, "lstm_rmse_stress"),
)


def scenario_payload(label: str, true_soh: float, error: float, family: str) -> dict[str, Any]:
    return {
        "name": f"health_bridge_{label}",
        "scenario_version": "health-bridge-v1",
        "travel_time_factor": 1.0,
        "energy_factor": 1.0,
        "true_soh_pct": true_soh,
        "estimated_soh_pct": true_soh + error,
        "loading_time_factor": 1.0,
        "loading_time_variation_pct": 0.10,
        "dump_time_factor": 1.0,
        "swap_service_factor": 1.0,
        "initial_soc_offset": 0.0,
        "initial_soc_jitter": 0.0,
        "hard_constraints": True,
        "require_shift_end_return": True,
        "swap_arrival_safety_soc_pct": 19.0,
        "endgame_direct_return_horizon_min": 90.0,
        "battery_packs_per_station": 5,
        "road_congestion_enabled": False,
        "road_congestion_max_delay_pct": 0.0,
        "road_congestion_scale": 3.0,
        "experiment_family": family,
        "soh_error_definition": "estimated_minus_true_percentage_points",
    }


def safe(kpi: Mapping[str, Any], audit: Mapping[str, Any]) -> bool:
    return (
        bool(audit["passed"])
        and int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def compact(kpi: Mapping[str, Any]) -> dict[str, Any]:
    return {key: kpi.get(key, 0) for key in METRICS}


def worker(payload: tuple[int, str, float, float, str, str, dict[str, Any]]) -> dict[str, Any]:
    seed, scenario_id, true_soh, error, family, policy, config = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = scenario_payload(scenario_id, true_soh, error, family)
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
        swap_arrival_soc_pct=float(scenario["swap_arrival_safety_soc_pct"]),
    )
    return {
        "scenario_id": scenario_id,
        "family": family,
        "true_soh_pct": true_soh,
        "estimated_soh_pct": true_soh + error,
        "soh_error_pct": error,
        "policy": policy,
        "seed": seed,
        "elapsed_sec": round(time.perf_counter() - started, 6),
        "kpi": compact(output["kpi"]),
        "safe": safe(output["kpi"], audit),
        "audit_passed": bool(audit["passed"]),
        "audit_violation_count": int(audit["violation_count"]),
        "audit_margins": dict(audit["margins"]),
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "run_count": len(rows),
        "all_safe": all(row["safe"] for row in rows),
        "all_audits_passed": all(row["audit_passed"] for row in rows),
        "audit_violation_count": sum(row["audit_violation_count"] for row in rows),
    }
    for metric in METRICS:
        values = [float(row["kpi"][metric]) for row in rows]
        result[metric] = mean_ci95(values)
    result["elapsed_sec_mean"] = round(statistics.mean(row["elapsed_sec"] for row in rows), 6)
    return result


def paired_policy(rows: list[dict[str, Any]], scenario_id: str) -> dict[str, Any]:
    learned = {
        row["seed"]: row
        for row in rows
        if row["scenario_id"] == scenario_id and row["policy"] == "layer12_learned"
    }
    fixed = {
        row["seed"]: row
        for row in rows
        if row["scenario_id"] == scenario_id and row["policy"] == "fixed_0p050"
    }
    paired_seeds = sorted(set(learned) & set(fixed))
    return {
        metric: mean_ci95(
            float(learned[seed]["kpi"][metric]) - float(fixed[seed]["kpi"][metric])
            for seed in paired_seeds
        )
        for metric in METRICS
    }


def paired_scenario(
    rows: list[dict[str, Any]], policy: str, scenario_id: str, reference_id: str
) -> dict[str, Any]:
    current = {
        row["seed"]: row
        for row in rows
        if row["scenario_id"] == scenario_id and row["policy"] == policy
    }
    reference = {
        row["seed"]: row
        for row in rows
        if row["scenario_id"] == reference_id and row["policy"] == policy
    }
    paired_seeds = sorted(set(current) & set(reference))
    return {
        metric: mean_ci95(
            float(current[seed]["kpi"][metric]) - float(reference[seed]["kpi"][metric])
            for seed in paired_seeds
        )
        for metric in METRICS
    }


def normalized_config(path: Path) -> dict[str, Any]:
    payload = load_json(path)
    return {key: value for key, value in payload.items() if not key.startswith("_")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=TASK_ROOT / "../paper/final/results/health_aware_bridge_20271441_20271460.json",
    )
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--scenario-id", choices=[item[0] for item in SCENARIOS])
    parser.add_argument("--seed-count", type=int)
    args = parser.parse_args()
    os.environ["PYTHONHASHSEED"] = "0"

    learned = normalized_config(TASK_ROOT / "configs/layer12_learned_active.json")
    fixed = normalized_config(TASK_ROOT / "configs/layer11_refined_loading_objective.json")
    fixed.update({"name": "health_bridge_fixed_0p050", "batch_window_min": 0.05})
    policies = (
        ("fixed_0p050", fixed),
        ("layer12_learned", learned),
    )
    scenarios = SCENARIOS[:2] if args.smoke else SCENARIOS
    if args.scenario_id:
        scenarios = tuple(item for item in SCENARIOS if item[0] == args.scenario_id)
    seeds = SEEDS[:2] if args.smoke else SEEDS
    if args.seed_count is not None:
        if args.seed_count <= 0 or args.seed_count > len(SEEDS):
            parser.error("--seed-count must be between 1 and 20")
        seeds = SEEDS[: args.seed_count]
    jobs = [
        (seed, label, true_soh, error, family, policy, config)
        for label, true_soh, error, family in scenarios
        for seed in seeds
        for policy, config in policies
    ]
    started = time.perf_counter()
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(worker, job) for job in jobs]
        for index, future in enumerate(as_completed(futures), start=1):
            row = future.result()
            rows.append(row)
            print(
                f"[{index:03d}/{len(futures):03d}] {row['scenario_id']} "
                f"{row['policy']} seed={row['seed']} safe={row['safe']}",
                flush=True,
            )
    rows.sort(key=lambda row: (row["scenario_id"], row["policy"], row["seed"]))

    summaries = {
        f"{scenario_id}:{policy}": summarize(
            [
                row
                for row in rows
                if row["scenario_id"] == scenario_id and row["policy"] == policy
            ]
        )
        for scenario_id, *_rest in scenarios
        for policy, _config in policies
    }
    result: dict[str, Any] = {
        "_schema_version": "health-aware-bridge.v1",
        "generated_at_epoch": time.time(),
        "elapsed_sec": round(time.perf_counter() - started, 6),
        "protocol": {
            "seeds": list(seeds),
            "policies": [policy for policy, _config in policies],
            "scenarios": [
                scenario_payload(label, true_soh, error, family)
                for label, true_soh, error, family in scenarios
            ],
            "unique_run_count": len(jobs),
            "error_amplitudes_note": (
                "The +/-2.093 and +/-3.279 percentage-point biases are "
                "performance-aligned stress magnitudes based on the EV TCLSTM "
                "and LSTM SOH RMSE values, not measured mine-truck BMS errors."
            ),
            "information_boundary": (
                "MCF planning uses estimated_soh_pct; execution and independent "
                "replay use true_soh_pct. Diagnostic mismatch counters do not "
                "alter candidate costs, masks, or assignments."
            ),
        },
        "summaries": summaries,
        "paired_policy_deltas_learned_minus_fixed": {
            scenario_id: paired_policy(rows, scenario_id)
            for scenario_id, *_rest in scenarios
        },
        "paired_scenario_deltas": {},
        "acceptance": {
            "all_runs_safe": all(row["safe"] for row in rows),
            "all_audits_passed": all(row["audit_passed"] for row in rows),
            "h100_zero_error_reproduced": None,
        },
        "runs": rows,
    }
    if not args.smoke and len(scenarios) == len(SCENARIOS) and len(seeds) == len(SEEDS):
        for scenario_id, _true_soh, _error, family in scenarios:
            reference = "H100_E0" if family.startswith("health_level") else "H90_E0"
            if scenario_id == reference:
                continue
            for policy, _config in policies:
                result["paired_scenario_deltas"][f"{scenario_id}:{policy}:vs:{reference}"] = paired_scenario(
                    rows, policy, scenario_id, reference
                )
        expected = {"fixed_0p050": 216019.0, "layer12_learned": 215900.0}
        result["acceptance"]["h100_zero_error_reproduced"] = all(
            abs(summaries[f"H100_E0:{policy}"]["total_tons"]["mean"] - target) <= 1e-9
            for policy, target in expected.items()
        )
    write_json(args.output, result)
    print(json.dumps(result["acceptance"], ensure_ascii=False, indent=2), flush=True)
    print(f"wrote {args.output.resolve()}", flush=True)


if __name__ == "__main__":
    main()

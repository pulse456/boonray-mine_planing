"""Run Basic-rule and per-truck Greedy weak baselines without MCF.

Two views are reported on the same 100-truck, five-station, five-pack setting:

1. a fair figure cohort with the common hard SOC/return constraints enabled;
2. a native-rule diagnostic with those safety repairs disabled, used only to
   count low-SOC episodes and end-of-shift trucks away from parking.

Neither baseline batches requests or calls the centralized min-cost-flow
dispatcher.  ``rolling`` is exposed as ``greedy_dispatch`` in the artifact to
avoid confusing it with rolling-horizon MCF.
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


POLICIES = (
    ("basic_rule", "basic"),
    ("greedy_dispatch", "rolling"),
)
METRICS = (
    "total_tons",
    "completed_trips",
    "truck_queue_min",
    "load_queue_min",
    "swap_queue_min",
    "dispatch_hold_min",
    "minimum_soc_pct",
    "p05_soc_pct",
    "low_soc_events",
    "hard_constraint_violations",
    "unreturned_trucks",
    "timeline_overlap_min",
    "time_accounting_error_min",
    "decision_time_total_ms",
    "decision_time_p95_ms",
)


def compact(kpi: Mapping[str, Any]) -> dict[str, Any]:
    return {key: kpi[key] for key in METRICS}


def worker(seed: int) -> list[dict[str, Any]]:
    runner = ExperimentRunner(TASK_ROOT)
    safe_scenario = ScenarioConfig(
        name="non_mcf_weak_baselines_common_safety",
        scenario_version="weak-baselines-v1",
        battery_packs_per_station=5,
        hard_constraints=True,
        require_shift_end_return=True,
    )
    native_payload = ScenarioConfig(
        name="non_mcf_weak_baselines_native_diagnostic",
        scenario_version="weak-baselines-native-v1",
        battery_packs_per_station=5,
        hard_constraints=False,
        require_shift_end_return=False,
    ).as_payload()
    rows: list[dict[str, Any]] = []
    for label, simulator_policy in POLICIES:
        for mode, scenario in (
            ("common_safety", safe_scenario),
            ("native_rule_diagnostic", native_payload),
        ):
            started = time.perf_counter()
            output = runner.run(
                simulator_policy,
                truck_count=100,
                seed=seed,
                scenario=scenario,
                include_audit_log=True,
            )
            audit_passed: bool | None = None
            audit_violation_count: int | None = None
            audit_violation_kinds: list[str] = []
            if mode == "common_safety":
                audit = audit_serialized_log(
                    output["audit_log"],
                    runner.route_network,
                    transport_reserve_soc_pct=15.0,
                    swap_arrival_soc_pct=float(safe_scenario.swap_arrival_safety_soc_pct),
                )
                audit_passed = bool(audit["passed"])
                audit_violation_count = int(audit["violation_count"])
                audit_violation_kinds = sorted(
                    {str(item["kind"]) for item in audit.get("violations", [])}
                )
            final_away = sum(
                str(item["location_id"]) != "PARK"
                for item in output["audit_log"]["final_trucks"].values()
            )
            kpi = output["kpi"]
            rows.append(
                {
                    "policy": label,
                    "simulator_policy": simulator_policy,
                    "mode": mode,
                    "seed": seed,
                    "scenario_hash": canonical_hash(output["scenario"]),
                    "elapsed_sec": round(time.perf_counter() - started, 6),
                    "kpi": compact(kpi),
                    "final_away_from_park_count": final_away,
                    "audit_passed": audit_passed,
                    "audit_violation_count": audit_violation_count,
                    "audit_violation_kinds": audit_violation_kinds,
                }
            )
    return rows


def groups(
    runs: Iterable[dict[str, Any]],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    result: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in runs:
        result.setdefault((row["mode"], row["policy"]), []).append(row)
    return result


def summarize(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for (mode, policy), items in sorted(groups(runs).items()):
        row: dict[str, Any] = {
            "mode": mode,
            "policy": policy,
            "run_count": len(items),
            "elapsed_sec_mean": round(
                statistics.mean(item["elapsed_sec"] for item in items), 6
            ),
            "all_audits_passed": (
                all(item["audit_passed"] for item in items)
                if mode == "common_safety" else None
            ),
            "total_low_soc_events": sum(
                int(item["kpi"]["low_soc_events"]) for item in items
            ),
            "runs_with_low_soc": sum(
                int(item["kpi"]["low_soc_events"]) > 0 for item in items
            ),
            "total_final_away_from_park": sum(
                int(item["final_away_from_park_count"]) for item in items
            ),
            "runs_with_final_away_from_park": sum(
                int(item["final_away_from_park_count"]) > 0 for item in items
            ),
        }
        for metric in METRICS:
            row[metric] = mean_ci95(
                float(item["kpi"][metric]) for item in items
            )
        row["final_away_from_park_count"] = mean_ci95(
            float(item["final_away_from_park_count"]) for item in items
        )
        result.append(row)
    return result


def paired_weak_contrast(runs: list[dict[str, Any]]) -> dict[str, Any]:
    safe = [row for row in runs if row["mode"] == "common_safety"]
    by = {(row["policy"], row["seed"]): row for row in safe}
    seeds = sorted({row["seed"] for row in safe})
    return {
        "contrast": "greedy_dispatch_minus_basic_rule",
        **{
            metric: mean_ci95(
                float(by[("greedy_dispatch", seed)]["kpi"][metric])
                - float(by[("basic_rule", seed)]["kpi"][metric])
                for seed in seeds
            )
            for metric in (
                "total_tons",
                "completed_trips",
                "truck_queue_min",
                "load_queue_min",
                "swap_queue_min",
                "minimum_soc_pct",
            )
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--active-confirmation",
        type=Path,
        default=TASK_ROOT.parent
        / "paper"
        / "final"
        / "results"
        / "layer12_learned_active_confirmation_20270701_20270720.json",
    )
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--seed-start", type=int)
    parser.add_argument("--seeds", type=int)
    args = parser.parse_args()

    if args.seed_start is None and args.seeds is None:
        active = load_json(args.active_confirmation)
        seeds = tuple(int(seed) for seed in active["protocol"]["test_seeds"])
        active_hash = canonical_hash(active["protocol"])
    elif args.seed_start is not None and args.seeds is not None and args.seeds >= 2:
        seeds = tuple(args.seed_start + index for index in range(args.seeds))
        active_hash = None
    else:
        parser.error("provide both --seed-start and --seeds (at least 2), or neither")
    # Keep tie-breaking and set/dict traversal identical in spawned workers.
    os.environ["PYTHONHASHSEED"] = "0"

    started = time.perf_counter()
    runs: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(worker, seed): seed for seed in seeds}
        for future in as_completed(futures):
            rows = future.result()
            runs.extend(rows)
            print(
                json.dumps(
                    {
                        "seed": futures[future],
                        "common_safety_tons": {
                            row["policy"]: row["kpi"]["total_tons"]
                            for row in rows if row["mode"] == "common_safety"
                        },
                        "native_low_soc": {
                            row["policy"]: row["kpi"]["low_soc_events"]
                            for row in rows
                            if row["mode"] == "native_rule_diagnostic"
                        },
                        "common_audit": {
                            row["policy"]: row["audit_passed"]
                            for row in rows if row["mode"] == "common_safety"
                        },
                    }
                ),
                flush=True,
            )

    mode_order = {"common_safety": 0, "native_rule_diagnostic": 1}
    policy_order = {label: index for index, (label, _policy) in enumerate(POLICIES)}
    runs.sort(
        key=lambda row: (
            mode_order[row["mode"]], row["seed"], policy_order[row["policy"]]
        )
    )
    result = {
        "_schema_version": "non-mcf-weak-baselines.v1",
        "description": (
            "Basic rule and per-truck greedy dispatch baselines. Common-safety "
            "runs are used in figures; native-rule runs are safety diagnostics only."
        ),
        "protocol": {
            "truck_count": 100,
            "station_count": 5,
            "battery_packs_per_station": 5,
            "seeds": list(seeds),
            "python_hash_seed": 0,
            "active_confirmation_protocol_hash": active_hash,
            "basic_rule": (
                "Fixed truck-to-shovel territory and home station; SOC <30% "
                "forces swap; at 30-40%, swap when the home-station queue is at "
                "most two trucks, otherwise run one more cycle only above the 15% reserve."
            ),
            "greedy_dispatch": (
                "Each available truck independently selects the minimum current "
                "cycle/queue/balance score; no request batch and no min-cost flow."
            ),
            "figure_mode": (
                "Common stochastic loading, hard SOC feasibility and shift-end return "
                "requirements match the centralized-policy cohort."
            ),
            "diagnostic_mode": (
                "The same rule logic with hard action repairs and mandatory return "
                "disabled; not used for throughput comparison."
            ),
        },
        "summaries": summarize(runs),
        "paired_common_safety": paired_weak_contrast(runs),
        "runs": runs,
        "all_common_safety_audits_passed": all(
            row["audit_passed"]
            for row in runs if row["mode"] == "common_safety"
        ),
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "summaries": result["summaries"],
                "paired_common_safety": result["paired_common_safety"],
                "all_common_safety_audits_passed": result[
                    "all_common_safety_audits_passed"
                ],
                "elapsed_sec": result["elapsed_sec"],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()

"""Paired ablation of learned clearing features and clearing safety guards."""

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
from src.stream_json import load_json  # noqa: E402


SEEDS = tuple(range(20270601, 20270621))
METRICS = (
    "total_tons",
    "completed_trips",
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
    "post_assignment_repairs",
    "minimum_soc_pct",
    "hard_constraint_violations",
    "low_soc_events",
    "unreturned_trucks",
    "timeline_overlap_min",
    "time_accounting_error_min",
)


def variants(base: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    def update(name: str, **changes: Any) -> dict[str, Any]:
        return {**base, "name": name, **changes}

    return {
        "full": update("learned_ablation_full"),
        "no_marginal_hold": update(
            "learned_no_marginal_hold", learned_hold_weight=0.0
        ),
        "no_arrival_gap": update(
            "learned_no_arrival_gap", learned_gap_weight=0.0
        ),
        "no_resource_pressure": update(
            "learned_no_resource_pressure", learned_pressure_weight=0.0
        ),
        "no_underfill": update(
            "learned_no_underfill", learned_underfill_weight=0.0
        ),
        "no_soc_margin": update(
            "learned_no_soc_margin", learned_soc_margin_weight=0.0
        ),
        "no_remaining_shift": update(
            "learned_no_remaining_shift", learned_remaining_shift_weight=0.0
        ),
        "no_context_features": update(
            "learned_no_context_features",
            learned_hold_weight=0.0,
            learned_gap_weight=0.0,
            learned_pressure_weight=0.0,
            learned_underfill_weight=0.0,
            learned_soc_margin_weight=0.0,
            learned_remaining_shift_weight=0.0,
        ),
        "no_return_guard": update(
            "learned_no_return_guard", learned_use_return_guard=False
        ),
        "no_soc_urgency_guard": update(
            "learned_no_soc_urgency_guard", learned_use_soc_urgency_guard=False
        ),
        "no_endgame_guard": update(
            "learned_no_endgame_guard", learned_use_endgame_guard=False
        ),
        "no_clearing_shield": update(
            "learned_no_clearing_shield",
            learned_use_return_guard=False,
            learned_use_soc_urgency_guard=False,
            learned_use_endgame_guard=False,
        ),
    }


def is_safe(kpi: Mapping[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def compact(kpi: Mapping[str, Any]) -> dict[str, Any]:
    result = {key: kpi[key] for key in METRICS}
    result.update(
        {
            "learned_score_mean": kpi.get("learned_score_mean", 0.0),
            "learned_wait_count": kpi.get("learned_wait_count", 0),
            "learned_clear_count": kpi.get("learned_clear_count", 0),
        }
    )
    return result


def config_hash(config: Mapping[str, Any]) -> str:
    return canonical_hash(asdict(LearnedBatchConfig.from_mapping(dict(config))))


def seed_worker(
    payload: tuple[int, list[tuple[str, dict[str, Any]]]],
) -> list[dict[str, Any]]:
    seed, specs = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    offset = seed % len(specs)
    ordered = specs[offset:] + specs[:offset]
    rows = []
    for name, config in ordered:
        started = time.perf_counter()
        output = runner.run(
            "layer12_learned",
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
                "variant": name,
                "seed": seed,
                "config_hash": config_hash(config),
                "elapsed_sec": round(time.perf_counter() - started, 6),
                "kpi": compact(output["kpi"]),
                "safe": is_safe(output["kpi"]),
                "audit_passed": bool(audit["passed"]),
                "audit_violation_count": len(audit.get("violations", [])),
            }
        )
    return rows


def summarize(
    candidates: Mapping[str, Mapping[str, Any]],
    runs: list[dict[str, Any]],
) -> dict[str, Any]:
    full_by_seed = {
        row["seed"]: row for row in runs if row["variant"] == "full"
    }
    summaries: dict[str, Any] = {}
    for name in candidates:
        items = [row for row in runs if row["variant"] == name]
        summary = {
            "run_count": len(items),
            "all_safe": all(row["safe"] for row in items),
            "all_audits_passed": all(row["audit_passed"] for row in items),
            "unsafe_run_count": sum(not row["safe"] for row in items),
            "audit_failure_count": sum(not row["audit_passed"] for row in items),
            "elapsed_sec_mean": round(
                statistics.mean(row["elapsed_sec"] for row in items), 6
            ),
        }
        for metric in METRICS:
            summary[f"{metric}_mean"] = round(
                statistics.mean(float(row["kpi"][metric]) for row in items), 6
            )
        if name != "full":
            summary["paired_vs_full"] = {
                metric: mean_ci95(
                    float(row["kpi"][metric])
                    - float(full_by_seed[row["seed"]]["kpi"][metric])
                    for row in items
                )
                for metric in METRICS
            }
            summary["paired_vs_full"]["elapsed_sec"] = mean_ci95(
                row["elapsed_sec"] - full_by_seed[row["seed"]]["elapsed_sec"]
                for row in items
            )
        summaries[name] = summary
    return summaries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--config",
        type=Path,
        default=TASK_ROOT / "configs" / "layer12_learned_cem.json",
    )
    parser.add_argument("--seed-start", type=int, default=SEEDS[0])
    parser.add_argument("--seeds", type=int, default=len(SEEDS))
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.seeds <= 0:
        parser.error("--seeds must be positive")
    seeds = tuple(args.seed_start + index for index in range(args.seeds))
    base_path = args.config
    if not base_path.is_absolute():
        base_path = (Path.cwd() / base_path).resolve()
    base = load_json(base_path)
    candidates = variants(base)
    specs = list(candidates.items())
    runs = []
    started = time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(seed_worker, (seed, specs)): seed for seed in seeds
        }
        for future in as_completed(futures):
            rows = future.result()
            runs.extend(rows)
            print(
                json.dumps(
                    {
                        "seed": futures[future],
                        "tons": {
                            row["variant"]: row["kpi"]["total_tons"]
                            for row in rows
                        },
                        "unsafe": [row["variant"] for row in rows if not row["safe"]],
                    }
                ),
                flush=True,
            )
    runs.sort(key=lambda row: (row["seed"], row["variant"]))
    summaries = summarize(candidates, runs)
    result = {
        "_schema_version": "layer12-learned-ablation.v1",
        "description": (
            "Paired learned-feature and clearing-guard ablation. Assignment-level "
            "SOC and action feasibility masks remain enabled in every variant."
        ),
        "protocol": {
            "truck_count": 100,
            "seeds": list(seeds),
            "scenario": ScenarioConfig().as_payload(),
            "variant_order_rotated_by_seed": True,
            "claim_boundary": (
                "Guard ablation removes only clearing-time return, SOC-urgency, "
                "and endgame guards; assignment-level hard constraints remain active."
            ),
        },
        "base_config_path": str(base_path),
        "base_config_hash": config_hash(base),
        "variants": candidates,
        "variant_config_hashes": {
            name: config_hash(config) for name, config in candidates.items()
        },
        "summaries": summaries,
        "runs": runs,
        "all_full_runs_safe": summaries["full"]["all_safe"],
        "all_full_audits_passed": summaries["full"]["all_audits_passed"],
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    print(json.dumps({
        "output": str(args.output),
        "summaries": summaries,
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()

"""Frozen-protocol disruption stress test for adapted Zhao D3QN-MCF.

The selected D3QN trigger and its MCF lower layer are loaded without further
training or tuning.  Eighty new D3QN runs use the four random-event profiles
and 20 seeds already used by the mining-HMARL comparison.  The paired learned
SS-AMBC rows are read from that frozen artifact so they are not rerun.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Mapping


TASK_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TASK_ROOT.parent
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import ExperimentRunner, canonical_hash, mean_ci95  # noqa: E402
from src.hrl_sota_dispatcher import ZhaoHRLTriggerConfig  # noqa: E402
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.stream_json import load_json, write_json  # noqa: E402


STRESS_SEEDS = tuple(range(20260901, 20260921))
COMMON_METRICS = (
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
    "dispatch_count",
    "post_assignment_repairs",
    "hard_constraint_violations",
    "low_soc_events",
    "unreturned_trucks",
    "timeline_overlap_min",
    "time_accounting_error_min",
)
D3QN_METRICS = (
    "d3qn_wait_count",
    "d3qn_clear_count",
    "d3qn_override_count",
    "d3qn_q_margin_mean",
    "d3qn_state_count",
)


def load_stress_module():
    path = TASK_ROOT / "scripts" / "42_run_random_event_stress_test.py"
    spec = importlib.util.spec_from_file_location("stress42_d3qn", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def safe(kpi: Mapping[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def compact(kpi: Mapping[str, Any]) -> dict[str, Any]:
    return {key: kpi.get(key, 0) for key in COMMON_METRICS + D3QN_METRICS}


def evaluate_worker(
    payload: tuple[str, int, int, dict[str, Any]]
) -> dict[str, Any]:
    profile, replicate, seed, config = payload
    stress = load_stress_module()
    scenario = stress.generate_risk_scenario(
        profile, replicate=replicate, seed=seed, truck_count=100
    )
    runner = ExperimentRunner(TASK_ROOT)
    started = time.perf_counter()
    output = runner.run(
        "zhao_hrl_d3qn_mcf",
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
        "policy": "zhao_hrl_d3qn_mcf",
        "profile": profile,
        "replicate": replicate,
        "seed": seed,
        "config_hash": canonical_hash(
            ZhaoHRLTriggerConfig.from_mapping(config).__dict__
        ),
        "elapsed_sec": round(time.perf_counter() - started, 6),
        "kpi": compact(output["kpi"]),
        "safe": safe(output["kpi"]),
        "audit_passed": bool(audit["passed"]),
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = COMMON_METRICS + D3QN_METRICS
    return {
        "run_count": len(rows),
        "metrics": {
            metric: mean_ci95(float(row["kpi"].get(metric, 0)) for row in rows)
            for metric in metrics
        },
        "safe_run_rate": sum(bool(row["safe"]) for row in rows) / max(1, len(rows)),
        "audit_pass_rate": sum(bool(row["audit_passed"]) for row in rows)
        / max(1, len(rows)),
        "elapsed_sec_mean": round(
            statistics.mean(float(row["elapsed_sec"]) for row in rows), 6
        ),
    }


def paired_difference(
    d3qn_rows: list[dict[str, Any]], learned_rows: list[dict[str, Any]], metric: str
) -> dict[str, Any]:
    lookup = {
        (row["profile"], int(row["seed"])): row for row in learned_rows
    }
    return mean_ci95(
        float(row["kpi"][metric])
        - float(lookup[(row["profile"], int(row["seed"]))]["kpi"][metric])
        for row in d3qn_rows
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument(
        "--config",
        type=Path,
        default=TASK_ROOT / "configs" / "zhao_hrl_d3qn_mcf.json",
    )
    parser.add_argument(
        "--learned-reference",
        type=Path,
        default=REPO_ROOT
        / "paper"
        / "final"
        / "results"
        / "zhao_mining_hmarl_comparison_20271441_20271460.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT
        / "paper"
        / "final"
        / "results"
        / "zhao_hrl_d3qn_mcf_stress_20260901_20260920.json",
    )
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    os.environ["PYTHONHASHSEED"] = "0"

    config = load_json(args.config)
    learned_artifact = load_json(args.learned_reference)
    stress = load_stress_module()
    seeds = STRESS_SEEDS[:2] if args.smoke else STRESS_SEEDS
    expected_reference_seeds = learned_artifact["protocol"]["stress_test_seeds"]
    if list(seeds) != list(expected_reference_seeds)[: len(seeds)]:
        raise RuntimeError("learned stress reference does not match requested seeds")
    if list(stress.PROFILE_ORDER) != list(learned_artifact["stress"]["profile_order"]):
        raise RuntimeError("learned stress reference does not match profile order")

    jobs = [
        (profile, replicate, seed, config)
        for profile in stress.PROFILE_ORDER
        for replicate, seed in enumerate(seeds, 1)
    ]
    started = time.perf_counter()
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(evaluate_worker, job) for job in jobs]
        for index, future in enumerate(as_completed(futures), 1):
            row = future.result()
            rows.append(row)
            print(
                f"{index}/{len(futures)} {row['profile']} seed={row['seed']} "
                f"tons={row['kpi']['total_tons']} safe={row['safe']} "
                f"audit={row['audit_passed']}",
                flush=True,
            )
    rows.sort(key=lambda row: (stress.PROFILE_ORDER.index(row["profile"]), row["seed"]))

    reference_rows = [
        row
        for row in learned_artifact["stress"]["runs"]
        if row["policy"] == "layer12_learned" and int(row["seed"]) in seeds
    ]
    summaries: dict[str, Any] = {}
    differences: dict[str, Any] = {}
    for profile in stress.PROFILE_ORDER:
        d3qn = [row for row in rows if row["profile"] == profile]
        learned = [row for row in reference_rows if row["profile"] == profile]
        if len(d3qn) != len(seeds) or len(learned) != len(seeds):
            raise RuntimeError(f"incomplete paired rows for {profile}")
        summaries[profile] = {
            "zhao_hrl_d3qn_mcf": summarize(d3qn),
            "layer12_learned": learned_artifact["stress"]["summaries"][profile][
                "layer12_learned"
            ],
        }
        differences[profile] = {
            metric: paired_difference(d3qn, learned, metric)
            for metric in (
                "total_tons",
                "completed_trips",
                "decision_time_total_ms",
                "decision_time_p95_ms",
                "batch_count",
                "mean_batch_size",
                "mean_batch_window_min",
            )
        }

    result = {
        "_schema_version": "zhao-hrl-d3qn-mcf-stress.v1",
        "description": (
            "Frozen-model disruption stress test of the adapted Zhao et al. "
            "D3QN trigger with the common safety-screened MCF lower layer."
        ),
        "protocol": {
            "truck_count": 100,
            "shift_min": 1260,
            "stress_test_seeds": list(seeds),
            "profile_order": list(stress.PROFILE_ORDER),
            "profile_specs": stress.PROFILE_SPECS,
            "d3qn_config_path": str(args.config.resolve()),
            "d3qn_config_hash": config.get("_config_hash"),
            "selected_model_seed": config.get("d3qn_training_model_seed"),
            "frozen_without_retraining_or_retuning": True,
            "learned_reference_artifact": str(args.learned_reference.resolve()),
            "new_d3qn_run_count": len(rows),
            "reused_learned_reference_run_count": len(reference_rows),
            "python_hash_seed": 0,
            "smoke": bool(args.smoke),
        },
        "summaries": summaries,
        "paired_d3qn_minus_learned": differences,
        "runs_d3qn": rows,
        "runs_learned_reference": sorted(
            reference_rows,
            key=lambda row: (
                stress.PROFILE_ORDER.index(row["profile"]),
                row["seed"],
            ),
        ),
        "all_d3qn_runs_safe": all(row["safe"] for row in rows),
        "all_d3qn_audits_passed": all(row["audit_passed"] for row in rows),
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    write_json(args.output, result)
    print(f"complete: {args.output}", flush=True)


if __name__ == "__main__":
    main()

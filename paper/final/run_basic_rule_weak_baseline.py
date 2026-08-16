"""Run Basic Rule as a post-hoc weak baseline on the paper protocols.

The locked confirmation family is not changed.  Basic Rule is evaluated on
the viewed 20260801--20260820 nominal seeds and on the existing 20-replicate
random-event stress scenarios so that every comparison shares scenario and
seed inputs with the reported policies.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
TASK_ROOT = REPO_ROOT / "real_mine_reconstruction"
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import ExperimentRunner, mean_ci95, summarize_runs
from src.stream_json import load_json, write_json


def paired_delta(
    treatment: list[dict[str, Any]],
    baseline: list[dict[str, Any]],
    metric: str,
) -> dict[str, float]:
    baseline_by_key = {
        (run.get("profile"), int(run["seed"])): run for run in baseline
    }
    differences = []
    for run in treatment:
        key = (run.get("profile"), int(run["seed"]))
        other = baseline_by_key[key]
        differences.append(float(run["kpi"][metric]) - float(other["kpi"][metric]))
    return mean_ci95(differences)


def compact_run(result: dict[str, Any], profile: str | None = None) -> dict[str, Any]:
    item = {
        "seed": int(result["seed"]),
        "policy": result["policy"],
        "scenario": result["scenario"],
        "scenario_hash": result["scenario_hash"],
        "elapsed_sec": result["elapsed_sec"],
        "kpi": result["kpi"],
    }
    if profile is not None:
        item["profile"] = profile
    return item


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("paper/final/results/basic_rule_weak_baseline_20260801_20260920.json"),
    )
    parser.add_argument(
        "--stress-input",
        type=Path,
        default=Path("real_mine_reconstruction/outputs/layer12_random_event_stress_test.json"),
    )
    parser.add_argument(
        "--stress-only",
        action="store_true",
        help="Skip the separate nominal-validation Basic Rule runs.",
    )
    args = parser.parse_args()
    output = args.output if args.output.is_absolute() else REPO_ROOT / args.output

    validation = load_json(
        REPO_ROOT / "paper/final/results/layer12_validation_20260801_20260820.json"
    )
    stress_input = (
        args.stress_input if args.stress_input.is_absolute()
        else REPO_ROOT / args.stress_input
    )
    stress = load_json(stress_input)
    runner = ExperimentRunner(TASK_ROOT)
    started = time.perf_counter()

    normal_scenario = dict(validation["protocol"]["scenario"])
    nominal_runs: list[dict[str, Any]] = []
    if not args.stress_only:
        for seed in validation["protocol"]["seeds"]:
            result = runner.run(
                "basic",
                truck_count=int(validation["protocol"]["truck_count"]),
                seed=int(seed),
                scenario=normal_scenario,
            )
            nominal_runs.append(compact_run(result))
            print(json.dumps({"phase": "nominal", "seed": seed,
                              "tons": result["kpi"]["total_tons"]}), flush=True)

    stress_scenarios: dict[tuple[str, int], dict[str, Any]] = {}
    for run in stress["runs"]:
        stress_scenarios.setdefault(
            (run["profile"], int(run["seed"])), dict(run["scenario"])
        )
    stress_runs: list[dict[str, Any]] = []
    stress_seeds = stress["metadata"].get("seeds")
    if stress_seeds is None:
        stress_seeds = list(range(
            int(stress["metadata"]["seed_start"]),
            int(stress["metadata"]["seed_start"])
            + int(stress["metadata"]["replicates"]),
        ))
    for profile in stress["metadata"]["profiles"]:
        for seed in stress_seeds:
            result = runner.run(
                "basic",
                truck_count=int(stress["metadata"]["truck_count"]),
                seed=seed,
                scenario=stress_scenarios[(profile, seed)],
            )
            stress_runs.append(compact_run(result, profile))
            print(json.dumps({"phase": "stress", "profile": profile,
                              "seed": seed, "tons": result["kpi"]["total_tons"]}),
                  flush=True)

    validation_runs = [
        run for run in validation["runs"]
        if run["policy"] in {"rolling", "layer11_refined", "layer12_adaptive"}
    ]
    nominal_comparisons = {}
    if not args.stress_only:
        for policy in ("rolling", "layer11_refined", "layer12_adaptive"):
            policy_runs = [run for run in validation_runs if run["policy"] == policy]
            nominal_comparisons[f"{policy}_minus_basic"] = {
                metric: paired_delta(policy_runs, nominal_runs, metric)
                for metric in (
                    "total_tons", "completed_trips", "truck_queue_min",
                    "load_queue_min", "swap_queue_min", "dispatch_hold_min",
                    "minimum_soc_pct",
                )
            }

    stress_summaries = {}
    stress_comparisons = {}
    for profile in stress["metadata"]["profiles"]:
        basic_profile = [run for run in stress_runs if run["profile"] == profile]
        stress_summaries[profile] = summarize_runs(basic_profile)
        stress_comparisons[profile] = {}
        for policy in ("rolling", "fixed_0p050", "layer11_refined", "layer12_adaptive"):
            policy_runs = [
                run for run in stress["runs"]
                if run["profile"] == profile and run["policy"] == policy
            ]
            stress_comparisons[profile][f"{policy}_minus_basic"] = {
                metric: paired_delta(policy_runs, basic_profile, metric)
                for metric in ("total_tons", "truck_queue_min", "minimum_soc_pct")
            }

    payload = {
        "_schema_version": "basic-rule-weak-baseline.v1",
        "description": (
            "Post-hoc Basic Rule weak baseline; not part of the locked confirmation family."
        ),
        "generated_at_epoch": time.time(),
        "elapsed_sec": round(time.perf_counter() - started, 3),
        "nominal": None if args.stress_only else {
            "protocol": {
                "seeds": validation["protocol"]["seeds"],
                "truck_count": validation["protocol"]["truck_count"],
                "scenario": normal_scenario,
                "status": "post-hoc exploratory weak baseline",
            },
            "summary": summarize_runs(nominal_runs),
            "paired_comparisons": nominal_comparisons,
            "runs": nominal_runs,
        },
        "stress": {
            "protocol": {
                "profiles": stress["metadata"]["profiles"],
                "seed_start": stress["metadata"]["seed_start"],
                "seeds": stress_seeds,
                "replicates": stress["metadata"]["replicates"],
                "status": "post-hoc exploratory weak baseline",
            },
            "summaries": stress_summaries,
            "paired_comparisons": stress_comparisons,
            "runs": stress_runs,
        },
    }
    write_json(output, payload)
    print(json.dumps({"output": str(output), "elapsed_sec": payload["elapsed_sec"]},
                     indent=2), flush=True)


if __name__ == "__main__":
    main()

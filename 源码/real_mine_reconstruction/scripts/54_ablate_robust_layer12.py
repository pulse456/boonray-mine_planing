"""Module ablation for the trained DR-SS-AMBC policy (layer12_robust).

Paired ablations over nominal and compound-severe profiles on fresh seeds:
  full            the deployed policy;
  oracle_gap      ETA prediction replaced by the true event-calendar gap;
  no_shaping      learned MCF cost shaping disabled;
  oracle_no_shape both replacements combined.

Together with the main confirmation these runs quantify each learned module's
contribution, including the oracle advantage of the event calendar.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import ExperimentRunner, mean_ci95, save_result  # noqa: E402
from src.stream_json import load_json  # noqa: E402


def _load_stress_module():
    path = TASK_ROOT / "scripts" / "42_run_random_event_stress_test.py"
    spec = importlib.util.spec_from_file_location("stress42", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


stress = _load_stress_module()
ABLATION_SEEDS = tuple(range(20273001, 20273021))
PROFILES = ("nominal", "compound_severe")


def safe(kpi: dict[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def variant_configs(robust: dict[str, Any]) -> dict[str, dict[str, Any]]:
    oracle = dict(robust)
    oracle["name"] = "robust_ablation_oracle_gap"
    oracle["robust_use_eta_prediction"] = False
    no_shape = dict(robust)
    no_shape["name"] = "robust_ablation_no_shaping"
    no_shape["robust_use_cost_shaping"] = False
    both = dict(oracle)
    both["name"] = "robust_ablation_oracle_no_shape"
    both["robust_use_cost_shaping"] = False
    return {
        "full": dict(robust),
        "oracle_gap": oracle,
        "no_shaping": no_shape,
        "oracle_no_shape": both,
    }


def run_worker(payload: tuple[str, str, dict[str, Any], int]) -> dict[str, Any]:
    variant, profile, config, seed = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = stress.generate_risk_scenario(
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
    return {
        "variant": variant,
        "profile": profile,
        "seed": seed,
        "total_tons": float(kpi["total_tons"]),
        "decision_time_total_ms": float(kpi["decision_time_total_ms"]),
        "batch_count": int(kpi["batch_count"]),
        "robust_wait_count": int(kpi.get("robust_wait_count", 0)),
        "robust_clear_count": int(kpi.get("robust_clear_count", 0)),
        "safe": safe(kpi),
    }


def paired(treatment: list[dict[str, Any]], baseline: list[dict[str, Any]]) -> dict[str, float]:
    other = {item["seed"]: item for item in baseline}
    return mean_ci95(
        item["total_tons"] - other[item["seed"]]["total_tons"] for item in treatment
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/layer12_robust_trained.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    args = parser.parse_args()

    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = TASK_ROOT / config_path
    robust = load_json(config_path)
    variants = variant_configs(robust)

    started = time.perf_counter()
    jobs = [
        (variant, profile, config, seed)
        for variant, config in variants.items()
        for profile in PROFILES
        for seed in ABLATION_SEEDS
    ]
    runs: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(run_worker, job) for job in jobs]
        for future in as_completed(futures):
            runs.append(future.result())

    summaries: dict[str, Any] = {}
    for profile in PROFILES:
        per_variant = {
            variant: {
                "tons": mean_ci95(
                    item["total_tons"]
                    for item in runs
                    if item["profile"] == profile and item["variant"] == variant
                ),
                "safe_rate": round(
                    statistics.mean(
                        item["safe"]
                        for item in runs
                        if item["profile"] == profile and item["variant"] == variant
                    ),
                    6,
                ),
                "decision_ms_mean": round(
                    statistics.mean(
                        item["decision_time_total_ms"]
                        for item in runs
                        if item["profile"] == profile and item["variant"] == variant
                    ),
                    3,
                ),
            }
            for variant in variants
        }
        baseline_full = [
            item
            for item in runs
            if item["profile"] == profile and item["variant"] == "full"
        ]
        deltas = {
            variant: paired(
                [item for item in runs if item["profile"] == profile and item["variant"] == variant],
                baseline_full,
            )
            for variant in variants
            if variant != "full"
        }
        summaries[profile] = {"variants": per_variant, "delta_vs_full": deltas}

    result = {
        "_schema_version": "layer12-robust-ablation.v1",
        "description": "Module ablation of DR-SS-AMBC (ETA prediction and cost shaping).",
        "protocol": {
            "truck_count": 100,
            "seeds": list(ABLATION_SEEDS),
            "profiles": list(PROFILES),
            "config_path": str(config_path),
        },
        "summaries": summaries,
        "runs": sorted(runs, key=lambda item: (item["profile"], item["variant"], item["seed"])),
        "elapsed_sec": round(time.perf_counter() - started, 3),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "summaries": summaries,
                "elapsed_sec": result["elapsed_sec"],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()

"""Ablate Layer12 timing components on paired seeds."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.centralized_dispatcher import OpportunityCostBatchConfig
from src.experiment_runner import (
    ExperimentRunner,
    ScenarioConfig,
    canonical_hash,
    mean_ci95,
    save_result,
)
from src.stream_json import load_json
from src.solver_provenance import (
    backend_proof,
    instrument_and_verify_ortools,
    portable_path,
    sha256_file,
)


ABLATION_SEEDS = tuple(range(20260901, 20260906))
BACKEND_CALLS: Counter[str] = Counter()


def config_hash(config: dict[str, Any]) -> str:
    normalized = asdict(OpportunityCostBatchConfig.from_mapping(config))
    return canonical_hash(normalized)


def variants(base: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        "full": {**base, "name": "layer12_full_ablation"},
        "no_soc_urgency": {
            **base,
            "name": "layer12_no_soc_urgency",
            "urgent_soc_margin_pct": -100.0,
        },
        "no_resource_pressure": {
            **base,
            "name": "layer12_no_resource_pressure",
            "congestion_value_weight": 0.0,
        },
        "no_endgame_shrink": {
            **base,
            "name": "layer12_no_endgame_shrink",
            "endgame_horizon_min": 0.0,
        },
        "fixed_window_timing": {
            **base,
            "name": "layer12_fixed_window_timing",
            "coordination_value_truck_min": 1_000_000.0,
            "urgent_soc_margin_pct": -100.0,
            "endgame_horizon_min": 0.0,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Paired ablation of Layer12 timing components."
    )
    parser.add_argument(
        "--seed-start",
        type=int,
        default=ABLATION_SEEDS[0],
        help="First seed in the contiguous ablation range.",
    )
    parser.add_argument(
        "--seeds",
        type=int,
        default=len(ABLATION_SEEDS),
        help="Number of consecutive paired seeds to run.",
    )
    parser.add_argument(
        "--output",
        default="outputs/layer12_component_ablation.json",
        help="Result JSON path, relative to the task root unless absolute.",
    )
    args = parser.parse_args()
    if args.seeds <= 0:
        parser.error("--seeds must be a positive integer")
    backend_base = instrument_and_verify_ortools(BACKEND_CALLS)

    ablation_seeds = tuple(
        args.seed_start + index for index in range(args.seeds)
    )
    base_path = TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json"
    base = load_json(base_path)
    candidates = variants(base)
    runner = ExperimentRunner(TASK_ROOT)
    runs = []
    started = time.perf_counter()
    for seed in ablation_seeds:
        for name, config in candidates.items():
            run = runner.run(
                "layer12_adaptive",
                truck_count=100,
                seed=seed,
                scenario=ScenarioConfig(),
                dispatch_config=config,
            )
            runs.append(
                {
                    "variant": name,
                    "config_hash": config_hash(config),
                    "seed": seed,
                    "kpi": run["kpi"],
                }
            )
            print(
                json.dumps(
                    {
                        "variant": name,
                        "seed": seed,
                        "tons": run["kpi"]["total_tons"],
                        "queue": run["kpi"]["truck_queue_min"],
                        "hold": run["kpi"]["dispatch_hold_min"],
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

    summaries = {}
    full_by_seed = {
        item["seed"]: item["kpi"]
        for item in runs
        if item["variant"] == "full"
    }
    for name in candidates:
        items = [item for item in runs if item["variant"] == name]
        summaries[name] = {
            "run_count": len(items),
            "safe": all(
                item["kpi"]["hard_constraint_violations"] == 0
                and item["kpi"]["low_soc_events"] == 0
                and item["kpi"]["unreturned_trucks"] == 0
                for item in items
            ),
            "total_tons_mean": statistics.mean(
                item["kpi"]["total_tons"] for item in items
            ),
            "truck_queue_min_mean": statistics.mean(
                item["kpi"]["truck_queue_min"] for item in items
            ),
            "dispatch_hold_min_mean": statistics.mean(
                item["kpi"]["dispatch_hold_min"] for item in items
            ),
        }
        if name != "full":
            summaries[name]["paired_vs_full"] = {
                metric: mean_ci95(
                    item["kpi"][metric]
                    - full_by_seed[item["seed"]][metric]
                    for item in items
                )
                for metric in (
                    "total_tons",
                    "truck_queue_min",
                    "dispatch_hold_min",
                )
            }

    proof = backend_proof(backend_base, BACKEND_CALLS)
    result = {
        "_schema_version": "layer12-ablation.v1",
        "command": [Path(sys.executable).name, *sys.argv],
        "seeds": list(ablation_seeds),
        "variants": candidates,
        "variant_config_hashes": {
            name: config_hash(config)
            for name, config in candidates.items()
        },
        "solver_backend_proof": proof,
        "input_sha256": {
            "layer12_config": {
                "path": portable_path(base_path),
                "sha256": sha256_file(base_path),
                "bytes": base_path.stat().st_size,
            }
        },
        "summaries": summaries,
        "elapsed_sec": round(time.perf_counter() - started, 6),
        "runs": runs,
    }
    output = Path(args.output)
    if not output.is_absolute():
        output = TASK_ROOT / output
    save_result(output, result)
    print(json.dumps(summaries, ensure_ascii=False, indent=2))
    print(output)


if __name__ == "__main__":
    main()

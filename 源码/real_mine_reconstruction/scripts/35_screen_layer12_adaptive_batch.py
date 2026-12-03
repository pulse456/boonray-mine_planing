"""Reproduce the Layer12 adaptive micro-batch parameter screening."""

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
    save_result,
)
from src.stream_json import load_json
from src.solver_provenance import (
    backend_proof,
    instrument_and_verify_ortools,
    portable_path,
    sha256_file,
)


SCREENING_SEEDS = tuple(range(20260708, 20260713))
BACKEND_CALLS: Counter[str] = Counter()


def candidate_configs(base: dict[str, Any]) -> list[dict[str, Any]]:
    common = {
        **base,
        "congestion_value_weight": 0.35,
        "urgent_soc_margin_pct": 4.0,
        "urgent_max_wait_min": 0.2,
        "endgame_horizon_min": 120.0,
        "endgame_min_window_min": 0.15,
    }
    variants = [
        {
            "name": "layer12_adaptive_m3_c1p2",
            "adaptive_min_batch_size": 3,
            "adaptive_target_batch_size": 7,
            "coordination_value_truck_min": 1.2,
        },
        {
            "name": "layer12_adaptive_m4_c1p2",
            "adaptive_min_batch_size": 4,
            "adaptive_target_batch_size": 8,
            "coordination_value_truck_min": 1.2,
        },
        {
            "name": "layer12_adaptive_m2_c0p6",
            "adaptive_min_batch_size": 2,
            "adaptive_target_batch_size": 6,
            "coordination_value_truck_min": 0.6,
        },
    ]
    return [{**common, **variant} for variant in variants]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        default="outputs/layer12_adaptive_microbatch_screening.json",
    )
    args = parser.parse_args()
    backend_base = instrument_and_verify_ortools(BACKEND_CALLS)
    base_path = TASK_ROOT / "configs" / "layer11_refined_loading_objective.json"
    base = load_json(
        base_path
    )
    runner = ExperimentRunner(TASK_ROOT)
    runs = []
    started = time.perf_counter()
    configs = candidate_configs(base)
    for config in configs:
        normalized = asdict(OpportunityCostBatchConfig.from_mapping(config))
        for seed in SCREENING_SEEDS:
            run = runner.run(
                "layer12_adaptive",
                truck_count=100,
                seed=seed,
                scenario=ScenarioConfig(),
                dispatch_config=config,
            )
            runs.append(
                {
                    "candidate": config["name"],
                    "config_hash": canonical_hash(normalized),
                    "seed": seed,
                    "kpi": run["kpi"],
                }
            )
            print(
                json.dumps(
                    {
                        "candidate": config["name"],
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
    for config in configs:
        items = [
            item["kpi"]
            for item in runs
            if item["candidate"] == config["name"]
        ]
        summaries[config["name"]] = {
            "safe": all(
                item["hard_constraint_violations"] == 0
                and item["low_soc_events"] == 0
                and item["unreturned_trucks"] == 0
                for item in items
            ),
            "total_tons_mean": statistics.mean(
                item["total_tons"] for item in items
            ),
            "truck_queue_min_mean": statistics.mean(
                item["truck_queue_min"] for item in items
            ),
            "dispatch_hold_min_mean": statistics.mean(
                item["dispatch_hold_min"] for item in items
            ),
        }
    selected = min(
        summaries,
        key=lambda name: (
            not summaries[name]["safe"],
            -summaries[name]["total_tons_mean"],
            summaries[name]["truck_queue_min_mean"],
            summaries[name]["dispatch_hold_min_mean"],
        ),
    )
    proof = backend_proof(backend_base, BACKEND_CALLS)
    result = {
        "_schema_version": "layer12-screening.v1",
        "command": [Path(sys.executable).name, *sys.argv],
        "selection_rule": [
            "safe",
            "maximum total_tons",
            "minimum truck_queue_min",
            "minimum dispatch_hold_min",
        ],
        "screening_seeds": list(SCREENING_SEEDS),
        "candidate_configs": configs,
        "summaries": summaries,
        "selected": selected,
        "solver_backend_proof": proof,
        "input_sha256": {
            "layer11_config": {
                "path": portable_path(base_path),
                "sha256": sha256_file(base_path),
                "bytes": base_path.stat().st_size,
            }
        },
        "elapsed_sec": round(time.perf_counter() - started, 6),
        "runs": runs,
    }
    output = Path(args.output)
    if not output.is_absolute():
        output = TASK_ROOT / output
    save_result(output, result)
    print(json.dumps({"selected": selected, "summaries": summaries}, indent=2))
    print(output)


if __name__ == "__main__":
    main()

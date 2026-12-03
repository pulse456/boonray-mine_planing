"""Validate Layer12 adaptive micro-batching on paired holdout seeds."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from collections import Counter

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import (
    ExperimentProtocol,
    ExperimentRunner,
    ScenarioConfig,
    save_result,
)
from src.stream_json import load_json
from src.solver_provenance import (
    backend_proof,
    instrument_and_verify_ortools,
    portable_path,
    sha256_file,
)

BACKEND_CALLS: Counter[str] = Counter()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Paired validation of Rolling, Layer11 and Layer12."
    )
    parser.add_argument("--truck-count", type=int, default=100)
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument(
        "--seed-start",
        type=int,
        default=20260801,
        help="Holdout seed start; defaults do not overlap Layer12 screening.",
    )
    parser.add_argument(
        "--output",
        default="outputs/layer12_adaptive_microbatch_validation.json",
    )
    parser.add_argument("--include-events", action="store_true")
    args = parser.parse_args()
    backend_base = instrument_and_verify_ortools(BACKEND_CALLS)

    layer11_path = TASK_ROOT / "configs" / "layer11_refined_loading_objective.json"
    layer12_path = TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json"
    layer11 = load_json(layer11_path)
    layer12 = load_json(layer12_path)
    screening = set(layer12.get("screening_seeds", []))
    holdout = tuple(args.seed_start + idx for idx in range(args.seeds))
    overlap = screening.intersection(holdout)
    if overlap:
        raise ValueError(
            f"holdout seeds overlap Layer12 screening seeds: {sorted(overlap)}"
        )

    protocol = ExperimentProtocol(
        name="layer12_adaptive_microbatch_holdout",
        truck_count=args.truck_count,
        seeds=holdout,
        scenario=ScenarioConfig(),
        policies=("rolling", "layer11_refined", "layer12_adaptive"),
    )
    result = ExperimentRunner(TASK_ROOT).run_protocol(
        protocol,
        dispatch_configs={
            "layer11_refined": layer11,
            "layer12_adaptive": layer12,
        },
        include_events=args.include_events,
    )
    result["command"] = [Path(sys.executable).name, *sys.argv]
    result["solver_backend_proof"] = backend_proof(backend_base, BACKEND_CALLS)
    result["input_sha256"] = {
        "layer11_config": {
            "path": portable_path(layer11_path),
            "sha256": sha256_file(layer11_path),
            "bytes": layer11_path.stat().st_size,
        },
        "layer12_config": {
            "path": portable_path(layer12_path),
            "sha256": sha256_file(layer12_path),
            "bytes": layer12_path.stat().st_size,
        },
    }
    output = Path(args.output)
    if not output.is_absolute():
        output = TASK_ROOT / output
    save_result(output, result)
    print(
        json.dumps(
            {
                "summaries": result["summaries"],
                "layer12_vs_layer11": result["paired_deltas"][
                    "layer12_adaptive_vs_layer11_refined"
                ],
                "acceptance": result["acceptance"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(output)


if __name__ == "__main__":
    main()

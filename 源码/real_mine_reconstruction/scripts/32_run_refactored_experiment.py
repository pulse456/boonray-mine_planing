"""Run the versioned normal-operation experiment interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import (
    ExperimentProtocol,
    ExperimentRunner,
    ScenarioConfig,
    save_result,
)
from src.stream_json import load_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Run refactored mine-dispatch experiments.")
    parser.add_argument("--truck-count", type=int, default=100)
    parser.add_argument("--seeds", type=int, default=1)
    parser.add_argument(
        "--seed-start",
        type=int,
        default=20260708,
        help="First common-random-number seed.",
    )
    parser.add_argument(
        "--policies",
        nargs="+",
        default=["rolling", "layer11_refined"],
    )
    parser.add_argument(
        "--legacy-deterministic",
        action="store_true",
        help="Disable new hard constraints and loading-time variation.",
    )
    parser.add_argument(
        "--include-events",
        action="store_true",
        help="Embed the structured EventPool log in each run result.",
    )
    parser.add_argument(
        "--output",
        default="outputs/refactored_policy_comparison.json",
    )
    args = parser.parse_args()

    scenario = (
        ScenarioConfig.legacy_deterministic()
        if args.legacy_deterministic
        else ScenarioConfig()
    )
    protocol = ExperimentProtocol(
        name="refactored_policy_comparison",
        truck_count=args.truck_count,
        seeds=tuple(args.seed_start + idx for idx in range(args.seeds)),
        scenario=scenario,
        policies=tuple(args.policies),
    )
    refined = load_json(
        TASK_ROOT / "configs" / "layer11_refined_loading_objective.json"
    )
    layer12_path = TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json"
    layer12 = load_json(layer12_path) if layer12_path.exists() else {}
    runner = ExperimentRunner(TASK_ROOT)
    result = runner.run_protocol(
        protocol,
        dispatch_configs={
            "layer11_refined": refined,
            "layer12": layer12,
            "layer12_adaptive": layer12,
        },
        include_events=args.include_events,
    )
    output = TASK_ROOT / args.output
    save_result(output, result)
    print(json.dumps(result["summaries"], ensure_ascii=False, indent=2))
    print(output)


if __name__ == "__main__":
    main()

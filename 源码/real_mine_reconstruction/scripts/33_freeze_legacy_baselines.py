"""Freeze deterministic compatibility baselines for 20/50/100 trucks."""

from __future__ import annotations

import argparse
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
    parser = argparse.ArgumentParser(
        description="Regenerate versioned, deterministic legacy baselines."
    )
    parser.add_argument(
        "--truck-counts",
        type=int,
        nargs="+",
        default=[20, 50, 100],
    )
    parser.add_argument("--seed", type=int, default=20260708)
    args = parser.parse_args()

    runner = ExperimentRunner(TASK_ROOT)
    refined = load_json(
        TASK_ROOT / "configs" / "layer11_refined_loading_objective.json"
    )
    for truck_count in args.truck_counts:
        protocol = ExperimentProtocol(
            name="legacy_compatibility_baseline",
            truck_count=truck_count,
            seeds=(args.seed,),
            scenario=ScenarioConfig.legacy_deterministic(),
            policies=("basic", "rolling", "layer11_refined"),
        )
        result = runner.run_protocol(
            protocol,
            dispatch_configs={"layer11_refined": refined},
        )
        output = (
            TASK_ROOT
            / "outputs"
            / f"refactored_legacy_baseline_{truck_count}.json"
        )
        save_result(output, result)
        print(output)


if __name__ == "__main__":
    main()

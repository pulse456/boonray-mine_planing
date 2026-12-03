"""Record the time-zero action composition under pruned and expanded MCF graphs."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import ExperimentRunner, ScenarioConfig, canonical_hash, save_result  # noqa: E402
from src.stream_json import load_json  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=20261101)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    base = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    adaptive = load_json(TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json")
    variants = {
        "pruned": {"top_k_transport": 12, "top_k_swap": 8},
        "expanded": {"top_k_transport": 1000, "top_k_swap": 1000},
    }
    policies = {
        "fixed_0p050": ("layer11_refined", {**base, "batch_window_min": 0.05}),
        "zero_wait": ("layer11_refined", {**base, "batch_window_min": 0.0}),
        "adaptive": ("layer12_adaptive", adaptive),
    }

    runner = ExperimentRunner(TASK_ROOT)
    records = []
    for variant, graph in variants.items():
        for policy_label, (policy_name, policy_config) in policies.items():
            config = {**policy_config, **graph, "name": f"initial_epoch_{variant}_{policy_label}"}
            result = runner.run(
                policy_name,
                truck_count=100,
                seed=args.seed,
                scenario=ScenarioConfig(),
                dispatch_config=config,
                include_events=True,
            )
            assignments = [
                event for event in result["events"]
                if event.get("event_type") == "dispatch_assignment"
                and abs(float(event.get("time_min", -1.0))) <= 1e-12
            ]
            actions = Counter(event["data"]["kind"] for event in assignments)
            batches = Counter(event["batch_id"] for event in assignments)
            if len(assignments) != 100 or sorted(batches.values()) != [20, 20, 20, 20, 20]:
                raise RuntimeError("unexpected time-zero partition")
            records.append({
                "graph_variant": variant,
                "policy": policy_label,
                "config_hash": canonical_hash(config),
                "time_zero_request_count": len(assignments),
                "time_zero_action_counts": dict(sorted(actions.items())),
                "time_zero_batch_sizes": dict(sorted(batches.items())),
            })
            print(json.dumps(records[-1], sort_keys=True), flush=True)

    save_result(args.output, {
        "_schema_version": "initial-epoch-diagnostic.v1",
        "description": (
            "Post-review deterministic diagnostic of the simultaneous time-zero epoch; "
            "not an additional inferential comparison."
        ),
        "seed_label": args.seed,
        "initial_soc_pattern_pct": [94.0, 95.5, 97.0, 98.5],
        "configured_max_batch_size": 20,
        "records": records,
    })


if __name__ == "__main__":
    main()

"""Re-run the Basic rule on the Table-8 stress seeds with the current code.

Produces the diagnostic Basic* column for the revised Table 8 so that every
entry in the table comes from the same frozen simulator version.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import ExperimentRunner, mean_ci95  # noqa: E402


def _load_stress_module():
    spec = importlib.util.spec_from_file_location(
        "stress42", TASK_ROOT / "scripts" / "42_run_random_event_stress_test.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


stress = _load_stress_module()
SEEDS = tuple(range(20260901, 20260921))


def worker(payload: tuple[str, int]) -> dict:
    profile, seed = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = stress.generate_risk_scenario(
        profile, replicate=SEEDS.index(seed) + 1, seed=seed, truck_count=100
    )
    output = runner.run("basic", truck_count=100, seed=seed, scenario=scenario)
    kpi = output["kpi"]
    return {
        "profile": profile,
        "seed": seed,
        "total_tons": float(kpi["total_tons"]),
        "safe": (
            int(kpi["hard_constraint_violations"]) == 0
            and int(kpi["low_soc_events"]) == 0
            and int(kpi["unreturned_trucks"]) == 0
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    jobs = [(profile, seed) for profile in stress.PROFILE_ORDER for seed in SEEDS]
    runs = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(worker, job) for job in jobs]
        for future in as_completed(futures):
            runs.append(future.result())
    summaries = {}
    for profile in stress.PROFILE_ORDER:
        items = [item for item in runs if item["profile"] == profile]
        summaries[profile] = {
            "tons": mean_ci95(item["total_tons"] for item in items),
            "safe_rate": round(statistics.mean(item["safe"] for item in items), 6),
        }
    payload = {
        "_schema_version": "layer12-basic-rule-table8-rerun.v1",
        "metadata": {"truck_count": 100, "seeds": list(SEEDS)},
        "summaries": summaries,
        "runs": sorted(runs, key=lambda item: (item["profile"], item["seed"])),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({p: round(s["tons"]["mean"]) for p, s in summaries.items()}))


if __name__ == "__main__":
    main()

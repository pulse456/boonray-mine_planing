"""Re-run the Table-8 random-event stress test with the DR-SS-AMBC policy.

Uses the ORIGINAL Table-8 seeds (20260901-20260920) and the same four risk
profiles so the new policy column is directly comparable with the published
table.  Policies: Rolling, fixed 2.1-min MCF, fixed 0.050-min MCF (primary
baseline), fixed 0.430-min MCF (window-matched control), and the trained
layer12_robust policy.  Everything is paired per seed and profile.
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
TABLE8_SEEDS = tuple(range(20260901, 20260921))
POLICIES = ("rolling", "layer11_refined", "fixed_0p050", "fixed_0p430", "layer12_robust")
POLICY_LABELS = {
    "rolling": "Rolling",
    "layer11_refined": "Fixed MCF (2.1 min)",
    "fixed_0p050": "Fixed MCF (0.050 min)",
    "fixed_0p430": "Fixed MCF (0.430 min)",
    "layer12_robust": "DR-SS-AMBC (robust)",
}


def safe(kpi: dict[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
    )


def run_worker(payload: tuple[str, str, int, dict[str, Any] | None]) -> dict[str, Any]:
    policy, profile, seed, config = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = stress.generate_risk_scenario(
        profile, replicate=TABLE8_SEEDS.index(seed) + 1, seed=seed, truck_count=100
    )
    runner_policy = "layer11_refined" if policy.startswith("fixed_") else policy
    output = runner.run(
        runner_policy,
        truck_count=100,
        seed=seed,
        scenario=scenario,
        dispatch_config=config,
    )
    kpi = output["kpi"]
    return {
        "policy": policy,
        "profile": profile,
        "seed": seed,
        "total_tons": float(kpi["total_tons"]),
        "truck_queue_min": float(kpi["truck_queue_min"]),
        "minimum_soc_pct": float(kpi["minimum_soc_pct"]),
        "realized_risk_event_count": int(kpi["realized_risk_event_count"]),
        "safe": safe(kpi),
    }


def paired(treatment: list[dict[str, Any]], baseline: list[dict[str, Any]], key: str = "total_tons") -> dict[str, float]:
    other = {item["seed"]: item for item in baseline}
    return mean_ci95(
        item[key] - other[item["seed"]][key] for item in treatment
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/layer12_robust_trained.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", default="docs/layer12_table8_robust_rerun.md")
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    args = parser.parse_args()

    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = TASK_ROOT / config_path
    robust = load_json(config_path)
    layer11 = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    fixed_0p050 = {**layer11, "name": "table8_fixed_0p050", "batch_window_min": 0.05}
    fixed_0p430 = {**layer11, "name": "table8_fixed_0p430", "batch_window_min": 0.43}
    configs = {
        "rolling": None,
        "layer11_refined": layer11,
        "fixed_0p050": fixed_0p050,
        "fixed_0p430": fixed_0p430,
        "layer12_robust": robust,
    }

    started = time.perf_counter()
    jobs = [
        (policy, profile, seed, configs[policy])
        for profile in stress.PROFILE_ORDER
        for seed in TABLE8_SEEDS
        for policy in POLICIES
    ]
    runs: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(run_worker, job) for job in jobs]
        for future in as_completed(futures):
            runs.append(future.result())

    profiles = list(stress.PROFILE_ORDER)
    by_cell: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in runs:
        by_cell.setdefault((item["profile"], item["policy"]), []).append(item)

    summaries: dict[str, Any] = {}
    for profile in profiles:
        per_policy = {
            policy: {
                "tons": mean_ci95(
                    item["total_tons"] for item in by_cell[(profile, policy)]
                ),
                "safe_rate": round(
                    statistics.mean(item["safe"] for item in by_cell[(profile, policy)]), 6
                ),
                "minimum_soc_pct_mean": round(
                    statistics.mean(
                        item["minimum_soc_pct"] for item in by_cell[(profile, policy)]
                    ),
                    3,
                ),
            }
            for policy in POLICIES
        }
        baseline = by_cell[(profile, "fixed_0p050")]
        deltas = {
            policy: paired(by_cell[(profile, policy)], baseline)
            for policy in POLICIES
            if policy != "fixed_0p050"
        }
        retention = {}
        if profile != "nominal":
            nominal_index = {
                policy_key: {
                    item["seed"]: item["total_tons"]
                    for item in by_cell[("nominal", policy_key)]
                }
                for policy_key in POLICIES
            }
            for policy_key in POLICIES:
                retention[policy_key] = mean_ci95(
                    item["total_tons"]
                    / max(1.0, nominal_index[policy_key][item["seed"]])
                    * 100.0
                    for item in by_cell[(profile, policy_key)]
                )
        summaries[profile] = {
            "policies": per_policy,
            "delta_vs_fixed_0p050": deltas,
            "retention_vs_nominal": retention,
        }

    payload = {
        "_schema_version": "layer12-table8-robust-rerun.v1",
        "description": (
            "Table-8 stress seeds re-run with the trained DR-SS-AMBC policy, "
            "paired per seed and profile against the fixed-window controls."
        ),
        "metadata": {
            "truck_count": 100,
            "seeds": list(TABLE8_SEEDS),
            "profiles": profiles,
            "policies": list(POLICIES),
            "config_path": str(config_path),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "python_hash_seed": int(os.environ.get("PYTHONHASHSEED", "-1")),
        },
        "summaries": summaries,
        "runs": sorted(runs, key=lambda item: (item["profile"], item["seed"], item["policy"])),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, payload)

    lines = [
        "# Table-8 重跑：DR-SS-AMBC vs 固定窗口控制（种子 20260901–20260920）",
        "",
        "| 工况 | Rolling | Fixed 2.1 | Fixed 0.050 | Fixed 0.430 | DR-SS-AMBC | Δ(robust−0.050) [CI95] |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for profile in profiles:
        block = summaries[profile]
        row = [f"{block['policies'][p]['tons']['mean']:,.0f}" for p in POLICIES]
        delta = block["delta_vs_fixed_0p050"]["layer12_robust"]
        lines.append(
            f"| {profile} | " + " | ".join(row) +
            f" | {delta['mean']:+,.0f} [{delta['ci95_low']:+,.0f}, {delta['ci95_high']:+,.0f}] |"
        )
    report = Path(args.report)
    if not report.is_absolute():
        report = TASK_ROOT / report
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "report": str(report),
                "robust_minus_fixed_0p050": {
                    profile: summaries[profile]["delta_vs_fixed_0p050"]["layer12_robust"]
                    for profile in profiles
                },
                "elapsed_sec": payload["metadata"]["elapsed_sec"],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()

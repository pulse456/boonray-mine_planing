"""Probe the empirical throughput ceiling of the existing policy family.

Runs a pool of timing policies (fixed windows, analytical SS-AMBC, learned
SS-AMBC) over the four random-event stress profiles on the Table-8 seeds and
reports, per profile: each policy's mean tonnage, paired deltas against the
0.050-min fixed window, the per-seed best-of-pool ("family oracle") band, and
the residual headroom of that oracle above the 0.050-min control.  The probe
uses no training and exists to size realistic improvement targets before any
new learner is built.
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

from src.experiment_runner import ExperimentRunner, ScenarioConfig, mean_ci95, save_result  # noqa: E402
from src.stream_json import load_json, write_json  # noqa: E402


def _load_stress_module():
    path = TASK_ROOT / "scripts" / "42_run_random_event_stress_test.py"
    spec = importlib.util.spec_from_file_location("stress42", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


stress = _load_stress_module()

PROBE_SEEDS = tuple(range(20260901, 20260921))
WINDOW_GRID = (0.0, 0.025, 0.05, 0.075, 0.10, 0.20, 0.43)
RUNNER: ExperimentRunner | None = None


def policy_pool() -> dict[str, tuple[str, dict[str, Any] | None]]:
    layer11 = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    analytical = load_json(TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json")
    learned = load_json(TASK_ROOT / "configs" / "layer12_learned_active.json")
    pool: dict[str, tuple[str, dict[str, Any] | None]] = {}
    for window in WINDOW_GRID:
        label = "zero_wait" if window == 0.0 else f"fixed_{int(round(window * 1000)):03d}"
        config = dict(layer11)
        config["name"] = f"headroom_{label}"
        config["batch_window_min"] = window
        pool[label] = ("layer11_refined", config)
    pool["analytical"] = ("layer12_adaptive", analytical)
    pool["learned_active"] = ("layer12_learned", learned)
    return pool


def run_cell(payload: tuple[str, str, dict[str, Any] | None, str, int, int, int]) -> dict[str, Any]:
    label, policy_key, config, profile, replicate, seed, truck_count = payload
    global RUNNER
    if RUNNER is None:
        RUNNER = ExperimentRunner(TASK_ROOT)
    scenario = stress.generate_risk_scenario(
        profile, replicate=replicate, seed=seed, truck_count=truck_count
    )
    output = RUNNER.run(
        policy_key,
        truck_count=truck_count,
        seed=seed,
        scenario=scenario,
        dispatch_config=config,
    )
    kpi = output["kpi"]
    return {
        "label": label,
        "profile": profile,
        "seed": seed,
        "total_tons": float(kpi["total_tons"]),
        "decision_time_total_ms": float(kpi["decision_time_total_ms"]),
        "dispatch_hold_min": float(kpi["dispatch_hold_min"]),
        "safe": bool(
            int(kpi["hard_constraint_violations"]) == 0
            and int(kpi["low_soc_events"]) == 0
            and int(kpi["unreturned_trucks"]) == 0
        ),
    }


def paired_delta(
    treatment: list[dict[str, Any]], baseline: dict[int, dict[str, Any]]
) -> dict[str, float]:
    return mean_ci95(
        item["total_tons"] - baseline[item["seed"]]["total_tons"] for item in treatment
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truck-count", type=int, default=100)
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument("--output", default="outputs/layer12_headroom_probe_20260901_20260920.json")
    args = parser.parse_args()

    pool = policy_pool()
    started = time.perf_counter()
    jobs = []
    for replicate, seed in enumerate(PROBE_SEEDS, start=1):
        for profile in stress.PROFILE_ORDER:
            for label, (policy_key, config) in pool.items():
                jobs.append((label, policy_key, config, profile, replicate, seed, args.truck_count))

    runs: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(run_cell, job) for job in jobs]
        for future in as_completed(futures):
            item = future.result()
            runs.append(item)

    profiles = list(stress.PROFILE_ORDER)
    labels = list(pool)
    by_cell: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in runs:
        by_cell.setdefault((item["profile"], item["label"]), []).append(item)

    summaries: dict[str, Any] = {}
    for profile in profiles:
        per_label = {
            label: {
                "tons": mean_ci95(item["total_tons"] for item in by_cell[(profile, label)]),
                "safe_rate": round(
                    sum(item["safe"] for item in by_cell[(profile, label)])
                    / len(by_cell[(profile, label)]),
                    6,
                ),
            }
            for label in labels
        }
        baseline = {item["seed"]: item for item in by_cell[(profile, "fixed_050")]}
        deltas = {
            label: paired_delta(by_cell[(profile, label)], baseline)
            for label in labels
            if label != "fixed_050"
        }
        seed_index: dict[int, dict[str, float]] = {}
        for item in by_cell[(profile, "fixed_050")]:
            seed_index[item["seed"]] = {}
        for label in labels:
            for item in by_cell[(profile, label)]:
                seed_index[item["seed"]][label] = item["total_tons"]
        oracle = {
            seed: max(per_label_tons.values()) for seed, per_label_tons in seed_index.items()
        }
        oracle_best_label = {
            seed: max(per_label_tons, key=per_label_tons.get)
            for seed, per_label_tons in seed_index.items()
        }
        summaries[profile] = {
            "policy_means": per_label,
            "paired_delta_vs_fixed_050": deltas,
            "family_oracle": {
                "tons": mean_ci95(oracle.values()),
                "best_label_counts": {
                    label: sum(1 for value in oracle_best_label.values() if value == label)
                    for label in labels
                },
            },
            "headroom_oracle_minus_fixed_050": mean_ci95(
                value - baseline[seed]["total_tons"] for seed, value in oracle.items()
            ),
        }

    payload = {
        "_schema_version": "layer12-headroom-probe.v1",
        "description": (
            "Empirical ceiling of the existing timing-policy family on the Table-8 "
            "stress seeds; no training involved."
        ),
        "metadata": {
            "truck_count": args.truck_count,
            "seeds": list(PROBE_SEEDS),
            "window_grid": list(WINDOW_GRID),
            "extra_policies": ["analytical", "learned_active"],
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "python_hash_seed": int(os.environ.get("PYTHONHASHSEED", "-1")),
        },
        "summaries": summaries,
        "runs": sorted(runs, key=lambda item: (item["profile"], item["seed"], item["label"])),
    }
    output = Path(args.output)
    if not output.is_absolute():
        output = TASK_ROOT / output
    write_json(output, payload)

    lines = [
        "# 策略族上限探测（Phase 0）",
        "",
        f"- 种子：{PROBE_SEEDS[0]}–{PROBE_SEEDS[-1]}（Table-8 同款），工况：{profiles}",
        f"- 策略池：固定窗 {list(WINDOW_GRID)} + analytical + learned_active",
        "",
        "| 工况 | fixed_0.050 | 族内最优策略均值 | 事后逐种子最优(oracle) | oracle − fixed_0.050 (CI95) |",
        "|---|---:|---:|---:|---:|",
    ]
    for profile in profiles:
        block = summaries[profile]
        fixed = block["policy_means"]["fixed_050"]["tons"]["mean"]
        best_label = max(
            labels, key=lambda label: block["policy_means"][label]["tons"]["mean"]
        )
        best = block["policy_means"][best_label]["tons"]["mean"]
        head = block["headroom_oracle_minus_fixed_050"]
        lines.append(
            f"| {profile} | {fixed:,.0f} | {best:,.0f} ({best_label}) | "
            f"{block['family_oracle']['tons']['mean']:,.0f} | "
            f"{head['mean']:+,.0f} [{head['ci95_low']:+,.0f}, {head['ci95_high']:+,.0f}] |"
        )
    report = TASK_ROOT / "docs" / "layer12_headroom_probe.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "elapsed_sec": payload["metadata"]["elapsed_sec"]}, ensure_ascii=False))
    for profile in profiles:
        block = summaries[profile]
        head = block["headroom_oracle_minus_fixed_050"]
        print(
            f"{profile}: fixed_050={block['policy_means']['fixed_050']['tons']['mean']:.0f} "
            f"oracle_headroom={head['mean']:+.0f} [{head['ci95_low']:+.0f}, {head['ci95_high']:+.0f}]"
        )


if __name__ == "__main__":
    main()

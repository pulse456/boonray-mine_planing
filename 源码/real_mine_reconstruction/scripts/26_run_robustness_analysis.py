"""Run paired multi-scenario robustness experiments for thesis reporting."""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_support import (
    compact_kpi,
    generate_scenarios,
    paired_delta,
    run_auction_policy,
    run_rule_policy,
    summarize_policy,
)
from src.stream_json import load_json, write_json


def policy_definitions() -> dict[str, dict[str, Any]]:
    layer11 = load_json(TASK_ROOT / "outputs" / "layer11_literature_hybrid_refinement.json")
    return {
        "basic": {"kind": "rule", "policy": "basic", "label": "Basic Rule"},
        "rolling": {"kind": "rule", "policy": "rolling", "label": "Rolling Optimization"},
        "layer9": {
            "kind": "auction",
            "config": load_json(TASK_ROOT / "configs" / "layer9_best_100_truck_safe_objective.json"),
            "label": "Layer 9 safe55_guard",
        },
        "layer10": {
            "kind": "auction",
            "config": load_json(TASK_ROOT / "configs" / "layer10_best_ml_policy_objective.json"),
            "label": "Layer 10 ml_g0_02",
        },
        "layer11_balanced": {
            "kind": "auction",
            "config": layer11["best_hard_reward"]["config"],
            "label": "Layer 11 balanced (l11_batch_12)",
        },
        "layer11_production": {
            "kind": "auction",
            "config": layer11["best_zero_low_soc"]["config"],
            "label": "Layer 11 production (l11_batch_13)",
        },
    }


def run_job(
    policy_name: str,
    definition: dict[str, Any],
    scenario: dict[str, Any],
    truck_count: int,
    base_seed: int,
) -> dict[str, Any]:
    scenario_index = int(scenario["name"].split("_")[-1])
    seed = base_seed + scenario_index
    tag = f"{policy_name}_{scenario_index}"
    started = time.perf_counter()
    if definition["kind"] == "rule":
        kpi = run_rule_policy(definition["policy"], truck_count, scenario, seed, tag)
    else:
        kpi = run_auction_policy(definition["config"], truck_count, scenario, seed, tag)
    return {
        "policy": policy_name,
        "scenario_name": scenario["name"],
        "scenario": scenario,
        "seed": seed,
        "elapsed_sec": round(time.perf_counter() - started, 3),
        "kpi": compact_kpi(kpi),
    }


def write_report(result: dict[str, Any]) -> None:
    lines = [
        "# 多场景稳健性实验报告",
        "",
        "## 实验设计",
        "",
        f"- 配对场景数：{result['metadata']['scenario_count']}",
        f"- 车辆数：{result['metadata']['truck_count']}",
        "- 扰动变量：道路行驶时间、能耗、装载时间、卸载时间、换电服务时间和初始 SOC。",
        "- 所有策略在同一组场景和随机种子上运行，报告均值、样本标准差和95%置信区间。",
        "- 时间类 KPI 从班内轨迹逐段裁剪计算，并检查车辆时间线重叠和时间闭合误差。",
        "",
        "## 汇总",
        "",
        "| 策略 | 运量均值 t | 95% CI | 趟次均值 | 总排队均值 min | P95换电等待 min | 最低SOC均值 | 零低SOC率 | 时间线有效率 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, summary in result["summaries"].items():
        label = result["labels"][name]
        tons = summary["total_tons"]
        lines.append(
            f"| {label} | {tons['mean']:,.1f} | [{tons['ci95_low']:,.1f}, {tons['ci95_high']:,.1f}] | "
            f"{summary['completed_trips']['mean']:,.1f} | {summary['truck_queue_min']['mean']:,.1f} | "
            f"{summary['p95_swap_wait_min']['mean']:,.2f} | {summary['minimum_soc_pct']['mean']:,.2f} | "
            f"{summary['zero_low_soc_rate'] * 100:.1f}% | {summary['valid_timeline_rate'] * 100:.1f}% |"
        )
    lines.extend([
        "",
        "## 相对 Rolling 的配对差值",
        "",
        "正运量差表示优于 Rolling；负排队差表示排队更少。",
        "",
        "| 策略 | 运量差均值 t | 运量差95% CI | 总排队差 min | 换电排队差 min | 最低SOC差 |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for name, delta in result["paired_deltas_vs_rolling"].items():
        tons = delta["total_tons"]
        lines.append(
            f"| {result['labels'][name]} | {tons['mean']:+,.1f} | "
            f"[{tons['ci95_low']:+,.1f}, {tons['ci95_high']:+,.1f}] | "
            f"{delta['truck_queue_min']['mean']:+,.1f} | {delta['swap_queue_min']['mean']:+,.1f} | "
            f"{delta['minimum_soc_pct']['mean']:+.2f} |"
        )
    (TASK_ROOT / "docs" / "robustness_analysis.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run paired robustness experiments.")
    parser.add_argument("--scenarios", type=int, default=20)
    parser.add_argument("--truck-count", type=int, default=100)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=20260714)
    args = parser.parse_args()

    started = time.perf_counter()
    scenarios = generate_scenarios(args.scenarios, args.seed)
    definitions = policy_definitions()
    results: list[dict[str, Any]] = []
    jobs = [
        (name, definition, scenario)
        for scenario in scenarios
        for name, definition in definitions.items()
    ]
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {
            executor.submit(run_job, name, definition, scenario, args.truck_count, args.seed): (name, scenario["name"])
            for name, definition, scenario in jobs
        }
        for future in as_completed(futures):
            item = future.result()
            results.append(item)
            print(json.dumps({
                "policy": item["policy"],
                "scenario": item["scenario_name"],
                "total_tons": item["kpi"]["total_tons"],
                "queue_min": item["kpi"]["truck_queue_min"],
                "low_soc": item["kpi"]["low_soc_events"],
                "overlap_min": item["kpi"]["timeline_overlap_min"],
            }, ensure_ascii=False))

    results.sort(key=lambda item: (item["policy"], item["scenario_name"]))
    by_policy = {
        name: [item for item in results if item["policy"] == name]
        for name in definitions
    }
    summaries = {name: summarize_policy(items) for name, items in by_policy.items()}
    rolling = by_policy["rolling"]
    deltas = {
        name: paired_delta(items, rolling)
        for name, items in by_policy.items()
        if name not in {"basic", "rolling"}
    }
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "scenario_count": args.scenarios,
            "truck_count": args.truck_count,
            "base_seed": args.seed,
            "workers": args.workers,
            "paired_design": True,
            "kpi_accounting_version": "trace_clipped_v2",
        },
        "labels": {name: definition["label"] for name, definition in definitions.items()},
        "scenarios": scenarios,
        "summaries": summaries,
        "paired_deltas_vs_rolling": deltas,
        "runs": results,
    }
    write_json(TASK_ROOT / "outputs" / "robustness_analysis.json", result)
    write_report(result)
    print(json.dumps({"summaries": summaries, "elapsed_sec": result["metadata"]["elapsed_sec"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

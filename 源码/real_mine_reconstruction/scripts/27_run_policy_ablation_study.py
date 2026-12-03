"""Run paired policy-component ablations around the balanced Layer 11 policy."""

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

from src.experiment_support import compact_kpi, generate_scenarios, paired_delta, run_auction_policy, summarize_policy
from src.stream_json import load_json, write_json


def ablation_definitions() -> dict[str, dict[str, Any]]:
    layer11 = load_json(TASK_ROOT / "outputs" / "layer11_literature_hybrid_refinement.json")
    full = dict(layer11["best_hard_reward"]["config"])

    def variant(name: str, label: str, **changes: Any) -> dict[str, Any]:
        config = dict(full)
        config.update(changes)
        config["name"] = name
        return {"label": label, "config": config}

    return {
        "full": {"label": "完整平衡策略", "config": full},
        "no_payload_reward": variant(
            "ablate_payload", "去除大载重奖励", payload_reward_weight=0.0
        ),
        "no_loading_balance": variant(
            "ablate_loading_balance",
            "去除装载均衡与重复任务惩罚",
            shovel_balance_weight=0.0,
            duplicate_penalty_weight=0.0,
        ),
        "no_station_balance": variant(
            "ablate_station_balance", "去除换电站负载均衡", station_balance_weight=0.0
        ),
        "no_arrival_soc_guard": variant(
            "ablate_arrival_soc_guard",
            "去除换电到站SOC保护",
            swap_arrival_safety_soc=0.0,
            swap_safety_penalty_weight=0.0,
        ),
        "no_queue_cost": variant(
            "ablate_queue_cost",
            "去除装载与换电等待成本",
            load_wait_weight=0.0,
            swap_wait_weight=0.0,
        ),
        "sequential_clearing": variant(
            "ablate_batch_clearing",
            "退化为逐车清算",
            batch_window_min=0.0,
            max_batch_size=1,
        ),
    }


def run_job(
    name: str,
    definition: dict[str, Any],
    scenario: dict[str, Any],
    truck_count: int,
    base_seed: int,
) -> dict[str, Any]:
    scenario_index = int(scenario["name"].split("_")[-1])
    seed = base_seed + scenario_index
    started = time.perf_counter()
    kpi = run_auction_policy(
        definition["config"],
        truck_count,
        scenario,
        seed,
        f"ablation_{name}_{scenario_index}",
    )
    return {
        "ablation": name,
        "scenario_name": scenario["name"],
        "scenario": scenario,
        "seed": seed,
        "elapsed_sec": round(time.perf_counter() - started, 3),
        "kpi": compact_kpi(kpi),
    }


def write_report(result: dict[str, Any]) -> None:
    lines = [
        "# Layer 11 策略组件消融实验",
        "",
        "## 设计说明",
        "",
        "以综合目标最优的 `l11_batch_12` 为完整策略，在相同扰动场景上逐项关闭策略组件。",
        "搜索算法本身不直接参与在线决策，因此本报告消融的是最终策略中可执行的机制，而不是简单删除搜索阶段名称。",
        "",
        "## 配对实验结果",
        "",
        "| 变体 | 运量均值 t | 相对完整策略 t | 总排队均值 min | 排队差 min | P95换电等待 min | 最低SOC | 零低SOC率 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, summary in result["summaries"].items():
        if name == "full":
            tons_delta = 0.0
            queue_delta = 0.0
        else:
            tons_delta = result["paired_deltas_vs_full"][name]["total_tons"]["mean"]
            queue_delta = result["paired_deltas_vs_full"][name]["truck_queue_min"]["mean"]
        lines.append(
            f"| {result['labels'][name]} | {summary['total_tons']['mean']:,.1f} | {tons_delta:+,.1f} | "
            f"{summary['truck_queue_min']['mean']:,.1f} | {queue_delta:+,.1f} | "
            f"{summary['p95_swap_wait_min']['mean']:,.2f} | {summary['minimum_soc_pct']['mean']:,.2f} | "
            f"{summary['zero_low_soc_rate'] * 100:.1f}% |"
        )
    lines.extend([
        "",
        "## 解释规则",
        "",
        "- 若运量差的95%置信区间不跨0，可认为该组件对运量有稳定贡献。",
        "- 若排队差为正，表示移除该组件后排队增加，原组件具有减排队作用。",
        "- 若零低SOC率下降或最低SOC明显降低，表示该组件承担安全作用。",
        "- 所有时间线有效率必须为100%，否则该组结果不能进入论文结论。",
    ])
    (TASK_ROOT / "docs" / "layer11_policy_ablation.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run paired Layer 11 component ablations.")
    parser.add_argument("--scenarios", type=int, default=12)
    parser.add_argument("--truck-count", type=int, default=100)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=20260714)
    args = parser.parse_args()

    started = time.perf_counter()
    scenarios = generate_scenarios(args.scenarios, args.seed)
    definitions = ablation_definitions()
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {
            executor.submit(run_job, name, definition, scenario, args.truck_count, args.seed): (name, scenario["name"])
            for scenario in scenarios
            for name, definition in definitions.items()
        }
        for future in as_completed(futures):
            item = future.result()
            results.append(item)
            print(json.dumps({
                "ablation": item["ablation"],
                "scenario": item["scenario_name"],
                "total_tons": item["kpi"]["total_tons"],
                "queue_min": item["kpi"]["truck_queue_min"],
                "low_soc": item["kpi"]["low_soc_events"],
                "overlap_min": item["kpi"]["timeline_overlap_min"],
            }, ensure_ascii=False))

    results.sort(key=lambda item: (item["ablation"], item["scenario_name"]))
    by_ablation = {
        name: [item for item in results if item["ablation"] == name]
        for name in definitions
    }
    full = by_ablation["full"]
    summaries = {name: summarize_policy(items) for name, items in by_ablation.items()}
    deltas = {
        name: paired_delta(items, full)
        for name, items in by_ablation.items()
        if name != "full"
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
            "baseline": "l11_batch_12",
            "kpi_accounting_version": "trace_clipped_v2",
        },
        "labels": {name: definition["label"] for name, definition in definitions.items()},
        "configs": {name: definition["config"] for name, definition in definitions.items()},
        "scenarios": scenarios,
        "summaries": summaries,
        "paired_deltas_vs_full": deltas,
        "runs": results,
    }
    write_json(TASK_ROOT / "outputs" / "layer11_policy_ablation.json", result)
    write_report(result)
    print(json.dumps({"summaries": summaries, "elapsed_sec": result["metadata"]["elapsed_sec"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

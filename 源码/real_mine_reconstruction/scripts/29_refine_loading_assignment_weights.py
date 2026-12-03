"""Refine shovel-balance and duplicate-task weights with held-out validation."""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_support import (
    compact_kpi,
    generate_scenarios,
    mean_ci95,
    paired_delta,
    run_auction_policy,
    run_rule_policy,
    summarize_policy,
)
from src.centralized_dispatcher import CentralizedDispatchConfig
from src.experiment_runner import canonical_hash
from src.stream_json import load_json, write_json


SHOVEL_BALANCE_VALUES = [0.0, 0.04, 0.08, 0.1568]
DUPLICATE_PENALTY_VALUES = [0.0, 0.4, 0.8, 1.4021]


def thesis_reward(kpi: dict[str, Any]) -> float:
    """Historical reporting score; feasibility is handled lexicographically."""
    return (
        float(kpi["total_tons"])
        - 0.03 * float(kpi["truck_queue_min"])
        - 0.06 * float(kpi["swap_queue_min"])
    )


def base_config() -> dict[str, Any]:
    layer11 = load_json(TASK_ROOT / "outputs" / "layer11_literature_hybrid_refinement.json")
    return dict(layer11["best_hard_reward"]["config"])


def candidate_configs() -> dict[str, dict[str, Any]]:
    base = base_config()
    configs = {}
    for shovel_weight in SHOVEL_BALANCE_VALUES:
        for duplicate_weight in DUPLICATE_PENALTY_VALUES:
            name = f"sb_{shovel_weight:.4f}_dp_{duplicate_weight:.4f}".replace(".", "p")
            config = dict(base)
            config.update({
                "name": name,
                "shovel_balance_weight": shovel_weight,
                "duplicate_penalty_weight": duplicate_weight,
            })
            configs[name] = config
    return configs


def run_auction_job(
    name: str,
    config: dict[str, Any],
    scenario: dict[str, Any],
    truck_count: int,
    seed_base: int,
    phase: str,
) -> dict[str, Any]:
    scenario_index = int(scenario["name"].split("_")[-1])
    seed = seed_base + scenario_index
    started = time.perf_counter()
    kpi = run_auction_policy(
        config,
        truck_count,
        scenario,
        seed,
        f"refine_{phase}_{name}_{scenario_index}",
    )
    compact = compact_kpi(kpi)
    compact["thesis_reward"] = round(thesis_reward(compact), 6)
    return {
        "policy": name,
        "scenario_name": scenario["name"],
        "scenario": scenario,
        "seed": seed,
        "elapsed_sec": round(time.perf_counter() - started, 3),
        "kpi": compact,
    }


def run_rolling_job(
    scenario: dict[str, Any],
    truck_count: int,
    seed_base: int,
) -> dict[str, Any]:
    scenario_index = int(scenario["name"].split("_")[-1])
    seed = seed_base + scenario_index
    started = time.perf_counter()
    kpi = run_rule_policy("rolling", truck_count, scenario, seed, f"refine_holdout_rolling_{scenario_index}")
    compact = compact_kpi(kpi)
    compact["thesis_reward"] = round(thesis_reward(compact), 6)
    return {
        "policy": "rolling",
        "scenario_name": scenario["name"],
        "scenario": scenario,
        "seed": seed,
        "elapsed_sec": round(time.perf_counter() - started, 3),
        "kpi": compact,
    }


def summarize(items: list[dict[str, Any]]) -> dict[str, Any]:
    summary = summarize_policy(items)
    summary["thesis_reward"] = mean_ci95(item["kpi"]["thesis_reward"] for item in items)
    return summary


def reward_delta(items: list[dict[str, Any]], baseline: list[dict[str, Any]]) -> dict[str, float]:
    baseline_by_scenario = {item["scenario_name"]: item for item in baseline}
    return mean_ci95(
        item["kpi"]["thesis_reward"]
        - baseline_by_scenario[item["scenario_name"]]["kpi"]["thesis_reward"]
        for item in items
    )


def evaluate_screening(
    configs: dict[str, dict[str, Any]],
    scenarios: list[dict[str, Any]],
    truck_count: int,
    workers: int,
    seed: int,
) -> list[dict[str, Any]]:
    results = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = {
            executor.submit(run_auction_job, name, config, scenario, truck_count, seed, "screen"): (name, scenario["name"])
            for scenario in scenarios
            for name, config in configs.items()
        }
        for future in as_completed(futures):
            item = future.result()
            results.append(item)
            print(json.dumps({
                "phase": "screen",
                "policy": item["policy"],
                "scenario": item["scenario_name"],
                "tons": item["kpi"]["total_tons"],
                "reward": item["kpi"]["thesis_reward"],
            }, ensure_ascii=False), flush=True)
    return sorted(results, key=lambda item: (item["policy"], item["scenario_name"]))


def select_candidate(
    configs: dict[str, dict[str, Any]],
    screening_runs: list[dict[str, Any]],
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    summaries = {}
    for name in configs:
        items = [item for item in screening_runs if item["policy"] == name]
        summaries[name] = summarize(items)
    valid = [
        name for name, summary in summaries.items()
        if summary["zero_low_soc_rate"] == 1.0 and summary["valid_timeline_rate"] == 1.0
    ]
    if not valid:
        raise RuntimeError("no safe and time-valid screening candidate")
    best_name = min(
        valid,
        key=lambda name: (
            -summaries[name]["total_tons"]["mean"],
            summaries[name]["truck_queue_min"]["mean"],
            summaries[name]["swap_queue_min"]["mean"],
        ),
    )
    return best_name, configs[best_name], summaries


def evaluate_holdout(
    original: dict[str, Any],
    refined: dict[str, Any],
    scenarios: list[dict[str, Any]],
    truck_count: int,
    workers: int,
    seed: int,
) -> list[dict[str, Any]]:
    results = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = {}
        for scenario in scenarios:
            futures[executor.submit(run_rolling_job, scenario, truck_count, seed)] = ("rolling", scenario["name"])
            futures[executor.submit(
                run_auction_job, "original", original, scenario, truck_count, seed, "holdout"
            )] = ("original", scenario["name"])
            futures[executor.submit(
                run_auction_job, "refined", refined, scenario, truck_count, seed, "holdout"
            )] = ("refined", scenario["name"])
        for future in as_completed(futures):
            item = future.result()
            results.append(item)
            print(json.dumps({
                "phase": "holdout",
                "policy": item["policy"],
                "scenario": item["scenario_name"],
                "tons": item["kpi"]["total_tons"],
                "reward": item["kpi"]["thesis_reward"],
            }, ensure_ascii=False), flush=True)
    return sorted(results, key=lambda item: (item["policy"], item["scenario_name"]))


def write_report(result: dict[str, Any]) -> None:
    best_name = result["selection"]["candidate_name"]
    best_config = result["selection"]["candidate_config"]
    lines = [
        "# 装载分配权重拆分重标定报告",
        "",
        "## 实验设计",
        "",
        f"- 筛选：{result['metadata']['screening_scenario_count']}个配对场景，4×4二维因子设计。",
        f"- 留出验证：{result['metadata']['holdout_scenario_count']}个全新配对场景，不参与参数选择。",
        "- 选择目标：零低SOC、时间线有效前提下，最大化论文综合奖励。",
        "- 置信区间：配对 Student-t 95% CI。",
        "",
        "```text",
        "选择规则：硬约束与时间线有效优先，其次最大化总运量，再最小化总排队和换电排队；综合奖励只保留为历史对照指标。",
        "```",
        "",
        "## 筛选结果",
        "",
        f"最佳候选：`{best_name}`，`shovel_balance_weight={best_config['shovel_balance_weight']}`，"
        f"`duplicate_penalty_weight={best_config['duplicate_penalty_weight']}`。",
        f"独立留出接受判定：{'通过' if result['selection'].get('accepted_on_holdout') else '未通过'}。",
        "",
        "| 排名 | shovel balance | duplicate penalty | 平均运量 t | 平均总排队 min | 平均换电排队 min | 平均奖励 |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    ranked = sorted(
        result["screening_summaries"].items(),
        key=lambda item: item[1]["thesis_reward"]["mean"],
        reverse=True,
    )
    for idx, (name, summary) in enumerate(ranked, start=1):
        config = result["screening_configs"][name]
        lines.append(
            f"| {idx} | {config['shovel_balance_weight']:.4f} | {config['duplicate_penalty_weight']:.4f} | "
            f"{summary['total_tons']['mean']:,.1f} | {summary['truck_queue_min']['mean']:,.1f} | "
            f"{summary['swap_queue_min']['mean']:,.1f} | {summary['thesis_reward']['mean']:,.1f} |"
        )
    lines.extend([
        "",
        "## 独立留出验证",
        "",
        "| 策略 | 平均运量 t | 平均趟次 | 平均总排队 min | 平均换电排队 min | 最低SOC | 零低SOC率 | 平均奖励 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for name in ["rolling", "original", "refined"]:
        summary = result["holdout_summaries"][name]
        lines.append(
            f"| {result['holdout_labels'][name]} | {summary['total_tons']['mean']:,.1f} | "
            f"{summary['completed_trips']['mean']:,.2f} | {summary['truck_queue_min']['mean']:,.1f} | "
            f"{summary['swap_queue_min']['mean']:,.1f} | {summary['minimum_soc_pct']['mean']:.2f} | "
            f"{summary['zero_low_soc_rate'] * 100:.1f}% | {summary['thesis_reward']['mean']:,.1f} |"
        )
    delta = result["paired_deltas"]["refined_vs_original"]
    reward = result["reward_deltas"]["refined_vs_original"]
    lines.extend([
        "",
        "### 精炼策略相对原策略",
        "",
        f"- 运量差：{delta['total_tons']['mean']:+,.1f} t，95% CI "
        f"`[{delta['total_tons']['ci95_low']:+,.1f}, {delta['total_tons']['ci95_high']:+,.1f}]`。",
        f"- 总排队差：{delta['truck_queue_min']['mean']:+,.1f} min。",
        f"- 换电排队差：{delta['swap_queue_min']['mean']:+,.1f} min。",
        f"- 综合奖励差：{reward['mean']:+,.1f}，95% CI `[{reward['ci95_low']:+,.1f}, {reward['ci95_high']:+,.1f}]`。",
        "",
        "只有留出验证中的配对区间支持改进时，精炼配置才替换原配置。",
    ])
    (TASK_ROOT / "docs" / "loading_assignment_weight_refinement.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Refine loading assignment weights with held-out validation.")
    parser.add_argument("--screening-scenarios", type=int, default=8)
    parser.add_argument("--holdout-scenarios", type=int, default=20)
    parser.add_argument("--truck-count", type=int, default=100)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--screening-seed", type=int, default=20260720)
    parser.add_argument("--holdout-seed", type=int, default=20260721)
    args = parser.parse_args()

    started = time.perf_counter()
    configs = candidate_configs()
    screen_scenarios = generate_scenarios(args.screening_scenarios, args.screening_seed)
    screening_runs = evaluate_screening(
        configs, screen_scenarios, args.truck_count, args.workers, args.screening_seed
    )
    best_name, best_config, screening_summaries = select_candidate(configs, screening_runs)
    original = base_config()
    holdout_scenarios = generate_scenarios(args.holdout_scenarios, args.holdout_seed)
    holdout_runs = evaluate_holdout(
        original, best_config, holdout_scenarios, args.truck_count, args.workers, args.holdout_seed
    )
    by_policy = {
        name: [item for item in holdout_runs if item["policy"] == name]
        for name in ["rolling", "original", "refined"]
    }
    holdout_summaries = {name: summarize(items) for name, items in by_policy.items()}
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "screening_scenario_count": args.screening_scenarios,
            "holdout_scenario_count": args.holdout_scenarios,
            "truck_count": args.truck_count,
            "workers": args.workers,
            "screening_seed": args.screening_seed,
            "holdout_seed": args.holdout_seed,
            "ci_method": "paired Student-t 95% confidence interval",
            "kpi_accounting_version": "trace_clipped_v2",
        },
        "screening_configs": configs,
        "screening_scenarios": screen_scenarios,
        "screening_summaries": screening_summaries,
        "screening_runs": screening_runs,
        "selection": {"candidate_name": best_name, "candidate_config": best_config},
        "holdout_labels": {
            "rolling": "Rolling Optimization",
            "original": "Layer 11 original (l11_batch_12)",
            "refined": f"Layer 11 refined ({best_name})",
        },
        "holdout_scenarios": holdout_scenarios,
        "holdout_summaries": holdout_summaries,
        "paired_deltas": {
            "original_vs_rolling": paired_delta(by_policy["original"], by_policy["rolling"]),
            "refined_vs_rolling": paired_delta(by_policy["refined"], by_policy["rolling"]),
            "refined_vs_original": paired_delta(by_policy["refined"], by_policy["original"]),
        },
        "reward_deltas": {
            "original_vs_rolling": reward_delta(by_policy["original"], by_policy["rolling"]),
            "refined_vs_rolling": reward_delta(by_policy["refined"], by_policy["rolling"]),
            "refined_vs_original": reward_delta(by_policy["refined"], by_policy["original"]),
        },
        "holdout_runs": holdout_runs,
    }
    accepted = (
        result["paired_deltas"]["refined_vs_original"]["total_tons"]["ci95_low"] > 0.0
        and holdout_summaries["refined"]["zero_low_soc_rate"] == 1.0
        and holdout_summaries["refined"]["valid_timeline_rate"] == 1.0
    )
    result["selection"]["accepted_on_holdout"] = accepted
    write_json(TASK_ROOT / "outputs" / "loading_assignment_weight_refinement.json", result)
    write_report(result)
    if accepted:
        normalized_config = asdict(
            CentralizedDispatchConfig.from_mapping(best_config)
        )
        write_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json", {
            "_schema_version": "dispatch-config.v2",
            "_config_hash": canonical_hash(normalized_config),
            "_config_hash_scope": "normalized CentralizedDispatchConfig",
            "scenario_version": "normal-v2",
            "valid_for": {
                "truck_count": truck_count,
                "shift_minutes": 1260,
                "operating_mode": "normal_equipment_operation",
            },
            "baseline_seed": 20260708,
            **best_config,
            "selection_reason": "Selected by factorial screening and accepted on independent paired holdout scenarios.",
        })
    print(json.dumps({
        "best_candidate": best_name,
        "accepted_on_holdout": accepted,
        "refined_vs_original": result["paired_deltas"]["refined_vs_original"],
        "reward_delta": result["reward_deltas"]["refined_vs_original"],
        "elapsed_sec": result["metadata"]["elapsed_sec"],
    }, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()

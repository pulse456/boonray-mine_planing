"""Layer 7: tune OR-Tools centralized auction objective weights.

The search is intentionally small and deterministic. It uses the 50-truck
case as the screening scenario, then validates the best candidates on both
20 and 50 trucks.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
ASSIGNMENT_SCRIPT = TASK_ROOT / "scripts" / "19_centralized_auction_assignment.py"
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json


def load_assignment_module(tag: str):
    module_name = f"layer7_assignment_{tag}"
    spec = importlib.util.spec_from_file_location(module_name, ASSIGNMENT_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {ASSIGNMENT_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def candidate_configs() -> list[dict[str, Any]]:
    base = {
        "name": "layer6_default",
        "batch_window_min": 2.0,
        "max_batch_size": 14,
        "top_k_transport": 8,
        "top_k_swap": 4,
        "load_wait_weight": 1.35,
        "dump_wait_weight": 1.15,
        "shovel_balance_weight": 0.18,
        "dump_balance_weight": 0.0,
        "duplicate_penalty_weight": 1.15,
        "soc_reward_weight": 0.02,
        "swap_wait_weight": 1.7,
        "station_balance_weight": 1.4,
        "preventive_swap_soc": 45.0,
        "force_swap_soc": 30.0,
        "safety_soc": 17.0,
    }
    variants = [
        {},
        {"name": "load_heavy", "load_wait_weight": 1.7, "shovel_balance_weight": 0.28},
        {"name": "load_very_heavy", "load_wait_weight": 2.2, "shovel_balance_weight": 0.38},
        {"name": "queue_balanced", "load_wait_weight": 1.7, "dump_wait_weight": 0.0, "shovel_balance_weight": 0.24, "dump_balance_weight": 0.0},
        {"name": "production_first", "load_wait_weight": 0.9, "dump_wait_weight": 0.9, "duplicate_penalty_weight": 0.85, "soc_reward_weight": 0.01},
        {"name": "conservative_soc", "preventive_swap_soc": 50.0, "safety_soc": 20.0, "soc_reward_weight": 0.04, "swap_wait_weight": 1.45},
        {"name": "later_swap", "preventive_swap_soc": 40.0, "safety_soc": 15.0, "soc_reward_weight": 0.01, "swap_wait_weight": 2.1},
        {"name": "wide_candidates", "top_k_transport": 12, "top_k_swap": 6, "max_batch_size": 20},
        {"name": "wide_load_heavy", "top_k_transport": 12, "top_k_swap": 6, "max_batch_size": 20, "load_wait_weight": 1.8, "shovel_balance_weight": 0.32},
        {"name": "larger_batch", "batch_window_min": 3.0, "max_batch_size": 24, "top_k_transport": 12, "top_k_swap": 6},
        {"name": "small_batch", "batch_window_min": 1.0, "max_batch_size": 10, "top_k_transport": 8, "top_k_swap": 4},
        {"name": "anti_clump", "duplicate_penalty_weight": 1.8, "shovel_balance_weight": 0.32, "dump_balance_weight": 0.0},
        {"name": "small_batch_safe", "batch_window_min": 1.0, "max_batch_size": 10, "preventive_swap_soc": 48.0, "safety_soc": 18.0, "soc_reward_weight": 0.035, "swap_wait_weight": 1.55},
        {"name": "small_batch_conservative", "batch_window_min": 1.0, "max_batch_size": 10, "preventive_swap_soc": 50.0, "safety_soc": 20.0, "soc_reward_weight": 0.04, "swap_wait_weight": 1.45},
        {"name": "wide_conservative", "top_k_transport": 12, "top_k_swap": 6, "max_batch_size": 20, "preventive_swap_soc": 50.0, "safety_soc": 20.0, "soc_reward_weight": 0.04, "swap_wait_weight": 1.45},
        {"name": "production_safe", "load_wait_weight": 0.95, "dump_wait_weight": 1.05, "duplicate_penalty_weight": 0.9, "preventive_swap_soc": 48.0, "safety_soc": 18.0, "soc_reward_weight": 0.03},
        {"name": "load_moderate_safe", "load_wait_weight": 1.35, "shovel_balance_weight": 0.24, "preventive_swap_soc": 48.0, "safety_soc": 18.0, "soc_reward_weight": 0.03},
    ]
    configs = []
    for variant in variants:
        cfg = dict(base)
        cfg.update(variant)
        configs.append(cfg)
    return configs


def apply_config(module, config: dict[str, Any]) -> None:
    mapping = {
        "batch_window_min": "BATCH_WINDOW_MIN",
        "max_batch_size": "MAX_BATCH_SIZE",
        "top_k_transport": "TOP_K_TRANSPORT",
        "top_k_swap": "TOP_K_SWAP",
        "load_wait_weight": "LOAD_WAIT_WEIGHT",
        "dump_wait_weight": "DUMP_WAIT_WEIGHT",
        "shovel_balance_weight": "SHOVEL_BALANCE_WEIGHT",
        "dump_balance_weight": "DUMP_BALANCE_WEIGHT",
        "duplicate_penalty_weight": "DUPLICATE_PENALTY_WEIGHT",
        "soc_reward_weight": "SOC_REWARD_WEIGHT",
        "payload_reward_weight": "PAYLOAD_REWARD_WEIGHT",
        "swap_wait_weight": "SWAP_WAIT_WEIGHT",
        "station_balance_weight": "STATION_BALANCE_WEIGHT",
        "preventive_swap_soc": "PREVENTIVE_SWAP_SOC",
        "force_swap_soc": "FORCE_SWAP_SOC",
        "safety_soc": "SAFETY_SOC",
    }
    for key, attr in mapping.items():
        if key in config:
            setattr(module, attr, config[key])
    optional_mapping = {
        "swap_arrival_safety_soc": "SWAP_ARRIVAL_SAFETY_SOC",
        "swap_safety_penalty_weight": "SWAP_SAFETY_PENALTY_WEIGHT",
    }
    for key, attr in optional_mapping.items():
        if key in config:
            setattr(module, attr, config[key])
    module.PARALLEL_CASES = False


def run_config(
    config: dict[str, Any],
    truck_count: int,
    tag: str,
    seed: int | None = None,
    scenario: dict[str, Any] | None = None,
    route_network: Any | None = None,
) -> dict[str, Any]:
    module = load_assignment_module(tag)
    apply_config(module, config)
    policy_mod = module.load_policy_module()
    started = time.perf_counter()
    case = module.run_case(
        policy_mod,
        truck_count,
        seed=seed,
        scenario=scenario,
        route_network=route_network,
    )
    elapsed = time.perf_counter() - started
    return {
        "config_name": config["name"],
        "truck_count": truck_count,
        "elapsed_sec": round(elapsed, 3),
        "config": config,
        "kpi": case["kpi"],
    }


def score_kpi(kpi: dict[str, Any]) -> float:
    # Production remains dominant; low-SOC risk and queues break near ties.
    return (
        kpi["total_tons"]
        - 1200.0 * kpi["low_soc_events"]
        - 0.035 * kpi["truck_queue_min"]
        - 0.08 * kpi["swap_queue_min"]
    )


def delta(kpi: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    return {
        "total_tons_delta": round(kpi["total_tons"] - baseline["total_tons"], 3),
        "total_tons_pct": round((kpi["total_tons"] / baseline["total_tons"] - 1.0) * 100.0, 2),
        "completed_trips_delta": kpi["completed_trips"] - baseline["completed_trips"],
        "truck_queue_min_delta": round(kpi["truck_queue_min"] - baseline["truck_queue_min"], 3),
        "swap_queue_min_delta": round(kpi["swap_queue_min"] - baseline["swap_queue_min"], 3),
        "low_soc_events_delta": kpi["low_soc_events"] - baseline["low_soc_events"],
    }


def write_report(result: dict[str, Any]) -> None:
    layer_data = load_json(TASK_ROOT / "outputs" / "strategy_layer_experiments.json")
    baseline_by_count = {case["truck_count"]: case["policies"] for case in layer_data["cases"]}
    lines = [
        "# Layer 7 OR-Tools 目标函数重标定结论",
        "",
        "## 本层增加内容",
        "",
        "本层没有改变真实路网、车辆运行和排队仿真，只调整集中式拍卖的 bid 成本函数，并批量搜索 OR-Tools 最小费用流的目标权重。",
        "",
        "搜索重点：",
        "",
        "- 移除卸载端容量惩罚，按新约束将卸载点视为可并行卸载。",
        "- 重新搜索装车等待、挖机负载均衡、换电安全阈值和批次规模。",
        "- 测试更大的候选集 `TOP_K_TRANSPORT/TOP_K_SWAP` 和更大的批次上限 `MAX_BATCH_SIZE`。",
        "- 测试 SOC 更保守或更激进的换电阈值。",
        "",
        "评分函数用于筛选，不替代最终 KPI：",
        "",
        "```text",
        "score = total_tons - 1200 * low_soc_events - 0.035 * truck_queue_min - 0.08 * swap_queue_min",
        "```",
        "",
        "产量仍是主导项；低 SOC 和排队只用于近似打破产量接近的配置。",
        "",
        "## 50 车筛选结果 Top 5",
        "",
    ]
    for item in result["screening_top5"]:
        kpi = item["kpi"]
        lines.extend([
            f"### {item['config_name']}",
            "",
            f"- score: {item['score']}",
            f"- total_tons: {kpi['total_tons']} t",
            f"- completed_trips: {kpi['completed_trips']}",
            f"- truck_queue_min: {kpi['truck_queue_min']} min",
        f"- dump_queue_min: {kpi['dump_queue_min']} min",
            f"- swap_queue_min: {kpi['swap_queue_min']} min",
            f"- low_soc_events: {kpi['low_soc_events']}",
            f"- elapsed_sec: {item['elapsed_sec']}",
            "",
        ])
    lines.extend(["## Top 配置回测", ""])
    for item in result["validation"]:
        kpi = item["kpi"]
        rolling = baseline_by_count[item["truck_count"]]["rolling"]
        basic = baseline_by_count[item["truck_count"]]["basic"]
        lines.extend([
            f"### {item['config_name']} / {item['truck_count']} 车",
            "",
            f"- total_tons: {kpi['total_tons']} t",
            f"- completed_trips: {kpi['completed_trips']}",
            f"- truck_queue_min: {kpi['truck_queue_min']} min",
        f"- dump_queue_min: {kpi['dump_queue_min']} min",
            f"- swap_queue_min: {kpi['swap_queue_min']} min",
            f"- low_soc_events: {kpi['low_soc_events']}",
            "",
            "相对 Rolling：",
            "",
            "```json",
            json.dumps(delta(kpi, rolling), ensure_ascii=False, indent=2),
            "```",
            "",
            "相对 Basic：",
            "",
            "```json",
            json.dumps(delta(kpi, basic), ensure_ascii=False, indent=2),
            "```",
            "",
        ])
    best = result["best_validation"]
    best_safe = result["best_safe_validation"]
    lines.extend([
        "## 结论",
        "",
        f"本轮评分最高配置为 `{best['config_name']}` / {best['truck_count']} 车，产量 {best['kpi']['total_tons']} t，低 SOC 风险 {best['kpi']['low_soc_events']}。",
        "",
        f"若把低 SOC 风险作为硬约束，最佳零风险配置为 `{best_safe['config_name']}` / {best_safe['truck_count']} 车，产量 {best_safe['kpi']['total_tons']} t，低 SOC 风险 {best_safe['kpi']['low_soc_events']}。",
        "",
        "本层说明：卸载点改为无限并行后，主要瓶颈会从卸载端转向挖机装车和换电。下一步应重点做挖机任务槽容量与未来回流预测，而不是继续调高 dump wait 权重。",
    ])
    (TASK_ROOT / "docs" / "layer7_objective_tuning_conclusion.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    configs = candidate_configs()
    screening = []
    for idx, config in enumerate(configs):
        item = run_config(config, 50, f"screen_{idx}")
        item["score"] = round(score_kpi(item["kpi"]), 3)
        screening.append(item)
        print(json.dumps({
            "phase": "screen",
            "config": item["config_name"],
            "score": item["score"],
            "total_tons": item["kpi"]["total_tons"],
            "truck_queue_min": item["kpi"]["truck_queue_min"],
            "low_soc_events": item["kpi"]["low_soc_events"],
            "elapsed_sec": item["elapsed_sec"],
        }, ensure_ascii=False))

    screening_sorted = sorted(
        screening,
        key=lambda item: (
            -item["score"],
            -item["kpi"]["total_tons"],
            item["kpi"]["low_soc_events"],
            item["kpi"]["truck_queue_min"],
        ),
    )
    top_configs = [item["config"] for item in screening_sorted[:3]]
    screening_safe = [item for item in screening_sorted if item["kpi"]["low_soc_events"] == 0]
    if screening_safe:
        best_safe_screening_config = screening_safe[0]["config"]
        if all(config["name"] != best_safe_screening_config["name"] for config in top_configs):
            top_configs.append(best_safe_screening_config)
    validation = []
    for cfg_idx, config in enumerate(top_configs):
        for truck_count in [20, 50]:
            item = run_config(config, truck_count, f"valid_{cfg_idx}_{truck_count}")
            item["score"] = round(score_kpi(item["kpi"]), 3)
            validation.append(item)
            print(json.dumps({
                "phase": "validate",
                "config": item["config_name"],
                "truck_count": truck_count,
                "score": item["score"],
                "total_tons": item["kpi"]["total_tons"],
                "truck_queue_min": item["kpi"]["truck_queue_min"],
                "low_soc_events": item["kpi"]["low_soc_events"],
                "elapsed_sec": item["elapsed_sec"],
            }, ensure_ascii=False))

    best_validation = max(
        [item for item in validation if item["truck_count"] == 50],
        key=lambda item: (
            item["score"],
            item["kpi"]["total_tons"],
            -item["kpi"]["low_soc_events"],
            -item["kpi"]["truck_queue_min"],
        ),
    )
    safe_validation = [item for item in validation if item["truck_count"] == 50 and item["kpi"]["low_soc_events"] == 0]
    best_safe_validation = max(
        safe_validation,
        key=lambda item: (
            item["kpi"]["total_tons"],
            -item["kpi"]["truck_queue_min"],
            -item["kpi"]["swap_queue_min"],
        ),
    ) if safe_validation else best_validation
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "screening_truck_count": 50,
            "validation_truck_counts": [20, 50],
            "candidate_count": len(configs),
            "score_formula": "total_tons - 1200*low_soc_events - 0.035*truck_queue_min - 0.08*swap_queue_min",
        },
        "screening": screening_sorted,
        "screening_top5": screening_sorted[:5],
        "validation": validation,
        "best_validation": best_validation,
        "best_safe_validation": best_safe_validation,
    }
    write_json(TASK_ROOT / "outputs" / "layer7_objective_tuning.json", result)
    write_report(result)


if __name__ == "__main__":
    main()

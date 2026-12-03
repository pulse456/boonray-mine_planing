"""Layer 8: safety-constrained search around the best Layer 7 objectives."""

from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
LAYER7_SCRIPT = TASK_ROOT / "scripts" / "20_tune_ortools_objective.py"
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json


def load_layer7_module():
    spec = importlib.util.spec_from_file_location("layer8_layer7_runner", LAYER7_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {LAYER7_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["layer8_layer7_runner"] = module
    spec.loader.exec_module(module)
    return module


def merge(base: dict[str, Any], name: str, **overrides: Any) -> dict[str, Any]:
    config = dict(base)
    config["name"] = name
    config.update(overrides)
    return config


def candidate_configs() -> list[dict[str, Any]]:
    high = load_json(TASK_ROOT / "configs" / "layer7_best_score_objective.json")
    safe = load_json(TASK_ROOT / "configs" / "layer7_best_objective.json")
    high.pop("selection_reason", None)
    safe.pop("selection_reason", None)
    return [
        high,
        safe,
        merge(high, "larger_batch_safe48", preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(high, "larger_batch_safe50", preventive_swap_soc=50.0, safety_soc=20.0, soc_reward_weight=0.04, swap_wait_weight=1.55),
        merge(high, "larger_batch_force32", force_swap_soc=32.0, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(high, "larger_batch_force35", force_swap_soc=35.0, preventive_swap_soc=50.0, safety_soc=20.0, soc_reward_weight=0.04),
        merge(high, "larger_batch_swap_easy", preventive_swap_soc=48.0, safety_soc=18.0, swap_wait_weight=1.25, soc_reward_weight=0.035),
        merge(high, "larger_batch_swap_balanced", preventive_swap_soc=48.0, safety_soc=18.0, swap_wait_weight=1.45, station_balance_weight=1.1, soc_reward_weight=0.035),
        merge(high, "larger_batch_load_focus_safe", load_wait_weight=1.8, shovel_balance_weight=0.28, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(high, "larger_batch_load_strong_safe", load_wait_weight=2.2, shovel_balance_weight=0.38, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(high, "middle_batch_safe", batch_window_min=2.5, max_batch_size=20, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(high, "middle_batch_safe50", batch_window_min=2.5, max_batch_size=20, preventive_swap_soc=50.0, safety_soc=20.0, soc_reward_weight=0.04, swap_wait_weight=1.55),
        merge(high, "middle_batch_safe47", batch_window_min=2.5, max_batch_size=20, preventive_swap_soc=47.0, safety_soc=18.0, soc_reward_weight=0.028),
        merge(high, "middle_batch_safe46", batch_window_min=2.5, max_batch_size=20, preventive_swap_soc=46.0, safety_soc=18.0, soc_reward_weight=0.026),
        merge(high, "middle_batch_force32", batch_window_min=2.5, max_batch_size=20, force_swap_soc=32.0, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(high, "middle_batch_swap_light", batch_window_min=2.5, max_batch_size=20, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03, swap_wait_weight=1.45),
        merge(high, "middle_batch_swap_strict", batch_window_min=2.5, max_batch_size=20, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03, swap_wait_weight=1.9),
        merge(high, "middle_batch_22_safe", batch_window_min=2.7, max_batch_size=22, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(high, "middle_batch_18_safe", batch_window_min=2.3, max_batch_size=18, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(high, "middle_batch_wide14_safe", batch_window_min=2.5, max_batch_size=20, top_k_transport=14, top_k_swap=7, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(high, "middle_batch_duplicate_light", batch_window_min=2.5, max_batch_size=20, duplicate_penalty_weight=0.95, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(high, "middle_batch_load_relaxed", batch_window_min=2.5, max_batch_size=20, load_wait_weight=1.15, preventive_swap_soc=48.0, safety_soc=18.0, soc_reward_weight=0.03),
        merge(safe, "production_safe_wide", batch_window_min=2.5, max_batch_size=20, top_k_transport=12, top_k_swap=6),
        merge(safe, "production_safe_load_focus", load_wait_weight=1.35, shovel_balance_weight=0.24),
        merge(safe, "production_safe_batch3", batch_window_min=3.0, max_batch_size=24, top_k_transport=12, top_k_swap=6),
    ]


def safety_score(kpi: dict[str, Any]) -> float:
    return (
        kpi["total_tons"]
        - 100000.0 * kpi["low_soc_events"]
        - 0.03 * kpi["truck_queue_min"]
        - 0.06 * kpi["swap_queue_min"]
    )


def soft_score(kpi: dict[str, Any]) -> float:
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
        "# Layer 8 安全约束目标搜索结论",
        "",
        "## 本层增加内容",
        "",
        "Layer 8 在卸载点可并行卸载的新约束下，围绕 Layer 7 的 `larger_batch` 高产配置进行安全约束搜索。目标是把低 SOC 风险作为硬约束，同时尽量保留产量。",
        "",
        "硬安全评分：",
        "",
        "```text",
        "safety_score = total_tons - 100000 * low_soc_events - 0.03 * truck_queue_min - 0.06 * swap_queue_min",
        "```",
        "",
        "## 50 车筛选 Top 6",
        "",
    ]
    for item in result["screening_top6"]:
        kpi = item["kpi"]
        lines.extend([
            f"### {item['config_name']}",
            "",
            f"- safety_score: {item['safety_score']}",
            f"- soft_score: {item['soft_score']}",
            f"- total_tons: {kpi['total_tons']} t",
            f"- completed_trips: {kpi['completed_trips']}",
            f"- truck_queue_min: {kpi['truck_queue_min']} min",
            f"- load_queue_min: {kpi['load_queue_min']} min",
            f"- swap_queue_min: {kpi['swap_queue_min']} min",
            f"- low_soc_events: {kpi['low_soc_events']}",
            "",
        ])
    lines.extend(["## 回测结果", ""])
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
            f"- load_queue_min: {kpi['load_queue_min']} min",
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
    best = result["best_safe_validation"]
    lines.extend([
        "## 结论",
        "",
        f"本轮最佳零低 SOC 配置为 `{best['config_name']}` / {best['truck_count']} 车：产量 {best['kpi']['total_tons']} t，低 SOC 风险 {best['kpi']['low_soc_events']}。",
        "",
        "如果生产安全要求低 SOC 必须为 0，应优先采用该配置；如果允许极少量低 SOC 风险，再考虑 Layer 7 的 `larger_batch` 产量优先配置。",
    ])
    (TASK_ROOT / "docs" / "layer8_safety_constrained_objective_conclusion.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    layer7 = load_layer7_module()
    screening = []
    for idx, config in enumerate(candidate_configs()):
        item = layer7.run_config(config, 50, f"layer8_screen_{idx}")
        item["safety_score"] = round(safety_score(item["kpi"]), 3)
        item["soft_score"] = round(soft_score(item["kpi"]), 3)
        screening.append(item)
        print(json.dumps({
            "phase": "screen",
            "config": item["config_name"],
            "safety_score": item["safety_score"],
            "soft_score": item["soft_score"],
            "total_tons": item["kpi"]["total_tons"],
            "low_soc_events": item["kpi"]["low_soc_events"],
            "truck_queue_min": item["kpi"]["truck_queue_min"],
        }, ensure_ascii=False))
    screening_sorted = sorted(
        screening,
        key=lambda item: (
            -item["safety_score"],
            -item["kpi"]["total_tons"],
            item["kpi"]["truck_queue_min"],
        ),
    )
    top_configs = []
    for item in screening_sorted:
        if item["kpi"]["low_soc_events"] == 0:
            top_configs.append(item["config"])
        if len(top_configs) >= 3:
            break
    if not top_configs:
        top_configs = [screening_sorted[0]["config"]]

    validation = []
    for cfg_idx, config in enumerate(top_configs):
        for truck_count in [20, 50]:
            item = layer7.run_config(config, truck_count, f"layer8_valid_{cfg_idx}_{truck_count}")
            item["safety_score"] = round(safety_score(item["kpi"]), 3)
            item["soft_score"] = round(soft_score(item["kpi"]), 3)
            validation.append(item)
            print(json.dumps({
                "phase": "validate",
                "config": item["config_name"],
                "truck_count": truck_count,
                "total_tons": item["kpi"]["total_tons"],
                "low_soc_events": item["kpi"]["low_soc_events"],
                "truck_queue_min": item["kpi"]["truck_queue_min"],
            }, ensure_ascii=False))

    safe_validation = [item for item in validation if item["truck_count"] == 50 and item["kpi"]["low_soc_events"] == 0]
    best_safe = max(
        safe_validation,
        key=lambda item: (
            item["kpi"]["total_tons"],
            -item["kpi"]["truck_queue_min"],
            -item["kpi"]["swap_queue_min"],
        ),
    ) if safe_validation else max(validation, key=lambda item: item["safety_score"])

    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "screening_truck_count": 50,
            "validation_truck_counts": [20, 50],
            "candidate_count": len(screening),
            "safety_score_formula": "total_tons - 100000*low_soc_events - 0.03*truck_queue_min - 0.06*swap_queue_min",
        },
        "screening": screening_sorted,
        "screening_top6": screening_sorted[:6],
        "validation": validation,
        "best_safe_validation": best_safe,
    }
    write_json(TASK_ROOT / "outputs" / "layer8_safety_constrained_objective.json", result)
    write_report(result)
    write_json(TASK_ROOT / "configs" / "layer8_best_safe_objective.json", {
        **best_safe["config"],
        "selection_reason": "Best zero-low-SOC 50-truck Layer 8 validation under parallel unloading constraints.",
    })


if __name__ == "__main__":
    main()

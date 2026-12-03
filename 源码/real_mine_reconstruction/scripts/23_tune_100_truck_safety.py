"""Layer 9: 100-truck safety-constrained tuning.

This layer does not replace the 20/50-truck search. It starts from the best
Layer 7/8 configurations and searches more conservative SOC and swap-station
selection parameters directly on the 100-truck scenario.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
LAYER7_SCRIPT = TASK_ROOT / "scripts" / "20_tune_ortools_objective.py"
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json


def load_layer7_module(tag: str):
    spec = importlib.util.spec_from_file_location(f"layer9_layer7_{tag}", LAYER7_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {LAYER7_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"layer9_layer7_{tag}"] = module
    spec.loader.exec_module(module)
    return module


def clean_config(path: Path) -> dict[str, Any]:
    config = load_json(path)
    config.pop("selection_reason", None)
    return config


def merge(base: dict[str, Any], name: str, **overrides: Any) -> dict[str, Any]:
    config = dict(base)
    config["name"] = name
    config.update(overrides)
    return config


def candidate_configs() -> list[dict[str, Any]]:
    score = clean_config(TASK_ROOT / "configs" / "layer7_best_score_objective.json")
    safe = clean_config(TASK_ROOT / "configs" / "layer8_best_safe_objective.json")
    bases = [
        merge(safe, "safe46_swap_guard", swap_arrival_safety_soc=18.0, swap_safety_penalty_weight=350.0),
        merge(score, "score45_swap_guard", swap_arrival_safety_soc=18.0, swap_safety_penalty_weight=350.0),
    ]
    variants = [
        merge(safe, "safe48_guard", preventive_swap_soc=48.0, safety_soc=19.0, soc_reward_weight=0.032, swap_arrival_safety_soc=18.0, swap_safety_penalty_weight=400.0),
        merge(safe, "safe50_guard", preventive_swap_soc=50.0, safety_soc=20.0, soc_reward_weight=0.038, swap_arrival_safety_soc=19.0, swap_safety_penalty_weight=450.0),
        merge(safe, "safe52_guard", preventive_swap_soc=52.0, safety_soc=21.0, soc_reward_weight=0.045, swap_arrival_safety_soc=20.0, swap_safety_penalty_weight=500.0),
        merge(safe, "safe55_guard", preventive_swap_soc=55.0, safety_soc=22.0, soc_reward_weight=0.055, swap_arrival_safety_soc=21.0, swap_safety_penalty_weight=550.0),
        merge(safe, "force32_safe50", force_swap_soc=32.0, preventive_swap_soc=50.0, safety_soc=20.0, soc_reward_weight=0.04, swap_arrival_safety_soc=19.0, swap_safety_penalty_weight=500.0),
        merge(safe, "force35_safe52", force_swap_soc=35.0, preventive_swap_soc=52.0, safety_soc=21.0, soc_reward_weight=0.05, swap_arrival_safety_soc=20.0, swap_safety_penalty_weight=550.0),
        merge(safe, "force38_safe55", force_swap_soc=38.0, preventive_swap_soc=55.0, safety_soc=22.0, soc_reward_weight=0.06, swap_arrival_safety_soc=21.0, swap_safety_penalty_weight=600.0),
        merge(safe, "safe50_swap_light", preventive_swap_soc=50.0, safety_soc=20.0, soc_reward_weight=0.04, swap_wait_weight=1.35, station_balance_weight=1.2, swap_arrival_safety_soc=19.0, swap_safety_penalty_weight=500.0),
        merge(safe, "safe52_swap_light", preventive_swap_soc=52.0, safety_soc=21.0, soc_reward_weight=0.05, swap_wait_weight=1.25, station_balance_weight=1.0, swap_arrival_safety_soc=20.0, swap_safety_penalty_weight=550.0),
        merge(safe, "safe52_more_swap_candidates", preventive_swap_soc=52.0, safety_soc=21.0, soc_reward_weight=0.05, top_k_swap=10, swap_arrival_safety_soc=20.0, swap_safety_penalty_weight=550.0),
        merge(safe, "safe52_wide_transport", preventive_swap_soc=52.0, safety_soc=21.0, soc_reward_weight=0.05, top_k_transport=14, top_k_swap=8, swap_arrival_safety_soc=20.0, swap_safety_penalty_weight=550.0),
        merge(safe, "safe52_smaller_batch", batch_window_min=2.0, max_batch_size=16, preventive_swap_soc=52.0, safety_soc=21.0, soc_reward_weight=0.05, swap_arrival_safety_soc=20.0, swap_safety_penalty_weight=550.0),
        merge(safe, "safe55_smaller_batch", batch_window_min=2.0, max_batch_size=16, preventive_swap_soc=55.0, safety_soc=22.0, soc_reward_weight=0.06, swap_arrival_safety_soc=21.0, swap_safety_penalty_weight=600.0),
        merge(score, "score_safe50_guard", preventive_swap_soc=50.0, safety_soc=20.0, soc_reward_weight=0.04, swap_arrival_safety_soc=19.0, swap_safety_penalty_weight=500.0),
        merge(score, "score_force35_safe52", force_swap_soc=35.0, preventive_swap_soc=52.0, safety_soc=21.0, soc_reward_weight=0.05, swap_arrival_safety_soc=20.0, swap_safety_penalty_weight=550.0),
        merge(score, "score_safe52_smaller_batch", batch_window_min=2.0, max_batch_size=16, preventive_swap_soc=52.0, safety_soc=21.0, soc_reward_weight=0.05, swap_arrival_safety_soc=20.0, swap_safety_penalty_weight=550.0),
    ]
    return bases + variants


def hard_safety_score(kpi: dict[str, Any]) -> float:
    return (
        kpi["total_tons"]
        - 1_000_000.0 * kpi["low_soc_events"]
        - 0.03 * kpi["truck_queue_min"]
        - 0.06 * kpi["swap_queue_min"]
    )


def production_score(kpi: dict[str, Any]) -> float:
    return (
        kpi["total_tons"]
        - 1_500.0 * kpi["low_soc_events"]
        - 0.035 * kpi["truck_queue_min"]
        - 0.08 * kpi["swap_queue_min"]
    )


def run_one(index: int, config: dict[str, Any]) -> dict[str, Any]:
    layer7 = load_layer7_module(f"worker_{os.getpid()}_{index}")
    item = layer7.run_config(config, 100, f"layer9_100_{index}")
    item["hard_safety_score"] = round(hard_safety_score(item["kpi"]), 3)
    item["production_score"] = round(production_score(item["kpi"]), 3)
    return item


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
    previous = result["previous_100_truck"]
    basic = previous["policies"]["basic"]
    rolling = previous["policies"]["rolling"]
    prev_safe = previous["policies"]["ortools_safe"]
    best = result["best_zero_low_soc"] or result["best_hard_safety"]
    lines = [
        "# Layer 9 100车安全约束搜索结论",
        "",
        "## 本层增加内容",
        "",
        "本层直接在100车场景上搜索参数，不再用50车结果外推。新增了换电站选择的到站SOC安全惩罚：当车辆到某换电站后的SOC低于安全余量时，该换电候选会被显著加价，从而优先选择能安全到达的换电站。",
        "",
        "硬安全评分：",
        "",
        "```text",
        "hard_safety_score = total_tons - 1000000 * low_soc_events - 0.03 * truck_queue_min - 0.06 * swap_queue_min",
        "```",
        "",
        "也就是说，先压低SOC风险，再比较产量和排队。",
        "",
        "## 100车候选结果 Top 8",
        "",
        "| 配置 | 总运量 t | 趟次 | 总排队 min | 换电排队 min | 低SOC | 安全评分 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for item in result["screening_top8"]:
        kpi = item["kpi"]
        lines.append(
            f"| {item['config_name']} | {kpi['total_tons']:,.0f} | {kpi['completed_trips']:,} | "
            f"{kpi['truck_queue_min']:,.3f} | {kpi['swap_queue_min']:,.3f} | {kpi['low_soc_events']} | "
            f"{item['hard_safety_score']:,.3f} |"
        )
    lines.extend([
        "",
        "## 最佳结果对比",
        "",
        f"- 最佳配置：`{best['config_name']}`",
        f"- 总运量：{best['kpi']['total_tons']:,.0f} t",
        f"- 完成趟次：{best['kpi']['completed_trips']:,}",
        f"- 总排队：{best['kpi']['truck_queue_min']:,.3f} min",
        f"- 换电排队：{best['kpi']['swap_queue_min']:,.3f} min",
        f"- 低SOC事件：{best['kpi']['low_soc_events']}",
        "",
        "相对 Basic Rule：",
        "",
        "```json",
        json.dumps(delta(best["kpi"], basic), ensure_ascii=False, indent=2),
        "```",
        "",
        "相对 Rolling Optimization：",
        "",
        "```json",
        json.dumps(delta(best["kpi"], rolling), ensure_ascii=False, indent=2),
        "```",
        "",
        "相对上一版 OR-Tools 安全优先：",
        "",
        "```json",
        json.dumps(delta(best["kpi"], prev_safe), ensure_ascii=False, indent=2),
        "```",
        "",
        "## 结论",
        "",
    ])
    if best["kpi"]["low_soc_events"] == 0:
        lines.append(
            f"100车下已经找到零低SOC配置 `{best['config_name']}`。它相对上一版安全优先配置的产量变化为 "
            f"{delta(best['kpi'], prev_safe)['total_tons_delta']:+,.0f} t，低SOC从 {prev_safe['low_soc_events']} 降到 0。"
        )
    else:
        lines.append(
            f"本轮仍未找到零低SOC配置，当前最低风险配置 `{best['config_name']}` 的低SOC为 {best['kpi']['low_soc_events']}。下一步需要加入更硬的任务可行性过滤或提前回站约束。"
        )
    (TASK_ROOT / "docs" / "layer9_100_truck_safety_constrained_conclusion.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    started = time.perf_counter()
    configs = candidate_configs()
    workers = min(4, os.cpu_count() or 1, len(configs))
    results: list[dict[str, Any]] = []
    parallel_backend = "process"
    try:
        executor_cm = ProcessPoolExecutor(max_workers=workers)
        executor = executor_cm.__enter__()
    except (OSError, PermissionError):
        parallel_backend = "thread"
        executor_cm = ThreadPoolExecutor(max_workers=workers)
        executor = executor_cm.__enter__()
    try:
        future_map = {executor.submit(run_one, idx, config): config["name"] for idx, config in enumerate(configs)}
        for future in as_completed(future_map):
            item = future.result()
            results.append(item)
            print(json.dumps({
                "config": item["config_name"],
                "total_tons": item["kpi"]["total_tons"],
                "truck_queue_min": item["kpi"]["truck_queue_min"],
                "swap_queue_min": item["kpi"]["swap_queue_min"],
                "low_soc_events": item["kpi"]["low_soc_events"],
                "hard_safety_score": item["hard_safety_score"],
            }, ensure_ascii=False))
    finally:
        executor_cm.__exit__(None, None, None)
    results_sorted = sorted(
        results,
        key=lambda item: (
            item["kpi"]["low_soc_events"],
            -item["kpi"]["total_tons"],
            item["kpi"]["truck_queue_min"],
            item["kpi"]["swap_queue_min"],
        ),
    )
    zero_low_soc = [item for item in results_sorted if item["kpi"]["low_soc_events"] == 0]
    best_zero = max(
        zero_low_soc,
        key=lambda item: (
            item["kpi"]["total_tons"],
            -item["kpi"]["truck_queue_min"],
            -item["kpi"]["swap_queue_min"],
        ),
    ) if zero_low_soc else None
    best_hard = max(
        results,
        key=lambda item: (
            item["hard_safety_score"],
            item["kpi"]["total_tons"],
            -item["kpi"]["truck_queue_min"],
        ),
    )
    previous = load_json(TASK_ROOT / "outputs" / "100_truck_policy_comparison.json")
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "truck_count": 100,
            "candidate_count": len(configs),
            "parallel_workers": workers,
            "parallel_backend": parallel_backend,
            "search_goal": "Minimize low-SOC events first, then maximize total tons.",
            "hard_safety_score_formula": "total_tons - 1000000*low_soc_events - 0.03*truck_queue_min - 0.06*swap_queue_min",
        },
        "previous_100_truck": previous,
        "screening": results_sorted,
        "screening_top8": results_sorted[:8],
        "best_zero_low_soc": best_zero,
        "best_hard_safety": best_hard,
    }
    write_json(TASK_ROOT / "outputs" / "layer9_100_truck_safety_constrained.json", result)
    write_report(result)
    if best_zero is not None:
        write_json(TASK_ROOT / "configs" / "layer9_best_100_truck_safe_objective.json", {
            **best_zero["config"],
            "selection_reason": "Best zero-low-SOC 100-truck Layer 9 configuration under parallel unloading constraints.",
        })
    else:
        write_json(TASK_ROOT / "configs" / "layer9_best_100_truck_safe_objective.json", {
            **best_hard["config"],
            "selection_reason": "Best hard-safety-score 100-truck Layer 9 configuration; zero low-SOC was not found.",
        })


if __name__ == "__main__":
    main()

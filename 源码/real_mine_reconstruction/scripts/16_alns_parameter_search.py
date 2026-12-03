"""Layer 3: ALNS-style neighborhood search over dispatch policy parameters.

This is not a full task-sequence ALNS yet. It searches the parameterized
auction policy with destroy/repair neighborhoods and evaluates each candidate
by a full real-road simulation.
"""

from __future__ import annotations

import importlib.util
import json
import math
import random
import sys
import time
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.real_route_network import RealRouteNetwork
from src.stream_json import load_json, write_json

RNG_SEED = 20260708

PARAM_SPACE = {
    "safety_soc": [16.0, 18.0, 20.0, 22.0],
    "load_wait_price": [0.8, 1.2, 1.6, 2.0],
    "dump_wait_price": [0.2, 0.4, 0.6, 0.8, 1.0],
    "shovel_price": [0.0, 0.1, 0.2, 0.35, 0.5],
    "dump_price": [0.0, 0.15, 0.28, 0.45],
    "station_wait_price": [1.0, 1.5, 1.9, 2.4],
    "station_balance_price": [0.6, 1.0, 1.4, 1.8, 2.2],
    "swap_buffer": [18.0, 20.0, 22.0, 25.0],
    "opportunistic_wait": [2.0, 4.0, 6.0, 8.0],
}


def load_policy_module():
    module_path = TASK_ROOT / "scripts" / "13_run_small_scale_policy_comparison.py"
    spec = importlib.util.spec_from_file_location("policy_alns_mod", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["policy_alns_mod"] = module
    spec.loader.exec_module(module)
    return module


def objective(kpi: dict[str, Any]) -> float:
    # Production first. Queue and SOC risk are secondary penalties.
    return (
        float(kpi["total_tons"])
        - 0.025 * float(kpi["truck_queue_min"])
        - 0.015 * float(kpi["swap_queue_min"])
        - 120.0 * float(kpi["low_soc_events"])
    )


def run_policy(policy_mod, route_network, task_summary, truck_count: int, params: dict[str, float]) -> dict[str, Any]:
    policy_mod.TRUCK_COUNT = truck_count
    policy_mod.STRATEGY_PARAMS["auction"] = {
        **policy_mod.STRATEGY_PARAMS.get("auction", {}),
        **params,
    }
    sim = policy_mod.SmallScaleSimulator("auction", task_summary, route_network)
    return sim.run()


def initial_params(policy_mod, truck_count: int) -> dict[str, float]:
    tuned = TASK_ROOT / "outputs" / "strategy_weight_tuning.json"
    if tuned.exists():
        data = load_json(tuned)
        for item in data.get("results", []):
            if item["truck_count"] == truck_count and item["policy"] == "auction":
                return dict(item["best"]["params"])
    return dict(policy_mod.STRATEGY_PARAMS["auction"])


def destroy_repair(params: dict[str, float], rng: random.Random, destroy_rate: float) -> dict[str, float]:
    candidate = dict(params)
    keys = list(PARAM_SPACE)
    change_count = max(1, round(len(keys) * destroy_rate))
    for key in rng.sample(keys, change_count):
        values = PARAM_SPACE[key]
        current = candidate.get(key)
        if current in values:
            idx = values.index(current)
            lo = max(0, idx - 1)
            hi = min(len(values) - 1, idx + 1)
            candidate[key] = rng.choice(values[lo : hi + 1])
        else:
            candidate[key] = rng.choice(values)
    return candidate


def search_case(policy_mod, truck_count: int, iterations: int) -> dict[str, Any]:
    rng = random.Random(RNG_SEED + truck_count)
    inference = load_json(TASK_ROOT / "outputs" / "task_type_inference.json")
    task_summary = inference["task_type_summary"]
    route_network = RealRouteNetwork(TASK_ROOT)

    current_params = initial_params(policy_mod, truck_count)
    current_kpi = run_policy(policy_mod, route_network, task_summary, truck_count, current_params)
    current_score = objective(current_kpi)
    best = {
        "params": dict(current_params),
        "kpi": current_kpi,
        "score": current_score,
        "iteration": 0,
    }
    history = [{
        "iteration": 0,
        "accepted": True,
        "score": current_score,
        "total_tons": current_kpi["total_tons"],
        "truck_queue_min": current_kpi["truck_queue_min"],
        "low_soc_events": current_kpi["low_soc_events"],
        "params": dict(current_params),
    }]

    temperature = 650.0
    for iteration in range(1, iterations + 1):
        destroy_rate = rng.choice([0.22, 0.34, 0.45])
        candidate_params = destroy_repair(current_params, rng, destroy_rate)
        candidate_kpi = run_policy(policy_mod, route_network, task_summary, truck_count, candidate_params)
        candidate_score = objective(candidate_kpi)
        delta = candidate_score - current_score
        accept = delta >= 0 or rng.random() < math.exp(delta / max(1e-9, temperature))
        if accept:
            current_params = candidate_params
            current_kpi = candidate_kpi
            current_score = candidate_score
        if candidate_score > best["score"]:
            best = {
                "params": dict(candidate_params),
                "kpi": candidate_kpi,
                "score": candidate_score,
                "iteration": iteration,
            }
        history.append({
            "iteration": iteration,
            "accepted": accept,
            "score": candidate_score,
            "total_tons": candidate_kpi["total_tons"],
            "truck_queue_min": candidate_kpi["truck_queue_min"],
            "swap_queue_min": candidate_kpi["swap_queue_min"],
            "low_soc_events": candidate_kpi["low_soc_events"],
            "params": dict(candidate_params),
        })
        temperature *= 0.92

    return {
        "truck_count": truck_count,
        "iterations": iterations,
        "initial": history[0],
        "best": best,
        "history": history,
    }


def delta(best: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    kpi = best["kpi"]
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
    by_count = {case["truck_count"]: case for case in layer_data["cases"]}
    lines = [
        "# Layer 3 ALNS 风格邻域搜索结论",
        "",
        "## 本层增加内容",
        "",
        "本层实现的是 ALNS 风格的参数邻域搜索，而不是完整任务链 ALNS。搜索对象是 Auction 策略的参数向量；每个候选参数都会完整运行一次真实路网 21 小时仿真。",
        "",
        "当前解结构：",
        "",
        "```text",
        "solution = {Auction 策略参数}",
        "destroy = 随机选择一部分参数释放",
        "repair = 在邻近离散取值中重建参数",
        "accept = 改善即接受，劣解按模拟退火概率接受",
        "```",
        "",
        "评价目标：",
        "",
        "```text",
        "score = total_tons - 0.025 * truck_queue_min - 0.015 * swap_queue_min - 120 * low_soc_events",
        "```",
        "",
    ]
    for case in result["cases"]:
        truck_count = case["truck_count"]
        rolling = by_count[truck_count]["policies"]["rolling"]
        auction = by_count[truck_count]["policies"]["auction"]
        best = case["best"]
        best_kpi = best["kpi"]
        lines.extend([
            f"## {truck_count} 车结果",
            "",
            f"- 初始 Auction 产量：{case['initial']['total_tons']} t",
            f"- ALNS 最优产量：{best_kpi['total_tons']} t",
            f"- ALNS 最优总排队：{best_kpi['truck_queue_min']} min",
            f"- ALNS 最优换电排队：{best_kpi['swap_queue_min']} min",
            f"- ALNS 低 SOC 风险：{best_kpi['low_soc_events']}",
            f"- 最优出现迭代：{best['iteration']}",
            "",
            "相对 Rolling Greedy：",
            "",
            "```json",
            json.dumps(delta(best, rolling), ensure_ascii=False, indent=2),
            "```",
            "",
            "相对默认 Auction：",
            "",
            "```json",
            json.dumps(delta(best, auction), ensure_ascii=False, indent=2),
            "```",
            "",
            "最优参数：",
            "",
            "```json",
            json.dumps(best["params"], ensure_ascii=False, indent=2),
            "```",
            "",
        ])
    lines.extend([
        "## 边界说明",
        "",
        "这不是最终形态的任务链 ALNS。完整 ALNS 需要把车辆未来任务序列显式化，例如：",
        "",
        "```text",
        "truck_route = [load(EX), dump(site), swap(BS), load(EX), ...]",
        "```",
        "",
        "然后 destroy/repair 直接作用在任务序列上。当前实现先用参数邻域搜索验证 Auction 机制的可调优空间，工程风险低，能快速给出可复现实验结论。",
    ])
    (TASK_ROOT / "docs" / "layer3_alns_conclusion.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    policy_mod = load_policy_module()
    cases = [
        search_case(policy_mod, truck_count=20, iterations=24),
        search_case(policy_mod, truck_count=50, iterations=24),
    ]
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "seed": RNG_SEED,
            "iterations_per_case": 24,
            "note": "ALNS-style parameter neighborhood search over auction policy.",
        },
        "cases": cases,
    }
    write_json(TASK_ROOT / "outputs" / "layer3_alns_parameter_search.json", result)
    write_report(result)
    print(json.dumps({
        case["truck_count"]: {
            "best_total_tons": case["best"]["kpi"]["total_tons"],
            "best_queue_min": case["best"]["kpi"]["truck_queue_min"],
            "best_iteration": case["best"]["iteration"],
        }
        for case in cases
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

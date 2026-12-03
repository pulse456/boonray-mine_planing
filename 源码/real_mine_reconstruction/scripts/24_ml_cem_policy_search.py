"""Layer 10: ML-assisted policy search for the 100-truck auction policy.

The learning loop is a lightweight surrogate-assisted cross-entropy method.
It treats the dispatch objective weights as a policy model, fits a ridge
surrogate from tried parameters to simulation reward, proposes new candidates,
then evaluates them in the deterministic simulator.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np

TASK_ROOT = Path(__file__).resolve().parents[1]
LAYER7_SCRIPT = TASK_ROOT / "scripts" / "20_tune_ortools_objective.py"
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json


PARAM_SPECS: dict[str, dict[str, Any]] = {
    "batch_window_min": {"lo": 1.8, "hi": 3.2, "kind": "float"},
    "max_batch_size": {"lo": 14, "hi": 26, "kind": "int"},
    "top_k_transport": {"lo": 10, "hi": 16, "kind": "int"},
    "top_k_swap": {"lo": 6, "hi": 12, "kind": "int"},
    "load_wait_weight": {"lo": 0.9, "hi": 1.9, "kind": "float"},
    "shovel_balance_weight": {"lo": 0.08, "hi": 0.34, "kind": "float"},
    "duplicate_penalty_weight": {"lo": 0.7, "hi": 1.6, "kind": "float"},
    "soc_reward_weight": {"lo": 0.035, "hi": 0.085, "kind": "float"},
    "payload_reward_weight": {"lo": 0.0, "hi": 0.16, "kind": "float"},
    "swap_wait_weight": {"lo": 1.15, "hi": 2.1, "kind": "float"},
    "station_balance_weight": {"lo": 0.8, "hi": 1.8, "kind": "float"},
    "preventive_swap_soc": {"lo": 50.0, "hi": 60.0, "kind": "float"},
    "force_swap_soc": {"lo": 28.0, "hi": 36.0, "kind": "float"},
    "safety_soc": {"lo": 20.0, "hi": 24.5, "kind": "float"},
    "swap_arrival_safety_soc": {"lo": 19.0, "hi": 23.5, "kind": "float"},
    "swap_safety_penalty_weight": {"lo": 350.0, "hi": 800.0, "kind": "float"},
}

FIXED_KEYS = {
    "dump_wait_weight": 1.15,
    "dump_balance_weight": 0.0,
}


def load_layer7_module(tag: str):
    spec = importlib.util.spec_from_file_location(f"layer10_layer7_{tag}", LAYER7_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {LAYER7_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"layer10_layer7_{tag}"] = module
    spec.loader.exec_module(module)
    return module


def vector_keys() -> list[str]:
    return list(PARAM_SPECS.keys())


def clamp_value(key: str, value: float) -> float | int:
    spec = PARAM_SPECS[key]
    lo = float(spec["lo"])
    hi = float(spec["hi"])
    value = min(hi, max(lo, value))
    if spec["kind"] == "int":
        return int(round(value))
    return round(float(value), 4)


def config_to_vector(config: dict[str, Any]) -> np.ndarray:
    values = []
    for key in vector_keys():
        default = 0.5 * (PARAM_SPECS[key]["lo"] + PARAM_SPECS[key]["hi"])
        values.append(float(config.get(key, default)))
    return np.array(values, dtype=float)


def vector_to_config(vector: np.ndarray, name: str) -> dict[str, Any]:
    config: dict[str, Any] = {"name": name}
    for idx, key in enumerate(vector_keys()):
        config[key] = clamp_value(key, float(vector[idx]))
    config.update(FIXED_KEYS)
    return config


def normalize_matrix(vectors: np.ndarray) -> np.ndarray:
    columns = []
    for idx, key in enumerate(vector_keys()):
        spec = PARAM_SPECS[key]
        lo = float(spec["lo"])
        hi = float(spec["hi"])
        columns.append((vectors[:, idx] - lo) / max(1e-9, hi - lo))
    x = np.column_stack(columns)
    return np.column_stack([np.ones(len(x)), x, x * x])


def fit_ridge(vectors: list[np.ndarray], rewards: list[float], alpha: float = 0.15) -> np.ndarray:
    x = normalize_matrix(np.vstack(vectors))
    y = np.array(rewards, dtype=float)
    reg = alpha * np.eye(x.shape[1])
    reg[0, 0] = 0.0
    return np.linalg.solve(x.T @ x + reg, x.T @ y)


def predict_reward(model: np.ndarray, vectors: np.ndarray) -> np.ndarray:
    return normalize_matrix(vectors) @ model


def hard_reward(kpi: dict[str, Any]) -> float:
    violations = (
        float(kpi.get("hard_constraint_violations", 0))
        + float(kpi.get("low_soc_events", 0))
        + float(kpi.get("unreturned_trucks", 0))
    )
    if violations > 0:
        return -1_000_000_000.0 - violations
    return (
        float(kpi["total_tons"])
        - 0.03 * float(kpi["truck_queue_min"])
        - 0.06 * float(kpi["swap_queue_min"])
    )


def production_reward(kpi: dict[str, Any]) -> float:
    if (
        float(kpi.get("hard_constraint_violations", 0))
        + float(kpi.get("low_soc_events", 0))
        + float(kpi.get("unreturned_trucks", 0))
        > 0
    ):
        return -1_000_000_000.0
    return (
        float(kpi["total_tons"])
        - 0.035 * float(kpi["truck_queue_min"])
        - 0.08 * float(kpi["swap_queue_min"])
    )


def signature(config: dict[str, Any]) -> tuple[Any, ...]:
    sig = []
    for key in vector_keys():
        value = config[key]
        if isinstance(value, float):
            sig.append(round(value, 3))
        else:
            sig.append(value)
    return tuple(sig)


def seed_observations() -> list[dict[str, Any]]:
    data = load_json(TASK_ROOT / "outputs" / "layer9_100_truck_safety_constrained.json")
    observations = []
    for item in data["screening"]:
        config = dict(item["config"])
        config.setdefault("payload_reward_weight", 0.0)
        config.update(FIXED_KEYS)
        observations.append({
            "source": "layer9",
            "config_name": item["config_name"],
            "config": config,
            "kpi": item["kpi"],
            "hard_reward": hard_reward(item["kpi"]),
            "production_reward": production_reward(item["kpi"]),
        })
    return observations


def sample_candidates(
    observations: list[dict[str, Any]],
    generation: int,
    rng: random.Random,
    count: int = 12,
    pool_size: int = 180,
) -> list[dict[str, Any]]:
    vectors = [config_to_vector(item["config"]) for item in observations]
    rewards = [float(item["hard_reward"]) for item in observations]
    model = fit_ridge(vectors, rewards)
    ranked = sorted(observations, key=lambda item: item["hard_reward"], reverse=True)
    elites = [config_to_vector(item["config"]) for item in ranked[: max(4, min(8, len(ranked)))]]
    elite_matrix = np.vstack(elites)
    mean = elite_matrix.mean(axis=0)
    std = elite_matrix.std(axis=0)
    for idx, key in enumerate(vector_keys()):
        span = float(PARAM_SPECS[key]["hi"] - PARAM_SPECS[key]["lo"])
        std[idx] = max(std[idx], span * (0.16 if generation == 0 else 0.09))
    pool = []
    for _ in range(pool_size):
        if rng.random() < 0.18:
            vector = np.array([
                rng.uniform(float(PARAM_SPECS[key]["lo"]), float(PARAM_SPECS[key]["hi"]))
                for key in vector_keys()
            ])
        else:
            vector = np.array([rng.gauss(mean[i], std[i]) for i in range(len(mean))])
        for idx, key in enumerate(vector_keys()):
            vector[idx] = float(clamp_value(key, vector[idx]))
        pool.append(vector)
    pool_matrix = np.vstack(pool)
    predicted = predict_reward(model, pool_matrix)
    used = {signature(item["config"]) for item in observations}
    candidates = []
    order = np.argsort(-predicted)
    for rank_idx in order:
        config = vector_to_config(pool_matrix[int(rank_idx)], f"ml_g{generation}_{len(candidates):02d}")
        sig = signature(config)
        if sig in used:
            continue
        used.add(sig)
        config["surrogate_predicted_reward"] = round(float(predicted[int(rank_idx)]), 3)
        candidates.append(config)
        if len(candidates) >= count:
            break
    return candidates


def run_one(index: int, config: dict[str, Any]) -> dict[str, Any]:
    layer7 = load_layer7_module(f"worker_{os.getpid()}_{index}")
    run_config = {key: value for key, value in config.items() if key != "surrogate_predicted_reward"}
    item = layer7.run_config(run_config, 100, f"layer10_100_{index}")
    item["surrogate_predicted_reward"] = config.get("surrogate_predicted_reward")
    item["hard_reward"] = round(hard_reward(item["kpi"]), 3)
    item["production_reward"] = round(production_reward(item["kpi"]), 3)
    return item


def evaluate_configs(configs: list[dict[str, Any]], generation: int) -> tuple[list[dict[str, Any]], str, int]:
    workers = min(4, os.cpu_count() or 1, len(configs))
    backend = "process"
    try:
        executor_cm = ProcessPoolExecutor(max_workers=workers)
        executor = executor_cm.__enter__()
    except (OSError, PermissionError):
        backend = "thread"
        executor_cm = ThreadPoolExecutor(max_workers=workers)
        executor = executor_cm.__enter__()
    results: list[dict[str, Any]] = []
    try:
        future_map = {
            executor.submit(run_one, generation * 100 + idx, config): config["name"]
            for idx, config in enumerate(configs)
        }
        for future in as_completed(future_map):
            item = future.result()
            results.append(item)
            print(json.dumps({
                "generation": generation,
                "config": item["config_name"],
                "predicted": item.get("surrogate_predicted_reward"),
                "total_tons": item["kpi"]["total_tons"],
                "truck_queue_min": item["kpi"]["truck_queue_min"],
                "swap_queue_min": item["kpi"]["swap_queue_min"],
                "low_soc_events": item["kpi"]["low_soc_events"],
                "hard_reward": item["hard_reward"],
            }, ensure_ascii=False))
    finally:
        executor_cm.__exit__(None, None, None)
    return results, backend, workers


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
    layer9 = result["layer9_baseline"]
    previous = layer9["previous_100_truck"]
    basic = previous["policies"]["basic"]
    rolling = previous["policies"]["rolling"]
    best = result["best_zero_low_soc"] or result["best_hard_reward"]
    layer9_best = layer9["best_zero_low_soc"]
    lines = [
        "# Layer 10 机器学习辅助调度搜索结论",
        "",
        "## 本层增加内容",
        "",
        "本层把调度目标函数参数视为一个可学习策略模型，采用 surrogate-assisted CEM：先用 Layer 9 已跑过的100车样本作为训练集，用 ridge surrogate 预测参数组合的安全奖励，再采样并仿真验证高预测值候选。",
        "",
        "同时新增一个可学习特征 `payload_reward_weight`，用于让模型自动决定是否应显式优先高载重 dn145 车辆获得运输任务。",
        "",
        "硬安全奖励：",
        "",
        "```text",
        "候选先按硬约束可行性筛选，再按总运量、总排队、换电排队做字典序选择；标量奖励仅用于代理模型拟合。",
        "```",
        "",
        "## 最佳 ML 候选",
        "",
        f"- 配置：`{best['config_name']}`",
        f"- 总运量：{best['kpi']['total_tons']:,.0f} t",
        f"- 完成趟次：{best['kpi']['completed_trips']:,}",
        f"- 总排队：{best['kpi']['truck_queue_min']:,.3f} min",
        f"- 换电排队：{best['kpi']['swap_queue_min']:,.3f} min",
        f"- 低 SOC 事件：{best['kpi']['low_soc_events']}",
        "",
        "## 对比",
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
        "相对 Layer 9 `safe55_guard`：",
        "",
        "```json",
        json.dumps(delta(best["kpi"], layer9_best["kpi"]), ensure_ascii=False, indent=2),
        "```",
        "",
        "## ML 搜索 Top 10",
        "",
        "| 配置 | 总运量 t | 趟次 | 总排队 min | 换电排队 min | 低SOC | payload权重 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for item in result["top10"]:
        kpi = item["kpi"]
        payload_weight = item["config"].get("payload_reward_weight", 0.0)
        lines.append(
            f"| {item['config_name']} | {kpi['total_tons']:,.0f} | {kpi['completed_trips']:,} | "
            f"{kpi['truck_queue_min']:,.3f} | {kpi['swap_queue_min']:,.3f} | {kpi['low_soc_events']} | "
            f"{payload_weight:.4f} |"
        )
    lines.extend([
        "",
        "## 结论",
        "",
    ])
    if best["kpi"]["low_soc_events"] == 0 and best["kpi"]["total_tons"] >= layer9_best["kpi"]["total_tons"]:
        lines.append(
            f"ML 搜索得到的 `{best['config_name']}` 已达到或超过 Layer 9：总运量变化 "
            f"{delta(best['kpi'], layer9_best['kpi'])['total_tons_delta']:+,.0f} t，低 SOC 保持 0。"
        )
    elif best["kpi"]["low_soc_events"] == 0:
        lines.append(
            f"ML 搜索得到零低 SOC 解，但产量低于 Layer 9 {abs(delta(best['kpi'], layer9_best['kpi'])['total_tons_delta']):,.0f} t。当前应继续固定 Layer 9 作为生产基线。"
        )
    else:
        lines.append("ML 搜索未找到零低 SOC 解，不能替代 Layer 9。")
    (TASK_ROOT / "docs" / "layer10_ml_policy_search_conclusion.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    started = time.perf_counter()
    rng = random.Random(20260710)
    observations = seed_observations()
    generation_summaries = []
    backends = []
    workers_used = []
    for generation in range(3):
        candidates = sample_candidates(observations, generation, rng, count=10 if generation == 0 else 8)
        results, backend, workers = evaluate_configs(candidates, generation)
        backends.append(backend)
        workers_used.append(workers)
        for item in results:
            observations.append({
                "source": f"ml_generation_{generation}",
                "config_name": item["config_name"],
                "config": item["config"],
                "kpi": item["kpi"],
                "hard_reward": item["hard_reward"],
                "production_reward": item["production_reward"],
                "surrogate_predicted_reward": item.get("surrogate_predicted_reward"),
            })
        best_gen = max(results, key=lambda item: item["hard_reward"])
        generation_summaries.append({
            "generation": generation,
            "candidate_count": len(candidates),
            "best_config": best_gen["config_name"],
            "best_total_tons": best_gen["kpi"]["total_tons"],
            "best_low_soc_events": best_gen["kpi"]["low_soc_events"],
            "best_hard_reward": best_gen["hard_reward"],
        })
    ranked = sorted(
        observations,
        key=lambda item: (
            item["kpi"].get("hard_constraint_violations", 0)
            + item["kpi"]["low_soc_events"]
            + item["kpi"].get("unreturned_trucks", 0),
            -item["kpi"]["total_tons"],
            item["kpi"]["truck_queue_min"],
            item["kpi"]["swap_queue_min"],
        ),
    )
    zero = [
        item
        for item in ranked
        if item["kpi"]["low_soc_events"] == 0
        and item["kpi"].get("hard_constraint_violations", 0) == 0
        and item["kpi"].get("unreturned_trucks", 0) == 0
    ]
    best_zero = max(
        zero,
        key=lambda item: (
            item["kpi"]["total_tons"],
            -item["kpi"]["truck_queue_min"],
            -item["kpi"]["swap_queue_min"],
        ),
    ) if zero else None
    best_hard = ranked[0]
    layer9 = load_json(TASK_ROOT / "outputs" / "layer9_100_truck_safety_constrained.json")
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "truck_count": 100,
            "method": "surrogate-assisted cross-entropy policy search",
            "seed_observation_count": len(seed_observations()),
            "total_observation_count": len(observations),
            "generation_summaries": generation_summaries,
            "parallel_backends": sorted(set(backends)),
            "parallel_workers_max": max(workers_used) if workers_used else 1,
        },
        "layer9_baseline": layer9,
        "observations": ranked,
        "top10": ranked[:10],
        "best_zero_low_soc": best_zero,
        "best_hard_reward": best_hard,
    }
    write_json(TASK_ROOT / "outputs" / "layer10_ml_policy_search.json", result)
    write_report(result)
    best = best_zero or best_hard
    write_json(TASK_ROOT / "configs" / "layer10_best_ml_policy_objective.json", {
        **best["config"],
        "selection_reason": "Best Layer 10 ML-assisted 100-truck policy search result.",
    })


if __name__ == "__main__":
    main()

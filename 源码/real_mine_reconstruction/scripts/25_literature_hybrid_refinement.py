"""Layer 11: literature-inspired hybrid refinement.

This layer keeps Layer 9/10 frozen and refines the Layer 10 ML policy with a
hybrid strategy inspired by simulation optimization, cross-entropy search, and
large-neighborhood local perturbation.
"""

from __future__ import annotations

import importlib.util
import json
import os
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np

TASK_ROOT = Path(__file__).resolve().parents[1]
LAYER10_SCRIPT = TASK_ROOT / "scripts" / "24_ml_cem_policy_search.py"
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json


def load_layer10_module(tag: str):
    spec = importlib.util.spec_from_file_location(f"layer11_layer10_{tag}", LAYER10_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {LAYER10_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"layer11_layer10_{tag}"] = module
    spec.loader.exec_module(module)
    return module


def clean_runtime_keys(config: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in config.items() if key not in {"selection_reason", "surrogate_predicted_reward"}}


def signature(config: dict[str, Any]) -> tuple[Any, ...]:
    layer10 = load_layer10_module("signature")
    return layer10.signature(config)


def load_observations() -> list[dict[str, Any]]:
    layer10 = load_json(TASK_ROOT / "outputs" / "layer10_ml_policy_search.json")
    observations = []
    for item in layer10["observations"]:
        config = clean_runtime_keys(dict(item["config"]))
        observations.append({
            "source": item.get("source", "layer10"),
            "config_name": item["config_name"],
            "config": config,
            "kpi": item["kpi"],
            "hard_reward": item["hard_reward"],
            "production_reward": item["production_reward"],
        })
    return observations


def mutate_config(base: dict[str, Any], name: str, rng: random.Random, scale: float) -> dict[str, Any]:
    layer10 = load_layer10_module(f"mutate_{name}")
    vector = layer10.config_to_vector(base)
    for idx, key in enumerate(layer10.vector_keys()):
        spec = layer10.PARAM_SPECS[key]
        span = float(spec["hi"] - spec["lo"])
        vector[idx] += rng.gauss(0.0, span * scale)
    config = layer10.vector_to_config(vector, name)
    config["dump_wait_weight"] = 1.15
    config["dump_balance_weight"] = 0.0
    return config


def deterministic_neighbors(best: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    idx = 0
    payload_values = [0.02, 0.03, 0.04, 0.05, 0.065, 0.08, 0.1]
    batch_values = [
        (1.8, 16),
        (1.9, 18),
        (2.0, 18),
        (2.1, 18),
        (2.2, 18),
        (2.1, 20),
        (2.3, 20),
    ]
    swap_values = [
        (1.55, 1.2),
        (1.65, 1.4),
        (1.8, 1.6),
        (1.95, 1.5),
    ]
    soc_values = [
        (50.0, 31.0, 21.0, 19.0),
        (51.0, 31.5, 21.5, 19.0),
        (52.0, 32.0, 22.0, 19.5),
        (53.0, 32.0, 22.0, 20.0),
    ]
    for payload in payload_values:
        cfg = dict(best)
        cfg["name"] = f"l11_payload_{idx:02d}"
        cfg["payload_reward_weight"] = payload
        candidates.append(cfg)
        idx += 1
    for batch_window, max_batch in batch_values:
        cfg = dict(best)
        cfg["name"] = f"l11_batch_{idx:02d}"
        cfg["batch_window_min"] = batch_window
        cfg["max_batch_size"] = max_batch
        candidates.append(cfg)
        idx += 1
    for swap_wait, station_balance in swap_values:
        cfg = dict(best)
        cfg["name"] = f"l11_swap_{idx:02d}"
        cfg["swap_wait_weight"] = swap_wait
        cfg["station_balance_weight"] = station_balance
        candidates.append(cfg)
        idx += 1
    for preventive, force, safety, arrival_safety in soc_values:
        cfg = dict(best)
        cfg["name"] = f"l11_soc_{idx:02d}"
        cfg["preventive_swap_soc"] = preventive
        cfg["force_swap_soc"] = force
        cfg["safety_soc"] = safety
        cfg["swap_arrival_safety_soc"] = arrival_safety
        candidates.append(cfg)
        idx += 1
    return [clean_runtime_keys(cfg) for cfg in candidates]


def surrogate_trust_region(observations: list[dict[str, Any]], rng: random.Random, count: int) -> list[dict[str, Any]]:
    layer10 = load_layer10_module("trust_region")
    ranked = sorted(observations, key=lambda item: item["hard_reward"], reverse=True)
    elites = ranked[:8]
    vectors = [layer10.config_to_vector(item["config"]) for item in observations]
    rewards = [float(item["hard_reward"]) for item in observations]
    model = layer10.fit_ridge(vectors, rewards, alpha=0.08)
    elite_matrix = np.vstack([layer10.config_to_vector(item["config"]) for item in elites])
    mean = elite_matrix.mean(axis=0)
    std = elite_matrix.std(axis=0)
    pool = []
    for _ in range(260):
        vector = mean.copy()
        for idx, key in enumerate(layer10.vector_keys()):
            span = float(layer10.PARAM_SPECS[key]["hi"] - layer10.PARAM_SPECS[key]["lo"])
            sigma = max(float(std[idx]), span * 0.045)
            vector[idx] = rng.gauss(float(mean[idx]), sigma)
            vector[idx] = float(layer10.clamp_value(key, vector[idx]))
        pool.append(vector)
    matrix = np.vstack(pool)
    predicted = layer10.predict_reward(model, matrix)
    used = {layer10.signature(item["config"]) for item in observations}
    candidates = []
    for rank_idx in np.argsort(-predicted):
        config = layer10.vector_to_config(matrix[int(rank_idx)], f"l11_surrogate_{len(candidates):02d}")
        config["dump_wait_weight"] = 1.15
        config["dump_balance_weight"] = 0.0
        sig = layer10.signature(config)
        if sig in used:
            continue
        config["surrogate_predicted_reward"] = round(float(predicted[int(rank_idx)]), 3)
        candidates.append(config)
        used.add(sig)
        if len(candidates) >= count:
            break
    return candidates


def build_candidates() -> list[dict[str, Any]]:
    rng = random.Random(20260711)
    layer10 = load_json(TASK_ROOT / "outputs" / "layer10_ml_policy_search.json")
    best = clean_runtime_keys(dict(layer10["best_zero_low_soc"]["config"]))
    observations = load_observations()
    candidates = deterministic_neighbors(best)
    for i in range(10):
        candidates.append(mutate_config(best, f"l11_mutate_{i:02d}", rng, scale=0.045))
    candidates.extend(surrogate_trust_region(observations, rng, count=14))
    unique: list[dict[str, Any]] = []
    seen = {signature(item["config"]) for item in observations}
    for config in candidates:
        sig = signature(config)
        if sig in seen:
            continue
        seen.add(sig)
        unique.append(config)
    return unique[:36]


def run_one(index: int, config: dict[str, Any]) -> dict[str, Any]:
    layer10 = load_layer10_module(f"worker_{os.getpid()}_{index}")
    return layer10.run_one(1100 + index, config)


def evaluate(configs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str, int]:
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
        futures = {executor.submit(run_one, idx, cfg): cfg["name"] for idx, cfg in enumerate(configs)}
        for future in as_completed(futures):
            item = future.result()
            results.append(item)
            print(json.dumps({
                "config": item["config_name"],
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
    layer10 = result["layer10_baseline"]
    layer9 = layer10["layer9_baseline"]
    previous = layer9["previous_100_truck"]
    basic = previous["policies"]["basic"]
    rolling = previous["policies"]["rolling"]
    best = result["best_zero_low_soc"] or result["best_hard_reward"]
    lines = [
        "# Layer 11 顶刊方法启发的混合优化结论",
        "",
        "## 方法来源与本层实现",
        "",
        "本层参考三类高水平文献路线：",
        "",
        "- 仿真优化/代理模型：用已评估样本训练低成本 surrogate，再把昂贵仿真预算集中到高潜力候选。",
        "- Cross-Entropy Method：围绕精英样本更新采样分布，持续向高奖励区域收缩。",
        "- ALNS/大邻域思想：对当前最佳解做成组扰动，例如批窗口、候选集、SOC阈值、换电站权重和载重奖励。",
        "",
        "硬安全奖励仍然保持：",
        "",
        "```text",
        "候选先按硬约束可行性筛选，再按总运量、总排队、换电排队做字典序选择；标量奖励仅用于代理模型拟合。",
        "```",
        "",
        "## 最佳结果",
        "",
        f"- 配置：`{best['config_name']}`",
        f"- 总运量：{best['kpi']['total_tons']:,.0f} t",
        f"- 完成趟次：{best['kpi']['completed_trips']:,}",
        f"- 总排队：{best['kpi']['truck_queue_min']:,.3f} min",
        f"- 换电排队：{best['kpi']['swap_queue_min']:,.3f} min",
        f"- 低 SOC：{best['kpi']['low_soc_events']}",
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
        "相对 Layer 10 ML：",
        "",
        "```json",
        json.dumps(delta(best["kpi"], layer10["best_zero_low_soc"]["kpi"]), ensure_ascii=False, indent=2),
        "```",
        "",
        "## Top 10",
        "",
        "| 配置 | 总运量 t | 趟次 | 总排队 min | 换电排队 min | 低SOC |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for item in result["top10"]:
        kpi = item["kpi"]
        lines.append(
            f"| {item['config_name']} | {kpi['total_tons']:,.0f} | {kpi['completed_trips']:,} | "
            f"{kpi['truck_queue_min']:,.3f} | {kpi['swap_queue_min']:,.3f} | {kpi['low_soc_events']} |"
        )
    (TASK_ROOT / "docs" / "layer11_literature_hybrid_refinement_conclusion.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    started = time.perf_counter()
    candidates = build_candidates()
    results, backend, workers = evaluate(candidates)
    layer10 = load_json(TASK_ROOT / "outputs" / "layer10_ml_policy_search.json")
    observations = []
    for item in layer10["observations"]:
        observations.append({
            "source": item.get("source", "layer10"),
            "config_name": item["config_name"],
            "config": clean_runtime_keys(dict(item["config"])),
            "kpi": item["kpi"],
            "hard_reward": item["hard_reward"],
            "production_reward": item["production_reward"],
        })
    for item in results:
        observations.append({
            "source": "layer11",
            "config_name": item["config_name"],
            "config": clean_runtime_keys(dict(item["config"])),
            "kpi": item["kpi"],
            "hard_reward": item["hard_reward"],
            "production_reward": item["production_reward"],
            "surrogate_predicted_reward": item.get("surrogate_predicted_reward"),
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
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "truck_count": 100,
            "method": "surrogate trust region + cross-entropy elite refinement + local large-neighborhood perturbation",
            "candidate_count": len(candidates),
            "parallel_backend": backend,
            "parallel_workers": workers,
        },
        "paper_method_notes": [
            "Simulation optimization uses a simulator as the expensive evaluator and searches policy/design parameters.",
            "Cross-entropy method updates a sampling distribution toward elite solutions.",
            "ALNS-style large-neighborhood perturbation changes groups of related parameters instead of one scalar at a time.",
        ],
        "layer10_baseline": layer10,
        "new_results": sorted(results, key=lambda item: item["hard_reward"], reverse=True),
        "observations": ranked,
        "top10": ranked[:10],
        "best_zero_low_soc": best_zero,
        "best_hard_reward": best_hard,
    }
    write_json(TASK_ROOT / "outputs" / "layer11_literature_hybrid_refinement.json", result)
    write_report(result)
    best = best_zero or best_hard
    write_json(TASK_ROOT / "configs" / "layer11_best_literature_hybrid_objective.json", {
        **best["config"],
        "selection_reason": "Best Layer 11 literature-inspired hybrid refinement result.",
    })


if __name__ == "__main__":
    main()

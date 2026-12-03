"""Tune MPC and auction weights on the real-road simulator."""

from __future__ import annotations

import importlib.util
import itertools
import json
import sys
import time
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json
from src.real_route_network import RealRouteNetwork


def load_policy_module():
    module_path = TASK_ROOT / "scripts" / "13_run_small_scale_policy_comparison.py"
    spec = importlib.util.spec_from_file_location("policy_tune_mod", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["policy_tune_mod"] = module
    spec.loader.exec_module(module)
    return module


def run_policy(policy_mod, route_network, task_summary, truck_count: int, policy: str, params: dict[str, float]) -> dict[str, Any]:
    policy_mod.TRUCK_COUNT = truck_count
    policy_mod.STRATEGY_PARAMS[policy] = {**policy_mod.STRATEGY_PARAMS.get(policy, {}), **params}
    sim = policy_mod.SmallScaleSimulator(policy, task_summary, route_network)
    return sim.run()


def objective(kpi: dict[str, Any]) -> float:
    # Primary objective is production. Queue time is a secondary tie breaker.
    return float(kpi["total_tons"]) - 0.03 * float(kpi["truck_queue_min"]) - 0.08 * float(kpi["low_soc_events"]) * 100.0


def param_grid(base: dict[str, float], choices: dict[str, list[float]]) -> list[dict[str, float]]:
    keys = list(choices)
    rows = []
    for combo in itertools.product(*[choices[key] for key in keys]):
        row = dict(base)
        row.update(dict(zip(keys, combo)))
        rows.append(row)
    return rows


def tune_for_case(policy_mod, truck_count: int, policy: str, candidates: list[dict[str, float]]) -> dict[str, Any]:
    inference = load_json(TASK_ROOT / "outputs" / "task_type_inference.json")
    task_summary = inference["task_type_summary"]
    route_network = RealRouteNetwork(TASK_ROOT)
    scored = []
    for idx, params in enumerate(candidates, start=1):
        kpi = run_policy(policy_mod, route_network, task_summary, truck_count, policy, params)
        scored.append({
            "rank_score": objective(kpi),
            "candidate_index": idx,
            "policy": policy,
            "truck_count": truck_count,
            "params": params,
            "kpi": kpi,
        })
    scored.sort(key=lambda item: item["rank_score"], reverse=True)
    return {
        "truck_count": truck_count,
        "policy": policy,
        "best": scored[0],
        "top5": scored[:5],
        "candidate_count": len(candidates),
    }


def write_report(result: dict[str, Any]) -> None:
    lines = [
        "# Layer 1/2 权重搜索结论",
        "",
        "## 搜索目的",
        "",
        "上一轮分层实验显示 MPC 和 Auction 机制已经接入真实路网仿真，但默认权重没有超过 Rolling Greedy。本轮将策略参数显式化，并做小规模网格搜索，目标函数以总产量为主，排队和低 SOC 风险为次级惩罚。",
        "",
        "目标函数：",
        "",
        "```text",
        "score = total_tons - 0.03 * truck_queue_min - 8 * low_soc_events",
        "```",
        "",
    ]
    for item in result["results"]:
        best = item["best"]
        kpi = best["kpi"]
        lines.extend([
            f"## {item['truck_count']} 车 {item['policy']} 最优候选",
            "",
            f"- 候选数量：{item['candidate_count']}",
            f"- 总产量：{kpi['total_tons']} t",
            f"- 完成趟次：{kpi['completed_trips']}",
            f"- 总排队：{kpi['truck_queue_min']} min",
            f"- 换电排队：{kpi['swap_queue_min']} min",
            f"- 低 SOC 风险：{kpi['low_soc_events']}",
            f"- 参数：`{json.dumps(best['params'], ensure_ascii=False)}`",
            "",
        ])
    lines.extend([
        "## 结论",
        "",
        "1. 权重搜索用于判断机制潜力，不代表最终最优参数。",
        "2. 如果搜索最优仍弱于 Rolling Greedy，下一步应扩大搜索空间或改目标结构，而不是继续增加复杂度。",
        "3. 50 车场景更能暴露换电与卸载瓶颈，后续建议把换电站容量和物料比例作为硬约束纳入。",
    ])
    (TASK_ROOT / "docs" / "strategy_weight_tuning_report.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    policy_mod = load_policy_module()
    mpc_base = policy_mod.STRATEGY_PARAMS["mpc"]
    auction_base = policy_mod.STRATEGY_PARAMS["auction"]
    mpc_candidates = param_grid(mpc_base, {
        "next_weight": [0.0, 0.12, 0.24],
        "dump_wait_weight": [0.7, 1.0, 1.3],
        "swap_buffer": [18.0, 22.0],
    })
    auction_candidates = param_grid(auction_base, {
        "dump_wait_price": [0.6, 1.0, 1.4],
        "shovel_price": [0.0, 0.2, 0.45],
        "station_balance_price": [0.8, 1.4],
    })
    results = []
    for truck_count in [20, 50]:
        results.append(tune_for_case(policy_mod, truck_count, "mpc", mpc_candidates))
        results.append(tune_for_case(policy_mod, truck_count, "auction", auction_candidates))
    output = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "objective": "total_tons - 0.03 * truck_queue_min - 8 * low_soc_events",
        },
        "results": results,
    }
    write_json(TASK_ROOT / "outputs" / "strategy_weight_tuning.json", output)
    write_report(output)
    print(json.dumps({
        f"{item['truck_count']}_{item['policy']}": {
            "total_tons": item["best"]["kpi"]["total_tons"],
            "queue": item["best"]["kpi"]["truck_queue_min"],
            "params": item["best"]["params"],
        }
        for item in results
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

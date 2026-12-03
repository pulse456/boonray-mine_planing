"""Full task-chain ALNS prototype on the real road-network simulator.

The solution is explicit:
    truck_id -> [shovel_id, shovel_id, ...]

ALNS destroy/repair modifies these truck task chains directly. Battery swaps
are still inserted online as safety actions during evaluation.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.real_route_network import RealRouteNetwork
from src.stream_json import load_json, write_json

RNG_SEED = 20260708
CHAIN_LENGTH = {20: 72, 50: 52}


def load_policy_module():
    module_path = TASK_ROOT / "scripts" / "13_run_small_scale_policy_comparison.py"
    spec = importlib.util.spec_from_file_location("policy_chain_mod", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["policy_chain_mod"] = module
    spec.loader.exec_module(module)
    return module


def objective(kpi: dict[str, Any]) -> float:
    return (
        float(kpi["total_tons"])
        - 0.025 * float(kpi["truck_queue_min"])
        - 0.015 * float(kpi["swap_queue_min"])
        - 150.0 * float(kpi["low_soc_events"])
    )


def load_initial_chains(truck_count: int, shovels: list[str]) -> dict[str, list[str]]:
    suffix = "_50" if truck_count == 50 else ""
    path = TASK_ROOT / "outputs" / f"small_scale_policy_animation{suffix}.json"
    chains = {f"T{i+1:02d}": [] for i in range(truck_count)}
    if path.exists():
        data = load_json(path)
        events = data.get("policies", {}).get("rolling", {}).get("production_events", [])
        for event in sorted(events, key=lambda item: item["time"]):
            truck_id = event["truck_id"]
            if truck_id in chains:
                chains[truck_id].append(event["shovel_id"])

    target_len = CHAIN_LENGTH.get(truck_count, 60)
    for idx, truck_id in enumerate(chains):
        if not chains[truck_id]:
            chains[truck_id] = [shovels[(idx + step) % len(shovels)] for step in range(target_len)]
        else:
            base = list(chains[truck_id])
            while len(chains[truck_id]) < target_len:
                chains[truck_id].extend(base)
            chains[truck_id] = chains[truck_id][:target_len]
    return chains


class TaskChainSimulator:
    def __init__(self, policy_mod, task_summary: dict[str, Any], route_network: RealRouteNetwork, chains: dict[str, list[str]]):
        self.policy_mod = policy_mod
        self.base = policy_mod.SmallScaleSimulator("rolling", task_summary, route_network)
        self.base.policy = "task_chain_alns"
        self.chains = chains
        self.ptr = {truck_id: 0 for truck_id in chains}
        self.shovel_by_id = {shovel.shovel_id: shovel for shovel in self.base.shovels}

    def __getattr__(self, name: str):
        return getattr(self.base, name)

    def preview_shovel(self, truck, now: float):
        chain = self.chains[truck.truck_id]
        start = self.ptr[truck.truck_id] % len(chain)
        for offset in range(min(8, len(chain))):
            shovel_id = chain[(start + offset) % len(chain)]
            shovel = self.shovel_by_id[shovel_id]
            if self.base.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, shovel, now, safety_soc=16.0):
                return shovel, offset
        return None, 0

    def consume(self, truck_id: str, offset: int) -> None:
        self.ptr[truck_id] = (self.ptr[truck_id] + offset + 1) % len(self.chains[truck_id])

    def dispatch_truck(self, truck, now: float) -> None:
        if now >= self.policy_mod.SHIFT_MIN:
            return
        self.base.kpi["dispatch_count"] += 1
        shovel, offset = self.preview_shovel(truck, now)
        if truck.soc < 30.0 or shovel is None:
            self.base.schedule_swap(truck, now, self.base.choose_station_rolling(truck, now), "forced")
            return
        next_soc = self.base.expected_cycle_soc(truck, shovel)
        station = self.base.choose_station_rolling(truck, now)
        travel, _ = self.base.route_to_station(truck, station)
        station_wait = self.base.predicted_station_wait(station, now + travel)
        if truck.soc - next_soc < 20.0:
            self.base.schedule_swap(truck, now, station, "preventive")
            return
        if truck.soc < 42.0 and station_wait < 5.0:
            self.base.schedule_swap(truck, now, station, "preventive")
            return
        self.consume(truck.truck_id, offset)
        self.base.schedule_production(truck, now, shovel)

    def run(self) -> dict[str, Any]:
        for truck_id in self.base.trucks:
            self.base.push(0.0, truck_id)
        while self.base.events:
            now, _seq, truck_id = self.base.events[0]
            import heapq

            now, _seq, truck_id = heapq.heappop(self.base.events)
            if now > self.policy_mod.SHIFT_MIN:
                break
            self.dispatch_truck(self.base.trucks[truck_id], now)
        return self.base.finish()


def evaluate(policy_mod, route_network, task_summary, truck_count: int, chains: dict[str, list[str]]) -> dict[str, Any]:
    policy_mod.TRUCK_COUNT = truck_count
    sim = TaskChainSimulator(policy_mod, task_summary, route_network, chains)
    return sim.run()


def chain_counts(chains: dict[str, list[str]], shovels: list[str]) -> dict[str, int]:
    counts = {shovel: 0 for shovel in shovels}
    for chain in chains.values():
        for shovel in chain:
            counts[shovel] = counts.get(shovel, 0) + 1
    return counts


def repair_segment(
    chain: list[str],
    start: int,
    length: int,
    shovels: list[str],
    rng: random.Random,
    mode: str,
    global_counts: dict[str, int],
) -> None:
    if mode == "balanced":
        ordered = sorted(shovels, key=lambda sid: (global_counts.get(sid, 0), rng.random()))
        for i in range(length):
            chain[(start + i) % len(chain)] = ordered[i % len(ordered)]
    elif mode == "spoil_push":
        spoil = [sid for sid in shovels if int(sid[2:]) >= 5]
        for i in range(length):
            chain[(start + i) % len(chain)] = rng.choice(spoil)
    elif mode == "coal_push":
        coal = [sid for sid in shovels if int(sid[2:]) <= 4]
        for i in range(length):
            chain[(start + i) % len(chain)] = rng.choice(coal)
    else:
        for i in range(length):
            chain[(start + i) % len(chain)] = rng.choice(shovels)


def mutate(chains: dict[str, list[str]], shovels: list[str], rng: random.Random) -> dict[str, list[str]]:
    candidate = copy.deepcopy(chains)
    truck_ids = list(candidate)
    destroy_truck_count = max(1, round(len(truck_ids) * rng.choice([0.12, 0.18, 0.26])))
    selected = rng.sample(truck_ids, destroy_truck_count)
    counts = chain_counts(candidate, shovels)
    mode = rng.choice(["balanced", "random", "spoil_push", "coal_push"])
    for truck_id in selected:
        chain = candidate[truck_id]
        length = rng.randint(3, min(10, len(chain)))
        start = rng.randrange(len(chain))
        repair_segment(chain, start, length, shovels, rng, mode, counts)
    return candidate


def search_case(policy_mod, truck_count: int, iterations: int) -> dict[str, Any]:
    rng = random.Random(RNG_SEED + truck_count * 17)
    policy_mod.TRUCK_COUNT = truck_count
    inference = load_json(TASK_ROOT / "outputs" / "task_type_inference.json")
    task_summary = inference["task_type_summary"]
    route_network = RealRouteNetwork(TASK_ROOT)
    shovels = [item["id"] for item in policy_mod.RESOURCE_LAYOUT["shovels"]]

    current_chains = load_initial_chains(truck_count, shovels)
    current_kpi = evaluate(policy_mod, route_network, task_summary, truck_count, current_chains)
    current_score = objective(current_kpi)
    best = {
        "iteration": 0,
        "score": current_score,
        "kpi": current_kpi,
        "chains": current_chains,
    }
    history = [{
        "iteration": 0,
        "accepted": True,
        "score": current_score,
        "total_tons": current_kpi["total_tons"],
        "truck_queue_min": current_kpi["truck_queue_min"],
        "swap_queue_min": current_kpi["swap_queue_min"],
        "low_soc_events": current_kpi["low_soc_events"],
    }]

    temperature = 700.0
    for iteration in range(1, iterations + 1):
        candidate_chains = mutate(current_chains, shovels, rng)
        candidate_kpi = evaluate(policy_mod, route_network, task_summary, truck_count, candidate_chains)
        candidate_score = objective(candidate_kpi)
        delta = candidate_score - current_score
        accept = delta >= 0 or rng.random() < math.exp(delta / max(1e-9, temperature))
        if accept:
            current_chains = candidate_chains
            current_kpi = candidate_kpi
            current_score = candidate_score
        if candidate_score > best["score"]:
            best = {
                "iteration": iteration,
                "score": candidate_score,
                "kpi": candidate_kpi,
                "chains": candidate_chains,
            }
        history.append({
            "iteration": iteration,
            "accepted": accept,
            "score": candidate_score,
            "total_tons": candidate_kpi["total_tons"],
            "truck_queue_min": candidate_kpi["truck_queue_min"],
            "swap_queue_min": candidate_kpi["swap_queue_min"],
            "low_soc_events": candidate_kpi["low_soc_events"],
        })
        temperature *= 0.9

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


def compact_chains(chains: dict[str, list[str]], limit: int = 12) -> dict[str, list[str]]:
    return {truck_id: chain[:limit] for truck_id, chain in chains.items()}


def write_report(result: dict[str, Any]) -> None:
    layer_data = load_json(TASK_ROOT / "outputs" / "strategy_layer_experiments.json")
    by_count = {case["truck_count"]: case for case in layer_data["cases"]}
    lines = [
        "# 完整任务链 ALNS 原型结论",
        "",
        "## 本层增加内容",
        "",
        "本层将解结构从“策略参数”升级为显式车辆任务链：",
        "",
        "```text",
        "solution = {truck_id: [EX03, EX07, EX02, ...]}",
        "```",
        "",
        "车辆按任务链中的挖机顺序执行运输任务；换电仍作为运行时安全动作插入。ALNS 的 destroy/repair 直接修改每辆车任务链中的若干连续片段。",
        "",
        "## 搜索机制",
        "",
        "- 初始解：从 Rolling Greedy 的真实仿真轨迹中抽取每辆车实际服务过的挖机序列。",
        "- Destroy：随机选择一部分车辆，释放其任务链中的一个连续片段。",
        "- Repair：用 balanced/random/spoil_push/coal_push 四种规则重建片段。",
        "- Accept：改善即接受，劣解按模拟退火概率接受。",
        "",
        "评价目标：",
        "",
        "```text",
        "score = total_tons - 0.025 * truck_queue_min - 0.015 * swap_queue_min - 150 * low_soc_events",
        "```",
        "",
    ]
    for case in result["cases"]:
        truck_count = case["truck_count"]
        rolling = by_count[truck_count]["policies"]["rolling"]
        best = case["best"]
        kpi = best["kpi"]
        lines.extend([
            f"## {truck_count} 车结果",
            "",
            f"- 初始任务链产量：{case['initial']['total_tons']} t",
            f"- 最优任务链产量：{kpi['total_tons']} t",
            f"- 最优完成趟次：{kpi['completed_trips']}",
            f"- 最优总排队：{kpi['truck_queue_min']} min",
            f"- 最优换电排队：{kpi['swap_queue_min']} min",
            f"- 低 SOC 风险：{kpi['low_soc_events']}",
            f"- 最优出现迭代：{best['iteration']}",
            "",
            "相对 Rolling Greedy：",
            "",
            "```json",
            json.dumps(delta(best, rolling), ensure_ascii=False, indent=2),
            "```",
            "",
            "部分任务链示例，每辆车只展示前 12 个任务：",
            "",
            "```json",
            json.dumps(compact_chains(best["chains"]), ensure_ascii=False, indent=2),
            "```",
            "",
        ])
    lines.extend([
        "## 结论",
        "",
        "完整任务链 ALNS 已经具备闭环：显式任务链、destroy/repair、完整真实路网评价和结论输出。",
        "",
        "当前版本仍是原型，换电动作没有进入任务链，而是由 SOC 安全规则在线插入。下一步若要继续提高严谨性，应把 `swap(BS)` 也写入任务链，并让 repair 同时决定挖机、卸点和换电站。",
    ])
    (TASK_ROOT / "docs" / "layer4_task_chain_alns_conclusion.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    policy_mod = load_policy_module()
    cases = [
        search_case(policy_mod, truck_count=20, iterations=20),
        search_case(policy_mod, truck_count=50, iterations=20),
    ]
    # Store compact chains in the JSON to keep file size manageable.
    json_cases = []
    for case in cases:
        stored = copy.deepcopy(case)
        stored["best"]["chains_preview"] = compact_chains(stored["best"].pop("chains"), limit=20)
        json_cases.append(stored)
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "seed": RNG_SEED,
            "iterations_per_case": 20,
            "note": "Full task-chain ALNS prototype. Battery swaps are inserted online by SOC safety rules.",
        },
        "cases": cases,
    }
    json_result = {**result, "cases": json_cases}
    write_json(TASK_ROOT / "outputs" / "layer4_task_chain_alns.json", json_result)
    write_report(result)
    print(json.dumps({
        case["truck_count"]: {
            "initial_total_tons": case["initial"]["total_tons"],
            "best_total_tons": case["best"]["kpi"]["total_tons"],
            "best_queue_min": case["best"]["kpi"]["truck_queue_min"],
            "best_iteration": case["best"]["iteration"],
        }
        for case in cases
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

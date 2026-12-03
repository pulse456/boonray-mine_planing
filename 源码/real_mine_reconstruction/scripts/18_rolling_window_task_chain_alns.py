"""Layer 5: rolling-window task-chain ALNS prototype.

Every planning interval, generate short shovel chains for trucks over a future
horizon. ALNS modifies those short chains. Execution still happens in the
discrete-event simulator with real-road routes, queueing, SOC, and swaps.
"""

from __future__ import annotations

import copy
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
PLAN_INTERVAL_MIN = 15.0
HORIZON_MIN = 60.0
CHAIN_LEN = 4
ALNS_ITER = 8


def load_policy_module():
    module_path = TASK_ROOT / "scripts" / "13_run_small_scale_policy_comparison.py"
    spec = importlib.util.spec_from_file_location("policy_window_mod", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["policy_window_mod"] = module
    spec.loader.exec_module(module)
    return module


class RollingWindowChainSimulator:
    def __init__(self, policy_mod, task_summary: dict[str, Any], route_network: RealRouteNetwork, seed: int = RNG_SEED):
        self.policy_mod = policy_mod
        self.base = policy_mod.SmallScaleSimulator("auction", task_summary, route_network, seed=seed)
        self.base.policy = "rolling_window_chain_alns"
        self.rng = random.Random(seed + policy_mod.TRUCK_COUNT)
        self.shovel_by_id = {shovel.shovel_id: shovel for shovel in self.base.shovels}
        self.shovel_ids = list(self.shovel_by_id)
        self.window_plan: dict[str, list[str]] = {}
        self.window_ptr: dict[str, int] = {}
        self.next_replan_at = -1.0
        self.replan_count = 0
        self.replan_history: list[dict[str, Any]] = []

    def __getattr__(self, name: str):
        return getattr(self.base, name)

    def route_cost(self, from_id: str, to_id: str, truck_type: str, payload: str) -> tuple[float, float]:
        route = self.base.route(from_id, to_id, truck_type, payload)
        return route.travel_time_min, route.soc_delta_pct

    def clone_state(self) -> dict[str, Any]:
        return {
            "shovel_available": {s.shovel_id: s.available_at for s in self.base.shovels},
            "shovel_jobs": {s.shovel_id: s.jobs for s in self.base.shovels},
            "dump_available": {m: [d.available_at for d in dumps] for m, dumps in self.base.dump_servers.items()},
            "station_available": {s.station_id: s.service_available_at for s in self.base.stations},
        }

    def greedy_seed_plan(self, now: float) -> dict[str, list[str]]:
        plan: dict[str, list[str]] = {}
        state = self.clone_state()
        trucks = sorted(self.base.trucks.values(), key=lambda truck: (truck.active_until, truck.truck_id))
        for truck in trucks:
            loc_id = truck.loc_id
            soc = truck.soc
            t = max(now, truck.active_until)
            chain = []
            for _ in range(CHAIN_LEN):
                best = None
                for shovel in self.base.shovels:
                    estimate = self.approx_cycle(loc_id, truck.truck_type, soc, shovel.shovel_id, t, state)
                    if estimate is None:
                        continue
                    score = estimate["finish"] - t + estimate["queue"] * 1.2
                    if best is None or score < best[0]:
                        best = (score, estimate, shovel.shovel_id)
                if best is None:
                    break
                _score, estimate, shovel_id = best
                chain.append(shovel_id)
                self.apply_approx(estimate, state)
                t = estimate["finish"]
                soc = estimate["remaining_soc"]
                loc_id = estimate["dump_id"]
                if t > now + HORIZON_MIN:
                    break
            if not chain:
                chain = [self.rng.choice(self.shovel_ids)]
            plan[truck.truck_id] = chain
        return plan

    def approx_cycle(
        self,
        from_id: str,
        truck_type: str,
        soc: float,
        shovel_id: str,
        now: float,
        state: dict[str, Any],
    ) -> dict[str, Any] | None:
        shovel = self.shovel_by_id[shovel_id]
        dump_id = "COAL_DUMP" if shovel.material == "coal" else "SPOIL_DUMP"
        empty_t, empty_soc = self.route_cost(from_id, shovel_id, truck_type, "empty")
        loaded_t, loaded_soc = self.route_cost(shovel_id, dump_id, truck_type, "loaded")
        soc_need = empty_soc + loaded_soc
        if soc - soc_need < 16.0:
            return None
        arrival_load = now + empty_t
        start_load = max(arrival_load, state["shovel_available"][shovel_id])
        load_wait = start_load - arrival_load
        finish_load = start_load + shovel.loading_min
        dump_list = state["dump_available"][shovel.material]
        dump_idx = min(range(len(dump_list)), key=lambda idx: dump_list[idx])
        arrival_dump = finish_load + loaded_t
        start_dump = max(arrival_dump, dump_list[dump_idx])
        dump_wait = start_dump - arrival_dump
        finish = start_dump + self.base.unload_time(shovel.material)
        return {
            "shovel_id": shovel_id,
            "material": shovel.material,
            "dump_id": dump_id,
            "dump_idx": dump_idx,
            "finish": finish,
            "queue": load_wait + dump_wait,
            "load_wait": load_wait,
            "dump_wait": dump_wait,
            "remaining_soc": soc - soc_need,
            "payload": self.policy_mod.TRUCK_TYPES[truck_type]["payload_t"],
        }

    def apply_approx(self, estimate: dict[str, Any], state: dict[str, Any]) -> None:
        shovel = self.shovel_by_id[estimate["shovel_id"]]
        state["shovel_available"][estimate["shovel_id"]] = estimate["finish"] - self.base.unload_time(shovel.material) - estimate["dump_wait"]
        state["shovel_jobs"][estimate["shovel_id"]] += 1
        state["dump_available"][estimate["material"]][estimate["dump_idx"]] = estimate["finish"]

    def score_plan(self, plan: dict[str, list[str]], now: float) -> float:
        state = self.clone_state()
        total_tons = 0.0
        queue = 0.0
        low_soc = 0
        trucks = sorted(self.base.trucks.values(), key=lambda truck: (truck.active_until, truck.truck_id))
        for truck in trucks:
            loc_id = truck.loc_id
            soc = truck.soc
            t = max(now, truck.active_until)
            for shovel_id in plan.get(truck.truck_id, []):
                if t > now + HORIZON_MIN:
                    break
                estimate = self.approx_cycle(loc_id, truck.truck_type, soc, shovel_id, t, state)
                if estimate is None:
                    low_soc += 1
                    station = self.base.choose_station_rolling(truck, t)
                    travel, _ = self.route_cost(loc_id, station.station_id, truck.truck_type, "empty")
                    t += travel + 9.0
                    soc = 100.0
                    loc_id = station.station_id
                    continue
                self.apply_approx(estimate, state)
                if estimate["finish"] <= now + HORIZON_MIN:
                    total_tons += estimate["payload"]
                queue += estimate["queue"]
                t = estimate["finish"]
                soc = estimate["remaining_soc"]
                loc_id = estimate["dump_id"]
        balance_penalty = 0.0
        job_values = list(state["shovel_jobs"].values())
        if len(job_values) > 1:
            mean = sum(job_values) / len(job_values)
            balance_penalty = sum(abs(v - mean) for v in job_values)
        return total_tons * 25.0 - queue * 1.8 - low_soc * 80.0 - balance_penalty * 0.4

    def mutate_plan(self, plan: dict[str, list[str]]) -> dict[str, list[str]]:
        candidate = copy.deepcopy(plan)
        truck_ids = list(candidate)
        selected_count = max(1, round(len(truck_ids) * self.rng.choice([0.12, 0.2, 0.3])))
        selected = self.rng.sample(truck_ids, selected_count)
        mode = self.rng.choice(["balanced", "random", "spoil", "coal"])
        counts = {sid: 0 for sid in self.shovel_ids}
        for chain in candidate.values():
            for sid in chain:
                counts[sid] = counts.get(sid, 0) + 1
        for truck_id in selected:
            chain = candidate[truck_id]
            if not chain:
                chain.append(self.rng.choice(self.shovel_ids))
            start = self.rng.randrange(len(chain))
            length = self.rng.randint(1, min(3, len(chain)))
            for offset in range(length):
                if mode == "balanced":
                    sid = min(self.shovel_ids, key=lambda item: (counts.get(item, 0), self.rng.random()))
                elif mode == "spoil":
                    sid = self.rng.choice([s for s in self.shovel_ids if int(s[2:]) >= 5])
                elif mode == "coal":
                    sid = self.rng.choice([s for s in self.shovel_ids if int(s[2:]) <= 4])
                else:
                    sid = self.rng.choice(self.shovel_ids)
                chain[(start + offset) % len(chain)] = sid
                counts[sid] = counts.get(sid, 0) + 1
        return candidate

    def replan(self, now: float) -> None:
        current = self.greedy_seed_plan(now)
        current_score = self.score_plan(current, now)
        best = current
        best_score = current_score
        temperature = 400.0
        for _ in range(ALNS_ITER):
            candidate = self.mutate_plan(current)
            score = self.score_plan(candidate, now)
            delta = score - current_score
            if delta >= 0 or self.rng.random() < math.exp(delta / max(1e-9, temperature)):
                current = candidate
                current_score = score
            if score > best_score:
                best = candidate
                best_score = score
            temperature *= 0.85
        self.window_plan = best
        self.window_ptr = {truck_id: 0 for truck_id in best}
        self.next_replan_at = now + PLAN_INTERVAL_MIN
        self.replan_count += 1
        self.replan_history.append({
            "time": round(now, 3),
            "score": round(best_score, 3),
            "planned_trucks": len(best),
        })

    def next_shovel_for(self, truck_id: str) -> str | None:
        chain = self.window_plan.get(truck_id)
        if not chain:
            return None
        ptr = self.window_ptr.get(truck_id, 0)
        shovel_id = chain[ptr % len(chain)]
        self.window_ptr[truck_id] = ptr + 1
        return shovel_id

    def dispatch_truck(self, truck, now: float) -> None:
        if now >= self.policy_mod.SHIFT_MIN:
            return
        if now >= self.next_replan_at or truck.truck_id not in self.window_plan:
            self.replan(now)
        self.base.kpi["dispatch_count"] += 1
        shovel_id = self.next_shovel_for(truck.truck_id)
        shovel = self.shovel_by_id.get(shovel_id) if shovel_id else None
        if shovel is None:
            shovel = self.base.choose_shovel_rolling(truck, now)
        else:
            rolling_shovel = self.base.choose_shovel_rolling(truck, now)
            if rolling_shovel is not None:
                planned = self.base.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, shovel, now, safety_soc=16.0)
                rolling = self.base.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, rolling_shovel, now, safety_soc=16.0)
                if planned is None or (rolling is not None and planned["cycle_time"] > rolling["cycle_time"] + 8.0):
                    shovel = rolling_shovel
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
        self.base.schedule_production(truck, now, shovel)

    def run(self) -> dict[str, Any]:
        for truck_id in self.base.trucks:
            self.base.push(0.0, truck_id)
        import heapq

        while self.base.events:
            now, _seq, truck_id = heapq.heappop(self.base.events)
            if now > self.policy_mod.SHIFT_MIN:
                break
            self.dispatch_truck(self.base.trucks[truck_id], now)
        kpi = self.base.finish()
        kpi["replan_count"] = self.replan_count
        return kpi


def run_case(policy_mod, truck_count: int) -> dict[str, Any]:
    policy_mod.TRUCK_COUNT = truck_count
    inference = load_json(TASK_ROOT / "outputs" / "task_type_inference.json")
    task_summary = inference["task_type_summary"]
    route_network = RealRouteNetwork(TASK_ROOT)
    sim = RollingWindowChainSimulator(policy_mod, task_summary, route_network)
    kpi = sim.run()
    return {
        "truck_count": truck_count,
        "kpi": kpi,
        "replan_history": sim.replan_history,
    }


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
    by_count = {case["truck_count"]: case for case in layer_data["cases"]}
    lines = [
        "# 滚动窗口任务链 ALNS 结论",
        "",
        "## 本层增加内容",
        "",
        "本层把固定全天任务链改成滚动窗口任务链。每 15 分钟基于当前车辆位置、SOC、挖机队列、卸载队列和换电状态，重新规划未来 60 分钟的短任务链。",
        "",
        "```text",
        "window_solution = {truck_id: [EX03, EX07, EX02, EX09]}",
        "replan_interval = 15 min",
        "horizon = 60 min",
        "ALNS iterations per window = 8",
        "```",
        "",
        "真实执行仍然由离散事件仿真完成，车辆行驶时间和 SOC 消耗来自真实路网。",
        "",
    ]
    for case in result["cases"]:
        truck_count = case["truck_count"]
        kpi = case["kpi"]
        rolling = by_count[truck_count]["policies"]["rolling"]
        task_chain_path = TASK_ROOT / "outputs" / "layer4_task_chain_alns.json"
        lines.extend([
            f"## {truck_count} 车结果",
            "",
            f"- 总产量：{kpi['total_tons']} t",
            f"- 完成趟次：{kpi['completed_trips']}",
            f"- 总排队：{kpi['truck_queue_min']} min",
            f"- 换电排队：{kpi['swap_queue_min']} min",
            f"- 低 SOC 风险：{kpi['low_soc_events']}",
            f"- 重规划次数：{kpi['replan_count']}",
            "",
            "相对 Rolling Greedy：",
            "",
            "```json",
            json.dumps(delta(kpi, rolling), ensure_ascii=False, indent=2),
            "```",
            "",
        ])
    lines.extend([
        "## 结论",
        "",
        "滚动窗口任务链比固定全天任务链更符合近实时调度思想：它保留了任务链优化结构，同时能周期性响应当前队列和 SOC 状态。",
        "",
        "如果本层结果仍弱于 Rolling Greedy，说明当前窗口评价函数和 repair 规则还不够强；下一步应让窗口评价器显式模拟换电站电池库存，并把 `swap(BS)` 作为任务链元素一起优化。",
    ])
    (TASK_ROOT / "docs" / "layer5_rolling_window_task_chain_alns_conclusion.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    policy_mod = load_policy_module()
    cases = [run_case(policy_mod, 20), run_case(policy_mod, 50)]
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "plan_interval_min": PLAN_INTERVAL_MIN,
            "horizon_min": HORIZON_MIN,
            "chain_len": CHAIN_LEN,
            "alns_iter_per_window": ALNS_ITER,
        },
        "cases": cases,
    }
    write_json(TASK_ROOT / "outputs" / "layer5_rolling_window_task_chain_alns.json", result)
    write_report(result)
    print(json.dumps({
        case["truck_count"]: {
            "total_tons": case["kpi"]["total_tons"],
            "queue": case["kpi"]["truck_queue_min"],
            "replan_count": case["kpi"]["replan_count"],
        }
        for case in cases
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

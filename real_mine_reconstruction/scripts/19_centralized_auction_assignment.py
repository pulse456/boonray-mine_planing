"""Layer 6: centralized auction/task assignment on the real-road simulator.

At each decision time, collect all currently available trucks, build a bid
matrix for transport and swap tasks, then clear the batch with a one-to-one
assignment heuristic.
"""

from __future__ import annotations

import heapq
import importlib.util
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.real_route_network import RealRouteNetwork
from src.stream_json import load_json, write_json

try:
    from scipy.optimize import linear_sum_assignment
except Exception:  # pragma: no cover - fallback for minimal environments.
    linear_sum_assignment = None

try:
    from ortools.graph.python import min_cost_flow as ortools_min_cost_flow
except Exception:  # pragma: no cover - fallback for minimal environments.
    ortools_min_cost_flow = None

BATCH_WINDOW_MIN = 2.0
MAX_DUPLICATES_PER_SHOVEL = 8
LOCAL_SEARCH_PASSES = 4
CLEARING_METHOD = "ortools_min_cost_flow"
BIG_M = 1_000_000.0
COST_SCALE = 1000
MAX_BATCH_SIZE = 14
TOP_K_TRANSPORT = 8
TOP_K_SWAP = 4
PARALLEL_CASES = True

SAFETY_SOC = 17.0
FORCE_SWAP_SOC = 30.0
PREVENTIVE_SWAP_SOC = 45.0
TRANSPORT_TIME_WEIGHT = 1.0
LOAD_WAIT_WEIGHT = 1.35
DUMP_WAIT_WEIGHT = 1.15
SHOVEL_BALANCE_WEIGHT = 0.18
DUMP_BALANCE_WEIGHT = 0.0
DUPLICATE_PENALTY_WEIGHT = 1.15
SOC_REWARD_WEIGHT = 0.02
PAYLOAD_REWARD_WEIGHT = 0.0
SWAP_WAIT_WEIGHT = 1.7
STATION_BALANCE_WEIGHT = 1.4
SWAP_SERVICE_COST = 4.0
SWAP_SLOT_PENALTY = 9.0
SWAP_ARRIVAL_SAFETY_SOC = 18.0
SWAP_SAFETY_PENALTY_WEIGHT = 250.0


class MinCostFlow:
    def __init__(self, n: int):
        self.graph: list[list[list[float | int]]] = [[] for _ in range(n)]

    def add_edge(self, fr: int, to: int, cap: int, cost: float) -> None:
        fwd = [to, len(self.graph[to]), cap, cost]
        rev = [fr, len(self.graph[fr]), 0, -cost]
        self.graph[fr].append(fwd)
        self.graph[to].append(rev)

    def min_cost_flow(self, source: int, sink: int, max_flow: int) -> tuple[int, float]:
        n = len(self.graph)
        flow = 0
        cost = 0.0
        potential = [0.0] * n
        while flow < max_flow:
            dist = [float("inf")] * n
            prev_v = [-1] * n
            prev_e = [-1] * n
            dist[source] = 0.0
            used = [False] * n
            for _ in range(n):
                v = -1
                for i in range(n):
                    if not used[i] and (v == -1 or dist[i] < dist[v]):
                        v = i
                if v == -1 or dist[v] == float("inf"):
                    break
                used[v] = True
                for ei, edge in enumerate(self.graph[v]):
                    to, _rev, cap, edge_cost = int(edge[0]), int(edge[1]), int(edge[2]), float(edge[3])
                    if cap <= 0:
                        continue
                    nd = dist[v] + edge_cost + potential[v] - potential[to]
                    if nd < dist[to]:
                        dist[to] = nd
                        prev_v[to] = v
                        prev_e[to] = ei
            if dist[sink] == float("inf"):
                break
            for v in range(n):
                if dist[v] < float("inf"):
                    potential[v] += dist[v]
            add = max_flow - flow
            v = sink
            while v != source:
                if v < 0:
                    add = 0
                    break
                edge = self.graph[prev_v[v]][prev_e[v]]
                add = min(add, int(edge[2]))
                v = prev_v[v]
            if add <= 0:
                break
            v = sink
            while v != source:
                edge = self.graph[prev_v[v]][prev_e[v]]
                edge[2] = int(edge[2]) - add
                rev_idx = int(edge[1])
                self.graph[v][rev_idx][2] = int(self.graph[v][rev_idx][2]) + add
                cost += add * float(edge[3])
                v = prev_v[v]
            flow += add
        return flow, cost


def hungarian_rectangular(cost: list[list[float]]) -> list[int]:
    """Minimize rectangular assignment cost for rows <= columns.

    Returns a list `assignment[row] = col`. Implementation follows the
    standard 1-indexed potential form for rectangular Hungarian algorithm.
    """
    if not cost:
        return []
    n = len(cost)
    m = len(cost[0])
    if n > m:
        raise ValueError("hungarian_rectangular requires rows <= columns")
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j] = cur
                    way[j] = j0
                if minv[j] < delta:
                    delta = minv[j]
                    j1 = j
            for j in range(0, m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    assignment = [-1] * n
    for j in range(1, m + 1):
        if p[j] != 0:
            assignment[p[j] - 1] = j - 1
    return assignment


def load_policy_module():
    module_path = TASK_ROOT / "scripts" / "13_run_small_scale_policy_comparison.py"
    spec = importlib.util.spec_from_file_location("policy_central_auction_mod", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["policy_central_auction_mod"] = module
    spec.loader.exec_module(module)
    return module


def batch_decision_time(batch: list[tuple[float, str]]) -> float:
    """A batch cannot be cleared before every included truck is available."""
    if not batch:
        raise ValueError("batch must not be empty")
    return max(available_at for available_at, _truck_id in batch)


class CentralizedAuctionSimulator:
    def __init__(
        self,
        policy_mod,
        task_summary: dict[str, Any],
        route_network: RealRouteNetwork,
        seed: int | None = None,
        scenario: dict[str, Any] | None = None,
    ):
        self.policy_mod = policy_mod
        self.base = policy_mod.SmallScaleSimulator(
            "auction",
            task_summary,
            route_network,
            seed=policy_mod.RNG_SEED if seed is None else seed,
            scenario=scenario,
        )
        self.base.policy = "centralized_auction"
        self.batch_count = 0
        self.assignment_count = 0
        self.forced_swap_assignments = 0
        self.transport_assignments = 0
        self.shovel_by_id = {shovel.shovel_id: shovel for shovel in self.base.shovels}

    def __getattr__(self, name: str):
        return getattr(self.base, name)

    def transport_bid(self, truck, shovel, now: float, duplicate_idx: int) -> dict[str, Any] | None:
        estimate = self.base.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, shovel, now, safety_soc=SAFETY_SOC)
        if estimate is None:
            return None
        avg_jobs = sum(s.jobs for s in self.base.shovels) / len(self.base.shovels)
        duplicate_penalty = duplicate_idx * shovel.loading_min * DUPLICATE_PENALTY_WEIGHT
        queue_price = estimate["load_wait"] * LOAD_WAIT_WEIGHT + estimate["dump_wait"] * DUMP_WAIT_WEIGHT
        balance_price = max(0.0, shovel.jobs - avg_jobs) * SHOVEL_BALANCE_WEIGHT
        soc_reward = min(estimate["remaining_soc"], PREVENTIVE_SWAP_SOC) * SOC_REWARD_WEIGHT
        payload_reward = self.policy_mod.TRUCK_TYPES[truck.truck_type]["payload_t"] * PAYLOAD_REWARD_WEIGHT
        cost = estimate["cycle_time"] * TRANSPORT_TIME_WEIGHT + queue_price + balance_price + duplicate_penalty - soc_reward - payload_reward
        return {
            "kind": "transport",
            "task_id": f"{shovel.shovel_id}#{duplicate_idx}",
            "shovel": shovel,
            "cost": cost,
        }

    def swap_bid(self, truck, station, now: float, slot_idx: int = 0) -> dict[str, Any]:
        travel, soc_need = self.base.route_to_station(truck, station)
        wait = self.base.predicted_station_wait(station, now + travel)
        avg_services = sum(s.service_count for s in self.base.stations) / len(self.base.stations)
        balance = max(0.0, station.service_count - avg_services) * STATION_BALANCE_WEIGHT
        slot_penalty = slot_idx * SWAP_SLOT_PENALTY
        arrival_soc = truck.soc - soc_need
        safety_shortfall = max(0.0, SWAP_ARRIVAL_SAFETY_SOC - arrival_soc)
        safety_penalty = safety_shortfall * SWAP_SAFETY_PENALTY_WEIGHT
        cost = travel + wait * SWAP_WAIT_WEIGHT + balance + SWAP_SERVICE_COST + slot_penalty + safety_penalty
        return {
            "kind": "swap",
            "task_id": f"swap:{station.station_id}#{slot_idx}",
            "station": station,
            "cost": cost,
            "arrival_soc": arrival_soc,
            "safety_shortfall": safety_shortfall,
        }

    def bids_for_truck(self, truck, now: float, batch_size: int) -> list[dict[str, Any]]:
        transport_bids = []
        swap_bids = []
        if truck.soc < FORCE_SWAP_SOC:
            forced = [
                self.swap_bid(truck, station, now, slot_idx)
                for station in self.base.stations
                for slot_idx in range(max(1, math.ceil(batch_size / len(self.base.stations)) + 2))
            ]
            return sorted(forced, key=lambda item: item["cost"])[:TOP_K_SWAP]
        for shovel in self.base.shovels:
            for dup in range(min(MAX_DUPLICATES_PER_SHOVEL, max(1, math.ceil(batch_size / len(self.base.shovels)) + 2))):
                bid = self.transport_bid(truck, shovel, now, dup)
                if bid is not None:
                    transport_bids.append(bid)
        # Add preventive swap as an optional task if SOC is moderate.
        if truck.soc < PREVENTIVE_SWAP_SOC:
            for station in self.base.stations:
                for slot_idx in range(max(1, math.ceil(batch_size / len(self.base.stations)) + 2)):
                    swap_bids.append(self.swap_bid(truck, station, now, slot_idx))
        bids = sorted(transport_bids, key=lambda item: item["cost"])[:TOP_K_TRANSPORT]
        bids.extend(sorted(swap_bids, key=lambda item: item["cost"])[:TOP_K_SWAP])
        if not bids:
            fallback = []
            for station in self.base.stations:
                for slot_idx in range(max(1, math.ceil(batch_size / len(self.base.stations)) + 2)):
                    fallback.append(self.swap_bid(truck, station, now, slot_idx))
            bids.extend(sorted(fallback, key=lambda item: item["cost"])[:TOP_K_SWAP])
        return bids

    def clear_batch(self, trucks: list[Any], now: float) -> list[tuple[Any, dict[str, Any]]]:
        all_options = {truck.truck_id: self.bids_for_truck(truck, now, len(trucks)) for truck in trucks}
        if CLEARING_METHOD == "ortools_min_cost_flow" and ortools_min_cost_flow is not None:
            return self.clear_batch_ortools_min_cost_flow(trucks, all_options, now)
        if CLEARING_METHOD == "scipy_hungarian" and linear_sum_assignment is not None:
            return self.clear_batch_scipy_hungarian(trucks, all_options, now)
        if CLEARING_METHOD == "min_cost_flow":
            return self.clear_batch_min_cost_flow(trucks, all_options, now)
        if CLEARING_METHOD == "hungarian":
            return self.clear_batch_hungarian(trucks, all_options, now)
        assigned_tasks: set[str] = set()
        assignments: list[tuple[Any, dict[str, Any]]] = []
        remaining = set(truck.truck_id for truck in trucks)
        truck_by_id = {truck.truck_id: truck for truck in trucks}

        while remaining:
            best = None
            for truck_id in remaining:
                for option in all_options[truck_id]:
                    unique_task = option["task_id"]
                    # Swap stations are capacity-scored, but multiple trucks may
                    # choose the same station because queueing handles capacity.
                    if option["kind"] == "transport" and unique_task in assigned_tasks:
                        continue
                    item = (option["cost"], truck_id, option)
                    if best is None or item[0] < best[0]:
                        best = item
            if best is None:
                break
            _cost, truck_id, option = best
            remaining.remove(truck_id)
            if option["kind"] == "transport":
                assigned_tasks.add(option["task_id"])
            assignments.append((truck_by_id[truck_id], option))
        return self.improve_assignments(assignments, all_options)

    def clear_batch_hungarian(
        self,
        trucks: list[Any],
        all_options: dict[str, list[dict[str, Any]]],
        now: float,
    ) -> list[tuple[Any, dict[str, Any]]]:
        task_keys = []
        seen = set()
        option_by_truck: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
        for truck in trucks:
            mapping = {}
            for option in all_options[truck.truck_id]:
                key = self.option_key(option)
                mapping[key] = option
                if key not in seen:
                    seen.add(key)
                    task_keys.append(key)
            option_by_truck[truck.truck_id] = mapping

        # Ensure there are enough columns. Dummy tasks mean "fallback swap".
        while len(task_keys) < len(trucks):
            task_keys.append(("dummy", f"dummy:{len(task_keys)}"))

        cost_matrix: list[list[float]] = []
        for truck in trucks:
            mapping = option_by_truck[truck.truck_id]
            row = []
            for key in task_keys:
                option = mapping.get(key)
                row.append(float(option["cost"]) if option else BIG_M)
            cost_matrix.append(row)

        assignment = hungarian_rectangular(cost_matrix)
        results = []
        for row_idx, col_idx in enumerate(assignment):
            truck = trucks[row_idx]
            key = task_keys[col_idx]
            option = option_by_truck[truck.truck_id].get(key)
            if option is None:
                station = self.base.choose_station_rolling(truck, now)
                option = self.swap_bid(truck, station, now, 0)
            results.append((truck, option))
        return results

    def clear_batch_scipy_hungarian(
        self,
        trucks: list[Any],
        all_options: dict[str, list[dict[str, Any]]],
        now: float,
    ) -> list[tuple[Any, dict[str, Any]]]:
        task_keys = []
        seen = set()
        option_by_truck: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
        for truck in trucks:
            mapping = {}
            for option in all_options[truck.truck_id]:
                key = self.option_key(option)
                mapping[key] = option
                if key not in seen:
                    seen.add(key)
                    task_keys.append(key)
            option_by_truck[truck.truck_id] = mapping

        while len(task_keys) < len(trucks):
            task_keys.append(("dummy", f"dummy:{len(task_keys)}"))

        import numpy as np

        matrix = np.full((len(trucks), len(task_keys)), BIG_M, dtype=float)
        for i, truck in enumerate(trucks):
            mapping = option_by_truck[truck.truck_id]
            for j, key in enumerate(task_keys):
                option = mapping.get(key)
                if option is not None:
                    matrix[i, j] = float(option["cost"])
        row_ind, col_ind = linear_sum_assignment(matrix)
        chosen_cols = {int(row): int(col) for row, col in zip(row_ind, col_ind)}
        results = []
        for i, truck in enumerate(trucks):
            col = chosen_cols.get(i)
            option = None
            if col is not None and col < len(task_keys):
                option = option_by_truck[truck.truck_id].get(task_keys[col])
            if option is None:
                station = self.base.choose_station_rolling(truck, now)
                option = self.swap_bid(truck, station, now, 0)
            results.append((truck, option))
        return results

    def clear_batch_ortools_min_cost_flow(
        self,
        trucks: list[Any],
        all_options: dict[str, list[dict[str, Any]]],
        now: float,
    ) -> list[tuple[Any, dict[str, Any]]]:
        task_keys = []
        seen = set()
        option_by_truck: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
        for truck in trucks:
            mapping = {}
            for option in all_options[truck.truck_id]:
                key = self.option_key(option)
                mapping[key] = option
                if key not in seen:
                    seen.add(key)
                    task_keys.append(key)
            option_by_truck[truck.truck_id] = mapping

        while len(task_keys) < len(trucks):
            task_keys.append(("dummy", f"dummy:{len(task_keys)}"))

        vehicle_offset = 1
        task_offset = vehicle_offset + len(trucks)
        sink = task_offset + len(task_keys)
        source = 0
        solver = ortools_min_cost_flow.SimpleMinCostFlow()

        for i, _truck in enumerate(trucks):
            solver.add_arc_with_capacity_and_unit_cost(source, vehicle_offset + i, 1, 0)
        for j, _task in enumerate(task_keys):
            solver.add_arc_with_capacity_and_unit_cost(task_offset + j, sink, 1, 0)
        for i, truck in enumerate(trucks):
            mapping = option_by_truck[truck.truck_id]
            for j, key in enumerate(task_keys):
                option = mapping.get(key)
                if option is None:
                    if key[0] != "dummy":
                        continue
                    cost = BIG_M
                else:
                    cost = float(option["cost"])
                solver.add_arc_with_capacity_and_unit_cost(
                    vehicle_offset + i,
                    task_offset + j,
                    1,
                    int(round(cost * COST_SCALE)),
                )

        for i, _truck in enumerate(trucks):
            solver.set_node_supply(vehicle_offset + i, 0)
        for j, _task in enumerate(task_keys):
            solver.set_node_supply(task_offset + j, 0)
        solver.set_node_supply(source, len(trucks))
        solver.set_node_supply(sink, -len(trucks))

        status = solver.solve()
        if status != solver.OPTIMAL:
            if linear_sum_assignment is not None:
                return self.clear_batch_scipy_hungarian(trucks, all_options, now)
            return self.clear_batch_min_cost_flow(trucks, all_options, now)

        results: list[tuple[Any, dict[str, Any]]] = []
        chosen_by_truck: dict[int, tuple[str, str]] = {}
        for arc in range(solver.num_arcs()):
            if solver.flow(arc) <= 0:
                continue
            tail = solver.tail(arc)
            head = solver.head(arc)
            if vehicle_offset <= tail < task_offset and task_offset <= head < sink:
                chosen_by_truck[tail - vehicle_offset] = task_keys[head - task_offset]

        for i, truck in enumerate(trucks):
            key = chosen_by_truck.get(i)
            option = option_by_truck[truck.truck_id].get(key) if key is not None else None
            if option is None:
                station = self.base.choose_station_rolling(truck, now)
                option = self.swap_bid(truck, station, now, 0)
            results.append((truck, option))
        return results

    def clear_batch_min_cost_flow(
        self,
        trucks: list[Any],
        all_options: dict[str, list[dict[str, Any]]],
        now: float,
    ) -> list[tuple[Any, dict[str, Any]]]:
        task_keys = []
        seen = set()
        option_by_truck: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
        for truck in trucks:
            mapping = {}
            for option in all_options[truck.truck_id]:
                key = self.option_key(option)
                mapping[key] = option
                if key not in seen:
                    seen.add(key)
                    task_keys.append(key)
            option_by_truck[truck.truck_id] = mapping

        while len(task_keys) < len(trucks):
            task_keys.append(("dummy", f"dummy:{len(task_keys)}"))

        vehicle_offset = 1
        task_offset = vehicle_offset + len(trucks)
        sink = task_offset + len(task_keys)
        source = 0
        mcf = MinCostFlow(sink + 1)

        for i, _truck in enumerate(trucks):
            mcf.add_edge(source, vehicle_offset + i, 1, 0.0)
        for j, _task in enumerate(task_keys):
            mcf.add_edge(task_offset + j, sink, 1, 0.0)
        for i, truck in enumerate(trucks):
            mapping = option_by_truck[truck.truck_id]
            for j, key in enumerate(task_keys):
                option = mapping.get(key)
                if option is None:
                    continue
                mcf.add_edge(vehicle_offset + i, task_offset + j, 1, float(option["cost"]))

        flow, _cost = mcf.min_cost_flow(source, sink, len(trucks))
        results: list[tuple[Any, dict[str, Any]]] = []
        assigned_trucks = set()
        for i, truck in enumerate(trucks):
            vnode = vehicle_offset + i
            chosen = None
            for edge in mcf.graph[vnode]:
                to, _rev, cap, _edge_cost = int(edge[0]), int(edge[1]), int(edge[2]), float(edge[3])
                if task_offset <= to < sink and cap == 0:
                    task_idx = to - task_offset
                    key = task_keys[task_idx]
                    chosen = option_by_truck[truck.truck_id].get(key)
                    break
            if chosen is None:
                station = self.base.choose_station_rolling(truck, now)
                chosen = self.swap_bid(truck, station, now, 0)
            results.append((truck, chosen))
            assigned_trucks.add(truck.truck_id)
        return results

    def option_key(self, option: dict[str, Any]) -> tuple[str, str]:
        return (option["kind"], option["task_id"])

    def improve_assignments(
        self,
        assignments: list[tuple[Any, dict[str, Any]]],
        all_options: dict[str, list[dict[str, Any]]],
    ) -> list[tuple[Any, dict[str, Any]]]:
        option_map = {
            truck_id: {self.option_key(option): option for option in options}
            for truck_id, options in all_options.items()
        }
        current = [(truck, dict(option)) for truck, option in assignments]
        for _pass in range(LOCAL_SEARCH_PASSES):
            improved = False
            for i in range(len(current)):
                truck_a, option_a = current[i]
                key_a = self.option_key(option_a)
                for j in range(i + 1, len(current)):
                    truck_b, option_b = current[j]
                    key_b = self.option_key(option_b)
                    alt_a = option_map.get(truck_a.truck_id, {}).get(key_b)
                    alt_b = option_map.get(truck_b.truck_id, {}).get(key_a)
                    if alt_a is None or alt_b is None:
                        continue
                    old_cost = option_a["cost"] + option_b["cost"]
                    new_cost = alt_a["cost"] + alt_b["cost"]
                    if new_cost + 1e-9 < old_cost:
                        current[i] = (truck_a, alt_a)
                        current[j] = (truck_b, alt_b)
                        option_a = alt_a
                        key_a = self.option_key(option_a)
                        improved = True
            if not improved:
                break
        return current

    def execute_assignment(self, truck, assignment: dict[str, Any], now: float) -> None:
        self.assignment_count += 1
        if assignment["kind"] == "swap":
            reason = "forced" if truck.soc < FORCE_SWAP_SOC else "preventive"
            self.forced_swap_assignments += 1 if reason == "forced" else 0
            self.base.schedule_swap(truck, now, assignment["station"], reason)
        else:
            self.transport_assignments += 1
            self.base.schedule_production(truck, now, assignment["shovel"])

    def run(self) -> dict[str, Any]:
        for truck_id in self.base.trucks:
            self.base.push(0.0, truck_id)
        while self.base.events:
            now, _seq, truck_id = heapq.heappop(self.base.events)
            if now > self.policy_mod.SHIFT_MIN:
                break
            batch = [(now, truck_id)]
            while self.base.events and self.base.events[0][0] <= now + BATCH_WINDOW_MIN:
                t2, _seq2, truck2 = heapq.heappop(self.base.events)
                if t2 <= self.policy_mod.SHIFT_MIN:
                    batch.append((t2, truck2))
            decision_time = batch_decision_time(batch)
            trucks_all = [self.base.trucks[item[1]] for item in batch]
            trucks_all.sort(key=lambda truck: (truck.soc, truck.active_until, truck.truck_id))
            for offset in range(0, len(trucks_all), MAX_BATCH_SIZE):
                trucks = trucks_all[offset : offset + MAX_BATCH_SIZE]
                self.batch_count += 1
                self.base.kpi["dispatch_count"] += len(trucks)
                assignments = self.clear_batch(trucks, decision_time)
                assigned_ids = {truck.truck_id for truck, _assignment in assignments}
                for truck, assignment in assignments:
                    self.execute_assignment(truck, assignment, decision_time)
                for truck in trucks:
                    if truck.truck_id not in assigned_ids:
                        station = self.base.choose_station_rolling(truck, decision_time)
                        self.base.schedule_swap(truck, decision_time, station, "forced")
        kpi = self.base.finish()
        kpi["batch_count"] = self.batch_count
        kpi["assignment_count"] = self.assignment_count
        kpi["transport_assignments"] = self.transport_assignments
        kpi["forced_swap_assignments"] = self.forced_swap_assignments
        return kpi


def run_case(
    policy_mod,
    truck_count: int,
    seed: int | None = None,
    scenario: dict[str, Any] | None = None,
    route_network: RealRouteNetwork | None = None,
) -> dict[str, Any]:
    policy_mod.TRUCK_COUNT = truck_count
    inference = load_json(TASK_ROOT / "outputs" / "task_type_inference.json")
    task_summary = inference["task_type_summary"]
    route_network = route_network or RealRouteNetwork(TASK_ROOT)
    sim = CentralizedAuctionSimulator(policy_mod, task_summary, route_network, seed=seed, scenario=scenario)
    return {
        "truck_count": truck_count,
        "kpi": sim.run(),
    }


def run_case_worker(truck_count: int) -> dict[str, Any]:
    policy_mod = load_policy_module()
    return run_case(policy_mod, truck_count)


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
        "# 集中式拍卖/任务分配模型结论",
        "",
        "## 本层增加内容",
        "",
        "本层将逐车 Auction 升级为集中式批量任务分配。每个决策批次收集当前可派车辆，构造车辆-任务 bid 矩阵，然后做一次清算。",
        "",
        "任务集合包括：",
        "",
        "- 运输任务：`truck -> shovel -> dump`，同一挖机按批次复制多个任务槽位。",
        "- 换电任务：`truck -> battery station`，换电站容量由排队模型处理。",
        "",
        "bid 成本包括真实路网周期时间、装车等待价格、挖机负载价格、换电等待价格、SOC 缓冲奖励和同一挖机重复分配惩罚。卸载点按可并行卸载建模，不再作为有限容量服务台。",
        "",
        "清算器：OR-Tools 最小费用流。网络结构为 `source -> vehicles -> task_slots -> sink`，车辆候选任务先按 bid 成本做 Top-K 裁剪，过大的批次按 `MAX_BATCH_SIZE` 拆分，避免单次清算规模过大。",
        "",
        f"批次窗口：{BATCH_WINDOW_MIN} min。",
        "",
    ]
    for case in result["cases"]:
        truck_count = case["truck_count"]
        kpi = case["kpi"]
        rolling = by_count[truck_count]["policies"]["rolling"]
        auction = by_count[truck_count]["policies"]["auction"]
        lines.extend([
            f"## {truck_count} 车结果",
            "",
            f"- 总产量：{kpi['total_tons']} t",
            f"- 完成趟次：{kpi['completed_trips']}",
            f"- 总排队：{kpi['truck_queue_min']} min",
            f"- 换电排队：{kpi['swap_queue_min']} min",
            f"- 低 SOC 风险：{kpi['low_soc_events']}",
            f"- 批次数：{kpi['batch_count']}",
            f"- 分配数：{kpi['assignment_count']}",
            "",
            "相对 Rolling Greedy：",
            "",
            "```json",
            json.dumps(delta(kpi, rolling), ensure_ascii=False, indent=2),
            "```",
            "",
            "相对逐车 Auction：",
            "",
            "```json",
            json.dumps(delta(kpi, auction), ensure_ascii=False, indent=2),
            "```",
            "",
        ])
    lines.extend([
        "## 结论",
        "",
        "集中式拍卖已经实现了批量收集车辆、构造 bid、一次性清算的任务分配闭环。它比逐车拍卖更接近论文中的 assignment problem。",
        "",
        "当前清算器已经从逐车贪心升级为集中式批量 assignment，并使用 OR-Tools 最小费用流替代纯 Python 清算器。它不是最终严格 MILP，但已经能表达车辆-任务竞争、换电候选和挖机重复分配惩罚。卸载点在当前约束下不是瓶颈；下一步如果要进一步提高数学严谨性，应把挖机装车容量、换电站服务/电池容量和班末回场约束显式建模，也可以切换到 MILP 以加入更多业务约束。",
    ])
    (TASK_ROOT / "docs" / "layer6_centralized_auction_conclusion.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    truck_counts = [20, 50]
    if PARALLEL_CASES and len(truck_counts) > 1:
        workers = min(len(truck_counts), os.cpu_count() or 1)
        try:
            with ProcessPoolExecutor(max_workers=workers) as executor:
                cases = list(executor.map(run_case_worker, truck_counts))
            parallel_backend = "process"
        except (OSError, PermissionError):
            with ThreadPoolExecutor(max_workers=workers) as executor:
                cases = list(executor.map(run_case_worker, truck_counts))
            parallel_backend = "thread_fallback"
    else:
        policy_mod = load_policy_module()
        cases = [run_case(policy_mod, truck_count) for truck_count in truck_counts]
        workers = 1
        parallel_backend = "serial"
    result = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "batch_window_min": BATCH_WINDOW_MIN,
            "max_duplicates_per_shovel": MAX_DUPLICATES_PER_SHOVEL,
            "local_search_passes": LOCAL_SEARCH_PASSES,
            "clearing_method": CLEARING_METHOD,
            "max_batch_size": MAX_BATCH_SIZE,
            "top_k_transport": TOP_K_TRANSPORT,
            "top_k_swap": TOP_K_SWAP,
            "parallel_cases": PARALLEL_CASES,
            "parallel_backend": parallel_backend,
            "parallel_workers": workers,
            "objective_weights": {
                "safety_soc": SAFETY_SOC,
                "force_swap_soc": FORCE_SWAP_SOC,
                "preventive_swap_soc": PREVENTIVE_SWAP_SOC,
                "transport_time_weight": TRANSPORT_TIME_WEIGHT,
                "load_wait_weight": LOAD_WAIT_WEIGHT,
                "dump_wait_weight": DUMP_WAIT_WEIGHT,
                "shovel_balance_weight": SHOVEL_BALANCE_WEIGHT,
                "dump_balance_weight": DUMP_BALANCE_WEIGHT,
                "duplicate_penalty_weight": DUPLICATE_PENALTY_WEIGHT,
                "soc_reward_weight": SOC_REWARD_WEIGHT,
                "payload_reward_weight": PAYLOAD_REWARD_WEIGHT,
                "swap_wait_weight": SWAP_WAIT_WEIGHT,
                "station_balance_weight": STATION_BALANCE_WEIGHT,
                "swap_service_cost": SWAP_SERVICE_COST,
                "swap_slot_penalty": SWAP_SLOT_PENALTY,
                "swap_arrival_safety_soc": SWAP_ARRIVAL_SAFETY_SOC,
                "swap_safety_penalty_weight": SWAP_SAFETY_PENALTY_WEIGHT,
            },
        },
        "cases": cases,
    }
    write_json(TASK_ROOT / "outputs" / "layer6_centralized_auction_assignment.json", result)
    write_report(result)
    print(json.dumps({
        case["truck_count"]: {
            "total_tons": case["kpi"]["total_tons"],
            "queue": case["kpi"]["truck_queue_min"],
            "batch_count": case["kpi"]["batch_count"],
        }
        for case in cases
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

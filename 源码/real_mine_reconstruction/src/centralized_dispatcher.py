"""Centralized minimum-cost-flow vehicle/task assignment.

At each decision time, collect available trucks, build transport and swap
candidates, then clear the batch with a one-to-one assignment model.  The
historical numbered script remains a compatibility entry point.
"""

from __future__ import annotations

import heapq
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.real_route_network import RealRouteNetwork
from src.stream_json import load_json, write_json
from src import simulator as simulator_module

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


@dataclass(frozen=True)
class CentralizedDispatchConfig:
    name: str = "centralized_min_cost_flow"
    batch_window_min: float = BATCH_WINDOW_MIN
    max_duplicates_per_shovel: int = MAX_DUPLICATES_PER_SHOVEL
    local_search_passes: int = LOCAL_SEARCH_PASSES
    clearing_method: str = CLEARING_METHOD
    big_m: float = BIG_M
    cost_scale: int = COST_SCALE
    max_batch_size: int = MAX_BATCH_SIZE
    top_k_transport: int = TOP_K_TRANSPORT
    top_k_swap: int = TOP_K_SWAP
    safety_soc: float = SAFETY_SOC
    force_swap_soc: float = FORCE_SWAP_SOC
    preventive_swap_soc: float = PREVENTIVE_SWAP_SOC
    transport_time_weight: float = TRANSPORT_TIME_WEIGHT
    load_wait_weight: float = LOAD_WAIT_WEIGHT
    dump_wait_weight: float = DUMP_WAIT_WEIGHT
    shovel_balance_weight: float = SHOVEL_BALANCE_WEIGHT
    dump_balance_weight: float = DUMP_BALANCE_WEIGHT
    duplicate_penalty_weight: float = DUPLICATE_PENALTY_WEIGHT
    soc_reward_weight: float = SOC_REWARD_WEIGHT
    payload_reward_weight: float = PAYLOAD_REWARD_WEIGHT
    swap_wait_weight: float = SWAP_WAIT_WEIGHT
    station_balance_weight: float = STATION_BALANCE_WEIGHT
    swap_service_cost: float = SWAP_SERVICE_COST
    swap_slot_penalty: float = SWAP_SLOT_PENALTY
    swap_arrival_safety_soc: float = SWAP_ARRIVAL_SAFETY_SOC
    swap_safety_penalty_weight: float = SWAP_SAFETY_PENALTY_WEIGHT

    @classmethod
    def from_mapping(cls, payload: dict[str, Any] | None) -> "CentralizedDispatchConfig":
        if payload is None:
            return cls()
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in payload.items() if key in allowed}
        return cls(**values)


@dataclass(frozen=True)
class OpportunityCostBatchConfig(CentralizedDispatchConfig):
    """Layer12 adaptive micro-batch parameters.

    The fixed Layer11 window is retained as a hard upper bound.  A pending
    arrival is admitted only when its estimated coordination value covers the
    extra truck-minutes imposed on trucks already waiting in the batch.
    """

    name: str = "layer12_opportunity_cost_adaptive_batch"
    adaptive_min_batch_size: int = 3
    adaptive_target_batch_size: int = 7
    coordination_value_truck_min: float = 1.2
    congestion_value_weight: float = 0.35
    urgent_soc_margin_pct: float = 4.0
    urgent_max_wait_min: float = 0.20
    endgame_horizon_min: float = 120.0
    endgame_min_window_min: float = 0.15

    @classmethod
    def from_mapping(
        cls,
        payload: dict[str, Any] | None,
    ) -> "OpportunityCostBatchConfig":
        if payload is None:
            return cls()
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in payload.items() if key in allowed}
        return cls(**values)


@dataclass(frozen=True)
class LearnedBatchConfig(OpportunityCostBatchConfig):
    """Safety-shielded contextual clearing policy learned offline.

    The weights score whether one more asynchronous request should be admitted.
    They never alter the inherited SOC, return, shift-end, or resource guards.
    """

    name: str = "layer12_learned_contextual_batch"
    learned_bias: float = 0.60
    learned_hold_weight: float = 1.00
    learned_gap_weight: float = 0.00
    learned_pressure_weight: float = 0.20
    learned_underfill_weight: float = 0.30
    learned_soc_margin_weight: float = 0.00
    learned_remaining_shift_weight: float = 0.00
    learned_use_return_guard: bool = True
    learned_use_soc_urgency_guard: bool = True
    learned_use_endgame_guard: bool = True

    @classmethod
    def from_mapping(cls, payload: dict[str, Any] | None) -> "LearnedBatchConfig":
        if payload is None:
            return cls()
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in payload.items() if key in allowed}
        return cls(**values)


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
    return simulator_module


def batch_decision_time(batch: list[tuple[float, str]]) -> float:
    """A batch cannot be cleared before every included truck is available."""
    if not batch:
        raise ValueError("batch must not be empty")
    return max(available_at for available_at, _truck_id in batch)


class CentralizedMinCostFlowDispatcher:
    name = "centralized_min_cost_flow"

    def __init__(
        self,
        policy_mod,
        task_summary: dict[str, Any],
        route_network: RealRouteNetwork,
        seed: int | None = None,
        scenario: dict[str, Any] | None = None,
        truck_count: int = 20,
        config: CentralizedDispatchConfig | dict[str, Any] | None = None,
    ):
        self.policy_mod = policy_mod
        self.config = (
            config
            if isinstance(config, CentralizedDispatchConfig)
            else CentralizedDispatchConfig.from_mapping(config)
        )
        scenario_payload = dict(scenario or {})
        scenario_payload.setdefault(
            "swap_arrival_safety_soc_pct",
            self.config.swap_arrival_safety_soc,
        )
        self.base = policy_mod.SmallScaleSimulator(
            "auction",
            task_summary,
            route_network,
            seed=policy_mod.RNG_SEED if seed is None else seed,
            scenario=scenario_payload,
            truck_count=truck_count,
        )
        self.base.policy = "centralized_auction"
        self.batch_count = 0
        self.assignment_count = 0
        self.forced_swap_assignments = 0
        self.transport_assignments = 0
        self.post_assignment_rechecks = 0
        self.post_assignment_repairs = 0
        self.post_assignment_repair_breakdown: dict[str, int] = {}
        self.health_guard_rechecks = 0
        self.health_guard_repairs = 0
        self.health_guard_repair_breakdown: dict[str, int] = {}
        self.shovel_by_id = {shovel.shovel_id: shovel for shovel in self.base.shovels}
        self.batch_window_observations: list[float] = []
        self.batch_size_observations: list[int] = []

    def __getattr__(self, name: str):
        return getattr(self.base, name)

    def transport_bid(self, truck, shovel, now: float, duplicate_idx: int) -> dict[str, Any] | None:
        cfg = self.config
        estimate = self.base.estimate_cycle(
            truck.loc_id,
            truck.truck_type,
            truck.soc,
            shovel,
            now,
            safety_soc=cfg.safety_soc,
        )
        if duplicate_idx == 0:
            self.base.audit_transport_candidate_estimation(
                truck,
                shovel,
                now,
                cfg.safety_soc,
                estimate is not None,
            )
        if estimate is None:
            return None
        avg_jobs = sum(s.jobs for s in self.base.shovels) / len(self.base.shovels)
        duplicate_penalty = (
            duplicate_idx * shovel.loading_min * cfg.duplicate_penalty_weight
        )
        queue_price = (
            estimate["load_wait"] * cfg.load_wait_weight
            + estimate["dump_wait"] * cfg.dump_wait_weight
        )
        balance_price = max(0.0, shovel.jobs - avg_jobs) * cfg.shovel_balance_weight
        soc_reward = (
            min(estimate["remaining_soc"], cfg.preventive_swap_soc)
            * cfg.soc_reward_weight
        )
        payload_reward = (
            self.policy_mod.TRUCK_TYPES[truck.truck_type]["payload_t"]
            * cfg.payload_reward_weight
        )
        cost = (
            estimate["cycle_time"] * cfg.transport_time_weight
            + queue_price
            + balance_price
            + duplicate_penalty
            - soc_reward
            - payload_reward
        )
        return {
            "kind": "transport",
            "task_id": f"{shovel.shovel_id}#{duplicate_idx}",
            "shovel": shovel,
            "cost": cost,
        }

    def swap_bid(self, truck, station, now: float, slot_idx: int = 0) -> dict[str, Any] | None:
        cfg = self.config
        travel, soc_need = self.base.route_to_station(truck, station, now)
        wait = self.base.predicted_station_wait(station, now + travel)
        avg_services = sum(s.service_count for s in self.base.stations) / len(self.base.stations)
        balance = (
            max(0.0, station.service_count - avg_services)
            * cfg.station_balance_weight
        )
        slot_penalty = slot_idx * cfg.swap_slot_penalty
        arrival_soc = truck.soc - soc_need
        safety_shortfall = max(0.0, cfg.swap_arrival_safety_soc - arrival_soc)
        if self.base.hard_constraints_enabled and safety_shortfall > 1e-9:
            return None
        if (
            self.base.hard_constraints_enabled
            and not self.base.swap_action_feasible(
                truck,
                station,
                now,
                cfg.swap_arrival_safety_soc,
            )
        ):
            return None
        safety_penalty = safety_shortfall * cfg.swap_safety_penalty_weight
        cost = (
            travel
            + wait * cfg.swap_wait_weight
            + balance
            + cfg.swap_service_cost
            + slot_penalty
            + safety_penalty
        )
        return {
            "kind": "swap",
            "task_id": f"swap:{station.station_id}#{slot_idx}",
            "station": station,
            "cost": cost,
            "arrival_soc": arrival_soc,
            "safety_shortfall": safety_shortfall,
        }

    def bids_for_truck(self, truck, now: float, batch_size: int) -> list[dict[str, Any]]:
        cfg = self.config
        transport_bids = []
        swap_bids = []
        if truck.soc < cfg.force_swap_soc:
            forced = [
                bid
                for station in self.base.stations
                for slot_idx in range(max(1, math.ceil(batch_size / len(self.base.stations)) + 2))
                if (bid := self.swap_bid(truck, station, now, slot_idx)) is not None
            ]
            if forced:
                return sorted(forced, key=lambda item: item["cost"])[: cfg.top_k_swap]
            return [self.return_bid(truck, now)] if self.return_bid(truck, now) else []
        for shovel in self.base.shovels:
            for dup in range(
                min(
                    cfg.max_duplicates_per_shovel,
                    max(1, math.ceil(batch_size / len(self.base.shovels)) + 2),
                )
            ):
                bid = self.transport_bid(truck, shovel, now, dup)
                if bid is not None:
                    transport_bids.append(bid)
        # Add preventive swap as an optional task if SOC is moderate.
        if truck.soc < cfg.preventive_swap_soc:
            for station in self.base.stations:
                for slot_idx in range(max(1, math.ceil(batch_size / len(self.base.stations)) + 2)):
                    bid = self.swap_bid(truck, station, now, slot_idx)
                    if bid is not None:
                        swap_bids.append(bid)
        bids = sorted(transport_bids, key=lambda item: item["cost"])[: cfg.top_k_transport]
        bids.extend(sorted(swap_bids, key=lambda item: item["cost"])[: cfg.top_k_swap])
        return_option = self.return_bid(truck, now)
        if self.base.hard_constraints_enabled and not transport_bids and return_option is not None:
            bids.append(return_option)
        if not bids:
            fallback = []
            for station in self.base.stations:
                for slot_idx in range(max(1, math.ceil(batch_size / len(self.base.stations)) + 2)):
                    bid = self.swap_bid(truck, station, now, slot_idx)
                    if bid is not None:
                        fallback.append(bid)
            bids.extend(sorted(fallback, key=lambda item: item["cost"])[: cfg.top_k_swap])
        return_bid = self.return_bid(truck, now)
        if not bids and return_bid is not None:
            bids.append(return_bid)
        return bids

    def return_bid(self, truck, now: float) -> dict[str, Any] | None:
        plan = self.base.direct_return_feasible(
            truck.loc_id,
            truck.truck_type,
            truck.soc,
            now,
            self.config.safety_soc,
        )
        if plan is None:
            return None
        return {
            "kind": "return",
            "task_id": f"return:{truck.truck_id}",
            "cost": float(plan["finish"] - now),
        }

    def fallback_option(self, truck, now: float) -> dict[str, Any]:
        if not self.base.hard_constraints_enabled:
            station = self.base.choose_station_rolling(truck, now)
            option = self.swap_bid(truck, station, now, 0)
            if option is not None:
                return option
        swaps = [
            option
            for station in self.base.stations
            if (option := self.swap_bid(truck, station, now, 0)) is not None
        ]
        if swaps:
            return min(swaps, key=lambda item: item["cost"])
        return_option = self.return_bid(truck, now)
        if return_option is not None:
            return return_option
        return {
            "kind": "hold",
            "task_id": f"hold:{truck.truck_id}",
            "cost": self.config.big_m,
            "reason": "no_safe_action",
        }

    def health_guard_fallback_option(self, truck, now: float) -> dict[str, Any]:
        """Select an execution-safe recovery without feeding true SOH to MCF."""

        ratio = self.base.realized_to_planned_soc_ratio
        swaps = []
        for station in self.base.stations:
            if not self.base.swap_action_feasible(
                truck,
                station,
                now,
                self.config.swap_arrival_safety_soc,
                soc_delta_scale=ratio,
            ):
                continue
            option = self.swap_bid(truck, station, now, 0)
            if option is not None:
                swaps.append(option)
        if swaps:
            return min(swaps, key=lambda item: item["cost"])
        plan = self.base.direct_return_feasible(
            truck.loc_id,
            truck.truck_type,
            truck.soc,
            now,
            self.config.safety_soc,
            soc_delta_scale=ratio,
        )
        if plan is not None:
            return {
                "kind": "return",
                "task_id": f"health-return:{truck.truck_id}",
                "cost": float(plan["finish"] - now),
            }
        return {
            "kind": "hold",
            "task_id": f"health-hold:{truck.truck_id}",
            "cost": self.config.big_m,
            "reason": "no_realized_safe_action",
        }

    def clear_batch(self, trucks: list[Any], now: float) -> list[tuple[Any, dict[str, Any]]]:
        all_options = {truck.truck_id: self.bids_for_truck(truck, now, len(trucks)) for truck in trucks}
        method = self.config.clearing_method
        if method == "ortools_min_cost_flow" and ortools_min_cost_flow is not None:
            return self.clear_batch_ortools_min_cost_flow(trucks, all_options, now)
        if method == "scipy_hungarian" and linear_sum_assignment is not None:
            return self.clear_batch_scipy_hungarian(trucks, all_options, now)
        if method == "min_cost_flow":
            return self.clear_batch_min_cost_flow(trucks, all_options, now)
        if method == "hungarian":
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
                row.append(float(option["cost"]) if option else self.config.big_m)
            cost_matrix.append(row)

        assignment = hungarian_rectangular(cost_matrix)
        results = []
        for row_idx, col_idx in enumerate(assignment):
            truck = trucks[row_idx]
            key = task_keys[col_idx]
            option = option_by_truck[truck.truck_id].get(key)
            if option is None:
                option = self.fallback_option(truck, now)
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

        matrix = np.full((len(trucks), len(task_keys)), self.config.big_m, dtype=float)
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
                option = self.fallback_option(truck, now)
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
                    cost = self.config.big_m
                else:
                    cost = float(option["cost"])
                solver.add_arc_with_capacity_and_unit_cost(
                    vehicle_offset + i,
                    task_offset + j,
                    1,
                    int(round(cost * self.config.cost_scale)),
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
                option = self.fallback_option(truck, now)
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
                chosen = self.fallback_option(truck, now)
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
        for _pass in range(self.config.local_search_passes):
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
        if self.base.hard_constraints_enabled and assignment["kind"] == "transport":
            self.post_assignment_rechecks += 1
            if (
                self.base.estimate_cycle(
                    truck.loc_id,
                    truck.truck_type,
                    truck.soc,
                    assignment["shovel"],
                    now,
                    safety_soc=self.config.safety_soc,
                )
                is None
            ):
                self.post_assignment_repairs += 1
                replacement = self.fallback_option(truck, now)
                key = f"transport_recheck_infeasible->{replacement['kind']}"
                self.post_assignment_repair_breakdown[key] = (
                    self.post_assignment_repair_breakdown.get(key, 0) + 1
                )
                assignment = replacement
        if abs(self.base.realized_to_planned_soc_ratio - 1.0) > 1e-12:
            realized_safe = True
            if assignment["kind"] == "transport":
                self.health_guard_rechecks += 1
                realized_safe = self.base.estimate_cycle(
                    truck.loc_id,
                    truck.truck_type,
                    truck.soc,
                    assignment["shovel"],
                    now,
                    safety_soc=self.config.safety_soc,
                    soc_delta_scale=self.base.realized_to_planned_soc_ratio,
                ) is not None
            elif assignment["kind"] == "swap":
                self.health_guard_rechecks += 1
                realized_safe = self.base.swap_action_feasible(
                    truck,
                    assignment["station"],
                    now,
                    self.config.swap_arrival_safety_soc,
                    soc_delta_scale=self.base.realized_to_planned_soc_ratio,
                )
            elif assignment["kind"] == "return":
                self.health_guard_rechecks += 1
                realized_safe = self.base.direct_return_feasible(
                    truck.loc_id,
                    truck.truck_type,
                    truck.soc,
                    now,
                    self.config.safety_soc,
                    soc_delta_scale=self.base.realized_to_planned_soc_ratio,
                ) is not None
            if not realized_safe:
                original_kind = assignment["kind"]
                assignment = self.health_guard_fallback_option(truck, now)
                self.health_guard_repairs += 1
                self.post_assignment_repairs += 1
                key = f"{original_kind}->{assignment['kind']}"
                self.health_guard_repair_breakdown[key] = (
                    self.health_guard_repair_breakdown.get(key, 0) + 1
                )
        if self.base.hard_constraints_enabled and assignment["kind"] == "swap":
            self.post_assignment_rechecks += 1
            if self.swap_bid(truck, assignment["station"], now, 0) is None:
                self.post_assignment_repairs += 1
                replacement = self.fallback_option(truck, now)
                key = f"swap_recheck_infeasible->{replacement['kind']}"
                self.post_assignment_repair_breakdown[key] = (
                    self.post_assignment_repair_breakdown.get(key, 0) + 1
                )
                assignment = replacement
        self.assignment_count += 1
        if assignment["kind"] == "swap":
            reason = (
                "forced"
                if truck.soc < self.config.force_swap_soc
                else "preventive"
            )
            self.forced_swap_assignments += 1 if reason == "forced" else 0
            self.base.schedule_swap(truck, now, assignment["station"], reason)
        elif assignment["kind"] == "transport":
            self.transport_assignments += 1
            self.base.schedule_production(truck, now, assignment["shovel"])
        elif assignment["kind"] == "return":
            self.base.schedule_return(
                truck,
                now,
                use_realized_guard=(
                    abs(self.base.realized_to_planned_soc_ratio - 1.0) > 1e-12
                ),
            )
        else:
            self.base.record_hard_constraint_violation(
                truck,
                now,
                assignment.get("reason", "no_safe_action"),
            )
        self.base.event_pool.add(
            time_min=now,
            event_type="dispatch_assignment",
            entity_type="truck",
            entity_id=truck.truck_id,
            batch_id=f"batch-{self.batch_count}",
            soc_pct=truck.soc,
            data={
                "kind": assignment["kind"],
                "task_id": assignment["task_id"],
                "cost": round(float(assignment["cost"]), 6),
            },
        )

    def can_include_batch_candidate(
        self,
        batch: list[tuple[float, str]],
        candidate_time: float,
        candidate_truck_id: str,
        batch_start: float,
    ) -> tuple[bool, str]:
        del batch_start
        if self.base.hard_constraints_enabled and self.base.return_required:
            proposed_ids = [item[1] for item in batch]
            proposed_ids.append(candidate_truck_id)
            all_can_still_exit = all(
                self.base.return_plan(
                    self.base.trucks[item_id].loc_id,
                    self.base.trucks[item_id].truck_type,
                    self.base.trucks[item_id].soc,
                    candidate_time,
                    self.config.safety_soc,
                )
                is not None
                for item_id in proposed_ids
            )
            if not all_can_still_exit:
                return False, "shift_return_guard"
        return True, "fixed_window"

    def collect_batch(
        self,
        now: float,
        truck_id: str,
    ) -> list[tuple[float, str]]:
        batch = [(now, truck_id)]
        while (
            self.base.events
            and self.base.events[0][0] <= now + self.config.batch_window_min
        ):
            candidate_time, _candidate_seq, candidate_truck_id = self.base.events[0]
            if candidate_time > self.base.shift_min:
                heapq.heappop(self.base.events)
                continue
            candidate_truck = self.base.trucks[candidate_truck_id]
            if (
                self.base.apply_pending_truck_risk_event(
                    candidate_truck,
                    candidate_time,
                )
                > candidate_time
            ):
                heapq.heappop(self.base.events)
                continue
            include, reason = self.can_include_batch_candidate(
                batch,
                candidate_time,
                candidate_truck_id,
                now,
            )
            if not include:
                self.base.event_pool.add(
                    time_min=batch_decision_time(batch),
                    event_type="batch_closed",
                    entity_type="dispatcher",
                    entity_id=self.name,
                    batch_id=f"batch-{self.batch_count + 1}",
                    data={
                        "reason": reason,
                        "batch_size": len(batch),
                        "next_arrival_min": round(candidate_time, 6),
                    },
                )
                break
            heapq.heappop(self.base.events)
            batch.append((candidate_time, candidate_truck_id))
        return batch

    def run(self) -> dict[str, Any]:
        for truck_id in self.base.trucks:
            self.base.push(0.0, truck_id)
        while self.base.events:
            now, _seq, truck_id = heapq.heappop(self.base.events)
            if now > self.base.shift_min:
                break
            if (
                self.base.apply_pending_truck_risk_event(
                    self.base.trucks[truck_id],
                    now,
                )
                > now
            ):
                continue
            batch = self.collect_batch(now, truck_id)
            decision_time = batch_decision_time(batch)
            self.batch_window_observations.append(decision_time - now)
            self.batch_size_observations.append(len(batch))
            for available_at, held_truck_id in batch:
                if decision_time > available_at:
                    held_truck = self.base.trucks[held_truck_id]
                    held_truck.state = "dispatch_hold"
                    self.base.add_trace(
                        held_truck,
                        available_at,
                        decision_time,
                        held_truck.loc_id,
                        held_truck.loc_id,
                        "dispatch_hold",
                        None,
                        held_truck.loc_id,
                    )
            trucks_all = [self.base.trucks[item[1]] for item in batch]
            trucks_all.sort(key=lambda truck: (truck.soc, truck.active_until, truck.truck_id))
            for offset in range(0, len(trucks_all), self.config.max_batch_size):
                trucks = trucks_all[offset : offset + self.config.max_batch_size]
                self.batch_count += 1
                self.base.kpi["dispatch_count"] += len(trucks)
                self.base.build_dispatch_snapshot(decision_time)
                for truck in trucks:
                    self.base.build_action_mask(
                        truck,
                        decision_time,
                        safety_soc=self.config.safety_soc,
                    )
                started = time.perf_counter()
                assignments = self.clear_batch(trucks, decision_time)
                self.base.decision_elapsed_ms.append(
                    (time.perf_counter() - started) * 1000.0
                )
                assigned_ids = {truck.truck_id for truck, _assignment in assignments}
                for truck, assignment in assignments:
                    self.execute_assignment(truck, assignment, decision_time)
                for truck in trucks:
                    if truck.truck_id not in assigned_ids:
                        self.execute_assignment(
                            truck,
                            self.fallback_option(truck, decision_time),
                            decision_time,
                        )
        kpi = self.base.finish()
        kpi["batch_count"] = self.batch_count
        kpi["assignment_count"] = self.assignment_count
        kpi["transport_assignments"] = self.transport_assignments
        kpi["forced_swap_assignments"] = self.forced_swap_assignments
        kpi["post_assignment_rechecks"] = self.post_assignment_rechecks
        kpi["post_assignment_repairs"] = self.post_assignment_repairs
        kpi["post_assignment_repair_breakdown"] = dict(
            sorted(self.post_assignment_repair_breakdown.items())
        )
        kpi["health_guard_rechecks"] = self.health_guard_rechecks
        kpi["health_guard_repairs"] = self.health_guard_repairs
        kpi["health_guard_repair_breakdown"] = dict(
            sorted(self.health_guard_repair_breakdown.items())
        )
        kpi["dispatch_config"] = asdict(self.config)
        kpi["mean_batch_size"] = round(
            sum(self.batch_size_observations)
            / max(1, len(self.batch_size_observations)),
            6,
        )
        kpi["mean_batch_window_min"] = round(
            sum(self.batch_window_observations)
            / max(1, len(self.batch_window_observations)),
            6,
        )
        return kpi


class OpportunityCostAdaptiveBatchDispatcher(CentralizedMinCostFlowDispatcher):
    """Layer12: safety-aware opportunity-cost adaptive micro-batching."""

    name = "layer12_opportunity_cost_adaptive_batch"

    def __init__(
        self,
        policy_mod,
        task_summary: dict[str, Any],
        route_network: RealRouteNetwork,
        seed: int | None = None,
        scenario: dict[str, Any] | None = None,
        truck_count: int = 20,
        config: OpportunityCostBatchConfig | dict[str, Any] | None = None,
    ):
        adaptive_config = (
            config
            if isinstance(config, OpportunityCostBatchConfig)
            else OpportunityCostBatchConfig.from_mapping(config)
        )
        super().__init__(
            policy_mod,
            task_summary,
            route_network,
            seed=seed,
            scenario=scenario,
            truck_count=truck_count,
            config=adaptive_config,
        )
        self.config = adaptive_config
        self.adaptive_include_count = 0
        self.adaptive_early_close_count = 0
        self.adaptive_close_reasons: dict[str, int] = {}
        self.adaptive_hold_avoided_truck_min = 0.0

    def resource_pressure(self, now: float) -> float:
        waits = [
            max(0.0, shovel.available_at - now)
            for shovel in self.base.shovels
        ]
        waits.extend(
            max(
                0.0,
                max(
                    station.service_available_at,
                    min(station.full_battery_ready),
                )
                - now,
            )
            for station in self.base.stations
        )
        return min(2.0, (sum(waits) / max(1, len(waits))) / 10.0)

    def effective_window(self, batch_start: float) -> float:
        cfg = self.config
        remaining = max(0.0, self.base.shift_min - batch_start)
        if remaining >= cfg.endgame_horizon_min:
            return cfg.batch_window_min
        fraction = remaining / max(1e-9, cfg.endgame_horizon_min)
        return cfg.endgame_min_window_min + (
            cfg.batch_window_min - cfg.endgame_min_window_min
        ) * fraction

    def can_include_batch_candidate(
        self,
        batch: list[tuple[float, str]],
        candidate_time: float,
        candidate_truck_id: str,
        batch_start: float,
    ) -> tuple[bool, str]:
        parent_ok, parent_reason = super().can_include_batch_candidate(
            batch,
            candidate_time,
            candidate_truck_id,
            batch_start,
        )
        if not parent_ok:
            self._record_close(parent_reason)
            return False, parent_reason

        cfg = self.config
        elapsed = candidate_time - batch_start
        if elapsed > self.effective_window(batch_start) + 1e-9:
            self._record_close("adaptive_window_limit")
            return False, "adaptive_window_limit"

        current_decision = batch_decision_time(batch)
        marginal_delay = max(0.0, candidate_time - current_decision)
        if marginal_delay <= 1e-12:
            self.adaptive_include_count += 1
            return True, "simultaneous_arrival"

        urgent = any(
            self.base.trucks[item_id].soc
            <= cfg.force_swap_soc + cfg.urgent_soc_margin_pct
            for _available_at, item_id in batch
        )
        if urgent and marginal_delay > cfg.urgent_max_wait_min:
            self.adaptive_hold_avoided_truck_min += marginal_delay * len(batch)
            self._record_close("soc_urgency")
            return False, "soc_urgency"

        if len(batch) < cfg.adaptive_min_batch_size:
            self.adaptive_include_count += 1
            return True, "minimum_batch"

        marginal_hold = marginal_delay * len(batch)
        pressure_multiplier = 1.0 + (
            cfg.congestion_value_weight * self.resource_pressure(current_decision)
        )
        saturation = min(
            1.0,
            cfg.adaptive_target_batch_size / max(1.0, float(len(batch))),
        )
        coordination_value = (
            cfg.coordination_value_truck_min
            * pressure_multiplier
            * saturation
        )
        if marginal_hold <= coordination_value + 1e-9:
            self.adaptive_include_count += 1
            return True, "coordination_value"

        self.adaptive_hold_avoided_truck_min += marginal_hold
        self._record_close("marginal_hold_cost")
        return False, "marginal_hold_cost"

    def _record_close(self, reason: str) -> None:
        self.adaptive_early_close_count += 1
        self.adaptive_close_reasons[reason] = (
            self.adaptive_close_reasons.get(reason, 0) + 1
        )

    def run(self) -> dict[str, Any]:
        kpi = super().run()
        kpi["adaptive_include_count"] = self.adaptive_include_count
        kpi["adaptive_early_close_count"] = self.adaptive_early_close_count
        kpi["adaptive_close_reasons"] = dict(
            sorted(self.adaptive_close_reasons.items())
        )
        kpi["adaptive_hold_avoided_truck_min"] = round(
            self.adaptive_hold_avoided_truck_min,
            6,
        )
        return kpi


class LearnedAdaptiveBatchDispatcher(OpportunityCostAdaptiveBatchDispatcher):
    """Layer12 learned contextual wait/clear policy with deterministic guards."""

    name = "layer12_learned_contextual_batch"

    def __init__(
        self,
        policy_mod,
        task_summary: dict[str, Any],
        route_network: RealRouteNetwork,
        seed: int | None = None,
        scenario: dict[str, Any] | None = None,
        truck_count: int = 20,
        config: LearnedBatchConfig | dict[str, Any] | None = None,
    ):
        learned_config = (
            config
            if isinstance(config, LearnedBatchConfig)
            else LearnedBatchConfig.from_mapping(config)
        )
        super().__init__(
            policy_mod,
            task_summary,
            route_network,
            seed=seed,
            scenario=scenario,
            truck_count=truck_count,
            config=learned_config,
        )
        self.config = learned_config
        self.learned_score_sum = 0.0
        self.learned_score_count = 0
        self.learned_wait_count = 0
        self.learned_clear_count = 0

    def learned_features(
        self,
        batch: list[tuple[float, str]],
        candidate_time: float,
    ) -> dict[str, float]:
        current_decision = batch_decision_time(batch)
        marginal_delay = max(0.0, candidate_time - current_decision)
        marginal_hold = marginal_delay * len(batch)
        target = max(1.0, float(self.config.adaptive_target_batch_size))
        underfill = max(-1.0, min(1.0, (target - len(batch)) / target))
        min_soc_margin = min(
            self.base.trucks[item_id].soc - self.config.force_swap_soc
            for _available_at, item_id in batch
        )
        return {
            "marginal_hold": marginal_hold,
            "arrival_gap": marginal_delay / 0.50,
            "resource_pressure": self.resource_pressure(current_decision),
            "underfill": underfill,
            "soc_margin": max(0.0, min(2.0, min_soc_margin / 10.0)),
            "remaining_shift": max(
                0.0,
                min(1.0, (self.base.shift_min - current_decision) / self.base.shift_min),
            ),
        }

    def learned_score(self, features: dict[str, float]) -> float:
        cfg = self.config
        return (
            cfg.learned_bias
            - cfg.learned_hold_weight * features["marginal_hold"]
            - cfg.learned_gap_weight * features["arrival_gap"]
            + cfg.learned_pressure_weight * features["resource_pressure"]
            + cfg.learned_underfill_weight * features["underfill"]
            + cfg.learned_soc_margin_weight * features["soc_margin"]
            + cfg.learned_remaining_shift_weight * features["remaining_shift"]
        )

    def can_include_batch_candidate(
        self,
        batch: list[tuple[float, str]],
        candidate_time: float,
        candidate_truck_id: str,
        batch_start: float,
    ) -> tuple[bool, str]:
        if self.config.learned_use_return_guard:
            parent_ok, parent_reason = CentralizedMinCostFlowDispatcher.can_include_batch_candidate(
                self,
                batch,
                candidate_time,
                candidate_truck_id,
                batch_start,
            )
            if not parent_ok:
                self._record_close(parent_reason)
                return False, parent_reason

        permitted_window = (
            self.effective_window(batch_start)
            if self.config.learned_use_endgame_guard
            else self.config.batch_window_min
        )
        if candidate_time - batch_start > permitted_window + 1e-9:
            self._record_close("learned_window_limit")
            return False, "learned_window_limit"

        current_decision = batch_decision_time(batch)
        marginal_delay = max(0.0, candidate_time - current_decision)
        if marginal_delay <= 1e-12:
            self.adaptive_include_count += 1
            return True, "simultaneous_arrival"

        urgent = any(
            self.base.trucks[item_id].soc
            <= self.config.force_swap_soc + self.config.urgent_soc_margin_pct
            for _available_at, item_id in batch
        )
        if (
            self.config.learned_use_soc_urgency_guard
            and urgent
            and marginal_delay > self.config.urgent_max_wait_min
        ):
            self.adaptive_hold_avoided_truck_min += marginal_delay * len(batch)
            self._record_close("soc_urgency")
            return False, "soc_urgency"

        if len(batch) < self.config.adaptive_min_batch_size:
            self.adaptive_include_count += 1
            return True, "minimum_batch"

        features = self.learned_features(batch, candidate_time)
        score = self.learned_score(features)
        self.learned_score_sum += score
        self.learned_score_count += 1
        if score >= 0.0:
            self.learned_wait_count += 1
            self.adaptive_include_count += 1
            return True, "learned_wait"

        self.learned_clear_count += 1
        self.adaptive_hold_avoided_truck_min += features["marginal_hold"]
        self._record_close("learned_clear")
        return False, "learned_clear"

    def run(self) -> dict[str, Any]:
        kpi = super().run()
        kpi["learned_score_mean"] = round(
            self.learned_score_sum / max(1, self.learned_score_count),
            6,
        )
        kpi["learned_score_count"] = self.learned_score_count
        kpi["learned_wait_count"] = self.learned_wait_count
        kpi["learned_clear_count"] = self.learned_clear_count
        return kpi


# ---------------------------------------------------------------------------
# Layer12-robust: distributionally robust contextual clearing (DR-SS-AMBC).
#
# Three learned modules replace the legacy linear scorer while the
# deterministic safety shield (return / SOC-urgency / endgame guards and all
# MCF feasibility masks) is inherited unchanged:
#
#   * a causal arrival-time predictor (ETA net) that replaces the event
#     calendar oracle used by the legacy learned features;
#   * a nonlinear contextual wait/clear policy (small MLP) over 19 state
#     features computed without reading future event times;
#   * a learned cost-shaping head that scales a bounded subset of the MCF
#     bid-cost components and adds bounded congestion surcharges, so the
#     learner can reroute assignments under disruptions.
# ---------------------------------------------------------------------------

ROBUST_ETA_FEATURES = (
    "remaining_shift",
    "arrival_rate_5min",
    "arrival_rate_15min",
    "ema_gap_min",
    "gap_cv",
    "busy_fraction",
    "available_fraction",
    "resource_pressure",
    "station_wait_mean",
    "shovel_wait_mean",
    "active_shovel_outages",
    "active_station_outages",
    "realized_breakdown_frac",
    "soc_fleet_mean",
    "soc_fleet_min",
    "soc_frac_below_force_swap",
)

ROBUST_POLICY_FEATURES = (
    "pred_gap_median",
    "pred_gap_p80",
    "marginal_hold_est",
    "batch_len_over_target",
    "underfill",
    "soc_margin_min_batch",
    "soc_spread_batch",
    "urgent_frac_batch",
    "resource_pressure",
    "station_wait_mean",
    "station_wait_max",
    "shovel_wait_mean",
    "active_shovel_outages",
    "active_station_outages",
    "realized_breakdown_frac",
    "remaining_shift",
    "endgame_frac",
    "arrival_rate_15min",
    "ema_gap_min",
)

ROBUST_SHAPE_FEATURES = (
    "remaining_shift",
    "resource_pressure",
    "station_wait_mean",
    "station_wait_max",
    "shovel_wait_mean",
    "active_station_outages",
    "active_shovel_outages",
    "realized_breakdown_frac",
    "soc_frac_below_force_swap",
    "arrival_rate_15min",
)

ROBUST_HIDDEN1 = 12
ROBUST_HIDDEN2 = 6
ROBUST_ETA_OUTPUTS = 2  # log-median and log-p80 of the next-arrival gap
ROBUST_SHAPE_OUTPUTS = 5  # 3 log-multipliers + 2 surcharge scales
ROBUST_SHAPE_LOG_MULT_CLIP = 0.70  # multiplier in [exp(-0.7), exp(0.7)] ~ [0.50, 2.01]
ROBUST_SHAPE_SURCHARGE_MAX = 3.0


def _mlp_forward(
    x: np.ndarray,
    w1: np.ndarray,
    b1: np.ndarray,
    w2: np.ndarray,
    b2: np.ndarray,
    w3: np.ndarray,
    b3: np.ndarray,
) -> np.ndarray:
    hidden1 = np.tanh(x @ w1 + b1)
    hidden2 = np.tanh(hidden1 @ w2 + b2)
    return hidden2 @ w3 + b3


def _as_matrix(values, rows: int, cols: int, name: str) -> np.ndarray | None:
    if not values:
        return None
    array = np.asarray(values, dtype=float).reshape(rows, cols)
    return array


@dataclass(frozen=True)
class RobustLearnedBatchConfig(LearnedBatchConfig):
    """DR-SS-AMBC parameters: three small networks serialized as flat lists.

    Empty weight lists are valid: the policy then falls back to the legacy
    linear scorer (or clear-now behavior), and cost shaping is disabled, so
    untrained configurations remain safe by construction.
    """

    name: str = "layer12_robust_contextual_batch"
    robust_use_eta_prediction: bool = True
    robust_use_cost_shaping: bool = True
    robust_use_context_features: bool = True
    robust_decision_mode: str = "mlp"  # mlp | linear | analytical
    robust_log_features: bool = False
    robust_mlp_w1: tuple[float, ...] = ()
    robust_mlp_b1: tuple[float, ...] = ()
    robust_mlp_w2: tuple[float, ...] = ()
    robust_mlp_b2: tuple[float, ...] = ()
    robust_mlp_w3: tuple[float, ...] = ()
    robust_mlp_b3: tuple[float, ...] = ()
    robust_eta_w1: tuple[float, ...] = ()
    robust_eta_b1: tuple[float, ...] = ()
    robust_eta_w2: tuple[float, ...] = ()
    robust_eta_b2: tuple[float, ...] = ()
    robust_eta_w3: tuple[float, ...] = ()
    robust_eta_b3: tuple[float, ...] = ()
    robust_shape_w1: tuple[float, ...] = ()
    robust_shape_b1: tuple[float, ...] = ()
    robust_shape_w2: tuple[float, ...] = ()
    robust_shape_b2: tuple[float, ...] = ()
    robust_shape_w3: tuple[float, ...] = ()
    robust_shape_b3: tuple[float, ...] = ()
    robust_window_w1: tuple[float, ...] = ()
    robust_window_b1: tuple[float, ...] = ()
    robust_window_w2: tuple[float, ...] = ()
    robust_window_b2: tuple[float, ...] = ()
    robust_window_w3: tuple[float, ...] = ()
    robust_window_b3: tuple[float, ...] = ()
    robust_window_min_min: float = 0.01
    robust_window_max_min: float = 0.60

    @classmethod
    def from_mapping(cls, payload: dict[str, Any] | None) -> "RobustLearnedBatchConfig":
        if payload is None:
            return cls()
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in payload.items() if key in allowed}
        return cls(**values)


class RobustLearnedBatchDispatcher(LearnedAdaptiveBatchDispatcher):
    """Layer12-robust: causal contextual policy + learned MCF cost shaping."""

    name = "layer12_robust_contextual_batch"

    def __init__(
        self,
        policy_mod,
        task_summary: dict[str, Any],
        route_network: RealRouteNetwork,
        seed: int | None = None,
        scenario: dict[str, Any] | None = None,
        truck_count: int = 20,
        config: RobustLearnedBatchConfig | dict[str, Any] | None = None,
    ):
        robust_config = (
            config
            if isinstance(config, RobustLearnedBatchConfig)
            else RobustLearnedBatchConfig.from_mapping(config)
        )
        super().__init__(
            policy_mod,
            task_summary,
            route_network,
            seed=seed,
            scenario=scenario,
            truck_count=truck_count,
            config=robust_config,
        )
        self.config = robust_config
        self.arrival_log: list[float] = []
        self.arrival_ema_gap = 0.35
        self.arrival_ema_gap_var = 0.10
        self.robust_wait_count = 0
        self.robust_clear_count = 0
        self.robust_score_sum = 0.0
        self.robust_score_count = 0
        self.robust_eta_pred_sum = 0.0
        self.robust_eta_pred_count = 0
        self.robust_shape_log_mult_sum = [0.0, 0.0, 0.0]
        self.robust_shape_surcharge_sum = [0.0, 0.0]
        self.robust_shape_count = 0
        self.robust_feature_log: list[dict[str, Any]] = []
        self._eta_cache: dict[float, tuple[float, float]] = {}
        self._window_cache: dict[float, float] = {}
        self.robust_window_observed: list[float] = []
        self._current_shape: tuple[np.ndarray, ...] | None = None
        self._mlp_weights = self._pack_mlp()
        self._eta_weights = self._pack_eta()
        self._shape_weights = self._pack_shape()
        self._window_weights = self._pack_window()

    # -- network packing ---------------------------------------------------

    def _pack_mlp(self) -> tuple[np.ndarray, ...] | None:
        cfg = self.config
        w1 = _as_matrix(cfg.robust_mlp_w1, len(ROBUST_POLICY_FEATURES), ROBUST_HIDDEN1, "mlp_w1")
        if w1 is None:
            return None
        return (
            w1,
            np.asarray(cfg.robust_mlp_b1, dtype=float),
            _as_matrix(cfg.robust_mlp_w2, ROBUST_HIDDEN1, ROBUST_HIDDEN2, "mlp_w2"),
            np.asarray(cfg.robust_mlp_b2, dtype=float),
            _as_matrix(cfg.robust_mlp_w3, ROBUST_HIDDEN2, 1, "mlp_w3"),
            np.asarray(cfg.robust_mlp_b3, dtype=float),
        )

    def _pack_eta(self) -> tuple[np.ndarray, ...] | None:
        cfg = self.config
        w1 = _as_matrix(cfg.robust_eta_w1, len(ROBUST_ETA_FEATURES), ROBUST_HIDDEN1, "eta_w1")
        if w1 is None:
            return None
        return (
            w1,
            np.asarray(cfg.robust_eta_b1, dtype=float),
            _as_matrix(cfg.robust_eta_w2, ROBUST_HIDDEN1, ROBUST_HIDDEN2, "eta_w2"),
            np.asarray(cfg.robust_eta_b2, dtype=float),
            _as_matrix(cfg.robust_eta_w3, ROBUST_HIDDEN2, ROBUST_ETA_OUTPUTS, "eta_w3"),
            np.asarray(cfg.robust_eta_b3, dtype=float),
        )

    def _pack_shape(self) -> tuple[np.ndarray, ...] | None:
        cfg = self.config
        w1 = _as_matrix(cfg.robust_shape_w1, len(ROBUST_SHAPE_FEATURES), ROBUST_HIDDEN1, "shape_w1")
        if w1 is None:
            return None
        return (
            w1,
            np.asarray(cfg.robust_shape_b1, dtype=float),
            _as_matrix(cfg.robust_shape_w2, ROBUST_HIDDEN1, ROBUST_HIDDEN2, "shape_w2"),
            np.asarray(cfg.robust_shape_b2, dtype=float),
            _as_matrix(cfg.robust_shape_w3, ROBUST_HIDDEN2, ROBUST_SHAPE_OUTPUTS, "shape_w3"),
            np.asarray(cfg.robust_shape_b3, dtype=float),
        )

    def _pack_window(self) -> tuple[np.ndarray, ...] | None:
        cfg = self.config
        w1 = _as_matrix(cfg.robust_window_w1, len(ROBUST_SHAPE_FEATURES), ROBUST_HIDDEN1, "window_w1")
        if w1 is None:
            return None
        return (
            w1,
            np.asarray(cfg.robust_window_b1, dtype=float),
            _as_matrix(cfg.robust_window_w2, ROBUST_HIDDEN1, ROBUST_HIDDEN2, "window_w2"),
            np.asarray(cfg.robust_window_b2, dtype=float),
            _as_matrix(cfg.robust_window_w3, ROBUST_HIDDEN2, 1, "window_w3"),
            np.asarray(cfg.robust_window_b3, dtype=float),
        )

    def context_window_max(self, now: float) -> float:
        """Learned upper bound on the admission window, from causal context.

        Maps the shared context features through a small network and a sigmoid
        into [robust_window_min_min, robust_window_max_min].  Empty weights fall
        back to the configured hard cap (no contextual effect).
        """
        cached = self._window_cache.get(now)
        if cached is not None:
            return cached
        weights = self._window_weights
        cfg = self.config
        if weights is None:
            value = float(cfg.batch_window_min)
        else:
            x = np.asarray(self.shape_features(now), dtype=float)
            logit = float(_mlp_forward(x, *weights)[0])
            span = max(1e-6, cfg.robust_window_max_min - cfg.robust_window_min_min)
            fraction = 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, logit))))
            value = cfg.robust_window_min_min + fraction * span
            value = min(value, float(cfg.batch_window_min))
        if len(self._window_cache) > 512:
            self._window_cache.clear()
        self._window_cache[now] = value
        self.robust_window_observed.append(value)
        return value

    def shape_features(self, now: float) -> list[float]:
        shovel_outages, station_outages = self._active_facility_outages(now)
        station_wait_mean, station_wait_max = self._station_wait_stats(now)
        _soc_mean, _soc_min, soc_below = self._soc_fleet_stats()
        return [
            max(0.0, min(1.0, (self.base.shift_min - now) / self.base.shift_min)),
            self.resource_pressure(now),
            min(5.0, station_wait_mean),
            min(8.0, station_wait_max),
            min(5.0, self._shovel_wait_mean(now)),
            float(station_outages),
            float(shovel_outages),
            self._realized_breakdown_frac(),
            soc_below,
            min(3.0, self._arrival_rate(now, 15.0)),
        ]

    # -- causal context features -------------------------------------------

    def _record_arrival(self, time_min: float) -> None:
        last = self.arrival_log[-1] if self.arrival_log else None
        if last is not None and time_min > last:
            gap = time_min - last
            alpha = 0.05
            delta = gap - self.arrival_ema_gap
            self.arrival_ema_gap += alpha * delta
            self.arrival_ema_gap_var = (1.0 - alpha) * (
                self.arrival_ema_gap_var + alpha * delta * delta
            )
        if last is None or time_min > last:
            self.arrival_log.append(time_min)

    def _arrival_rate(self, now: float, window_min: float) -> float:
        if not self.arrival_log:
            return 0.0
        count = 0
        for time_min in reversed(self.arrival_log):
            if time_min <= now - window_min:
                break
            if time_min <= now:
                count += 1
        return count / window_min

    def _active_facility_outages(self, now: float) -> tuple[int, int]:
        shovel_outages = 0
        station_outages = 0
        for event in self.base.risk_events:
            if event["type"] not in {"shovel_outage", "station_outage"}:
                continue
            start = float(event["start_min"])
            end = start + float(event["duration_min"])
            if start <= now < end:
                if event["type"] == "shovel_outage":
                    shovel_outages += 1
                else:
                    station_outages += 1
        return shovel_outages, station_outages

    def _realized_breakdown_frac(self) -> float:
        truck_ids = set(self.base.trucks)
        realized = sum(
            1
            for event in self.base.risk_events
            if event["type"] == "truck_breakdown"
            and str(event["event_id"]) in self.base.realized_risk_event_ids
        )
        return realized / max(1, len(truck_ids))

    def _station_wait_stats(self, now: float) -> tuple[float, float]:
        waits = [
            max(
                0.0,
                max(
                    station.service_available_at,
                    min(station.full_battery_ready),
                )
                - now,
            )
            for station in self.base.stations
        ]
        return (sum(waits) / max(1, len(waits)), max(waits))

    def _shovel_wait_mean(self, now: float) -> float:
        waits = [max(0.0, shovel.available_at - now) for shovel in self.base.shovels]
        return sum(waits) / max(1, len(waits))

    def _soc_fleet_stats(self) -> tuple[float, float, float]:
        socs = [truck.soc for truck in self.base.trucks.values()]
        force_swap = self.config.force_swap_soc
        below = sum(1 for soc in socs if soc <= force_swap)
        return (
            sum(socs) / max(1, len(socs)) / 100.0,
            min(socs) / 100.0,
            below / max(1, len(socs)),
        )

    def eta_features(self, now: float) -> list[float]:
        shovel_outages, station_outages = self._active_facility_outages(now)
        station_wait_mean, _ = self._station_wait_stats(now)
        soc_mean, _soc_min, soc_below = self._soc_fleet_stats()
        truck_count = max(1, len(self.base.trucks))
        busy = sum(
            1
            for truck in self.base.trucks.values()
            if truck.active_until > now + 1e-9
        )
        gap_cv = math.sqrt(max(0.0, self.arrival_ema_gap_var)) / max(
            0.05, self.arrival_ema_gap
        )
        return [
            max(0.0, min(1.0, (self.base.shift_min - now) / self.base.shift_min)),
            min(3.0, self._arrival_rate(now, 5.0)),
            min(3.0, self._arrival_rate(now, 15.0)),
            min(5.0, self.arrival_ema_gap),
            min(3.0, gap_cv),
            min(1.0, busy / truck_count),
            min(1.0, (truck_count - busy) / truck_count),
            self.resource_pressure(now),
            min(5.0, station_wait_mean),
            min(5.0, self._shovel_wait_mean(now)),
            float(shovel_outages),
            float(station_outages),
            self._realized_breakdown_frac(),
            soc_mean,
            _soc_min,
            soc_below,
        ]

    def predict_gap(self, now: float) -> tuple[float, float]:
        """Predict (median, p80) of minutes until the next truck arrival."""
        cached = self._eta_cache.get(now)
        if cached is not None:
            return cached
        if self._eta_weights is None:
            prediction = (self.arrival_ema_gap, 1.5 * self.arrival_ema_gap)
        else:
            x = np.asarray(self.eta_features(now), dtype=float)
            out = _mlp_forward(x, *self._eta_weights)
            prediction = (
                max(0.0, math.expm1(float(out[0]))),
                max(0.0, math.expm1(float(out[1]))),
            )
            self.robust_eta_pred_sum += prediction[0]
            self.robust_eta_pred_count += 1
        if len(self._eta_cache) > 512:
            self._eta_cache.clear()
        self._eta_cache[now] = prediction
        return prediction

    def policy_features(
        self,
        batch: list[tuple[float, str]],
        decision_time: float,
        true_gap: float,
    ) -> list[float]:
        if self.config.robust_use_eta_prediction:
            gap_median, gap_p80 = self.predict_gap(decision_time)
        else:
            gap_median = max(0.0, true_gap)
            gap_p80 = max(0.0, true_gap)
        target = max(1.0, float(self.config.adaptive_target_batch_size))
        socs = [self.base.trucks[item_id].soc for _t, item_id in batch]
        urgent_cutoff = self.config.force_swap_soc + self.config.urgent_soc_margin_pct
        shovel_outages, station_outages = self._active_facility_outages(decision_time)
        station_wait_mean, station_wait_max = self._station_wait_stats(decision_time)
        remaining = max(0.0, self.base.shift_min - decision_time)
        horizon = max(1e-9, self.config.endgame_horizon_min)
        endgame_frac = (
            0.0
            if remaining >= horizon
            else max(0.0, min(1.0, (horizon - remaining) / horizon))
        )
        return [
            min(5.0, gap_median),
            min(8.0, gap_p80),
            min(10.0, gap_median * len(batch)),
            min(3.0, len(batch) / target),
            max(-1.0, min(1.0, (target - len(batch)) / target)),
            max(0.0, min(2.0, (min(socs) - self.config.force_swap_soc) / 10.0)),
            max(0.0, min(2.0, (max(socs) - min(socs)) / 10.0)),
            (sum(1 for soc in socs if soc <= urgent_cutoff) / max(1, len(socs))),
            self.resource_pressure(decision_time),
            min(5.0, station_wait_mean),
            min(8.0, station_wait_max),
            min(5.0, self._shovel_wait_mean(decision_time)),
            float(shovel_outages),
            float(station_outages),
            self._realized_breakdown_frac(),
            max(0.0, min(1.0, remaining / self.base.shift_min)),
            endgame_frac,
            min(3.0, self._arrival_rate(decision_time, 15.0)),
            min(5.0, self.arrival_ema_gap),
        ]

    # -- learned cost shaping -----------------------------------------------

    def _compute_shape(self, now: float) -> tuple[np.ndarray, ...] | None:
        if not self.config.robust_use_cost_shaping or self._shape_weights is None:
            return None
        x = np.asarray(self.shape_features(now), dtype=float)
        out = _mlp_forward(x, *self._shape_weights)
        self.robust_shape_log_mult_sum = [
            total + float(value)
            for total, value in zip(self.robust_shape_log_mult_sum, out[:3])
        ]
        self.robust_shape_surcharge_sum = [
            total + float(value)
            for total, value in zip(self.robust_shape_surcharge_sum, out[3:])
        ]
        self.robust_shape_count += 1
        return np.clip(out, -ROBUST_SHAPE_LOG_MULT_CLIP, ROBUST_SHAPE_SURCHARGE_MAX)

    def clear_batch(self, trucks, now: float):
        self._current_shape = self._compute_shape(now)
        try:
            return super().clear_batch(trucks, now)
        finally:
            self._current_shape = None

    def _shape_values(self) -> tuple[float, float, float, float, float] | None:
        shape = self._current_shape
        if shape is None:
            return None
        return (
            float(shape[0]),
            float(shape[1]),
            float(shape[2]),
            max(0.0, float(shape[3])),
            max(0.0, float(shape[4])),
        )

    def transport_bid(self, truck, shovel, now: float, duplicate_idx: int) -> dict[str, Any] | None:
        shape = self._shape_values()
        if shape is None:
            return super().transport_bid(truck, shovel, now, duplicate_idx)
        load_mult, dump_mult, soc_mult, shovel_surcharge, _station_surcharge = shape
        cfg = self.config
        estimate = self.base.estimate_cycle(
            truck.loc_id,
            truck.truck_type,
            truck.soc,
            shovel,
            now,
            safety_soc=cfg.safety_soc,
        )
        if estimate is None:
            return None
        avg_jobs = sum(s.jobs for s in self.base.shovels) / len(self.base.shovels)
        duplicate_penalty = (
            duplicate_idx * shovel.loading_min * cfg.duplicate_penalty_weight
        )
        queue_price = (
            estimate["load_wait"] * cfg.load_wait_weight * math.exp(load_mult)
            + estimate["dump_wait"] * cfg.dump_wait_weight * math.exp(dump_mult)
        )
        balance_price = max(0.0, shovel.jobs - avg_jobs) * cfg.shovel_balance_weight
        soc_reward = (
            min(estimate["remaining_soc"], cfg.preventive_swap_soc)
            * cfg.soc_reward_weight
            * math.exp(soc_mult)
        )
        payload_reward = (
            self.policy_mod.TRUCK_TYPES[truck.truck_type]["payload_t"]
            * cfg.payload_reward_weight
        )
        shovel_pressure = min(2.0, max(0.0, shovel.available_at - now) / 10.0)
        cost = (
            estimate["cycle_time"] * cfg.transport_time_weight
            + queue_price
            + balance_price
            + duplicate_penalty
            - soc_reward
            - payload_reward
            + shovel_surcharge * 0.5 * shovel_pressure
        )
        return {
            "kind": "transport",
            "task_id": f"{shovel.shovel_id}#{duplicate_idx}",
            "shovel": shovel,
            "cost": cost,
        }

    def swap_bid(self, truck, station, now: float, slot_idx: int = 0) -> dict[str, Any] | None:
        bid = super().swap_bid(truck, station, now, slot_idx)
        if bid is None:
            return None
        shape = self._shape_values()
        if shape is None:
            return bid
        _load_mult, _dump_mult, _soc_mult, _shovel_surcharge, station_surcharge = shape
        station_pressure = min(
            2.0,
            max(
                0.0,
                max(
                    station.service_available_at,
                    min(station.full_battery_ready),
                )
                - now,
            )
            / 10.0,
        )
        bid["cost"] += station_surcharge * 0.5 * station_pressure
        return bid

    # -- wait/clear decision -------------------------------------------------

    def collect_batch(
        self,
        now: float,
        truck_id: str,
    ) -> list[tuple[float, str]]:
        self._record_arrival(now)
        return super().collect_batch(now, truck_id)

    def can_include_batch_candidate(
        self,
        batch: list[tuple[float, str]],
        candidate_time: float,
        candidate_truck_id: str,
        batch_start: float,
    ) -> tuple[bool, str]:
        mode = self.config.robust_decision_mode
        self._record_arrival(candidate_time)
        if self.config.robust_log_features:
            current = batch_decision_time(batch)
            self.robust_feature_log.append(
                {
                    "decision_time": round(current, 3),
                    "batch_len": len(batch),
                    "true_gap": round(max(0.0, candidate_time - current), 6),
                    "eta_features": [round(value, 6) for value in self.eta_features(current)],
                    "policy_features": [
                        round(value, 6)
                        for value in self.policy_features(batch, current, max(0.0, candidate_time - current))
                    ],
                }
            )
        if mode == "analytical":
            return OpportunityCostAdaptiveBatchDispatcher.can_include_batch_candidate(
                self, batch, candidate_time, candidate_truck_id, batch_start
            )
        if mode == "linear":
            return LearnedAdaptiveBatchDispatcher.can_include_batch_candidate(
                self, batch, candidate_time, candidate_truck_id, batch_start
            )

        if self.config.learned_use_return_guard:
            parent_ok, parent_reason = CentralizedMinCostFlowDispatcher.can_include_batch_candidate(
                self, batch, candidate_time, candidate_truck_id, batch_start
            )
            if not parent_ok:
                self._record_close(parent_reason)
                return False, parent_reason

        permitted_window = (
            self.effective_window(batch_start)
            if self.config.learned_use_endgame_guard
            else self.config.batch_window_min
        )
        permitted_window = min(permitted_window, self.context_window_max(batch_start))
        if candidate_time - batch_start > permitted_window + 1e-9:
            self._record_close("robust_window_limit")
            return False, "robust_window_limit"

        current_decision = batch_decision_time(batch)
        marginal_delay = max(0.0, candidate_time - current_decision)
        if marginal_delay <= 1e-12:
            self.adaptive_include_count += 1
            return True, "simultaneous_arrival"

        urgent = any(
            self.base.trucks[item_id].soc
            <= self.config.force_swap_soc + self.config.urgent_soc_margin_pct
            for _available_at, item_id in batch
        )
        if (
            self.config.learned_use_soc_urgency_guard
            and urgent
            and marginal_delay > self.config.urgent_max_wait_min
        ):
            self.adaptive_hold_avoided_truck_min += marginal_delay * len(batch)
            self._record_close("soc_urgency")
            return False, "soc_urgency"

        if len(batch) < self.config.adaptive_min_batch_size:
            self.adaptive_include_count += 1
            return True, "minimum_batch"

        features = self.policy_features(batch, current_decision, marginal_delay)
        if not self.config.robust_use_context_features or self._mlp_weights is None:
            legacy = self.learned_features(batch, candidate_time)
            score = self.learned_score(legacy)
        else:
            score = float(_mlp_forward(np.asarray(features, dtype=float), *self._mlp_weights)[0])
        self.robust_score_sum += score
        self.robust_score_count += 1
        if score >= 0.0:
            self.robust_wait_count += 1
            self.adaptive_include_count += 1
            return True, "robust_wait"

        self.robust_clear_count += 1
        self.adaptive_hold_avoided_truck_min += features[2]
        self._record_close("robust_clear")
        return False, "robust_clear"

    def run(self) -> dict[str, Any]:
        kpi = super().run()
        kpi["robust_wait_count"] = self.robust_wait_count
        kpi["robust_clear_count"] = self.robust_clear_count
        kpi["robust_score_mean"] = round(
            self.robust_score_sum / max(1, self.robust_score_count), 6
        )
        kpi["robust_eta_pred_mean_min"] = round(
            self.robust_eta_pred_sum / max(1, self.robust_eta_pred_count), 6
        )
        if self.robust_window_observed:
            kpi["robust_context_window_mean_min"] = round(
                sum(self.robust_window_observed) / len(self.robust_window_observed), 6
            )
            kpi["robust_context_window_max_observed_min"] = round(
                max(self.robust_window_observed), 6
            )
        if self.robust_shape_count:
            kpi["robust_shape_log_mult_mean"] = [
                round(total / self.robust_shape_count, 6)
                for total in self.robust_shape_log_mult_sum
            ]
            kpi["robust_shape_surcharge_mean"] = [
                round(total / self.robust_shape_count, 6)
                for total in self.robust_shape_surcharge_sum
            ]
        if self.config.robust_log_features:
            kpi["robust_feature_log"] = self.robust_feature_log
        return kpi


def run_case(
    policy_mod,
    truck_count: int,
    seed: int | None = None,
    scenario: dict[str, Any] | None = None,
    route_network: RealRouteNetwork | None = None,
    config: CentralizedDispatchConfig | dict[str, Any] | None = None,
    dispatcher_cls=CentralizedMinCostFlowDispatcher,
) -> dict[str, Any]:
    inference = load_json(TASK_ROOT / "outputs" / "task_type_inference.json")
    task_summary = inference["task_type_summary"]
    route_network = route_network or RealRouteNetwork(TASK_ROOT)
    sim = dispatcher_cls(
        policy_mod,
        task_summary,
        route_network,
        seed=seed,
        scenario=scenario,
        truck_count=truck_count,
        config=config,
    )
    return {
        "truck_count": truck_count,
        "kpi": sim.run(),
    }


# Compatibility name retained for older experiment scripts.
CentralizedAuctionSimulator = CentralizedMinCostFlowDispatcher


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

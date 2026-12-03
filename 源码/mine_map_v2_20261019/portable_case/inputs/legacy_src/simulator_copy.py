"""Discrete-time mine haulage simulator."""

from __future__ import annotations

import heapq
from copy import deepcopy
from typing import Any

from .dispatch_policies import (
    basic_should_swap,
    choose_nearest_station,
    choose_shovel,
)
from .energy_model import TRUCK_TYPES, query_speed_energy
from .mine_model import route_segment_cost


class MineSimulator:
    def __init__(self, scenario: dict[str, Any], policy: str = "smart", sample_interval_min: int = 5):
        self.scenario = scenario
        self.policy = policy
        self.sample_interval_min = sample_interval_min
        self.minute = 0.0
        self.shift_minutes = scenario["metadata"]["shift_minutes"]
        self.dispatch_stop_min = self.shift_minutes - scenario["metadata"].get("dispatch_stop_before_shift_end_min", 60)
        self.config = scenario.get("config", {})
        self.basic_rule = self.config.get("basic_rule", {})
        self.smart_policy = self.config.get("smart_policy", {})
        self.reserve_soc_pct = float(self.basic_rule.get("reserve_soc_pct", 15.0))
        self.nodes = scenario["nodes"]
        self.segment_by_id = {seg["id"]: seg for seg in scenario["road_segments"]}
        self.graph = self._build_graph()
        self.route_cache: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        self.facilities = scenario["facilities"]
        self.shovels = self.facilities["shovels"]
        self.stations = self.facilities["swap_stations"]
        self.coal_unload_time_min = float(self.facilities["coal_dumps"][0]["unload_time_min"])
        self.spoil_unload_time_min = float(self.facilities["spoil_dumps"][0]["unload_time_min"])
        self.shovel_state = {
            s["id"]: {"queue": [], "service": None, "remaining_min": 0.0, "idle_min": 0.0}
            for s in self.shovels
        }
        self.station_state = {
            s["id"]: {
                "queue": [],
                "service": None,
                "phase": "idle",
                "remaining_min": 0.0,
                "full_batteries": s["initial_full_batteries"],
                "charging": [],
                "waiting_empty": [],
            }
            for s in self.stations
        }
        self.trucks = {t["id"]: self._make_truck(t) for t in scenario["trucks"]}
        self.trace: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.kpi = {
            "coal_tons": 0.0,
            "spoil_tons": 0.0,
            "truck_queue_min": 0.0,
            "swap_queue_min": 0.0,
            "low_soc_events": 0,
            "completed_trips": 0,
            "return_to_depot_min": None,
        }

    def _make_truck(self, spec: dict[str, Any]) -> dict[str, Any]:
        node = self.nodes[spec["start_node"]]
        return {
            "id": spec["id"],
            "truck_type": spec["truck_type"],
            "node_id": spec["start_node"],
            "x": node["x"],
            "y": node["y"],
            "soc_pct": spec["initial_soc_pct"],
            "state": "ready",
            "task": None,
            "payload_t": 0.0,
            "target_id": None,
            "route": [],
            "route_end_node": None,
            "arrive_state": None,
            "leg_index": 0,
            "leg_remaining_min": 0.0,
            "wait_remaining_min": 0.0,
            "return_after_swap": False,
            "low_soc_flag": False,
            "done": False,
        }

    def _build_graph(self) -> dict[str, list[dict[str, Any]]]:
        graph: dict[str, list[dict[str, Any]]] = {node_id: [] for node_id in self.nodes}
        for road in self.scenario["roads"]:
            segments = [self.segment_by_id[seg_id] for seg_id in road["segment_ids"]]
            graph[road["from_node"]].append({"to": road["to_node"], "road_id": road["id"], "segments": segments, "reverse": False})
            graph[road["to_node"]].append({"to": road["from_node"], "road_id": road["id"], "segments": segments, "reverse": True})
        return graph

    def route_cost(self, start: str, end: str, truck_type: str, payload: str) -> dict[str, float]:
        route = self.shortest_route(start, end, truck_type, payload)
        return {"time_min": route["time_min"], "energy_kwh": route["energy_kwh"], "soc_delta_pct": route["soc_delta_pct"]}

    def shortest_route(self, start: str, end: str, truck_type: str, payload: str) -> dict[str, Any]:
        key = (start, end, truck_type, payload)
        if key in self.route_cache:
            return deepcopy(self.route_cache[key])
        heap = [(0.0, start, [])]
        best = {start: 0.0}
        while heap:
            cost_min, node_id, edges = heapq.heappop(heap)
            if node_id == end:
                route = self._route_summary(edges, truck_type, payload)
                self.route_cache[key] = route
                return deepcopy(route)
            if cost_min > best.get(node_id, float("inf")):
                continue
            for edge in self.graph[node_id]:
                c = route_segment_cost(edge["segments"], truck_type, payload, edge["reverse"])
                new_cost = cost_min + c["time_min"]
                if new_cost < best.get(edge["to"], float("inf")):
                    best[edge["to"]] = new_cost
                    heapq.heappush(heap, (new_cost, edge["to"], edges + [edge]))
        raise ValueError(f"no route from {start} to {end}")

    def _route_summary(self, edges: list[dict[str, Any]], truck_type: str, payload: str) -> dict[str, Any]:
        legs = []
        time_min = 0.0
        energy_kwh = 0.0
        soc = 0.0
        for edge in edges:
            ordered = list(reversed(edge["segments"])) if edge["reverse"] else edge["segments"]
            direction = "ba" if edge["reverse"] else "ab"
            for seg in ordered:
                result = query_speed_energy(truck_type, payload, seg, direction)
                if edge["reverse"]:
                    x1, y1, x2, y2 = seg["x2"], seg["y2"], seg["x1"], seg["y1"]
                else:
                    x1, y1, x2, y2 = seg["x1"], seg["y1"], seg["x2"], seg["y2"]
                legs.append({
                    "segment_id": seg["id"],
                    "road_id": seg["road_id"],
                    "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                    "duration_min": result.travel_time_min,
                    "soc_delta_pct": result.soc_delta_pct,
                    "speed_kmh": result.speed_kmh,
                })
                time_min += result.travel_time_min
                energy_kwh += result.energy_kwh
                soc += result.soc_delta_pct
        return {"legs": legs, "time_min": time_min, "energy_kwh": energy_kwh, "soc_delta_pct": soc}

    def run(self, max_extra_return_min: int = 0) -> dict[str, Any]:
        for truck in self.trucks.values():
            self.dispatch(truck)
        max_minute = self.shift_minutes + max(0, max_extra_return_min)
        next_sample = 0.0
        while self.minute < max_minute:
            if self.minute >= next_sample:
                self.sample_trace()
                next_sample += self.sample_interval_min
            self.tick(min(1.0, max_minute - self.minute))
            if self.kpi["return_to_depot_min"] is None and all(t["done"] for t in self.trucks.values()):
                self.kpi["return_to_depot_min"] = round(self.minute, 1)
        if not self.trace or self.trace[-1]["minute"] != round(self.minute, 1):
            self.sample_trace()
        return self.result()

    def tick(self, dt: float) -> None:
        self.minute += dt
        for truck in self.trucks.values():
            self.update_truck(truck, dt)
        self.update_shovels(dt)
        self.update_stations(dt)

    def update_truck(self, truck: dict[str, Any], dt: float) -> None:
        if truck["state"] == "moving":
            self.advance_route(truck, dt)
        elif truck["state"] == "dumping":
            truck["wait_remaining_min"] -= dt
            if truck["wait_remaining_min"] <= 0:
                if truck["task"] == "coal":
                    self.kpi["coal_tons"] += truck["payload_t"]
                elif truck["task"] == "spoil":
                    self.kpi["spoil_tons"] += truck["payload_t"]
                self.kpi["completed_trips"] += 1
                truck["payload_t"] = 0.0
                truck["task"] = None
                self.dispatch(truck)
        elif truck["state"] in {"queue_load", "queue_swap"}:
            self.kpi["truck_queue_min"] += dt
            if truck["state"] == "queue_swap":
                self.kpi["swap_queue_min"] += dt
        if truck["soc_pct"] < self.reserve_soc_pct and not truck["low_soc_flag"]:
            truck["low_soc_flag"] = True
            self.kpi["low_soc_events"] += 1
        if truck["soc_pct"] >= 30:
            truck["low_soc_flag"] = False

    def advance_route(self, truck: dict[str, Any], dt: float) -> None:
        remaining_dt = dt
        while remaining_dt > 1e-9 and truck["state"] == "moving":
            if truck["leg_index"] >= len(truck["route"]):
                self.finish_route(truck)
                break
            leg = truck["route"][truck["leg_index"]]
            if truck["leg_remaining_min"] <= 0:
                truck["leg_remaining_min"] = max(leg["duration_min"], 1e-6)
            used = min(remaining_dt, truck["leg_remaining_min"])
            old_remaining = truck["leg_remaining_min"]
            truck["leg_remaining_min"] -= used
            remaining_dt -= used
            fraction_used = used / max(leg["duration_min"], 1e-6)
            truck["soc_pct"] = max(0.0, truck["soc_pct"] - leg["soc_delta_pct"] * fraction_used)
            progress = 1.0 - truck["leg_remaining_min"] / max(leg["duration_min"], 1e-6)
            truck["x"] = leg["x1"] + (leg["x2"] - leg["x1"]) * progress
            truck["y"] = leg["y1"] + (leg["y2"] - leg["y1"]) * progress
            if old_remaining <= used + 1e-9:
                truck["x"] = leg["x2"]
                truck["y"] = leg["y2"]
                truck["leg_index"] += 1
                truck["leg_remaining_min"] = 0.0
        if truck["state"] == "moving" and truck["leg_index"] >= len(truck["route"]):
            self.finish_route(truck)

    def finish_route(self, truck: dict[str, Any]) -> None:
        truck["node_id"] = truck["route_end_node"]
        node = self.nodes[truck["node_id"]]
        truck["x"] = node["x"]
        truck["y"] = node["y"]
        truck["route"] = []
        truck["leg_index"] = 0
        truck["leg_remaining_min"] = 0.0
        arrive_state = truck["arrive_state"]
        truck["arrive_state"] = None
        if arrive_state == "queue_load":
            shovel_state = self.shovel_state[truck["target_id"]]
            truck["state"] = "queue_load"
            shovel_state["queue"].append(truck["id"])
        elif arrive_state == "queue_swap":
            station_state = self.station_state[truck["target_id"]]
            truck["state"] = "queue_swap"
            station_state["queue"].append(truck["id"])
        elif arrive_state == "dumping":
            truck["state"] = "dumping"
            truck["wait_remaining_min"] = self.coal_unload_time_min if truck["task"] == "coal" else self.spoil_unload_time_min
        elif arrive_state == "depot_done":
            truck["state"] = "depot"
            truck["done"] = True
        else:
            truck["state"] = "ready"
            self.dispatch(truck)

    def dispatch(self, truck: dict[str, Any]) -> None:
        if truck["done"]:
            return
        if self.minute >= self.dispatch_stop_min:
            self.dispatch_to_end_of_day(truck)
            return
        station = choose_nearest_station(truck["node_id"], self.stations, self.route_cost, truck["truck_type"], self.station_state, self.smart_policy)
        shovel = choose_shovel(truck["node_id"], self.shovels, self.route_cost, truck["truck_type"], self.shovel_state, self.policy, self.smart_policy)
        dest = "COAL" if shovel["material"] == "coal" else "SPOIL"
        next_trip_soc = (
            self.route_cost(truck["node_id"], shovel["node_id"], truck["truck_type"], "empty")["soc_delta_pct"]
            + self.route_cost(shovel["node_id"], dest, truck["truck_type"], "loaded")["soc_delta_pct"]
            + self.route_cost(dest, station["node_id"], truck["truck_type"], "empty")["soc_delta_pct"]
        )
        if basic_should_swap(truck["soc_pct"], len(self.station_state[station["id"]]["queue"]), next_trip_soc, self.basic_rule):
            self.send_to_station(truck, station, return_after_swap=False)
        else:
            self.send_to_shovel(truck, shovel)

    def dispatch_to_end_of_day(self, truck: dict[str, Any]) -> None:
        if truck["node_id"] == "DEPOT" and truck["soc_pct"] >= 95:
            truck["state"] = "depot"
            truck["done"] = True
            return
        if truck["soc_pct"] < 95 and truck["state"] != "swapping":
            station = choose_nearest_station(truck["node_id"], self.stations, self.route_cost, truck["truck_type"], self.station_state, self.smart_policy)
            self.send_to_station(truck, station, return_after_swap=True)
        else:
            self.move_to(truck, "DEPOT", "empty", "depot_done")

    def send_to_shovel(self, truck: dict[str, Any], shovel: dict[str, Any]) -> None:
        truck["target_id"] = shovel["id"]
        truck["task"] = shovel["material"]
        self.move_to(truck, shovel["node_id"], "empty", "queue_load")

    def send_to_station(self, truck: dict[str, Any], station: dict[str, Any], return_after_swap: bool) -> None:
        truck["target_id"] = station["id"]
        truck["return_after_swap"] = return_after_swap
        self.move_to(truck, station["node_id"], "empty", "queue_swap")

    def move_to(self, truck: dict[str, Any], end_node: str, payload: str, arrive_state: str) -> None:
        if truck["node_id"] == end_node:
            truck["route_end_node"] = end_node
            truck["arrive_state"] = arrive_state
            self.finish_route(truck)
            return
        route = self.shortest_route(truck["node_id"], end_node, truck["truck_type"], payload)
        truck["route"] = route["legs"]
        truck["route_end_node"] = end_node
        truck["arrive_state"] = arrive_state
        truck["leg_index"] = 0
        truck["leg_remaining_min"] = route["legs"][0]["duration_min"] if route["legs"] else 0.0
        truck["state"] = "moving"

    def update_shovels(self, dt: float) -> None:
        for shovel in self.shovels:
            state = self.shovel_state[shovel["id"]]
            if state["service"] is None and state["queue"]:
                truck_id = state["queue"].pop(0)
                state["service"] = truck_id
                state["remaining_min"] = shovel["loading_time_min"]
                self.trucks[truck_id]["state"] = "loading"
            if state["service"] is not None:
                state["remaining_min"] -= dt
                if state["remaining_min"] <= 0:
                    truck = self.trucks[state["service"]]
                    state["service"] = None
                    state["remaining_min"] = 0.0
                    truck["payload_t"] = TRUCK_TYPES[truck["truck_type"]].rated_payload_t
                    dest = "COAL" if truck["task"] == "coal" else "SPOIL"
                    self.move_to(truck, dest, "loaded", "dumping")
            else:
                state["idle_min"] += dt

    def update_stations(self, dt: float) -> None:
        for station in self.stations:
            state = self.station_state[station["id"]]
            for battery in state["charging"]:
                battery["remaining_min"] -= dt
            finished = [b for b in state["charging"] if b["remaining_min"] <= 0]
            if finished:
                state["full_batteries"] = min(station["battery_slots"], state["full_batteries"] + len(finished))
                state["charging"] = [b for b in state["charging"] if b["remaining_min"] > 0]
            while state["waiting_empty"] and len(state["charging"]) < station["charge_parallel_limit"]:
                state["charging"].append({"remaining_min": state["waiting_empty"].pop(0)})
            if state["service"] is None and state["queue"] and state["full_batteries"] > 0:
                truck_id = state["queue"].pop(0)
                state["service"] = truck_id
                state["phase"] = "entry"
                state["remaining_min"] = station["entry_min"]
                self.trucks[truck_id]["state"] = "swapping"
            if state["service"] is not None:
                state["remaining_min"] -= dt
                if state["remaining_min"] <= 0:
                    if state["phase"] == "entry":
                        state["phase"] = "swap"
                        state["remaining_min"] = station["swap_min"]
                    elif state["phase"] == "swap":
                        truck = self.trucks[state["service"]]
                        old_soc = truck["soc_pct"]
                        state["full_batteries"] -= 1
                        charge_min = max(12.0, station["charge_minutes_empty_to_full"] * (1 - old_soc / 100.0))
                        if len(state["charging"]) < station["charge_parallel_limit"]:
                            state["charging"].append({"remaining_min": charge_min})
                        else:
                            state["waiting_empty"].append(charge_min)
                        truck["soc_pct"] = 96.0
                        state["phase"] = "exit"
                        state["remaining_min"] = station["exit_min"]
                    else:
                        truck = self.trucks[state["service"]]
                        state["service"] = None
                        state["phase"] = "idle"
                        state["remaining_min"] = 0.0
                        if truck["return_after_swap"]:
                            truck["return_after_swap"] = False
                            self.move_to(truck, "DEPOT", "empty", "depot_done")
                        else:
                            self.dispatch(truck)

    def sample_trace(self) -> None:
        trucks = []
        for truck in self.trucks.values():
            trucks.append({
                "id": truck["id"],
                "truck_type": truck["truck_type"],
                "x": round(truck["x"], 2),
                "y": round(truck["y"], 2),
                "soc_pct": round(truck["soc_pct"], 1),
                "state": truck["state"],
                "task": truck["task"],
                "payload_t": round(truck["payload_t"], 1),
            })
        station_queues = {sid: len(state["queue"]) for sid, state in self.station_state.items()}
        shovel_queues = {sid: len(state["queue"]) for sid, state in self.shovel_state.items()}
        state_counts: dict[str, int] = {}
        for item in trucks:
            state_counts[item["state"]] = state_counts.get(item["state"], 0) + 1
        state_groups = {
            "on_road": state_counts.get("moving", 0),
            "service": sum(state_counts.get(s, 0) for s in ["loading", "dumping", "swapping"]),
            "queue": sum(count for state, count in state_counts.items() if state.startswith("queue")),
            "depot": state_counts.get("depot", 0),
            "ready": state_counts.get("ready", 0),
            "other": 0,
        }
        state_groups["known_total"] = state_groups["on_road"] + state_groups["service"] + state_groups["queue"] + state_groups["depot"] + state_groups["ready"]
        state_groups["other"] = len(trucks) - state_groups["known_total"]
        state_groups["total"] = len(trucks)
        self.trace.append({
            "minute": round(self.minute, 1),
            "trucks": trucks,
            "kpi": deepcopy(self.kpi),
            "station_queues": station_queues,
            "shovel_queues": shovel_queues,
            "state_counts": state_counts,
            "state_groups": state_groups,
        })

    def result(self) -> dict[str, Any]:
        returned = sum(1 for t in self.trucks.values() if t["done"])
        self.kpi["total_tons"] = self.kpi["coal_tons"] + self.kpi["spoil_tons"]
        self.kpi["returned_to_depot"] = returned
        self.kpi["truck_count"] = len(self.trucks)
        self.kpi["policy"] = self.policy
        self.kpi["simulated_minutes"] = round(self.minute, 1)
        return {
            "metadata": {
                "policy": self.policy,
                "sample_interval_min": self.sample_interval_min,
                "shift_minutes": self.shift_minutes,
                "dispatch_stop_min": self.dispatch_stop_min,
            },
            "kpi": self.kpi,
            "trace": self.trace,
        }





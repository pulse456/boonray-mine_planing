"""Dispatch policies for the mine simulator."""

from __future__ import annotations

from typing import Any, Callable


DEFAULT_BASIC_RULE = {
    "reserve_soc_pct": 15.0,
    "force_swap_soc_pct": 30.0,
    "preventive_swap_soc_pct": 40.0,
    "preventive_queue_limit": 2,
}

DEFAULT_SMART_POLICY = {
    "shovel_queue_weight": 1.15,
    "coal_priority_multiplier": 0.94,
    "station_queue_weight": 1.0,
    "station_empty_battery_penalty_min": 15.0,
}


def basic_should_swap(
    soc_pct: float,
    station_queue_len: int,
    next_trip_soc: float,
    rule: dict[str, Any] | None = None,
) -> bool:
    rule = {**DEFAULT_BASIC_RULE, **(rule or {})}
    reserve_soc_pct = float(rule["reserve_soc_pct"])
    if soc_pct < float(rule["force_swap_soc_pct"]):
        return True
    if soc_pct < float(rule["preventive_swap_soc_pct"]):
        enough_for_trip = soc_pct - next_trip_soc >= reserve_soc_pct
        if station_queue_len <= int(rule["preventive_queue_limit"]):
            return True
        return not enough_for_trip
    return False


def choose_nearest_station(
    current_node: str,
    stations: list[dict[str, Any]],
    route_cost: Callable[[str, str, str, str], dict[str, float]],
    truck_type: str,
    station_state: dict[str, Any],
    smart_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    policy = {**DEFAULT_SMART_POLICY, **(smart_policy or {})}
    scored = []
    for station in stations:
        state = station_state[station["id"]]
        cost = route_cost(current_node, station["node_id"], truck_type, "empty")
        queue_penalty = len(state["queue"]) * station["swap_min"] * float(policy["station_queue_weight"])
        battery_penalty = float(policy["station_empty_battery_penalty_min"]) if state["full_batteries"] <= 0 else 0.0
        scored.append((cost["time_min"] + queue_penalty + battery_penalty, station))
    scored.sort(key=lambda item: item[0])
    return scored[0][1]


def choose_shovel(
    current_node: str,
    shovels: list[dict[str, Any]],
    route_cost: Callable[[str, str, str, str], dict[str, float]],
    truck_type: str,
    shovel_state: dict[str, Any],
    policy: str = "smart",
    smart_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    smart = {**DEFAULT_SMART_POLICY, **(smart_policy or {})}
    scored = []
    for shovel in shovels:
        to_pickup = route_cost(current_node, shovel["node_id"], truck_type, "empty")
        dest = "COAL" if shovel["material"] == "coal" else "SPOIL"
        loaded_cost = route_cost(shovel["node_id"], dest, truck_type, "loaded")
        state = shovel_state[shovel["id"]]
        queue_min = len(state["queue"]) * shovel["loading_time_min"] + max(0.0, state["remaining_min"])
        material_priority = float(smart["coal_priority_multiplier"]) if shovel["material"] == "coal" else 1.0
        if policy == "basic":
            score = (to_pickup["time_min"] + loaded_cost["time_min"]) * material_priority
        else:
            score = (
                (to_pickup["time_min"] + loaded_cost["time_min"]) * material_priority
                + queue_min * float(smart["shovel_queue_weight"])
            )
        scored.append((score, shovel, to_pickup["soc_delta_pct"] + loaded_cost["soc_delta_pct"]))
    scored.sort(key=lambda item: item[0])
    return scored[0][1]

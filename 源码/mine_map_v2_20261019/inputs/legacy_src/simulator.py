"""Real-road discrete-event simulator used by rule and optimization policies.

This module is importable production code.  The historical numbered script is
kept as a thin compatibility entry point.
"""

from __future__ import annotations

import heapq
import argparse
import hashlib
import json
import math
import random
import statistics
import sys
import time
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json
from src.real_route_network import RealRouteNetwork, Route, haversine_m
from src.dispatch_contract import (
    ActionMask,
    ActionType,
    DispatchSnapshot,
    FacilityView,
    ReservationView,
    TruckState,
    TruckView,
)
from src.event_pool import EventPool

SHIFT_MIN = 21 * 60
TRUCK_COUNT = 20
RNG_SEED = 20260708

TRUCK_TYPES = {
    "dn145": {"payload_t": 100.0},
    "dn105": {"payload_t": 60.0},
}

ANIMATION_STEP_MIN = 5

STRATEGY_PARAMS = {
    "mpc": {
        "safety_soc": 18.0,
        "next_weight": 0.28,
        "load_wait_weight": 1.2,
        "dump_wait_weight": 1.15,
        "balance_weight": 0.18,
        "soc_reward": 0.03,
        "swap_buffer": 25.0,
        "opportunistic_wait": 6.0,
    },
    "auction": {
        "safety_soc": 18.0,
        "load_wait_price": 1.8,
        "dump_wait_price": 1.5,
        "shovel_price": 0.45,
        "dump_price": 0.28,
        "station_wait_price": 1.9,
        "station_balance_price": 1.8,
        "swap_buffer": 22.0,
        "opportunistic_wait": 4.0,
    },
}


def animation_resource_layout() -> dict[str, Any]:
    # Coordinates are selected from the real resource file. Some business
    # meanings still need confirmation, so the 10 shovel roles and coal/spoil
    # split are scenario assumptions placed on real map positions.
    return {
        "parking": {"id": "PARK", "label": "停车场", "type": "parking", "x": 89.28128, "y": 44.840983},
        "coal_dump": {"id": "COAL_DUMP", "label": "煤矿卸载点", "type": "dump", "material": "coal", "x": 89.262432, "y": 44.841209},
        "spoil_dump": {"id": "SPOIL_DUMP", "label": "渣土场", "type": "dump", "material": "spoil", "x": 89.246948, "y": 44.836289},
        "shovels": [
            {"id": "EX01", "label": "EX01 煤", "type": "shovel", "material": "coal", "x": 89.276666, "y": 44.831346},
            {"id": "EX02", "label": "EX02 煤", "type": "shovel", "material": "coal", "x": 89.278376, "y": 44.836237},
            {"id": "EX03", "label": "EX03 煤", "type": "shovel", "material": "coal", "x": 89.280992, "y": 44.82947},
            {"id": "EX04", "label": "EX04 煤", "type": "shovel", "material": "coal", "x": 89.280547, "y": 44.839152},
            {"id": "EX05", "label": "EX05 土", "type": "shovel", "material": "spoil", "x": 89.29356, "y": 44.827873},
            {"id": "EX06", "label": "EX06 土", "type": "shovel", "material": "spoil", "x": 89.28425, "y": 44.83729},
            {"id": "EX07", "label": "EX07 土", "type": "shovel", "material": "spoil", "x": 89.279051, "y": 44.83888},
            {"id": "EX08", "label": "EX08 土", "type": "shovel", "material": "spoil", "x": 89.281215, "y": 44.829273},
            {"id": "EX09", "label": "EX09 土", "type": "shovel", "material": "spoil", "x": 89.284604, "y": 44.837104},
            {"id": "EX10", "label": "EX10 土", "type": "shovel", "material": "spoil", "x": 89.276581, "y": 44.83156},
        ],
        "stations": [
            {"id": "BS1", "label": "BS1", "type": "station", "x": 89.293403, "y": 44.84831},
            {"id": "BS2", "label": "BS2", "type": "station", "x": 89.293443, "y": 44.848267},
            {"id": "BS3", "label": "BS3", "type": "station", "x": 89.294056, "y": 44.848511},
            {"id": "BS4", "label": "BS4", "type": "station", "x": 89.294207, "y": 44.848211},
            {"id": "BS5", "label": "BS5", "type": "station", "x": 89.293605, "y": 44.848094},
        ],
    }


RESOURCE_LAYOUT = animation_resource_layout()
RESOURCE_BY_ID = {
    RESOURCE_LAYOUT["parking"]["id"]: RESOURCE_LAYOUT["parking"],
    RESOURCE_LAYOUT["coal_dump"]["id"]: RESOURCE_LAYOUT["coal_dump"],
    RESOURCE_LAYOUT["spoil_dump"]["id"]: RESOURCE_LAYOUT["spoil_dump"],
}
for _resource in RESOURCE_LAYOUT["shovels"] + RESOURCE_LAYOUT["stations"]:
    RESOURCE_BY_ID[_resource["id"]] = _resource


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def interpolate_polyline(points: list[list[float]] | list[tuple[float, float]], ratio: float) -> tuple[float, float]:
    if not points:
        return (0.0, 0.0)
    if len(points) == 1:
        return (float(points[0][0]), float(points[0][1]))
    total = 0.0
    lengths = []
    for idx in range(len(points) - 1):
        a = (float(points[idx][0]), float(points[idx][1]))
        b = (float(points[idx + 1][0]), float(points[idx + 1][1]))
        length = haversine_m(a, b)
        lengths.append(length)
        total += length
    if total <= 1e-9:
        return (float(points[-1][0]), float(points[-1][1]))
    target = clamp(ratio, 0.0, 1.0) * total
    seen = 0.0
    for idx, length in enumerate(lengths):
        if seen + length >= target:
            local = 0.0 if length <= 1e-9 else (target - seen) / length
            x1, y1 = float(points[idx][0]), float(points[idx][1])
            x2, y2 = float(points[idx + 1][0]), float(points[idx + 1][1])
            return (x1 + (x2 - x1) * local, y1 + (y2 - y1) * local)
        seen += length
    return (float(points[-1][0]), float(points[-1][1]))


@dataclass
class Truck:
    truck_id: str
    truck_type: str
    home_station: int
    soc: float = 96.0
    loc: str = "parking"
    loc_id: str = "PARK"
    completed: int = 0
    low_soc_flag: bool = False
    productive_min: float = 0.0
    queue_min: float = 0.0
    swap_queue_min: float = 0.0
    active_until: float = 0.0
    state: str = TruckState.PARKED.value


@dataclass
class Shovel:
    shovel_id: str
    material: str
    loading_min: float
    empty_factor: float
    loaded_factor: float
    available_at: float = 0.0
    busy_min: float = 0.0
    jobs: int = 0


@dataclass
class Station:
    station_id: str
    travel_factor: float
    service_available_at: float = 0.0
    full_battery_ready: list[float] = field(default_factory=lambda: [0.0] * 5)
    busy_min: float = 0.0
    service_count: int = 0
    wait_times: list[float] = field(default_factory=list)


@dataclass
class DumpServer:
    material: str
    available_at: float = 0.0
    busy_min: float = 0.0
    jobs: int = 0


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * q)))
    return ordered[idx]


def clipped_duration(start: float, end: float, horizon: float = SHIFT_MIN) -> float:
    """Return the portion of an interval that lies inside the reporting horizon."""
    return max(0.0, min(float(end), horizon) - max(0.0, float(start)))


def merged_interval_duration(intervals: list[tuple[float, float]], horizon: float = SHIFT_MIN) -> float:
    clipped = sorted(
        (max(0.0, start), min(end, horizon))
        for start, end in intervals
        if clipped_duration(start, end, horizon) > 0.0
    )
    if not clipped:
        return 0.0
    total = 0.0
    current_start, current_end = clipped[0]
    for start, end in clipped[1:]:
        if start <= current_end:
            current_end = max(current_end, end)
        else:
            total += current_end - current_start
            current_start, current_end = start, end
    return total + current_end - current_start


def summarize_trace_accounting(
    trace_segments: list[dict[str, Any]],
    truck_ids: list[str],
    horizon: float = SHIFT_MIN,
) -> dict[str, Any]:
    """Build auditable fleet-time KPIs from clipped trace intervals."""
    state_minutes: dict[str, float] = {}
    intervals_by_truck: dict[str, list[tuple[float, float]]] = {truck_id: [] for truck_id in truck_ids}
    raw_by_truck: dict[str, float] = {truck_id: 0.0 for truck_id in truck_ids}
    for segment in trace_segments:
        duration = clipped_duration(segment["start"], segment["end"], horizon)
        if duration <= 0.0:
            continue
        state = str(segment["state"])
        truck_id = str(segment["truck_id"])
        state_minutes[state] = state_minutes.get(state, 0.0) + duration
        intervals_by_truck.setdefault(truck_id, []).append((float(segment["start"]), float(segment["end"])))
        raw_by_truck[truck_id] = raw_by_truck.get(truck_id, 0.0) + duration

    covered_by_truck = {
        truck_id: merged_interval_duration(intervals_by_truck.get(truck_id, []), horizon)
        for truck_id in truck_ids
    }
    overlap_by_truck = {
        truck_id: max(0.0, raw_by_truck.get(truck_id, 0.0) - covered_by_truck[truck_id])
        for truck_id in truck_ids
    }
    fleet_capacity = len(truck_ids) * horizon
    covered = sum(covered_by_truck.values())
    return {
        "state_minutes": state_minutes,
        "fleet_capacity_min": fleet_capacity,
        "covered_min": covered,
        "idle_unaccounted_min": max(0.0, fleet_capacity - covered),
        "overlap_min": sum(overlap_by_truck.values()),
        "overlap_by_truck": overlap_by_truck,
    }


def build_simplified_real_map(max_lanes: int = 180) -> dict[str, Any]:
    road_data = load_json(TASK_ROOT / "outputs" / "real_road_segments.json")
    viewer_data = load_json(TASK_ROOT / "web" / "viewer_data.json")
    lanes: dict[str, list[dict[str, Any]]] = {}
    lane_meta: dict[str, dict[str, Any]] = {}
    for segment in road_data["segments"]:
        lane_uid = str(segment["lane_uid"])
        lanes.setdefault(lane_uid, []).append(segment)
        meta = lane_meta.setdefault(lane_uid, {
            "lane_uid": lane_uid,
            "lane_name": segment.get("lane_name") or "",
            "distance_m": 0.0,
            "temp_road": bool(segment.get("temp_road")),
        })
        meta["distance_m"] += float(segment.get("distance_m") or 0.0)
        meta["temp_road"] = bool(meta["temp_road"] or segment.get("temp_road"))

    selected = sorted(
        lane_meta.values(),
        key=lambda item: (item["temp_road"], -item["distance_m"]),
    )[:max_lanes]
    selected_ids = {item["lane_uid"] for item in selected}
    polylines = []
    for lane_uid in selected_ids:
        lane_segments = sorted(lanes[lane_uid], key=lambda item: item["segment_id"])
        points = []
        for idx, segment in enumerate(lane_segments):
            if idx == 0:
                points.append([round(segment["x1"], 7), round(segment["y1"], 7)])
            points.append([round(segment["x2"], 7), round(segment["y2"], 7)])
        meta = lane_meta[lane_uid]
        polylines.append({
            "lane_uid": lane_uid,
            "lane_name": meta["lane_name"],
            "distance_m": round(meta["distance_m"], 1),
            "temp_road": meta["temp_road"],
            "points": points,
        })
    polylines.sort(key=lambda item: item["distance_m"], reverse=True)
    return {
        "bounds": viewer_data["bounds"],
        "polylines": polylines,
        "source_segment_count": len(road_data["segments"]),
        "source_lane_count": len(lanes),
        "display_lane_count": len(polylines),
        "note": "Simplified from real road segments by grouping 30m segments into lane polylines and keeping the longest lanes.",
    }


class SmallScaleSimulator:
    def __init__(
        self,
        policy: str,
        task_summary: dict[str, Any],
        route_network: RealRouteNetwork,
        seed: int = RNG_SEED,
        scenario: dict[str, Any] | None = None,
        truck_count: int = TRUCK_COUNT,
        shift_min: float = SHIFT_MIN,
    ):
        self.policy = policy
        self.truck_count = int(truck_count)
        self.shift_min = float(shift_min)
        if self.truck_count <= 0:
            raise ValueError("truck_count must be positive")
        self.initial_soc_rng = random.Random(seed ^ 0x51A7)
        self.loading_rng = random.Random(seed ^ 0x10AD)
        self.policy_rng = random.Random(seed ^ 0xD15A)
        self.seed = seed
        self.run_id = f"run-{uuid.uuid4().hex[:12]}"
        self.scenario = {
            "name": "nominal",
            "scenario_version": "legacy-v1",
            "travel_time_factor": 1.0,
            "energy_factor": 1.0,
            "true_soh_pct": 100.0,
            "estimated_soh_pct": 100.0,
            "loading_time_factor": 1.0,
            "loading_time_variation_pct": 0.0,
            "dump_time_factor": 1.0,
            "swap_service_factor": 1.0,
            "initial_soc_offset": 0.0,
            "initial_soc_jitter": 0.0,
            "hard_constraints": False,
            "require_shift_end_return": False,
            "swap_arrival_safety_soc_pct": 19.0,
            "endgame_direct_return_horizon_min": 90.0,
            "battery_packs_per_station": 5,
            "road_congestion_enabled": False,
            "road_congestion_max_delay_pct": 0.0,
            "road_congestion_scale": 3.0,
            **(scenario or {}),
        }
        if int(self.scenario["battery_packs_per_station"]) <= 0:
            raise ValueError("battery_packs_per_station must be positive")
        if float(self.scenario["road_congestion_max_delay_pct"]) < 0.0:
            raise ValueError("road_congestion_max_delay_pct must be nonnegative")
        if float(self.scenario["road_congestion_scale"]) <= 0.0:
            raise ValueError("road_congestion_scale must be positive")
        for key in ("true_soh_pct", "estimated_soh_pct"):
            value = float(self.scenario[key])
            if not 0.0 < value <= 100.0:
                raise ValueError(f"{key} must be in (0, 100]")
        self.risk_events = self._normalize_risk_events(
            self.scenario.get("risk_events", [])
        )
        self.scenario["risk_events"] = [dict(item) for item in self.risk_events]
        self.applied_truck_risk_events: set[str] = set()
        self.realized_risk_event_ids: set[str] = set()
        self.risk_event_impacts: list[dict[str, Any]] = []
        self.facility_outage_delay_min = 0.0
        self.task_summary = task_summary
        self.route_network = route_network
        self.resource_nodes = self.route_network.bind_resources(RESOURCE_LAYOUT)
        self.params = STRATEGY_PARAMS.get(policy, {})
        self.trucks = self.make_trucks()
        self.shovels = self.make_shovels()
        self.stations = self.make_stations()
        # Dump points allow parallel unloading in the current field assumption.
        # Keep aggregate counters for reporting, but do not constrain arrivals
        # with finite dump servers.
        self.dump_servers = {
            "coal": [DumpServer("coal")],
            "spoil": [DumpServer("spoil")],
        }
        self.events: list[tuple[float, int, str]] = []
        self.event_seq = 0
        self.event_pool = EventPool()
        self.reservations: list[dict[str, Any]] = []
        self.road_travel_reservations: list[dict[str, Any]] = []
        self.road_reservations_by_sequence: dict[int, dict[str, Any]] = {}
        self.road_reservation_time_buckets: dict[int, list[int]] = {}
        self.road_reservation_bucket_min = 5.0
        self.road_congestion_preview_cache: dict[tuple[Any, ...], Route] = {}
        self.road_route_segment_sets: dict[tuple[str, ...], frozenset[str]] = {}
        self.road_route_overlap_fraction_cache: dict[
            tuple[tuple[str, ...], tuple[str, ...]], float
        ] = {}
        self.road_reservation_seq = 0
        self.route_source_distance_m: dict[str, float] = {}
        self.hard_constraint_events: list[dict[str, Any]] = []
        self.return_events: list[dict[str, Any]] = []
        self.decision_elapsed_ms: list[float] = []
        self.kpi = {
            "policy": policy,
            "truck_count": self.truck_count,
            "shift_minutes": self.shift_min,
            "coal_tons": 0.0,
            "spoil_tons": 0.0,
            "total_tons": 0.0,
            "completed_trips": 0,
            "completed_coal_trips": 0,
            "completed_spoil_trips": 0,
            "truck_queue_min": 0.0,
            "load_queue_min": 0.0,
            "dump_queue_min": 0.0,
            "swap_queue_min": 0.0,
            "low_soc_events": 0,
            "preventive_swap_count": 0,
            "forced_swap_count": 0,
            "swap_count": 0,
            "dispatch_count": 0,
            "dispatch_hold_min": 0.0,
            "hard_constraint_violations": 0,
            "candidate_action_count": 0,
            "feasible_action_count": 0,
            "false_feasible_candidates": 0,
            "false_infeasible_candidates": 0,
            "road_travel_count": 0,
            "road_delayed_travel_count": 0,
            "road_congestion_delay_min": 0.0,
            "road_peak_overlap_equivalent": 0.0,
        }
        self.trace_segments: list[dict[str, Any]] = []
        self.production_events: list[dict[str, Any]] = []
        self.swap_events: list[dict[str, Any]] = []
        self.low_soc_events: list[dict[str, Any]] = []
        self.soc_observations: list[float] = [truck.soc for truck in self.trucks.values()]

    def make_trucks(self) -> dict[str, Truck]:
        trucks = {}
        dn145_count = round(self.truck_count * 0.6)
        for idx in range(self.truck_count):
            truck_type = "dn145" if idx < dn145_count else "dn105"
            trucks[f"T{idx+1:02d}"] = Truck(
                truck_id=f"T{idx+1:02d}",
                truck_type=truck_type,
                home_station=idx % 5,
                soc=clamp(
                    94.0
                    + (idx % 4) * 1.5
                    + float(self.scenario["initial_soc_offset"])
                    + self.initial_soc_rng.uniform(
                        -float(self.scenario["initial_soc_jitter"]),
                        float(self.scenario["initial_soc_jitter"]),
                    ),
                    0.0,
                    100.0,
                ),
            )
        return trucks

    def make_shovels(self) -> list[Shovel]:
        # Four coal shovels and six spoil shovels. Factors represent spatial
        # differences observed in real mine operation.
        factors = [0.82, 0.88, 0.95, 1.00, 1.05, 1.10, 1.16, 1.22, 1.30, 1.38]
        shovels = []
        for idx, factor in enumerate(factors):
            material = "coal" if idx < 4 else "spoil"
            loading = 4.2 + (idx % 4) * 0.35 + (0.25 if material == "spoil" else 0.0)
            shovels.append(
                Shovel(
                    shovel_id=f"EX{idx+1:02d}",
                    material=material,
                    loading_min=loading * float(self.scenario["loading_time_factor"]),
                    empty_factor=factor,
                    loaded_factor=0.92 + factor * 0.12,
                )
            )
        return shovels

    def make_stations(self) -> list[Station]:
        pack_count = int(self.scenario["battery_packs_per_station"])
        return [
            Station(
                station_id=f"BS{idx+1}",
                travel_factor=0.85 + idx * 0.09,
                full_battery_ready=[0.0] * pack_count,
            )
            for idx in range(5)
        ]

    def _normalize_risk_events(self, raw_events: Any) -> list[dict[str, Any]]:
        """Validate and normalize exogenous events shared by paired policies."""
        allowed = {"truck_breakdown", "shovel_outage", "station_outage"}
        events: list[dict[str, Any]] = []
        seen: set[str] = set()
        for idx, raw in enumerate(raw_events or []):
            item = dict(raw)
            event_type = str(item.get("type", ""))
            if event_type not in allowed:
                raise ValueError(f"unsupported risk event type: {event_type}")
            event_id = str(item.get("event_id") or f"risk-{idx + 1:03d}")
            if event_id in seen:
                raise ValueError(f"duplicate risk event id: {event_id}")
            seen.add(event_id)
            start_min = float(item.get("start_min", 0.0))
            duration_min = float(item.get("duration_min", 0.0))
            resource_id = str(item.get("resource_id", ""))
            if start_min < 0.0 or duration_min <= 0.0 or not resource_id:
                raise ValueError(f"invalid risk event: {item}")
            events.append(
                {
                    "event_id": event_id,
                    "type": event_type,
                    "resource_id": resource_id,
                    "start_min": round(start_min, 6),
                    "duration_min": round(duration_min, 6),
                    "end_min": round(start_min + duration_min, 6),
                }
            )
        return sorted(events, key=lambda item: (item["start_min"], item["event_id"]))

    def _record_risk_impact(
        self,
        event: dict[str, Any],
        delay_min: float,
        *,
        entity_id: str,
        realized_at: float,
    ) -> None:
        self.realized_risk_event_ids.add(str(event["event_id"]))
        self.risk_event_impacts.append(
            {
                "event_id": event["event_id"],
                "type": event["type"],
                "resource_id": event["resource_id"],
                "entity_id": entity_id,
                "realized_at": round(realized_at, 6),
                "delay_min": round(max(0.0, delay_min), 6),
            }
        )

    def resource_service_start(
        self,
        resource_id: str,
        ready_at: float,
        service_duration: float,
        *,
        record: bool = False,
        entity_id: str = "",
    ) -> float:
        """Shift a service interval past any overlapping facility outage."""
        candidate = float(ready_at)
        duration = max(0.0, float(service_duration))
        matching = [
            event
            for event in self.risk_events
            if event["resource_id"] == resource_id
            and event["type"] in {"shovel_outage", "station_outage"}
        ]
        for event in matching:
            event_start = float(event["start_min"])
            event_end = float(event["end_min"])
            if candidate < event_end and candidate + duration > event_start:
                before = candidate
                candidate = event_end
                if record and candidate > before:
                    delay = candidate - before
                    self.facility_outage_delay_min += delay
                    self._record_risk_impact(
                        event,
                        delay,
                        entity_id=entity_id,
                        realized_at=before,
                    )
        return candidate

    def apply_pending_truck_risk_event(self, truck: Truck, now: float) -> float:
        """Apply a trigger-based truck failure at its next dispatch epoch."""
        for event in self.risk_events:
            if event["type"] != "truck_breakdown":
                continue
            if event["resource_id"] != truck.truck_id:
                continue
            event_id = str(event["event_id"])
            if event_id in self.applied_truck_risk_events:
                continue
            if now + 1e-9 < float(event["start_min"]):
                continue
            self.applied_truck_risk_events.add(event_id)
            finish = now + float(event["duration_min"])
            self.add_trace(
                truck,
                now,
                finish,
                truck.loc_id,
                truck.loc_id,
                "risk_delay",
                None,
                truck.loc_id,
            )
            truck.active_until = finish
            truck.state = "risk_delay"
            self._record_risk_impact(
                event,
                float(event["duration_min"]),
                entity_id=truck.truck_id,
                realized_at=now,
            )
            self.event_pool.add(
                time_min=now,
                event_type="truck_breakdown",
                entity_type="truck",
                entity_id=truck.truck_id,
                from_state=TruckState.WAITING_DISPATCH.value,
                to_state="risk_delay",
                data={
                    "event_id": event_id,
                    "duration_min": float(event["duration_min"]),
                },
            )
            if finish <= self.shift_min:
                self.push(finish, truck.truck_id)
            return finish
        return now

    @property
    def empty_time_base(self) -> float:
        return max(12.0, float(self.task_summary["101"]["duration_min_p50"]) - 4.2)

    @property
    def loaded_time_base(self) -> float:
        return max(10.0, float(self.task_summary["102"]["duration_min_p50"]) - 2.5)

    @property
    def empty_soc_base(self) -> float:
        return float(self.task_summary["101"]["soc_drop_pct_mean"])

    @property
    def loaded_soc_base(self) -> float:
        return float(self.task_summary["102"]["soc_drop_pct_mean"])

    @property
    def swap_access_time_base(self) -> float:
        return 14.0

    @property
    def swap_access_soc_base(self) -> float:
        return 1.2

    def push(self, t: float, truck_id: str) -> None:
        self.event_seq += 1
        heapq.heappush(self.events, (t, self.event_seq, truck_id))

    def coord(self, resource_id: str) -> dict[str, float]:
        resource = RESOURCE_BY_ID[resource_id]
        return {"x": float(resource["x"]), "y": float(resource["y"])}

    def route(self, from_id: str, to_id: str, truck_type: str, payload_state: str) -> Route:
        route = self.route_network.shortest_route(from_id, to_id, truck_type, payload_state)
        base_time = route.travel_time_min * float(self.scenario["travel_time_factor"])
        return Route(
            from_id=route.from_id,
            to_id=route.to_id,
            truck_type=route.truck_type,
            payload_state=route.payload_state,
            travel_time_min=base_time,
            soc_delta_pct=route.soc_delta_pct * self.planning_energy_factor,
            distance_m=route.distance_m,
            points=route.points,
            segment_ids=route.segment_ids,
            source_distance_m=dict(route.source_distance_m),
            base_travel_time_min=base_time,
        )

    def route_candidates(
        self,
        from_id: str,
        to_id: str,
        truck_type: str,
        payload_state: str,
        k: int = 3,
    ) -> tuple[Route, ...]:
        return tuple(
            Route(
                from_id=route.from_id,
                to_id=route.to_id,
                truck_type=route.truck_type,
                payload_state=route.payload_state,
                travel_time_min=(
                    route.travel_time_min
                    * float(self.scenario["travel_time_factor"])
                ),
                soc_delta_pct=(
                    route.soc_delta_pct
                    * self.planning_energy_factor
                ),
                distance_m=route.distance_m,
                points=route.points,
                segment_ids=route.segment_ids,
                source_distance_m=dict(route.source_distance_m),
                base_travel_time_min=(
                    route.travel_time_min
                    * float(self.scenario["travel_time_factor"])
                ),
            )
            for route in self.route_network.diverse_routes(
                from_id,
                to_id,
                truck_type,
                payload_state,
                k=k,
            )
        )

    @property
    def planning_energy_factor(self) -> float:
        """Energy multiplier visible to the dispatcher."""

        return (
            float(self.scenario["energy_factor"])
            * 100.0
            / float(self.scenario["estimated_soh_pct"])
        )

    @property
    def realized_energy_factor(self) -> float:
        """Energy multiplier used only by execution and independent audit."""

        return (
            float(self.scenario["energy_factor"])
            * 100.0
            / float(self.scenario["true_soh_pct"])
        )

    @property
    def realized_to_planned_soc_ratio(self) -> float:
        return self.realized_energy_factor / self.planning_energy_factor

    def realized_soc_delta(self, planned_soc_delta_pct: float) -> float:
        return float(planned_soc_delta_pct) * self.realized_to_planned_soc_ratio

    def apply_road_congestion(
        self,
        route: Route,
        start: float,
        *,
        commit: bool = False,
        truck_id: str | None = None,
    ) -> Route:
        """Apply bounded delay from active trips that share route segments.

        Equivalent occupancy sums the fraction of the candidate route shared
        with each active committed trip. Energy use is unchanged because this
        first experiment isolates the travel-time effect.
        """

        cache_key = (
            self.road_reservation_seq,
            route.from_id,
            route.to_id,
            route.truck_type,
            route.payload_state,
            tuple(route.segment_ids),
            round(float(start), 9),
        )
        if not commit and cache_key in self.road_congestion_preview_cache:
            return self.road_congestion_preview_cache[cache_key]

        base_time = float(
            route.base_travel_time_min
            if route.base_travel_time_min is not None
            else route.travel_time_min
        )
        enabled = bool(self.scenario.get("road_congestion_enabled", False))
        max_delay = float(self.scenario.get("road_congestion_max_delay_pct", 0.0))
        route_segments = frozenset(route.segment_ids)
        route_signature = (
            route.from_id,
            route.to_id,
            route.truck_type,
            route.payload_state,
            tuple(route.segment_ids),
        )
        self.road_route_segment_sets.setdefault(route_signature, route_segments)
        overlap = 0.0
        if enabled and max_delay > 0.0 and route_segments:
            bucket = math.floor(start / self.road_reservation_bucket_min)
            candidate_sequences = self.road_reservation_time_buckets.get(bucket, ())
            for sequence in candidate_sequences:
                item = self.road_reservations_by_sequence[sequence]
                if float(item["start"]) <= start < float(item["end"]):
                    item_signature = (
                        str(item["from"]),
                        str(item["to"]),
                        str(item["truck_type"]),
                        str(item["payload_state"]),
                        tuple(item["segment_ids"]),
                    )
                    pair = (route_signature, item_signature)
                    shared_fraction = self.road_route_overlap_fraction_cache.get(pair)
                    if shared_fraction is None:
                        shared_fraction = len(
                            route_segments.intersection(
                                self.road_route_segment_sets[item_signature]
                            )
                        ) / len(route_segments)
                        self.road_route_overlap_fraction_cache[pair] = shared_fraction
                    overlap += shared_fraction
        scale = float(self.scenario.get("road_congestion_scale", 3.0))
        delay_fraction = (
            max_delay * (1.0 - math.exp(-overlap / scale))
            if enabled and overlap > 0.0
            else 0.0
        )
        delay = base_time * delay_fraction
        adjusted = replace(
            route,
            travel_time_min=base_time + delay,
            base_travel_time_min=base_time,
            road_delay_min=delay,
            road_overlap_equivalent=overlap,
            road_congestion_factor=1.0 + delay_fraction,
        )
        if commit:
            self.road_reservation_seq += 1
            item = {
                "sequence": self.road_reservation_seq,
                "truck_id": truck_id,
                "start": float(start),
                "end": float(start + adjusted.travel_time_min),
                "from": route.from_id,
                "to": route.to_id,
                "truck_type": route.truck_type,
                "payload_state": route.payload_state,
                "segment_ids": sorted(route_segments),
                "base_travel_time_min": base_time,
                "road_delay_min": delay,
                "overlap_equivalent": overlap,
                "congestion_factor": 1.0 + delay_fraction,
            }
            self.road_travel_reservations.append(item)
            self.road_reservations_by_sequence[self.road_reservation_seq] = item
            first_bucket = math.floor(float(item["start"]) / self.road_reservation_bucket_min)
            last_bucket = math.floor(
                max(float(item["start"]), float(item["end"]) - 1e-12)
                / self.road_reservation_bucket_min
            )
            for bucket in range(first_bucket, last_bucket + 1):
                self.road_reservation_time_buckets.setdefault(bucket, []).append(
                    self.road_reservation_seq
                )
            self.road_congestion_preview_cache.clear()
            self.kpi["road_travel_count"] += 1
            if delay > 1e-12:
                self.kpi["road_delayed_travel_count"] += 1
            self.kpi["road_congestion_delay_min"] += delay
            self.kpi["road_peak_overlap_equivalent"] = max(
                float(self.kpi["road_peak_overlap_equivalent"]), overlap
            )
        else:
            self.road_congestion_preview_cache[cache_key] = adjusted
        return adjusted

    def road_congestion_upper_bound(self, route: Route) -> Route:
        """Return the configured worst-case time for hard return guards."""

        base_time = float(
            route.base_travel_time_min
            if route.base_travel_time_min is not None
            else route.travel_time_min
        )
        enabled = bool(self.scenario.get("road_congestion_enabled", False))
        max_delay = (
            float(self.scenario.get("road_congestion_max_delay_pct", 0.0))
            if enabled else 0.0
        )
        return replace(
            route,
            travel_time_min=base_time * (1.0 + max_delay),
            base_travel_time_min=base_time,
            road_delay_min=base_time * max_delay,
            road_congestion_factor=1.0 + max_delay,
        )

    def add_trace(
        self,
        truck: Truck,
        start: float,
        end: float,
        start_id: str,
        end_id: str,
        state: str,
        material: str | None = None,
        target_id: str | None = None,
        route: Route | None = None,
    ) -> None:
        if end <= start:
            return
        if route and route.points:
            points = [[round(x, 7), round(y, 7)] for x, y in route.points]
            start_xy = {"x": points[0][0], "y": points[0][1]}
            end_xy = {"x": points[-1][0], "y": points[-1][1]}
            distance_m = route.distance_m
        else:
            points = None
            start_xy = self.coord(start_id)
            end_xy = self.coord(end_id)
            distance_m = haversine_m((start_xy["x"], start_xy["y"]), (end_xy["x"], end_xy["y"]))
        self.trace_segments.append({
            "truck_id": truck.truck_id,
            "truck_type": truck.truck_type,
            "start": round(start, 3),
            "end": round(end, 3),
            "from": start_id,
            "to": end_id,
            "start_x": round(start_xy["x"], 4),
            "start_y": round(start_xy["y"], 4),
            "end_x": round(end_xy["x"], 4),
            "end_y": round(end_xy["y"], 4),
            "state": state,
            "material": material,
            "target_id": target_id or end_id,
            "distance_m": round(distance_m, 3),
            "points": points,
            "segment_ids": list(route.segment_ids) if route is not None else [],
            "base_travel_time_min": (
                round(float(route.base_travel_time_min), 6)
                if route is not None and route.base_travel_time_min is not None
                else None
            ),
            "road_delay_min": (
                round(float(route.road_delay_min), 6) if route is not None else 0.0
            ),
            "road_overlap_equivalent": (
                round(float(route.road_overlap_equivalent), 6)
                if route is not None else 0.0
            ),
            "road_congestion_factor": (
                round(float(route.road_congestion_factor), 6)
                if route is not None else 1.0
            ),
            "planned_soc_delta_pct": (
                round(float(route.soc_delta_pct), 6) if route is not None else 0.0
            ),
            "realized_soc_delta_pct": (
                round(self.realized_soc_delta(route.soc_delta_pct), 6)
                if route is not None else 0.0
            ),
        })
        trace = self.trace_segments[-1]
        self.event_pool.record_interval(
            entity_id=truck.truck_id,
            start_min=start,
            end_min=end,
            state=state,
            resource_id=target_id or end_id,
            data={
                "from": start_id,
                "to": end_id,
                "material": material,
                "distance_m": round(distance_m, 3),
            },
        )
        if route is not None:
            for source, source_distance in route.source_distance_m.items():
                self.route_source_distance_m[source] = (
                    self.route_source_distance_m.get(source, 0.0) + float(source_distance)
                )

    def add_reservation(
        self,
        resource_id: str,
        truck_id: str,
        start: float,
        end: float,
        kind: str,
    ) -> None:
        if end <= start:
            return
        self.reservations.append(
            {
                "resource_id": resource_id,
                "truck_id": truck_id,
                "start": float(start),
                "end": float(end),
                "kind": kind,
            }
        )

    def build_dispatch_snapshot(self, now: float) -> DispatchSnapshot:
        trucks = tuple(
            TruckView(
                truck_id=truck.truck_id,
                truck_type=truck.truck_type,
                state=truck.state,
                location_id=truck.loc_id,
                soc_pct=round(truck.soc, 6),
                available_at_min=round(truck.active_until, 6),
            )
            for truck in sorted(self.trucks.values(), key=lambda item: item.truck_id)
        )
        facilities = tuple(
            [
                *(
                    FacilityView(
                        facility_id=shovel.shovel_id,
                        facility_type="shovel",
                        available_at_min=shovel.available_at,
                        service_count=shovel.jobs,
                    )
                    for shovel in self.shovels
                ),
                *(
                    FacilityView(
                        facility_id=station.station_id,
                        facility_type="swap_station",
                        available_at_min=max(
                            station.service_available_at,
                            min(station.full_battery_ready),
                        ),
                        service_count=station.service_count,
                    )
                    for station in self.stations
                ),
            ]
        )
        reservations = tuple(
            ReservationView(
                resource_id=item["resource_id"],
                truck_id=item["truck_id"],
                start_min=item["start"],
                end_min=item["end"],
                kind=item["kind"],
            )
            for item in self.reservations
            if item["end"] >= now
        )
        return DispatchSnapshot(
            snapshot_id=f"{self.run_id}:{self.event_seq}:{now:.6f}",
            now_min=now,
            shift_end_min=self.shift_min,
            trucks=trucks,
            facilities=facilities,
            reservations=reservations,
            kpi_items=tuple(
                (key, float(value))
                for key, value in self.kpi.items()
                if isinstance(value, (int, float))
            ),
        )

    def build_action_mask(
        self,
        truck: Truck,
        now: float,
        safety_soc: float = 15.0,
    ) -> ActionMask:
        allowed: set[tuple[str, str | None]] = set()
        rejected: list[tuple[tuple[str, str | None], str]] = []
        for shovel in self.shovels:
            key = (ActionType.TRANSPORT.value, shovel.shovel_id)
            if (
                self.estimate_cycle(
                    truck.loc_id,
                    truck.truck_type,
                    truck.soc,
                    shovel,
                    now,
                    safety_soc=safety_soc,
                )
                is not None
            ):
                allowed.add(key)
            else:
                rejected.append((key, "soc_or_shift_return_infeasible"))
        swap_safety = float(self.scenario["swap_arrival_safety_soc_pct"])
        for station in self.stations:
            key = (ActionType.SWAP.value, station.station_id)
            feasible = self.swap_action_feasible(
                truck,
                station,
                now,
                swap_safety,
            )
            if feasible:
                allowed.add(key)
            else:
                rejected.append((key, "swap_arrival_soc_or_shift_infeasible"))
        return_key = (ActionType.RETURN.value, "PARK")
        if (
            self.direct_return_feasible(
                truck.loc_id,
                truck.truck_type,
                truck.soc,
                now,
                safety_soc,
            )
            is not None
        ):
            allowed.add(return_key)
        else:
            rejected.append((return_key, "direct_return_infeasible"))
        if not allowed:
            allowed.add((ActionType.HOLD.value, None))
        self.kpi["candidate_action_count"] += len(self.shovels) + len(self.stations) + 1
        self.kpi["feasible_action_count"] += len(allowed)
        return ActionMask(
            truck_id=truck.truck_id,
            allowed=frozenset(allowed),
            rejected_reasons=tuple(rejected),
        )

    def route_from_loc_to_loader(self, truck: Truck, shovel: Shovel) -> tuple[float, float]:
        route = self.route(truck.loc_id, shovel.shovel_id, truck.truck_type, "empty")
        return route.travel_time_min, route.soc_delta_pct

    def loaded_route_to_dump(self, truck: Truck, shovel: Shovel) -> tuple[float, float]:
        dump_id = "COAL_DUMP" if shovel.material == "coal" else "SPOIL_DUMP"
        route = self.route(shovel.shovel_id, dump_id, truck.truck_type, "loaded")
        return route.travel_time_min, route.soc_delta_pct

    def route_to_station(
        self,
        truck: Truck,
        station: Station,
        now: float | None = None,
    ) -> tuple[float, float]:
        route = self.route(truck.loc_id, station.station_id, truck.truck_type, "empty")
        if now is not None:
            route = self.apply_road_congestion(route, now)
        return route.travel_time_min, route.soc_delta_pct

    def predicted_station_wait(self, station: Station, arrival: float) -> float:
        ready = min(station.full_battery_ready)
        base_start = max(arrival, station.service_available_at, ready)
        start = self.resource_service_start(
            station.station_id,
            base_start,
            self.swap_service_time,
        )
        return max(0.0, start - arrival)

    def expected_cycle_soc(self, truck: Truck, shovel: Shovel) -> float:
        return self.route_from_loc_to_loader(truck, shovel)[1] + self.loaded_route_to_dump(truck, shovel)[1]

    @property
    def hard_constraints_enabled(self) -> bool:
        return bool(self.scenario.get("hard_constraints", False))

    @property
    def return_required(self) -> bool:
        return bool(self.scenario.get("require_shift_end_return", False))

    def direct_return_feasible(
        self,
        from_id: str,
        truck_type: str,
        soc: float,
        start: float,
        safety_soc: float,
        soc_delta_scale: float = 1.0,
    ) -> dict[str, Any] | None:
        route = self.road_congestion_upper_bound(
            self.route(from_id, "PARK", truck_type, "empty")
        )
        arrival_soc = soc - route.soc_delta_pct * soc_delta_scale
        finish = start + route.travel_time_min
        if arrival_soc + 1e-9 < safety_soc:
            return None
        if self.return_required and finish > self.shift_min + 1e-9:
            return None
        return {
            "kind": "return",
            "route": route,
            "finish": finish,
            "arrival_soc": arrival_soc,
        }

    def return_plan(
        self,
        from_id: str,
        truck_type: str,
        soc: float,
        start: float,
        safety_soc: float,
        soc_delta_scale: float = 1.0,
    ) -> dict[str, Any] | None:
        direct = self.direct_return_feasible(
            from_id,
            truck_type,
            soc,
            start,
            safety_soc,
            soc_delta_scale,
        )
        if direct is not None:
            return direct
        swap_safety = float(self.scenario["swap_arrival_safety_soc_pct"])
        candidates: list[dict[str, Any]] = []
        for station in self.stations:
            to_station = self.road_congestion_upper_bound(
                self.route(from_id, station.station_id, truck_type, "empty")
            )
            station_soc = soc - to_station.soc_delta_pct * soc_delta_scale
            if station_soc + 1e-9 < swap_safety:
                continue
            arrival = start + to_station.travel_time_min
            wait = self.predicted_station_wait(station, arrival)
            swap_finish = arrival + wait + self.swap_service_time
            to_park = self.road_congestion_upper_bound(
                self.route(station.station_id, "PARK", truck_type, "empty")
            )
            finish = swap_finish + to_park.travel_time_min
            if 100.0 - to_park.soc_delta_pct * soc_delta_scale + 1e-9 < safety_soc:
                continue
            if self.return_required and finish > self.shift_min + 1e-9:
                continue
            candidates.append(
                {
                    "kind": "swap_then_return",
                    "station": station,
                    "to_station": to_station,
                    "to_park": to_park,
                    "finish": finish,
                    "arrival_soc": station_soc,
                    "wait": wait,
                }
            )
        return min(candidates, key=lambda item: item["finish"]) if candidates else None

    def swap_action_feasible(
        self,
        truck: Truck,
        station: Station,
        now: float,
        safety_soc: float | None = None,
        soc_delta_scale: float = 1.0,
    ) -> bool:
        reserve = (
            float(self.scenario["swap_arrival_safety_soc_pct"])
            if safety_soc is None
            else float(safety_soc)
        )
        route = self.apply_road_congestion(
            self.route(
                truck.loc_id,
                station.station_id,
                truck.truck_type,
                "empty",
            ),
            now,
        )
        if truck.soc - route.soc_delta_pct * soc_delta_scale + 1e-9 < reserve:
            return False
        if not self.return_required:
            return True
        arrival = now + route.travel_time_min
        wait = self.predicted_station_wait(station, arrival)
        finish = arrival + wait + self.swap_service_time
        to_park = self.road_congestion_upper_bound(
            self.route(
                station.station_id,
                "PARK",
                truck.truck_type,
                "empty",
            )
        )
        return finish + to_park.travel_time_min <= self.shift_min + 1e-9

    def record_hard_constraint_violation(
        self,
        truck: Truck,
        now: float,
        reason: str,
    ) -> None:
        item = {
            "time": round(now, 6),
            "truck_id": truck.truck_id,
            "soc_pct": round(truck.soc, 6),
            "location_id": truck.loc_id,
            "reason": reason,
        }
        self.hard_constraint_events.append(item)
        self.kpi["hard_constraint_violations"] += 1
        previous_state = truck.state
        truck.state = TruckState.SAFE_STOP.value
        self.event_pool.add(
            time_min=now,
            event_type="hard_constraint_violation",
            entity_type="truck",
            entity_id=truck.truck_id,
            from_state=previous_state,
            to_state=TruckState.SAFE_STOP.value,
            soc_pct=truck.soc,
            data=item,
        )

    def choose_station_basic(self, truck: Truck) -> Station:
        return self.stations[truck.home_station]

    def choose_station_rolling(self, truck: Truck, now: float) -> Station:
        scored = []
        avg_services = statistics.mean([s.service_count for s in self.stations])
        for station in self.stations:
            travel, _soc = self.route_to_station(truck, station, now)
            wait = self.predicted_station_wait(station, now + travel)
            balance_penalty = max(0.0, station.service_count - avg_services) * 0.9
            scored.append((travel + wait * 1.4 + balance_penalty, station))
        return min(scored, key=lambda item: item[0])[1]

    def choose_station_auction(self, truck: Truck, now: float) -> Station:
        scored = []
        avg_services = statistics.mean([s.service_count for s in self.stations])
        wait_weight = float(self.params.get("station_wait_price", 1.9))
        balance_weight = float(self.params.get("station_balance_price", 1.8))
        for station in self.stations:
            travel, _soc = self.route_to_station(truck, station, now)
            wait = self.predicted_station_wait(station, now + travel)
            station_price = max(0.0, station.service_count - avg_services) * balance_weight
            wait_price = wait * wait_weight
            scored.append((travel + wait_price + station_price, station))
        return min(scored, key=lambda item: item[0])[1]

    def choose_station_policy(self, truck: Truck, now: float) -> Station:
        if self.policy == "basic":
            return self.choose_station_basic(truck)
        if self.policy == "auction":
            return self.choose_station_auction(truck, now)
        return self.choose_station_rolling(truck, now)

    def choose_shovel_basic(self, truck: Truck) -> Shovel:
        # Basic rule uses a fixed shovel territory assignment and ignores the
        # real-time queue. This is a stronger and more realistic baseline than
        # sending every truck to the globally nearest shovel.
        idx = (int(truck.truck_id[1:]) - 1) % len(self.shovels)
        return self.shovels[idx]

    def choose_shovel_rolling(self, truck: Truck, now: float) -> Shovel | None:
        candidates = []
        for shovel in self.shovels:
            estimate = self.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, shovel, now)
            if estimate is None:
                continue
            balance_penalty = max(0.0, shovel.jobs - statistics.mean([s.jobs for s in self.shovels])) * 0.12
            score = estimate["cycle_time"] + estimate["load_wait"] * 1.4 + estimate["dump_wait"] * 0.9 + balance_penalty
            candidates.append((score, shovel))
        if not candidates:
            return None
        return min(candidates, key=lambda item: item[0])[1]

    def estimate_cycle(
        self,
        from_id: str,
        truck_type: str,
        soc: float,
        shovel: Shovel,
        now: float,
        safety_soc: float = 15.0,
        soc_delta_scale: float = 1.0,
    ) -> dict[str, float] | None:
        dump_id = "COAL_DUMP" if shovel.material == "coal" else "SPOIL_DUMP"
        empty_route = self.apply_road_congestion(
            self.route(from_id, shovel.shovel_id, truck_type, "empty"),
            now,
        )
        arrival_load = now + empty_route.travel_time_min
        loading_estimate = shovel.loading_min
        if self.hard_constraints_enabled and self.return_required:
            loading_estimate *= 1.0 + max(
                0.0,
                float(self.scenario.get("loading_time_variation_pct", 0.0)),
            )
        start_load = self.resource_service_start(
            shovel.shovel_id,
            max(arrival_load, shovel.available_at),
            loading_estimate,
        )
        load_wait = max(0.0, start_load - arrival_load)
        finish_load = arrival_load + load_wait + loading_estimate
        loaded_route = self.apply_road_congestion(
            self.route(shovel.shovel_id, dump_id, truck_type, "loaded"),
            finish_load,
        )
        arrival_dump = finish_load + loaded_route.travel_time_min
        dump_wait = 0.0
        finish = arrival_dump + dump_wait + self.unload_time(shovel.material)
        soc_need = (
            empty_route.soc_delta_pct + loaded_route.soc_delta_pct
        ) * soc_delta_scale
        if soc - soc_need < safety_soc:
            return None
        return_plan = None
        if self.hard_constraints_enabled:
            if (
                self.return_required
                and self.shift_min - finish
                <= float(
                    self.scenario.get(
                        "endgame_direct_return_horizon_min",
                        90.0,
                    )
                )
            ):
                return_plan = self.direct_return_feasible(
                    dump_id,
                    truck_type,
                    soc - soc_need,
                    finish,
                    safety_soc,
                    soc_delta_scale,
                )
            else:
                return_plan = self.return_plan(
                    dump_id,
                    truck_type,
                    soc - soc_need,
                    finish,
                    safety_soc,
                    soc_delta_scale,
                )
            if return_plan is None:
                return None
        return {
            "cycle_time": finish - now,
            "finish": finish,
            "load_wait": load_wait,
            "dump_wait": dump_wait,
            "soc_need": soc_need,
            "remaining_soc": soc - soc_need,
            "dump_id": dump_id,
            "return_finish": return_plan["finish"] if return_plan is not None else finish,
        }

    def audit_transport_candidate_estimation(
        self,
        truck: Truck,
        shovel: Shovel,
        now: float,
        safety_soc: float,
        planned_feasible: bool,
    ) -> None:
        """Classify estimation errors without changing the dispatch decision.

        The dispatcher supplies only its planned feasibility result.  This
        observer independently recomputes feasibility with the realized SOH;
        its output is diagnostic and is never returned to the dispatcher.
        """

        if abs(self.realized_to_planned_soc_ratio - 1.0) <= 1e-12:
            return
        realized_feasible = self.estimate_cycle(
            truck.loc_id,
            truck.truck_type,
            truck.soc,
            shovel,
            now,
            safety_soc=safety_soc,
            soc_delta_scale=self.realized_to_planned_soc_ratio,
        ) is not None
        if planned_feasible and not realized_feasible:
            self.kpi["false_feasible_candidates"] += 1
        elif not planned_feasible and realized_feasible:
            self.kpi["false_infeasible_candidates"] += 1

    def choose_shovel_mpc(self, truck: Truck, now: float) -> Shovel | None:
        candidates = []
        avg_jobs = statistics.mean([s.jobs for s in self.shovels])
        safety_soc = float(self.params.get("safety_soc", 18.0))
        next_weight = float(self.params.get("next_weight", 0.28))
        load_wait_weight = float(self.params.get("load_wait_weight", 1.2))
        dump_wait_weight = float(self.params.get("dump_wait_weight", 1.15))
        balance_weight = float(self.params.get("balance_weight", 0.18))
        soc_reward_weight = float(self.params.get("soc_reward", 0.03))
        for shovel in self.shovels:
            first = self.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, shovel, now, safety_soc=safety_soc)
            if first is None:
                continue
            next_best = 45.0
            if first["finish"] < self.shift_min - 20:
                next_scores = []
                for next_shovel in self.shovels:
                    second = self.estimate_cycle(
                        str(first["dump_id"]),
                        truck.truck_type,
                        first["remaining_soc"],
                        next_shovel,
                        first["finish"],
                        safety_soc=safety_soc,
                    )
                    if second is not None:
                        next_scores.append(second["cycle_time"] + second["load_wait"] + second["dump_wait"])
                if next_scores:
                    next_best = min(next_scores)
                else:
                    station = self.choose_station_rolling(truck, first["finish"])
                    travel, _soc = self.route(str(first["dump_id"]), station.station_id, truck.truck_type, "empty").travel_time_min, 0.0
                    next_best = travel + self.predicted_station_wait(station, first["finish"] + travel) + self.swap_service_time
            balance = max(0.0, shovel.jobs - avg_jobs) * balance_weight
            soc_buffer_reward = min(first["remaining_soc"], 45.0) * soc_reward_weight
            score = first["cycle_time"] + first["load_wait"] * load_wait_weight + first["dump_wait"] * dump_wait_weight + next_best * next_weight + balance - soc_buffer_reward
            candidates.append((score, shovel))
        if not candidates:
            return None
        return min(candidates, key=lambda item: item[0])[1]

    def choose_shovel_auction(self, truck: Truck, now: float) -> Shovel | None:
        candidates = []
        avg_jobs = statistics.mean([s.jobs for s in self.shovels])
        avg_dump_jobs = {
            material: statistics.mean([d.jobs for d in dumps])
            for material, dumps in self.dump_servers.items()
        }
        safety_soc = float(self.params.get("safety_soc", 18.0))
        load_wait_price = float(self.params.get("load_wait_price", 1.8))
        dump_wait_price = float(self.params.get("dump_wait_price", 1.5))
        shovel_price_weight = float(self.params.get("shovel_price", 0.45))
        dump_price_weight = float(self.params.get("dump_price", 0.28))
        for shovel in self.shovels:
            estimate = self.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, shovel, now, safety_soc=safety_soc)
            if estimate is None:
                continue
            dump_server = min(self.dump_servers[shovel.material], key=lambda d: d.available_at)
            shovel_price = max(0.0, shovel.jobs - avg_jobs) * shovel_price_weight
            dump_price = max(0.0, dump_server.jobs - avg_dump_jobs[shovel.material]) * dump_price_weight
            queue_price = estimate["load_wait"] * load_wait_price + estimate["dump_wait"] * dump_wait_price
            score = estimate["cycle_time"] + queue_price + shovel_price + dump_price
            candidates.append((score, shovel))
        if not candidates:
            return None
        return min(candidates, key=lambda item: item[0])[1]

    def feasible_shovels(self, truck: Truck, now: float) -> list[tuple[Shovel, dict[str, float]]]:
        result: list[tuple[Shovel, dict[str, float]]] = []
        for shovel in self.shovels:
            estimate = self.estimate_cycle(
                truck.loc_id,
                truck.truck_type,
                truck.soc,
                shovel,
                now,
            )
            if estimate is not None:
                result.append((shovel, estimate))
        return result

    def choose_shovel_random(self, truck: Truck, now: float) -> Shovel | None:
        candidates = self.feasible_shovels(truck, now)
        return self.policy_rng.choice(candidates)[0] if candidates else None

    def choose_shovel_nearest(self, truck: Truck, now: float) -> Shovel | None:
        candidates = self.feasible_shovels(truck, now)
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda item: self.route(
                truck.loc_id,
                item[0].shovel_id,
                truck.truck_type,
                "empty",
            ).travel_time_min,
        )[0]

    def choose_shovel_shortest_queue(self, truck: Truck, now: float) -> Shovel | None:
        candidates = self.feasible_shovels(truck, now)
        if not candidates:
            return None
        return min(candidates, key=lambda item: (item[1]["load_wait"], item[1]["cycle_time"]))[0]

    def choose_shovel_sptf(self, truck: Truck, now: float) -> Shovel | None:
        candidates = self.feasible_shovels(truck, now)
        return min(candidates, key=lambda item: item[1]["cycle_time"])[0] if candidates else None

    def choose_shovel_policy(self, truck: Truck, now: float) -> Shovel | None:
        if self.policy in {"basic", "fixed"}:
            return self.choose_shovel_basic(truck)
        if self.policy == "random":
            return self.choose_shovel_random(truck, now)
        if self.policy == "nearest":
            return self.choose_shovel_nearest(truck, now)
        if self.policy in {"shortest_queue", "sq"}:
            return self.choose_shovel_shortest_queue(truck, now)
        if self.policy == "sptf":
            return self.choose_shovel_sptf(truck, now)
        if self.policy == "mpc":
            return self.choose_shovel_mpc(truck, now)
        if self.policy == "auction":
            return self.choose_shovel_auction(truck, now)
        return self.choose_shovel_rolling(truck, now)

    def unload_time(self, material: str) -> float:
        base = 3.0 if material == "coal" else 2.3
        return base * float(self.scenario["dump_time_factor"])

    @property
    def swap_service_time(self) -> float:
        return 9.0 * float(self.scenario["swap_service_factor"])

    def in_shift_factor(self, now: float, finish: float) -> float:
        duration = max(1e-9, finish - now)
        return clamp((min(finish, self.shift_min) - now) / duration, 0.0, 1.0)

    def basic_should_swap(self, truck: Truck, now: float) -> tuple[bool, str]:
        station = self.choose_station_basic(truck)
        queue_len_est = math.ceil(max(0.0, station.service_available_at - now) / 9.0)
        best_shovel = self.choose_shovel_basic(truck)
        next_soc = self.expected_cycle_soc(truck, best_shovel)
        if truck.soc < 30.0:
            return True, "forced"
        if truck.soc < 40.0:
            enough = truck.soc - next_soc >= 15.0
            if queue_len_est <= 2:
                return True, "preventive"
            return (not enough), "forced" if not enough else "run_one_more"
        return False, "transport"

    def rolling_should_swap(self, truck: Truck, now: float) -> tuple[bool, str]:
        best = self.choose_shovel_policy(truck, now)
        if truck.soc < 30.0:
            return True, "forced"
        if best is None:
            return True, "no_transport"
        next_soc = self.expected_cycle_soc(truck, best)
        station = self.choose_station_policy(truck, now)
        travel, _ = self.route_to_station(truck, station, now)
        station_wait = self.predicted_station_wait(station, now + travel)
        buffer = float(self.params.get("swap_buffer", 22.0))
        if truck.soc - next_soc < buffer:
            return True, "preventive"
        opportunistic_wait = float(self.params.get("opportunistic_wait", 4.0))
        if truck.soc < 45.0 and station_wait < opportunistic_wait:
            return True, "preventive"
        return False, "transport"

    def dispatch_truck(self, truck: Truck, now: float) -> None:
        if now >= self.shift_min:
            return
        if self.apply_pending_truck_risk_event(truck, now) > now:
            return
        truck.state = TruckState.WAITING_DISPATCH.value
        self.build_dispatch_snapshot(now)
        self.build_action_mask(truck, now)
        self.kpi["dispatch_count"] += 1
        if self.policy in {"basic", "fixed"}:
            should_swap, reason = self.basic_should_swap(truck, now)
            if should_swap:
                self.schedule_swap(truck, now, self.choose_station_basic(truck), reason)
            else:
                shovel = self.choose_shovel_basic(truck)
                if (
                    not self.hard_constraints_enabled
                    or self.estimate_cycle(
                        truck.loc_id,
                        truck.truck_type,
                        truck.soc,
                        shovel,
                        now,
                    )
                    is not None
                ):
                    self.schedule_production(truck, now, shovel)
                else:
                    self.schedule_safe_exit(truck, now)
        else:
            should_swap, reason = self.rolling_should_swap(truck, now)
            if should_swap:
                if self.hard_constraints_enabled and reason == "no_transport":
                    self.schedule_safe_exit(truck, now)
                    return
                station = self.choose_station_policy(truck, now)
                if (
                    not self.hard_constraints_enabled
                    or self.swap_action_feasible(truck, station, now)
                ):
                    self.schedule_swap(truck, now, station, reason)
                else:
                    self.schedule_safe_exit(truck, now)
            else:
                shovel = self.choose_shovel_policy(truck, now)
                if shovel is None:
                    self.schedule_safe_exit(truck, now)
                else:
                    self.schedule_production(truck, now, shovel)

    def schedule_safe_exit(self, truck: Truck, now: float) -> None:
        plan = self.return_plan(
            truck.loc_id,
            truck.truck_type,
            truck.soc,
            now,
            float(self.scenario.get("swap_arrival_safety_soc_pct", 19.0)),
        )
        if plan is None:
            self.record_hard_constraint_violation(truck, now, "no_safe_transport_swap_or_return")
            return
        if plan["kind"] == "return":
            self.schedule_return(truck, now)
            return
        self.schedule_swap(truck, now, plan["station"], "shift_return")

    def sample_loading_time(self, shovel: Shovel) -> float:
        variation = max(0.0, float(self.scenario.get("loading_time_variation_pct", 0.0)))
        if variation <= 0.0:
            return shovel.loading_min
        draw_key = f"{self.seed}:loading:{shovel.shovel_id}:{shovel.jobs}".encode(
            "utf-8"
        )
        draw_seed = int.from_bytes(hashlib.sha256(draw_key).digest()[:8], "big")
        rng = random.Random(draw_seed)
        return rng.triangular(
            shovel.loading_min * (1.0 - variation),
            shovel.loading_min * (1.0 + variation),
            shovel.loading_min,
        )

    def schedule_production(
        self,
        truck: Truck,
        now: float,
        shovel: Shovel,
        *,
        empty_route_override: Route | None = None,
        loaded_route_override: Route | None = None,
    ) -> None:
        origin_id = truck.loc_id
        shovel_id = shovel.shovel_id
        dump_id = "COAL_DUMP" if shovel.material == "coal" else "SPOIL_DUMP"
        empty_route = self.apply_road_congestion(
            empty_route_override
            or self.route(origin_id, shovel_id, truck.truck_type, "empty"),
            now,
            commit=True,
            truck_id=truck.truck_id,
        )
        empty_time, empty_soc = empty_route.travel_time_min, empty_route.soc_delta_pct
        arrival_load = now + empty_time
        loading_duration = self.sample_loading_time(shovel)
        start_load = self.resource_service_start(
            shovel_id,
            max(arrival_load, shovel.available_at),
            loading_duration,
            record=True,
            entity_id=truck.truck_id,
        )
        load_wait = start_load - arrival_load
        finish_load = start_load + loading_duration
        loaded_route = self.apply_road_congestion(
            loaded_route_override
            or self.route(shovel_id, dump_id, truck.truck_type, "loaded"),
            finish_load,
            commit=True,
            truck_id=truck.truck_id,
        )
        loaded_time, loaded_soc = loaded_route.travel_time_min, loaded_route.soc_delta_pct

        self.add_trace(truck, now, arrival_load, origin_id, shovel_id, "to_loader", shovel.material, shovel_id, empty_route)
        self.add_trace(truck, arrival_load, start_load, shovel_id, shovel_id, "queue_load", shovel.material, shovel_id)
        self.add_trace(truck, start_load, finish_load, shovel_id, shovel_id, "loading", shovel.material, shovel_id)

        shovel.available_at = finish_load
        shovel.busy_min += loading_duration
        shovel.jobs += 1
        self.add_reservation(shovel_id, truck.truck_id, start_load, finish_load, "loading")

        dump = self.dump_servers[shovel.material][0]
        arrival_dump = finish_load + loaded_time
        start_dump = arrival_dump
        dump_wait = start_dump - arrival_dump
        finish = start_dump + self.unload_time(shovel.material)

        self.add_trace(truck, finish_load, arrival_dump, shovel_id, dump_id, "loaded_haul", shovel.material, dump_id, loaded_route)
        self.add_trace(truck, arrival_dump, start_dump, dump_id, dump_id, "queue_dump", shovel.material, dump_id)
        self.add_trace(truck, start_dump, finish, dump_id, dump_id, "dumping", shovel.material, dump_id)

        dump.available_at = max(dump.available_at, finish)
        dump.busy_min += self.unload_time(shovel.material)
        dump.jobs += 1

        truck.soc -= self.realized_soc_delta(empty_soc + loaded_soc)
        self.soc_observations.append(truck.soc)
        truck.loc = "dump"
        truck.loc_id = dump_id
        truck.completed += 1
        productive = empty_time + loading_duration + loaded_time + self.unload_time(shovel.material)
        factor = self.in_shift_factor(now, finish)
        truck.productive_min += productive * factor
        truck.queue_min += (load_wait + dump_wait) * factor
        self.kpi["truck_queue_min"] += (load_wait + dump_wait) * factor
        self.kpi["load_queue_min"] += load_wait * factor
        self.kpi["dump_queue_min"] += dump_wait * factor
        truck.active_until = finish
        truck.state = TruckState.DUMPING.value

        if truck.soc < 15.0 and not truck.low_soc_flag:
            self.kpi["low_soc_events"] += 1
            truck.low_soc_flag = True
            self.low_soc_events.append({"time": round(finish, 3), "truck_id": truck.truck_id})
        if truck.soc >= 30:
            truck.low_soc_flag = False

        if finish <= self.shift_min:
            payload = TRUCK_TYPES[truck.truck_type]["payload_t"]
            self.kpi["total_tons"] += payload
            self.kpi[f"{shovel.material}_tons"] += payload
            self.kpi["completed_trips"] += 1
            self.kpi[f"completed_{shovel.material}_trips"] += 1
            self.production_events.append({
                "time": round(finish, 3),
                "truck_id": truck.truck_id,
                "truck_type": truck.truck_type,
                "material": shovel.material,
                "payload_t": payload,
                "shovel_id": shovel_id,
                "dump_id": dump_id,
            })
            self.push(finish, truck.truck_id)

    def schedule_swap(self, truck: Truck, now: float, station: Station, reason: str) -> None:
        origin_id = truck.loc_id
        station_id = station.station_id
        swap_route = self.apply_road_congestion(
            self.route(origin_id, station_id, truck.truck_type, "empty"),
            now,
            commit=True,
            truck_id=truck.truck_id,
        )
        travel, soc = swap_route.travel_time_min, swap_route.soc_delta_pct
        arrival = now + travel
        ready_time = min(station.full_battery_ready)
        battery_idx = station.full_battery_ready.index(ready_time)
        start = self.resource_service_start(
            station_id,
            max(arrival, station.service_available_at, ready_time),
            self.swap_service_time,
            record=True,
            entity_id=truck.truck_id,
        )
        wait = start - arrival
        finish = start + self.swap_service_time

        self.add_trace(truck, now, arrival, origin_id, station_id, "to_swap", None, station_id, swap_route)
        self.add_trace(truck, arrival, start, station_id, station_id, "queue_swap", None, station_id)
        self.add_trace(truck, start, finish, station_id, station_id, "swapping", None, station_id)

        station.service_available_at = finish
        station.full_battery_ready[battery_idx] = start + 60.0
        station.busy_min += self.swap_service_time
        station.service_count += 1
        station.wait_times.append(wait)
        self.add_reservation(station_id, truck.truck_id, start, finish, "battery_swap")

        truck.soc = max(0.0, truck.soc - self.realized_soc_delta(soc))
        self.soc_observations.append(truck.soc)
        if truck.soc < 15.0 and not truck.low_soc_flag:
            self.kpi["low_soc_events"] += 1
            truck.low_soc_flag = True
            self.low_soc_events.append({"time": round(arrival, 3), "truck_id": truck.truck_id})
        truck.soc = 100.0
        truck.loc = "station"
        factor = self.in_shift_factor(now, finish)
        truck.productive_min += (travel + self.swap_service_time) * factor
        truck.queue_min += wait * factor
        truck.swap_queue_min += wait * factor
        self.kpi["truck_queue_min"] += wait * factor
        self.kpi["swap_queue_min"] += wait * factor
        self.kpi["swap_count"] += 1
        if reason == "forced":
            self.kpi["forced_swap_count"] += 1
        elif reason == "preventive":
            self.kpi["preventive_swap_count"] += 1
        self.swap_events.append({
            "time": round(finish, 3),
            "truck_id": truck.truck_id,
            "station_id": station_id,
            "reason": reason,
            "wait_min": round(wait, 3),
        })
        truck.active_until = finish
        truck.loc = "station"
        truck.loc_id = station_id
        truck.state = TruckState.SWAPPING.value
        if finish <= self.shift_min:
            self.push(finish, truck.truck_id)

    def schedule_return(
        self,
        truck: Truck,
        now: float,
        *,
        use_realized_guard: bool = False,
    ) -> None:
        if truck.loc_id == "PARK":
            truck.state = TruckState.PARKED.value
            truck.loc = "parking"
            truck.active_until = now
            return
        base_route = self.route(truck.loc_id, "PARK", truck.truck_type, "empty")
        route = self.apply_road_congestion(base_route, now)
        planned_arrival_soc = truck.soc - route.soc_delta_pct
        guarded_arrival_soc = (
            truck.soc - self.realized_soc_delta(route.soc_delta_pct)
            if use_realized_guard
            else planned_arrival_soc
        )
        safety_soc = float(self.scenario.get("swap_arrival_safety_soc_pct", 19.0))
        finish = now + route.travel_time_min
        if guarded_arrival_soc + 1e-9 < safety_soc or finish > self.shift_min + 1e-9:
            self.record_hard_constraint_violation(truck, now, "unsafe_or_late_return")
            return
        route = self.apply_road_congestion(
            base_route,
            now,
            commit=True,
            truck_id=truck.truck_id,
        )
        finish = now + route.travel_time_min
        arrival_soc = truck.soc - self.realized_soc_delta(route.soc_delta_pct)
        origin_id = truck.loc_id
        self.add_trace(
            truck,
            now,
            finish,
            origin_id,
            "PARK",
            "returning",
            None,
            "PARK",
            route,
        )
        truck.soc = arrival_soc
        self.soc_observations.append(truck.soc)
        truck.loc = "parking"
        truck.loc_id = "PARK"
        truck.active_until = finish
        truck.state = TruckState.PARKED.value
        event = {
            "time": round(finish, 3),
            "truck_id": truck.truck_id,
            "soc_pct": round(truck.soc, 3),
        }
        self.return_events.append(event)
        self.event_pool.add(
            time_min=finish,
            event_type="return_complete",
            entity_type="truck",
            entity_id=truck.truck_id,
            to_state=TruckState.PARKED.value,
            resource_id="PARK",
            soc_pct=truck.soc,
        )

    def run(self) -> dict[str, Any]:
        for truck_id in self.trucks:
            self.push(0.0, truck_id)
        while self.events:
            now, _seq, truck_id = heapq.heappop(self.events)
            if now > self.shift_min:
                break
            started = time.perf_counter()
            self.dispatch_truck(self.trucks[truck_id], now)
            self.decision_elapsed_ms.append((time.perf_counter() - started) * 1000.0)
        return self.finish()

    def vehicle_at(self, truck_id: str, minute: float) -> dict[str, Any]:
        active = None
        last = None
        for segment in self.trace_segments:
            if segment["truck_id"] != truck_id:
                continue
            if segment["start"] <= minute < segment["end"]:
                active = segment
                break
            if segment["end"] <= minute and (last is None or segment["end"] > last["end"]):
                last = segment

        truck = self.trucks[truck_id]
        if active is not None:
            duration = max(1e-9, active["end"] - active["start"])
            ratio = clamp((minute - active["start"]) / duration, 0.0, 1.0)
            if active.get("points"):
                x, y = interpolate_polyline(active["points"], ratio)
            else:
                x = active["start_x"] + (active["end_x"] - active["start_x"]) * ratio
                y = active["start_y"] + (active["end_y"] - active["start_y"]) * ratio
            state = active["state"]
            material = active["material"]
            target_id = active["target_id"]
        elif last is not None:
            x = last["end_x"]
            y = last["end_y"]
            state = "idle"
            material = last["material"]
            target_id = last["to"]
        else:
            parking = self.coord("PARK")
            x = parking["x"]
            y = parking["y"]
            state = "idle"
            material = None
            target_id = "PARK"

        idx = int(truck_id[1:])
        return {
            "truck_id": truck_id,
            "truck_type": truck.truck_type,
            "x": round(x, 4),
            "y": round(y, 4),
            "state": state,
            "material": material,
            "target_id": target_id,
            "jitter_px": ((idx % 5) - 2) * 4,
        }

    def clipped_segment_min(self, segment: dict[str, Any], minute: float) -> float:
        return clipped_duration(segment["start"], segment["end"], min(minute, self.shift_min))

    def cumulative_animation_kpi(self, minute: float) -> dict[str, Any]:
        completed_events = [event for event in self.production_events if event["time"] <= minute]
        coal_tons = sum(event["payload_t"] for event in completed_events if event["material"] == "coal")
        spoil_tons = sum(event["payload_t"] for event in completed_events if event["material"] == "spoil")
        queue_states = {"queue_load", "queue_dump", "queue_swap"}
        queue_total = sum(
            self.clipped_segment_min(segment, minute)
            for segment in self.trace_segments
            if segment["state"] in queue_states
        )
        swap_queue = sum(
            self.clipped_segment_min(segment, minute)
            for segment in self.trace_segments
            if segment["state"] == "queue_swap"
        )
        state_counts: dict[str, int] = {}
        for truck_id in self.trucks:
            state = self.vehicle_at(truck_id, minute)["state"]
            state_counts[state] = state_counts.get(state, 0) + 1
        return {
            "coal_tons": round(coal_tons, 1),
            "spoil_tons": round(spoil_tons, 1),
            "total_tons": round(coal_tons + spoil_tons, 1),
            "completed_trips": len(completed_events),
            "truck_queue_min": round(queue_total, 1),
            "swap_queue_min": round(swap_queue, 1),
            "swap_count": sum(1 for event in self.swap_events if event["time"] <= minute),
            "low_soc_events": sum(1 for event in self.low_soc_events if event["time"] <= minute),
            "state_counts": state_counts,
        }

    def animation_payload(self) -> dict[str, Any]:
        snapshots = []
        for minute in range(0, int(self.shift_min) + ANIMATION_STEP_MIN, ANIMATION_STEP_MIN):
            capped = min(minute, self.shift_min)
            snapshots.append({
                "minute": capped,
                "vehicles": [self.vehicle_at(truck_id, capped) for truck_id in sorted(self.trucks)],
                "kpi": self.cumulative_animation_kpi(capped),
            })
        return {
            "policy": self.policy,
            "snapshots": snapshots,
            "trace_segments": self.trace_segments,
            "production_events": self.production_events,
            "swap_events": self.swap_events,
            "low_soc_events": self.low_soc_events,
        }

    def finish(self) -> dict[str, Any]:
        accounting = summarize_trace_accounting(self.trace_segments, list(self.trucks), self.shift_min)
        state = accounting["state_minutes"]
        productive_states = {"to_loader", "loading", "loaded_haul", "dumping", "to_swap", "swapping"}
        queue_states = {"queue_load", "queue_dump", "queue_swap"}
        truck_productive = sum(state.get(name, 0.0) for name in productive_states)
        truck_queue = sum(state.get(name, 0.0) for name in queue_states)
        dispatch_hold = state.get("dispatch_hold", 0.0)
        return_travel = state.get("returning", 0.0)
        risk_delay = state.get("risk_delay", 0.0)
        fleet_capacity = float(accounting["fleet_capacity_min"])
        shovel_busy = {
            shovel.shovel_id: sum(
                self.clipped_segment_min(segment, self.shift_min)
                for segment in self.trace_segments
                if segment["state"] == "loading" and segment.get("target_id") == shovel.shovel_id
            )
            for shovel in self.shovels
        }
        shovel_idle = sum(max(0.0, self.shift_min - busy) for busy in shovel_busy.values())
        swap_waits = [
            self.clipped_segment_min(segment, self.shift_min)
            for segment in self.trace_segments
            if segment["state"] == "queue_swap" and self.clipped_segment_min(segment, self.shift_min) > 0.0
        ]
        completed_swaps = [event for event in self.swap_events if event["time"] <= self.shift_min]
        station_counts = {
            station.station_id: sum(1 for event in completed_swaps if event["station_id"] == station.station_id)
            for station in self.stations
        }
        shovel_jobs = {
            shovel.shovel_id: sum(1 for event in self.production_events if event["shovel_id"] == shovel.shovel_id)
            for shovel in self.shovels
        }
        self.kpi.update({
            "truck_queue_min": truck_queue,
            "load_queue_min": state.get("queue_load", 0.0),
            "dump_queue_min": state.get("queue_dump", 0.0),
            "swap_queue_min": state.get("queue_swap", 0.0),
            "swap_count": len(completed_swaps),
            "preventive_swap_count": sum(1 for event in completed_swaps if event["reason"] == "preventive"),
            "forced_swap_count": sum(1 for event in completed_swaps if event["reason"] == "forced"),
            "dispatch_hold_min": dispatch_hold,
        })
        decision_times = sorted(self.decision_elapsed_ms)

        def decision_pct(q: float) -> float:
            if not decision_times:
                return 0.0
            idx = min(
                len(decision_times) - 1,
                max(0, int((len(decision_times) - 1) * q)),
            )
            return decision_times[idx]

        raw_source_distance = {
            key: round(value, 3)
            for key, value in sorted(self.route_source_distance_m.items())
        }
        grouped_source_distance = {
            "gps_calibrated": raw_source_distance.get("gps_calibrated", 0.0),
            "inferred": sum(
                raw_source_distance.get(key, 0.0)
                for key in (
                    "reverse_direction_inferred",
                    "payload_state_inferred",
                    "connector_assumption",
                )
            ),
            "formula_fallback": raw_source_distance.get("formula_fallback", 0.0),
        }
        source_total = sum(grouped_source_distance.values())
        unreturned = sum(
            1
            for truck in self.trucks.values()
            if truck.loc_id != "PARK" and self.return_required
        )
        self.kpi.update({
            "truck_productive_min": round(truck_productive, 3),
            "truck_productive_utilization_pct": round(truck_productive / fleet_capacity * 100.0, 2),
            "truck_queue_pct": round(truck_queue / fleet_capacity * 100.0, 2),
            "dispatch_hold_pct": round(dispatch_hold / fleet_capacity * 100.0, 2),
            "risk_delay_min": round(risk_delay, 3),
            "facility_outage_delay_min": round(self.facility_outage_delay_min, 3),
            "scheduled_risk_event_count": len(self.risk_events),
            "realized_risk_event_count": len(self.realized_risk_event_ids),
            "realized_risk_event_ids": sorted(self.realized_risk_event_ids),
            "risk_event_impacts": [dict(item) for item in self.risk_event_impacts],
            "return_travel_min": round(return_travel, 3),
            "truck_idle_unaccounted_min": round(accounting["idle_unaccounted_min"], 3),
            "truck_idle_unaccounted_pct": round(accounting["idle_unaccounted_min"] / fleet_capacity * 100.0, 2),
            "timeline_overlap_min": round(accounting["overlap_min"], 6),
            "time_accounting_error_min": round(
                fleet_capacity
                - truck_productive
                - truck_queue
                - dispatch_hold
                - return_travel
                - risk_delay
                - accounting["idle_unaccounted_min"],
                6,
            ),
            "avg_queue_min_per_completed_trip": round(self.kpi["truck_queue_min"] / max(1, self.kpi["completed_trips"]), 3),
            "avg_swap_wait_min": round(statistics.mean(swap_waits), 3) if swap_waits else 0.0,
            "p95_swap_wait_min": round(pct(swap_waits, 0.95), 3) if swap_waits else 0.0,
            "shovel_idle_min": round(shovel_idle, 3),
            "avg_shovel_utilization_pct": round(statistics.mean([busy / self.shift_min * 100 for busy in shovel_busy.values()]), 2),
            "station_load_std": round(statistics.pstdev(station_counts.values()), 3),
            "station_service_counts": station_counts,
            "shovel_jobs": shovel_jobs,
            "minimum_soc_pct": round(min(self.soc_observations), 3),
            "p05_soc_pct": round(pct(self.soc_observations, 0.05), 3),
            "true_soh_pct": float(self.scenario["true_soh_pct"]),
            "estimated_soh_pct": float(self.scenario["estimated_soh_pct"]),
            "soh_estimation_error_pct": round(
                float(self.scenario["estimated_soh_pct"])
                - float(self.scenario["true_soh_pct"]),
                6,
            ),
            "scenario": self.scenario,
            "seed": self.seed,
            "tons_per_truck": round(self.kpi["total_tons"] / self.truck_count, 3),
            "unreturned_trucks": unreturned,
            "return_count": len(self.return_events),
            "event_count": len(self.event_pool.events),
            "route_source_distance_m": raw_source_distance,
            "route_source_distance_grouped_m": {
                key: round(value, 3)
                for key, value in grouped_source_distance.items()
            },
            "route_source_distance_pct": {
                key: round(value / source_total * 100.0, 3) if source_total else 0.0
                for key, value in grouped_source_distance.items()
            },
            "decision_time_total_ms": round(sum(decision_times), 6),
            "decision_time_mean_ms": round(statistics.mean(decision_times), 6)
            if decision_times
            else 0.0,
            "decision_time_p50_ms": round(decision_pct(0.50), 6),
            "decision_time_p95_ms": round(decision_pct(0.95), 6),
            "road_congestion_delay_min": round(
                float(self.kpi["road_congestion_delay_min"]), 6
            ),
            "road_mean_delay_min_per_travel": round(
                float(self.kpi["road_congestion_delay_min"])
                / max(1, int(self.kpi["road_travel_count"])),
                6,
            ),
            "road_peak_overlap_equivalent": round(
                float(self.kpi["road_peak_overlap_equivalent"]), 6
            ),
            "_schema_version": "simulation-result.v2",
            "run_id": self.run_id,
        })
        for key in ["coal_tons", "spoil_tons", "total_tons", "truck_queue_min", "load_queue_min", "dump_queue_min", "swap_queue_min"]:
            self.kpi[key] = round(self.kpi[key], 3)
        return self.kpi


def compare(truck_count: int = TRUCK_COUNT, suffix: str = "") -> dict[str, Any]:
    if suffix and not suffix.startswith("_"):
        suffix = f"_{suffix}"
    inference = load_json(TASK_ROOT / "outputs" / "task_type_inference.json")
    task_summary = inference["task_type_summary"]
    route_network = RealRouteNetwork(TASK_ROOT)
    basic_sim = SmallScaleSimulator(
        "basic",
        task_summary,
        route_network,
        truck_count=truck_count,
    )
    basic = basic_sim.run()
    rolling_sim = SmallScaleSimulator(
        "rolling",
        task_summary,
        route_network,
        truck_count=truck_count,
    )
    rolling = rolling_sim.run()
    comparison = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "seed": RNG_SEED,
            "truck_count": truck_count,
            "shift_minutes": basic_sim.shift_min,
            "source_task_inference": "outputs/task_type_inference.json",
            "source_complete_energy_table": "outputs/complete_energy_model_table.json",
            "note": "Small-scale deterministic scenario on the real road network. Road travel time and SOC are queried from complete_energy_model_table.json.",
        },
        "policies": {
            "basic": basic,
            "rolling": rolling,
        },
        "improvement": {
            "total_tons_delta": round(rolling["total_tons"] - basic["total_tons"], 3),
            "total_tons_pct": round((rolling["total_tons"] / basic["total_tons"] - 1.0) * 100.0, 2) if basic["total_tons"] else None,
            "completed_trips_delta": rolling["completed_trips"] - basic["completed_trips"],
            "truck_queue_min_delta": round(rolling["truck_queue_min"] - basic["truck_queue_min"], 3),
            "truck_queue_min_pct": round((1.0 - rolling["truck_queue_min"] / basic["truck_queue_min"]) * 100.0, 2) if basic["truck_queue_min"] else None,
            "swap_queue_min_delta": round(rolling["swap_queue_min"] - basic["swap_queue_min"], 3),
            "shovel_idle_min_delta": round(rolling["shovel_idle_min"] - basic["shovel_idle_min"], 3),
            "low_soc_events_delta": rolling["low_soc_events"] - basic["low_soc_events"],
        },
    }
    comparison_name = f"small_scale_policy_comparison{suffix}.json"
    animation_name = f"small_scale_policy_animation{suffix}.json"
    web_animation_name = f"policy_animation_data{suffix}.json"
    write_json(TASK_ROOT / "outputs" / comparison_name, comparison)
    animation = {
        "metadata": {
            "generated_at_epoch": comparison["metadata"]["generated_at_epoch"],
            "seed": RNG_SEED,
            "truck_count": truck_count,
            "shift_minutes": basic_sim.shift_min,
            "time_step_minutes": ANIMATION_STEP_MIN,
            "note": "Replay of the 20-truck policy comparison on simplified real road-network geometry. Vehicle movement follows shortest paths over real road segments.",
            "resource_node_count": len(route_network.resource_nodes),
            "road_node_count": len(route_network.nodes),
        },
        "resources": RESOURCE_LAYOUT,
        "real_map": build_simplified_real_map(),
        "policies": {
            "basic": {
                "label": "Basic Rule",
                "final_kpi": basic,
                **basic_sim.animation_payload(),
            },
            "rolling": {
                "label": "近实时滚动优化",
                "final_kpi": rolling,
                **rolling_sim.animation_payload(),
            },
        },
        "improvement": comparison["improvement"],
    }
    write_json(TASK_ROOT / "outputs" / animation_name, animation)
    web_animation = {
        **animation,
        "metadata": {
            **animation["metadata"],
            "note": animation["metadata"]["note"] + f" Browser payload keeps snapshots only; full route traces are in outputs/{animation_name}.",
        },
        "policies": {
            policy: {
                key: value
                for key, value in payload.items()
                if key not in {"trace_segments", "production_events", "swap_events", "low_soc_events"}
            }
            for policy, payload in animation["policies"].items()
        },
    }
    write_json(TASK_ROOT / "web" / web_animation_name, web_animation)
    return comparison


def main() -> None:
    parser = argparse.ArgumentParser(description="Run real-road policy comparison.")
    parser.add_argument("--truck-count", type=int, default=TRUCK_COUNT)
    parser.add_argument("--suffix", default="", help="Output suffix, e.g. _50")
    args = parser.parse_args()
    result = compare(truck_count=args.truck_count, suffix=args.suffix)
    print(json.dumps(result["improvement"], ensure_ascii=False, indent=2))
    print(json.dumps(result["policies"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

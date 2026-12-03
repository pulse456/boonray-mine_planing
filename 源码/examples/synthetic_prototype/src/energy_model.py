"""Speed and energy query interface for mine road cells/segments.

This module is intentionally isolated because it should be replaced by real
field-calibrated data later. The simulator calls only query_speed_energy().
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Mapping


@dataclass(frozen=True)
class TruckType:
    name: str
    rated_payload_t: float
    battery_kwh: float
    max_speed_kmh: float = 45.0
    min_speed_kmh: float = 12.0
    empty_kwh_per_km: float = 4.2
    loaded_kwh_per_km: float = 7.6


@dataclass(frozen=True)
class SpeedEnergyResult:
    speed_kmh: float
    travel_time_min: float
    energy_kwh: float
    soc_delta_pct: float
    grade_pct: float
    roughness: float
    distance_m: float


TRUCK_TYPES: dict[str, TruckType] = {
    "dn145": TruckType(
        name="dn145",
        rated_payload_t=100.0,
        battery_kwh=850.0,
        empty_kwh_per_km=4.8,
        loaded_kwh_per_km=8.7,
    ),
    "dn105": TruckType(
        name="dn105",
        rated_payload_t=60.0,
        battery_kwh=620.0,
        empty_kwh_per_km=3.8,
        loaded_kwh_per_km=6.5,
    ),
}


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def payload_tons(truck: TruckType, payload: str | float | int) -> float:
    if isinstance(payload, str):
        if payload == "empty":
            return 0.0
        if payload == "half":
            return truck.rated_payload_t * 0.5
        if payload == "loaded":
            return truck.rated_payload_t
        raise ValueError(f"unknown payload state: {payload}")
    return clamp(float(payload), 0.0, truck.rated_payload_t)


def segment_grade(segment: Mapping[str, Any], direction: str) -> float:
    if direction == "ba":
        return float(segment.get("grade_ba_pct", -segment.get("grade_ab_pct", 0.0)))
    return float(segment.get("grade_ab_pct", 0.0))


def query_speed_energy(
    truck_type: str,
    payload: str | float | int,
    segment: Mapping[str, Any],
    direction: str = "ab",
) -> SpeedEnergyResult:
    """Return speed/time/energy for one road segment.

    Parameters
    ----------
    truck_type:
        "dn145" or "dn105" for the current prototype.
    payload:
        "empty", "half", "loaded", or an explicit payload in tons.
    segment:
        Mapping with at least distance_m, roughness, grade_ab_pct and grade_ba_pct.
    direction:
        "ab" or "ba". Uphill/downhill must be direction-sensitive.
    """

    truck = TRUCK_TYPES[truck_type]
    payload_t = payload_tons(truck, payload)
    payload_ratio = payload_t / truck.rated_payload_t if truck.rated_payload_t else 0.0
    distance_m = float(segment.get("distance_m", 30.0))
    roughness = float(segment.get("roughness", 1.0))
    grade_pct = segment_grade(segment, direction)

    uphill_penalty = max(grade_pct, 0.0) * (2.4 + 1.2 * payload_ratio)
    downhill_bonus = min(abs(min(grade_pct, 0.0)) * 0.9, 5.0)
    roughness_penalty = max(roughness - 1.0, 0.0) * (10.0 + 5.0 * payload_ratio)
    payload_penalty = payload_ratio * 10.0
    type_penalty = 1.5 if truck_type == "dn145" and payload_ratio > 0.7 else 0.0

    speed_kmh = truck.max_speed_kmh - payload_penalty - uphill_penalty - roughness_penalty - type_penalty + downhill_bonus
    speed_kmh = clamp(speed_kmh, truck.min_speed_kmh, truck.max_speed_kmh)

    distance_km = distance_m / 1000.0
    base_energy = truck.empty_kwh_per_km + (truck.loaded_kwh_per_km - truck.empty_kwh_per_km) * payload_ratio
    grade_energy = max(grade_pct, 0.0) * distance_km * (8.5 + 5.5 * payload_ratio)
    rough_energy = max(roughness - 1.0, 0.0) * distance_km * (2.5 + 1.8 * payload_ratio)
    downhill_recovery = min(abs(min(grade_pct, 0.0)) * distance_km * 1.6, base_energy * distance_km * 0.18)
    energy_kwh = max(0.03, base_energy * distance_km + grade_energy + rough_energy - downhill_recovery)

    travel_time_min = distance_km / speed_kmh * 60.0
    soc_delta_pct = energy_kwh / truck.battery_kwh * 100.0

    return SpeedEnergyResult(
        speed_kmh=round(speed_kmh, 2),
        travel_time_min=round(travel_time_min, 4),
        energy_kwh=round(energy_kwh, 4),
        soc_delta_pct=round(soc_delta_pct, 4),
        grade_pct=round(grade_pct, 3),
        roughness=round(roughness, 3),
        distance_m=round(distance_m, 2),
    )


def speed_layer_record(
    segment: Mapping[str, Any],
    truck_type: str,
    payload: str | float | int,
    direction: str,
) -> dict[str, Any]:
    result = query_speed_energy(truck_type, payload, segment, direction)
    return {
        "segment_id": segment["id"],
        "road_id": segment["road_id"],
        "direction": direction,
        "truck_type": truck_type,
        "payload": payload,
        "x1": segment["x1"],
        "y1": segment["y1"],
        "x2": segment["x2"],
        "y2": segment["y2"],
        **asdict(result),
    }


def build_speed_layer(
    segments: list[Mapping[str, Any]],
    truck_type: str = "dn145",
    payload: str | float | int = "loaded",
    direction: str = "ab",
) -> list[dict[str, Any]]:
    return [speed_layer_record(seg, truck_type, payload, direction) for seg in segments]

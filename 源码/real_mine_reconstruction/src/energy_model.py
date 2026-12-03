"""Speed and energy query interface for real mine road segments.

The simulator calls only query_speed_energy(). This module first looks for a
real GPS-calibrated row in outputs/real_energy_model_table.json. If a segment
has no calibrated data, it falls back to the original conservative formula.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from functools import lru_cache
from pathlib import Path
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
    source: str
    confidence: str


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


def segment_identifier(segment: Mapping[str, Any]) -> str | None:
    value = segment.get("segment_id") or segment.get("id")
    return str(value) if value is not None else None


def normalize_payload_state(payload: str | float | int) -> str:
    if isinstance(payload, str):
        if payload in {"loaded", "empty", "half"}:
            return payload
        if payload in {"full", "heavy"}:
            return "loaded"
        return payload
    return "loaded" if float(payload) > 1e-9 else "empty"


@lru_cache(maxsize=1)
def real_lookup_table() -> dict[tuple[str, str, str, str], dict[str, Any]]:
    root = Path(__file__).resolve().parents[1]
    override = os.environ.get("BOONRAY_ENERGY_MODEL_TABLE")
    complete_path = Path(override).resolve() if override else root / "outputs" / "complete_energy_model_table.json"
    table_path = complete_path if complete_path.exists() else root / "outputs" / "real_energy_model_table.json"
    if not table_path.exists():
        return {}
    data = json.loads(table_path.read_text(encoding="utf-8"))
    lookup: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    rows = data.get("rows", data.get("lookup_rows_best_by_payload", []))
    for row in rows:
        key = (
            str(row["segment_id"]),
            str(row["direction"]),
            str(row["truck_type"]),
            str(row["payload_state"]),
        )
        lookup[key] = row
    return lookup


def query_real_speed_energy(
    truck_type: str,
    payload: str | float | int,
    segment: Mapping[str, Any],
    direction: str,
) -> SpeedEnergyResult | None:
    segment_id = segment_identifier(segment)
    if not segment_id:
        return None
    payload_state = normalize_payload_state(payload)
    lookup = real_lookup_table()
    candidates = [
        (segment_id, direction, truck_type, payload_state),
        (segment_id, "unknown", truck_type, payload_state),
        (segment_id, direction, "dn145", payload_state),
        (segment_id, "unknown", "dn145", payload_state),
    ]
    row = next((lookup[key] for key in candidates if key in lookup), None)
    if not row:
        return None

    truck = TRUCK_TYPES[truck_type]
    distance_m = float(segment.get("distance_m", row.get("segment_distance_m_mean", 30.0)) or 30.0)
    distance_km = distance_m / 1000.0
    speed_kmh = float(row.get("speed_kmh") or row.get("speed_kmh_p50") or row.get("speed_kmh_mean") or truck.max_speed_kmh)
    speed_kmh = clamp(speed_kmh, 1.0, truck.max_speed_kmh)
    soc_per_km = row.get("soc_drop_pct_per_km")
    row_soc_delta = row.get("soc_delta_pct")
    if isinstance(row_soc_delta, (int, float)):
        soc_delta_pct = max(0.0, float(row_soc_delta))
        energy_kwh = soc_delta_pct / 100.0 * truck.battery_kwh
    elif isinstance(soc_per_km, (int, float)):
        soc_delta_pct = max(0.0, float(soc_per_km) * distance_km)
        energy_kwh = soc_delta_pct / 100.0 * truck.battery_kwh
    else:
        fallback_payload = payload_state if payload_state in {"empty", "loaded", "half"} else payload
        fallback = query_formula_speed_energy(truck_type, fallback_payload, segment, direction)
        energy_kwh = fallback.energy_kwh
        soc_delta_pct = fallback.soc_delta_pct

    return SpeedEnergyResult(
        speed_kmh=round(speed_kmh, 2),
        travel_time_min=round(
            float(row.get("travel_time_min", distance_km / speed_kmh * 60.0)),
            5,
        ),
        energy_kwh=round(energy_kwh, 4),
        soc_delta_pct=round(soc_delta_pct, 6),
        grade_pct=round(segment_grade(segment, direction), 3),
        roughness=round(float(segment.get("roughness", 1.0)), 3),
        distance_m=round(distance_m, 2),
        source=str(row.get("source", "gps_calibrated")),
        confidence=str(row.get("confidence", "high")),
    )


def query_speed_energy(
    truck_type: str,
    payload: str | float | int,
    segment: Mapping[str, Any],
    direction: str = "ab",
) -> SpeedEnergyResult:
    """Return speed/time/energy for one road segment.

    Real-data lookup priority:
      1. segment_id + direction + truck_type + payload_state
      2. same segment with unknown direction
      3. dn145 calibrated row as speed fallback for other truck types
      4. formula fallback
    """

    real_result = query_real_speed_energy(truck_type, payload, segment, direction)
    if real_result:
        return real_result
    return query_formula_speed_energy(truck_type, payload, segment, direction)


def query_formula_speed_energy(
    truck_type: str,
    payload: str | float | int,
    segment: Mapping[str, Any],
    direction: str = "ab",
) -> SpeedEnergyResult:
    """Fallback formula used when no calibrated row exists."""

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
        source="formula_fallback",
        confidence="low",
    )


def speed_layer_record(
    segment: Mapping[str, Any],
    truck_type: str,
    payload: str | float | int,
    direction: str,
) -> dict[str, Any]:
    result = query_speed_energy(truck_type, payload, segment, direction)
    return {
        "segment_id": segment_identifier(segment),
        "road_id": segment.get("road_id") or segment.get("lane_uid"),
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


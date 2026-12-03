"""Build a complete speed/energy lookup table with explicit fallback sources.

The calibrated table only contains segment/direction/payload combinations that
have enough GPS samples. This script fills every segment for:
  - direction: ab, ba
  - payload_state: empty, loaded
  - truck_type: dn145, dn105

It does not overwrite the GPS-calibrated table. Every filled row carries a
source and confidence label so optimization results can distinguish measured
data from assumptions.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json

TRUCKS = {
    "dn145": {"battery_kwh": 850.0, "rated_payload_t": 100.0, "max_speed_kmh": 45.0},
    "dn105": {"battery_kwh": 620.0, "rated_payload_t": 60.0, "max_speed_kmh": 45.0},
}
DIRECTIONS = ["ab", "ba"]
PAYLOADS = ["empty", "loaded"]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def grade(segment: dict[str, Any], direction: str) -> float:
    raw = float(segment.get("grade_ba_pct" if direction == "ba" else "grade_ab_pct", 0.0) or 0.0)
    # A few short resource-file segments contain abnormal z jumps. Keep the
    # raw geometry elsewhere, but cap the effective grade used for fallback
    # assumptions so missing data does not create impossible energy values.
    return clamp(raw, -12.0, 12.0)


def formula_value(segment: dict[str, Any], truck_type: str, payload: str, direction: str) -> dict[str, Any]:
    g = grade(segment, direction)
    loaded = payload == "loaded"
    truck = TRUCKS[truck_type]
    distance_km = float(segment.get("distance_m", 30.0) or 30.0) / 1000.0

    base_speed = 31.0 if not loaded else 23.0
    uphill_penalty = max(g, 0.0) * (1.7 if loaded else 1.15)
    downhill_bonus = min(abs(min(g, 0.0)) * 0.55, 4.0)
    speed = clamp(base_speed - uphill_penalty + downhill_bonus, 8.0 if loaded else 10.0, 42.0)

    base_soc_per_km = 0.72 if not loaded else 3.15
    if truck_type == "dn105":
        base_soc_per_km *= 0.92
    slope_soc = max(g, 0.0) * (0.045 if loaded else 0.018)
    regen = abs(min(g, 0.0)) * (0.012 if loaded else 0.008)
    soc_per_km = max(0.18, base_soc_per_km + slope_soc - regen)
    return {
        "speed_kmh": round(speed, 3),
        "soc_drop_pct_per_km": round(soc_per_km, 5),
        "energy_kwh_per_km": round(soc_per_km / 100.0 * truck["battery_kwh"], 5),
        "source": "formula_fallback",
        "confidence": "low",
        "assumption_note": "fallback from conservative speed/energy formula using grade and payload",
        "sample_count": 0,
    }


def build_calibrated_lookup(table: dict[str, Any]) -> dict[tuple[str, str, str, str], dict[str, Any]]:
    lookup = {}
    for row in table.get("lookup_rows_best_by_payload", []):
        key = (row["segment_id"], row["direction"], row["truck_type"], row["payload_state"])
        lookup[key] = {
            "speed_kmh": float(row.get("speed_kmh_p50") or row.get("speed_kmh_mean")),
            "speed_kmh_mean": row.get("speed_kmh_mean"),
            "speed_kmh_p85": row.get("speed_kmh_p85"),
            "soc_drop_pct_per_km": row.get("soc_drop_pct_per_km"),
            "energy_kwh_per_km": row.get("energy_kwh_per_km"),
            "source": "gps_calibrated",
            "confidence": "high",
            "sample_count": row.get("sample_count", 0),
            "task_type_id": row.get("task_type_id"),
            "task_semantic": row.get("task_semantic"),
        }
    return lookup


def infer_from_reverse(
    segment: dict[str, Any],
    target: tuple[str, str, str, str],
    lookup: dict[tuple[str, str, str, str], dict[str, Any]],
) -> dict[str, Any] | None:
    sid, direction, truck_type, payload = target
    other_direction = "ba" if direction == "ab" else "ab"
    source = lookup.get((sid, other_direction, truck_type, payload))
    if not source:
        return None
    g_target = grade(segment, direction)
    g_source = grade(segment, other_direction)
    grade_delta = g_target - g_source
    loaded = payload == "loaded"
    speed = float(source["speed_kmh"]) - max(grade_delta, 0.0) * (1.2 if loaded else 0.8) + max(-grade_delta, 0.0) * 0.35
    speed = clamp(speed, 8.0 if loaded else 10.0, TRUCKS[truck_type]["max_speed_kmh"])
    soc = float(source["soc_drop_pct_per_km"] or 0.8)
    soc *= 1.0 + max(grade_delta, 0.0) * (0.025 if loaded else 0.012)
    soc *= 1.0 - min(max(-grade_delta, 0.0) * 0.006, 0.12)
    return {
        "speed_kmh": round(speed, 3),
        "soc_drop_pct_per_km": round(max(0.15, soc), 5),
        "energy_kwh_per_km": round(max(0.15, soc) / 100.0 * TRUCKS[truck_type]["battery_kwh"], 5),
        "source": "reverse_direction_inferred",
        "confidence": "medium",
        "assumption_note": f"inferred from {other_direction} calibrated row with grade adjustment",
        "sample_count": source.get("sample_count", 0),
    }


def infer_from_payload(
    segment: dict[str, Any],
    target: tuple[str, str, str, str],
    lookup: dict[tuple[str, str, str, str], dict[str, Any]],
) -> dict[str, Any] | None:
    sid, direction, truck_type, payload = target
    other_payload = "empty" if payload == "loaded" else "loaded"
    source = lookup.get((sid, direction, truck_type, other_payload))
    if not source:
        return None
    g = grade(segment, direction)
    if payload == "loaded":
        speed = float(source["speed_kmh"]) * (0.76 - min(max(g, 0.0) * 0.012, 0.16))
        soc = float(source["soc_drop_pct_per_km"] or 0.75) * (4.0 + max(g, 0.0) * 0.08)
    else:
        speed = float(source["speed_kmh"]) * (1.22 + min(abs(min(g, 0.0)) * 0.006, 0.10))
        soc = float(source["soc_drop_pct_per_km"] or 3.0) * 0.24
    speed = clamp(speed, 8.0 if payload == "loaded" else 10.0, TRUCKS[truck_type]["max_speed_kmh"])
    soc = max(0.15, soc)
    return {
        "speed_kmh": round(speed, 3),
        "soc_drop_pct_per_km": round(soc, 5),
        "energy_kwh_per_km": round(soc / 100.0 * TRUCKS[truck_type]["battery_kwh"], 5),
        "source": "payload_state_inferred",
        "confidence": "medium_low",
        "assumption_note": f"inferred from {other_payload} row with payload multiplier",
        "sample_count": source.get("sample_count", 0),
    }


def infer_from_truck(
    target: tuple[str, str, str, str],
    lookup: dict[tuple[str, str, str, str], dict[str, Any]],
) -> dict[str, Any] | None:
    sid, direction, truck_type, payload = target
    other_truck = "dn145" if truck_type == "dn105" else "dn105"
    source = lookup.get((sid, direction, other_truck, payload))
    if not source:
        return None
    speed = float(source["speed_kmh"]) * (1.03 if truck_type == "dn105" else 0.98)
    soc = float(source["soc_drop_pct_per_km"] or 1.0)
    # Keep SOC percentage comparable by adjusting for battery and payload scale.
    soc *= 0.92 if truck_type == "dn105" else 1.08
    return {
        "speed_kmh": round(clamp(speed, 8.0, TRUCKS[truck_type]["max_speed_kmh"]), 3),
        "soc_drop_pct_per_km": round(max(0.15, soc), 5),
        "energy_kwh_per_km": round(max(0.15, soc) / 100.0 * TRUCKS[truck_type]["battery_kwh"], 5),
        "source": "truck_type_scaled",
        "confidence": "medium",
        "assumption_note": f"scaled from {other_truck} row",
        "sample_count": source.get("sample_count", 0),
    }


def choose_value(segment: dict[str, Any], key: tuple[str, str, str, str], lookup: dict[tuple[str, str, str, str], dict[str, Any]]) -> dict[str, Any]:
    if key in lookup:
        return dict(lookup[key])
    for method in [infer_from_reverse, infer_from_payload]:
        value = method(segment, key, lookup)
        if value:
            return value
    value = infer_from_truck(key, lookup)
    if value:
        return value
    return formula_value(segment, key[2], key[3], key[1])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--segments", default="outputs/real_road_segments.json")
    parser.add_argument("--calibrated", default="outputs/real_energy_model_table.json")
    parser.add_argument("--output", default="outputs/complete_energy_model_table.json")
    args = parser.parse_args()
    segment_path = Path(args.segments)
    calibrated_path = Path(args.calibrated)
    output_path = Path(args.output)
    if not segment_path.is_absolute():
        segment_path = TASK_ROOT / segment_path
    if not calibrated_path.is_absolute():
        calibrated_path = TASK_ROOT / calibrated_path
    if not output_path.is_absolute():
        output_path = TASK_ROOT / output_path
    segments = load_json(segment_path)["segments"]
    calibrated = load_json(calibrated_path)
    lookup = build_calibrated_lookup(calibrated)

    rows = []
    source_counts: dict[str, int] = {}
    confidence_counts: dict[str, int] = {}
    for seg in segments:
        sid = seg["segment_id"]
        for direction in DIRECTIONS:
            for truck_type in TRUCKS:
                for payload in PAYLOADS:
                    key = (sid, direction, truck_type, payload)
                    value = choose_value(seg, key, lookup)
                    source_counts[value["source"]] = source_counts.get(value["source"], 0) + 1
                    confidence_counts[value["confidence"]] = confidence_counts.get(value["confidence"], 0) + 1
                    distance_m = float(seg.get("distance_m", 30.0) or 30.0)
                    speed = float(value["speed_kmh"])
                    rows.append({
                        "segment_id": sid,
                        "lane_uid": seg.get("lane_uid"),
                        "direction": direction,
                        "truck_type": truck_type,
                        "payload_state": payload,
                        "distance_m": round(distance_m, 3),
                        "grade_pct": round(grade(seg, direction), 4),
                        "speed_kmh": round(speed, 3),
                        "travel_time_min": round((distance_m / 1000.0) / max(speed, 1e-6) * 60.0, 5),
                        "soc_drop_pct_per_km": value["soc_drop_pct_per_km"],
                        "soc_delta_pct": round(float(value["soc_drop_pct_per_km"]) * distance_m / 1000.0, 6),
                        "energy_kwh_per_km": value["energy_kwh_per_km"],
                        "source": value["source"],
                        "confidence": value["confidence"],
                        "sample_count": value.get("sample_count", 0),
                        "assumption_note": value.get("assumption_note", ""),
                    })

    speeds = [row["speed_kmh"] for row in rows]
    socs = [row["soc_drop_pct_per_km"] for row in rows]
    output = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "source_segments": str(segment_path),
            "source_calibrated_table": str(calibrated_path),
            "segment_count": len(segments),
            "row_count": len(rows),
            "coverage": "all segment_id x direction x truck_type x payload_state combinations",
            "source_counts": source_counts,
            "confidence_counts": confidence_counts,
            "speed_kmh_mean": round(statistics.mean(speeds), 3),
            "soc_drop_pct_per_km_mean": round(statistics.mean(socs), 5),
            "caveat": "Rows not marked gps_calibrated are modeling assumptions for solvability, not field observations.",
        },
        "rows": rows,
    }
    write_json(output_path, output)
    print(json.dumps(output["metadata"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

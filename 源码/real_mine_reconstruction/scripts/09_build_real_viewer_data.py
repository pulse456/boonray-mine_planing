"""Build compact JSON payload for the real mine GIS viewer."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json


RESOURCE_CATEGORY = {
    102: "dump_site",
    103: "loading_area",
    105: "battery_station",
    113: "parking_lot",
    151: "loading_spot",
    152: "unloading_spot",
    155: "battery_swap_position",
    181: "dump_work_area",
    182: "loading_work_area",
    13: "meeting_area",
    50: "mine_boundary",
    107: "speed_limit_region",
    110: "slope_region",
    114: "parking_region",
    115: "intersection_region",
    117: "temporary_control_region",
    118: "compaction_region",
    119: "operation_region",
}


def bounds_from_segments(segments: list[dict[str, Any]]) -> dict[str, float]:
    xs = []
    ys = []
    for seg in segments:
        xs.extend([float(seg["x1"]), float(seg["x2"])])
        ys.extend([float(seg["y1"]), float(seg["y2"])])
    return {
        "min_lon": min(xs),
        "max_lon": max(xs),
        "min_lat": min(ys),
        "max_lat": max(ys),
    }


def energy_lookup(table: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    rows = {}
    for row in table.get("lookup_rows_best_by_payload", []):
        if row.get("truck_type") != "dn145":
            continue
        key = (row["segment_id"], row["direction"], row["payload_state"])
        rows[key] = row
    return rows


def layer_stats(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "speed_kmh": row.get("speed_kmh_p50") or row.get("speed_kmh_mean"),
        "speed_mean_kmh": row.get("speed_kmh_mean"),
        "speed_p85_kmh": row.get("speed_kmh_p85"),
        "soc_pct_per_km": row.get("soc_drop_pct_per_km"),
        "energy_kwh_per_km": row.get("energy_kwh_per_km"),
        "samples": row.get("sample_count"),
        "task_type_id": row.get("task_type_id"),
        "task_semantic": row.get("task_semantic"),
        "energy_confidence": row.get("energy_confidence"),
    }


def compact_segments(segments: list[dict[str, Any]], lookup: dict[tuple[str, str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    compact = []
    for seg in segments:
        sid = seg["segment_id"]
        compact.append({
            "segment_id": sid,
            "lane_uid": seg.get("lane_uid"),
            "temp_road": seg.get("temp_road"),
            "x1": seg["x1"],
            "y1": seg["y1"],
            "x2": seg["x2"],
            "y2": seg["y2"],
            "distance_m": seg.get("distance_m"),
            "grade_ab_pct": seg.get("grade_ab_pct"),
            "grade_ba_pct": seg.get("grade_ba_pct"),
            "layers": {
                "loaded_ab": layer_stats(lookup.get((sid, "ab", "loaded"))),
                "loaded_ba": layer_stats(lookup.get((sid, "ba", "loaded"))),
                "empty_ab": layer_stats(lookup.get((sid, "ab", "empty"))),
                "empty_ba": layer_stats(lookup.get((sid, "ba", "empty"))),
            },
        })
    return compact


def compact_resource(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "uid": item.get("uid"),
        "name": item.get("name"),
        "resource_type_id": item.get("resource_type_id"),
        "category": RESOURCE_CATEGORY.get(int(item.get("resource_type_id", -1)), f"type_{item.get('resource_type_id')}"),
        "polygon": item.get("polygon") or [],
    }


def compact_task_summary(inference: dict[str, Any]) -> dict[str, Any]:
    summary = {}
    for type_id, item in inference.get("task_type_summary", {}).items():
        summary[type_id] = {
            "task_count": item.get("task_count"),
            "duration_min_mean": item.get("duration_min_mean"),
            "odometer_delta_mean": item.get("odometer_delta_mean"),
            "soc_drop_pct_per_km_mean": item.get("soc_drop_pct_per_km_mean"),
            "altitude_delta_m_mean": item.get("altitude_delta_m_mean"),
            "moving_speed_kmh_mean": item.get("moving_speed_kmh_mean"),
            "top_routes": item.get("route_counts"),
        }
    return summary


def main() -> None:
    segments = load_json(TASK_ROOT / "outputs" / "real_road_segments.json")["segments"]
    facilities_data = load_json(TASK_ROOT / "outputs" / "real_facilities.json")
    energy_table = load_json(TASK_ROOT / "outputs" / "real_energy_model_table.json")
    inference = load_json(TASK_ROOT / "outputs" / "task_type_inference.json")
    full_summary = load_json(TASK_ROOT / "outputs" / "full_match_summary.json")
    gps_sample = load_json(TASK_ROOT / "outputs" / "matched_gps_full_sample.json").get("matches", [])
    lookup = energy_lookup(energy_table)
    payload = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "segment_count": len(segments),
            "facility_count": len(facilities_data.get("facilities") or []),
            "region_count": len(facilities_data.get("regions") or []),
            "gps_sample_count": min(3000, len(gps_sample)),
            "match_summary": {
                "tasks": full_summary.get("counters", {}).get("tasks"),
                "points": full_summary.get("counters", {}).get("points"),
                "moving_points": full_summary.get("counters", {}).get("moving_points"),
                "matched_points": full_summary.get("counters", {}).get("matched_points"),
                "matched_rate_over_moving": full_summary.get("matched_rate_over_moving"),
            },
            "note": "Speeds are GPS segment medians where available. Energy is task-type SOC/km assigned to segment rows.",
        },
        "bounds": bounds_from_segments(segments),
        "segments": compact_segments(segments, lookup),
        "facilities": [compact_resource(item) for item in facilities_data.get("facilities", [])],
        "regions": [compact_resource(item) for item in facilities_data.get("regions", [])],
        "task_type_mapping": energy_table.get("task_type_mapping"),
        "task_type_summary": compact_task_summary(inference),
        "inferred_task_type_mapping": inference.get("inferred_task_type_mapping"),
        "gps_sample": gps_sample[:3000],
    }
    output = TASK_ROOT / "web" / "viewer_data.json"
    write_json(output, payload)
    print(f"wrote {output} segments={len(payload['segments'])} gps_sample={len(payload['gps_sample'])}")


if __name__ == "__main__":
    main()

"""Parse resource JSON into lanes, facilities and regions.

Run from repository root:
    py real_mine_reconstruction/scripts/02_parse_resources.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json

LANE_TYPE_IDS = {101, 116}
FACILITY_TYPE_IDS = {105, 113, 151, 152, 155, 181, 182, 102, 103}
REGION_TYPE_IDS = {50, 107, 110, 118, 119, 114, 13, 115, 117}


def parse_payload(payload: str) -> dict[str, Any]:
    return json.loads(payload) if isinstance(payload, str) and payload.startswith("{") else {}


def curve_points(nested: dict[str, Any]) -> list[dict[str, float]]:
    points = []
    for segment in nested.get("central_curve", {}).get("segment", []):
        points.extend(segment.get("line_segment", {}).get("point", []))
    return [p for p in points if isinstance(p, dict) and "x" in p and "y" in p]


def polygon_points(nested: dict[str, Any]) -> list[dict[str, float]]:
    if isinstance(nested.get("polygon"), dict):
        return nested["polygon"].get("point", []) or []
    gps_points = nested.get("gpsPoints")
    if isinstance(gps_points, list):
        return [
            {"x": gps_points[idx], "y": gps_points[idx + 1], "z": gps_points[idx + 2]}
            for idx in range(0, len(gps_points) - 2, 3)
        ]
    return []


def simplify_points(points: list[dict[str, Any]], max_points: int | None = None) -> list[dict[str, float]]:
    result = []
    for p in points:
        x, y = p.get("x"), p.get("y")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            continue
        if not (80 <= x <= 100 and 40 <= y <= 50):
            continue
        result.append({"x": x, "y": y, "z": float(p.get("z", 0.0) or 0.0)})
    if max_points and len(result) > max_points:
        step = max(1, len(result) // max_points)
        result = result[::step]
    return result


def main() -> None:
    config = load_json(TASK_ROOT / "configs" / "real_data_config.json")
    resource_file = (TASK_ROOT / config["raw_data"]["resource_file"]).resolve()
    data = load_json(resource_file)
    lanes = []
    facilities = []
    regions = []
    unknown = []

    for obj in data:
        values = list(obj.values())
        if len(values) < 4:
            continue
        name, resource_type, resource_type_id, payload = values[0], values[1], int(values[2]), values[3]
        nested = parse_payload(payload)
        base = {
            "name": name,
            "resource_type": resource_type,
            "resource_type_id": resource_type_id,
            "uid": nested.get("uid") or nested.get("res_id") or nested.get("id", {}).get("id") if isinstance(nested.get("id"), dict) else nested.get("uid") or nested.get("res_id"),
        }
        if resource_type_id in LANE_TYPE_IDS:
            points = simplify_points(curve_points(nested))
            if points:
                lanes.append({
                    **base,
                    "width": nested.get("width"),
                    "direction": nested.get("direction"),
                    "speed_limit": nested.get("speed_limit"),
                    "temp_road": nested.get("temp_road"),
                    "predecessor_uid": nested.get("predecessor_uid"),
                    "successor_uid": nested.get("successor_uid"),
                    "enter_parking_id": nested.get("enter_parking_id"),
                    "leave_parking_id": nested.get("leave_parking_id"),
                    "points": points,
                })
        elif resource_type_id in FACILITY_TYPE_IDS:
            facilities.append({
                **base,
                "polygon": simplify_points(polygon_points(nested), max_points=200),
                "position": nested.get("position"),
                "enter_lane_id": nested.get("enter_lane_id"),
                "leave_lane_id": nested.get("leave_lane_id"),
                "work_mode": nested.get("work_mode"),
            })
        elif resource_type_id in REGION_TYPE_IDS:
            regions.append({
                **base,
                "polygon": simplify_points(polygon_points(nested), max_points=300),
                "speed_limit": nested.get("speed_limit"),
                "slope_type": nested.get("slope_type"),
                "up_speed_limit": nested.get("up_speed_limit"),
                "down_speed_limit": nested.get("down_speed_limit"),
                "empty_speed_limit": nested.get("empty_speed_limit"),
                "heavy_speed_limit": nested.get("heavy_speed_limit"),
                "overlap": nested.get("overlap", []),
            })
        else:
            unknown.append({**base})

    summary = {
        "source": str(resource_file),
        "counts": {
            "lanes": len(lanes),
            "facilities": len(facilities),
            "regions": len(regions),
            "unknown_or_unused": len(unknown),
        },
        "lane_type_ids": sorted(LANE_TYPE_IDS),
        "facility_type_ids": sorted(FACILITY_TYPE_IDS),
        "region_type_ids": sorted(REGION_TYPE_IDS),
    }
    write_json(TASK_ROOT / config["outputs"]["real_lanes"], {"lanes": lanes})
    write_json(TASK_ROOT / config["outputs"]["real_facilities"], {"facilities": facilities, "regions": regions})
    write_json(TASK_ROOT / config["outputs"]["resource_summary"], summary)
    print(summary)


if __name__ == "__main__":
    main()

"""Split parsed HD lanes into road segments.

Run after 02_parse_resources.py:
    py real_mine_reconstruction/scripts/03_build_real_road_segments.py
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json

EARTH_M_PER_DEG_LAT = 111_320.0


def meters_per_deg_lon(lat: float) -> float:
    return EARTH_M_PER_DEG_LAT * math.cos(math.radians(lat))


def distance_m(a: dict, b: dict) -> float:
    mean_lat = (a["y"] + b["y"]) / 2
    dx = (b["x"] - a["x"]) * meters_per_deg_lon(mean_lat)
    dy = (b["y"] - a["y"]) * EARTH_M_PER_DEG_LAT
    return math.hypot(dx, dy)


def interpolate(a: dict, b: dict, ratio: float) -> dict:
    return {
        "x": a["x"] + (b["x"] - a["x"]) * ratio,
        "y": a["y"] + (b["y"] - a["y"]) * ratio,
        "z": a.get("z", 0.0) + (b.get("z", 0.0) - a.get("z", 0.0)) * ratio,
    }


def split_polyline(points: list[dict], segment_length_m: float) -> list[tuple[dict, dict, float]]:
    """Split a polyline into approximately fixed-length segments.

    The HD map central curve is often sampled every ~1 m. We accumulate those
    short samples and emit one segment about every segment_length_m meters.
    """
    if len(points) < 2:
        return []
    result = []
    current_start = points[0]
    cursor = points[0]
    remaining_target = segment_length_m
    idx = 0
    while idx < len(points) - 1:
        next_point = points[idx + 1]
        leg_len = distance_m(cursor, next_point)
        if leg_len <= 1e-9:
            idx += 1
            cursor = next_point
            continue
        if leg_len >= remaining_target:
            ratio = remaining_target / leg_len
            cut = interpolate(cursor, next_point, ratio)
            result.append((current_start, cut, distance_m(current_start, cut)))
            current_start = cut
            cursor = cut
            remaining_target = segment_length_m
        else:
            remaining_target -= leg_len
            idx += 1
            cursor = next_point
    tail_len = distance_m(current_start, points[-1])
    if tail_len > 1.0:
        result.append((current_start, points[-1], tail_len))
    return result


def main() -> None:
    config = load_json(TASK_ROOT / "configs" / "real_data_config.json")
    lanes = load_json(TASK_ROOT / config["outputs"]["real_lanes"])["lanes"]
    segment_length_m = float(config["road_model"]["segment_length_m"])
    segments = []
    for lane in lanes:
        lane_uid = lane.get("uid") or lane.get("name")
        for idx, (p1, p2, length) in enumerate(split_polyline(lane["points"], segment_length_m)):
            dz = p2.get("z", 0.0) - p1.get("z", 0.0)
            grade_pct = 100 * dz / length if length else 0.0
            segments.append({
                "segment_id": f"{lane_uid}_S{idx:05d}",
                "lane_uid": lane_uid,
                "lane_name": lane.get("name"),
                "resource_type_id": lane.get("resource_type_id"),
                "temp_road": lane.get("temp_road"),
                "width": lane.get("width"),
                "direction": lane.get("direction"),
                "speed_limit": lane.get("speed_limit"),
                "x1": p1["x"], "y1": p1["y"], "z1": p1.get("z", 0.0),
                "x2": p2["x"], "y2": p2["y"], "z2": p2.get("z", 0.0),
                "distance_m": round(length, 3),
                "grade_ab_pct": round(grade_pct, 4),
                "grade_ba_pct": round(-grade_pct, 4),
            })
    write_json(TASK_ROOT / config["outputs"]["real_road_segments"], {"segments": segments})
    print(f"segments: {len(segments)}")


if __name__ == "__main__":
    main()


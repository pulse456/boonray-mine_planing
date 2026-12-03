"""Map-match a small GPS sample to real road segments using the grid index."""

from __future__ import annotations

import sys
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.spatial_index import SegmentSpatialIndex, direction_from_motion
from src.stream_json import iter_json_array, load_json, write_json


def main() -> None:
    config = load_json(TASK_ROOT / "configs" / "real_data_config.json")
    gps_dir = (TASK_ROOT / config["raw_data"]["gps_dir"]).resolve()
    segments = load_json(TASK_ROOT / config["outputs"]["real_road_segments"])["segments"]
    max_dist = float(config["map_matching"]["max_match_distance_m"])
    radius = float(config["map_matching"]["candidate_search_radius_m"])
    task_limit = int(config["sampling"]["gps_tasks_per_vehicle_for_inspection"])
    min_speed = float(config["map_matching"]["min_moving_speed_mps"])
    index = SegmentSpatialIndex(segments, grid_size_m=radius, search_radius_m=radius)
    matches = []
    for gps_file in sorted(gps_dir.glob("*.json"))[:2]:
        for task in iter_json_array(gps_file, limit=task_limit):
            prev_msg = None
            for msg in (task.get("rt_message") or [])[::10]:
                if msg.get("speed", 0) < min_speed:
                    prev_msg = msg
                    continue
                seg, dist, _ratio = index.nearest(msg["longitude"], msg["latitude"], max_dist)
                direction = direction_from_motion(prev_msg, msg, seg, index.ref_lat) if seg else None
                matches.append({
                    "sn": task.get("sn"),
                    "task_id": task.get("task_id"),
                    "task_type_id": task.get("task_type_id"),
                    "received_at": msg.get("received_at"),
                    "longitude": msg.get("longitude"),
                    "latitude": msg.get("latitude"),
                    "speed_mps": msg.get("speed"),
                    "soc": msg.get("soc"),
                    "odometer": msg.get("odometer"),
                    "matched_segment_id": seg.segment_id if seg else None,
                    "matched_lane_uid": seg.lane_uid if seg else None,
                    "direction": direction,
                    "match_distance_m": round(dist, 3) if dist is not None else None,
                })
                prev_msg = msg
    write_json(TASK_ROOT / config["outputs"]["matched_gps_sample"], {"matches": matches})
    matched = sum(1 for item in matches if item["matched_segment_id"])
    print(f"sample points: {len(matches)}, matched: {matched}")


if __name__ == "__main__":
    main()

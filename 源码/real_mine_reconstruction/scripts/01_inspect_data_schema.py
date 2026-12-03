"""Inspect GPS and resource data schemas without reading all GPS data.

Run from repository root:
    py real_mine_reconstruction/scripts/01_inspect_data_schema.py
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import iter_json_array, load_json, write_json


def read_config() -> dict:
    return load_json(TASK_ROOT / "configs" / "real_data_config.json")


def gps_file_summary(gps_path: Path, task_limit: int, source_dir: Path | None = None) -> dict:
    task_type_counter = Counter()
    point_keys = set()
    task_keys = set()
    lon = []
    lat = []
    alt = []
    speed = []
    examples = []
    for idx, task in enumerate(iter_json_array(gps_path, limit=task_limit)):
        task_keys.update(task.keys())
        task_type_counter[task.get("task_type_id")] += 1
        messages = task.get("rt_message") or []
        if messages:
            point_keys.update(messages[0].keys())
            for msg in messages[: min(len(messages), 300)]:
                for target, value in [
                    (lon, msg.get("longitude")),
                    (lat, msg.get("latitude")),
                    (alt, msg.get("altitude")),
                    (speed, msg.get("speed")),
                ]:
                    if isinstance(value, (int, float)):
                        target.append(value)
        if idx < 2:
            examples.append({
                "task_id": task.get("task_id"),
                "task_type_id": task.get("task_type_id"),
                "actual_start_time": task.get("actual_start_time"),
                "actual_end_time": task.get("actual_end_time"),
                "sn": task.get("sn"),
                "points": len(messages),
            })
    speed_values = [v for v in speed if isinstance(v, (int, float))]
    return {
        "file": gps_path.name,
        "source_dir": str(source_dir or gps_path.parent),
        "size_mb": round(gps_path.stat().st_size / 1024 / 1024, 2),
        "sampled_tasks": sum(task_type_counter.values()),
        "task_keys": sorted(task_keys),
        "point_keys": sorted(point_keys),
        "task_type_counts": dict(task_type_counter),
        "lon_range_sample": [min(lon), max(lon)] if lon else None,
        "lat_range_sample": [min(lat), max(lat)] if lat else None,
        "alt_range_sample": [min(alt), max(alt)] if alt else None,
        "speed_sample": {
            "min": min(speed_values) if speed_values else None,
            "median": statistics.median(speed_values) if speed_values else None,
            "max": max(speed_values) if speed_values else None,
        },
        "examples": examples,
    }


def resource_summary(resource_path: Path) -> dict:
    data = load_json(resource_path)
    type_counter = Counter()
    examples = {}
    filtered_lon = []
    filtered_lat = []
    for obj in data:
        values = list(obj.values())
        if len(values) < 4:
            continue
        name, resource_type, resource_type_id, payload = values[0], values[1], values[2], values[3]
        type_counter[(str(resource_type_id), str(resource_type))] += 1
        examples.setdefault((str(resource_type_id), str(resource_type)), str(name))
        if isinstance(payload, str) and payload.startswith("{"):
            nested = json.loads(payload)
            collect_lon_lat(nested, filtered_lon, filtered_lat)
    return {
        "resource_count": len(data),
        "type_counts": [
            {"resource_type_id": k[0], "resource_type": k[1], "count": v, "example_name": examples[k]}
            for k, v in type_counter.most_common()
        ],
        "filtered_lon_range": [min(filtered_lon), max(filtered_lon)] if filtered_lon else None,
        "filtered_lat_range": [min(filtered_lat), max(filtered_lat)] if filtered_lat else None,
        "filtered_geo_points": len(filtered_lon),
    }


def collect_lon_lat(obj, lon: list, lat: list) -> None:
    if isinstance(obj, dict):
        if isinstance(obj.get("x"), (int, float)) and isinstance(obj.get("y"), (int, float)):
            if 80 <= obj["x"] <= 100 and 40 <= obj["y"] <= 50:
                lon.append(obj["x"])
                lat.append(obj["y"])
        gps_points = obj.get("gpsPoints")
        if isinstance(gps_points, list):
            for idx in range(0, len(gps_points) - 2, 3):
                x, y = gps_points[idx], gps_points[idx + 1]
                if isinstance(x, (int, float)) and isinstance(y, (int, float)) and 80 <= x <= 100 and 40 <= y <= 50:
                    lon.append(x)
                    lat.append(y)
        for value in obj.values():
            collect_lon_lat(value, lon, lat)
    elif isinstance(obj, list):
        for value in obj:
            collect_lon_lat(value, lon, lat)


def main() -> None:
    config = read_config()
    raw_dirs = config["raw_data"].get("gps_dirs") or [config["raw_data"]["gps_dir"]]
    gps_dirs = [(TASK_ROOT / raw).resolve() for raw in raw_dirs]
    resource_file = (TASK_ROOT / config["raw_data"]["resource_file"]).resolve()
    task_limit = int(config["sampling"]["gps_tasks_per_vehicle_for_inspection"])
    report = {
        "gps_dirs": [str(path) for path in gps_dirs],
        "resource_file": str(resource_file),
        "gps_files": [
            gps_file_summary(path, task_limit, source_dir=gps_dir)
            for gps_dir in gps_dirs
            for path in sorted(gps_dir.glob("*.json"))
        ],
        "resources": resource_summary(resource_file),
    }
    out_path = TASK_ROOT / config["outputs"]["schema_report"]
    write_json(out_path, report)
    print(f"wrote {out_path}")
    print(f"gps files: {len(report['gps_files'])}, resources: {report['resources']['resource_count']}")


if __name__ == "__main__":
    main()

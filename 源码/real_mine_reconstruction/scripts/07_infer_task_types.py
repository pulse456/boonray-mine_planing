"""Infer task_type_id semantics from GPS traces and resource polygons.

The raw GPS tasks do not include a business dictionary for task_type_id.
This script builds evidence from:
  - start/end locations relative to known mine resources
  - low-speed dwell locations
  - duration, odometer, SOC and altitude deltas
  - task-type transition sequence per truck

Run from repository root:
    py real_mine_reconstruction/scripts/07_infer_task_types.py
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.spatial_index import M_PER_DEG_LAT, m_per_deg_lon, to_xy
from src.stream_json import iter_json_array, load_json, write_json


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
}

REGION_CATEGORY = {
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

CATEGORY_PRIORITY = {
    "loading_spot": 1,
    "loading_work_area": 2,
    "unloading_spot": 3,
    "dump_site": 4,
    "dump_work_area": 5,
    "battery_swap_position": 6,
    "battery_station": 7,
    "parking_lot": 8,
}


@dataclass(frozen=True)
class ResourceShape:
    idx: int
    uid: str | None
    name: str | None
    resource_type_id: int
    category: str
    points_xy: tuple[tuple[float, float], ...]
    bbox: tuple[float, float, float, float]
    centroid_xy: tuple[float, float]


class ResourceSpatialIndex:
    def __init__(self, resources: list[dict[str, Any]], ref_lat: float, grid_size_m: float = 80.0, pad_m: float = 60.0):
        self.ref_lat = ref_lat
        self.grid_size_m = float(grid_size_m)
        self.pad_m = float(pad_m)
        self.shapes = self._make_shapes(resources)
        self.cells: dict[tuple[int, int], list[int]] = defaultdict(list)
        self._build()

    def _cell(self, x: float, y: float) -> tuple[int, int]:
        return math.floor(x / self.grid_size_m), math.floor(y / self.grid_size_m)

    def _make_shapes(self, resources: list[dict[str, Any]]) -> list[ResourceShape]:
        shapes = []
        for item in resources:
            points = item.get("polygon") or []
            if len(points) < 3:
                continue
            rtype = int(item.get("resource_type_id", -1))
            category = RESOURCE_CATEGORY.get(rtype) or REGION_CATEGORY.get(rtype) or f"type_{rtype}"
            xy = tuple(to_xy(float(p["x"]), float(p["y"]), self.ref_lat) for p in points if "x" in p and "y" in p)
            if len(xy) < 3:
                continue
            xs = [p[0] for p in xy]
            ys = [p[1] for p in xy]
            shapes.append(
                ResourceShape(
                    idx=len(shapes),
                    uid=item.get("uid"),
                    name=item.get("name"),
                    resource_type_id=rtype,
                    category=category,
                    points_xy=xy,
                    bbox=(min(xs), min(ys), max(xs), max(ys)),
                    centroid_xy=(sum(xs) / len(xs), sum(ys) / len(ys)),
                )
            )
        return shapes

    def _build(self) -> None:
        for shape in self.shapes:
            min_x, min_y, max_x, max_y = shape.bbox
            c1 = self._cell(min_x - self.pad_m, min_y - self.pad_m)
            c2 = self._cell(max_x + self.pad_m, max_y + self.pad_m)
            for cx in range(c1[0], c2[0] + 1):
                for cy in range(c1[1], c2[1] + 1):
                    self.cells[(cx, cy)].append(shape.idx)

    def classify(self, lon: float, lat: float, max_distance_m: float = 60.0) -> dict[str, Any]:
        x, y = to_xy(lon, lat, self.ref_lat)
        cx, cy = self._cell(x, y)
        radius_cells = max(1, math.ceil(max_distance_m / self.grid_size_m))
        seen: set[int] = set()
        matches = []
        for ix in range(cx - radius_cells, cx + radius_cells + 1):
            for iy in range(cy - radius_cells, cy + radius_cells + 1):
                for idx in self.cells.get((ix, iy), []):
                    if idx in seen:
                        continue
                    seen.add(idx)
                    shape = self.shapes[idx]
                    dist = point_to_polygon_distance(x, y, shape.points_xy)
                    inside = point_in_polygon(x, y, shape.points_xy)
                    if inside or dist <= max_distance_m:
                        matches.append({
                            "category": shape.category,
                            "resource_type_id": shape.resource_type_id,
                            "uid": shape.uid,
                            "name": shape.name,
                            "inside": inside,
                            "distance_m": 0.0 if inside else round(dist, 3),
                        })
        if not matches:
            return {"category": "road_or_unknown", "matches": []}
        matches.sort(key=lambda item: (0 if item["inside"] else 1, CATEGORY_PRIORITY.get(item["category"], 99), item["distance_m"]))
        return {"category": matches[0]["category"], "matches": matches[:5]}


def point_in_polygon(x: float, y: float, polygon: tuple[tuple[float, float], ...]) -> bool:
    inside = False
    j = len(polygon) - 1
    for i, (xi, yi) in enumerate(polygon):
        xj, yj = polygon[j]
        if (yi > y) != (yj > y):
            cross_x = (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi
            if x < cross_x:
                inside = not inside
        j = i
    return inside


def point_to_polygon_distance(x: float, y: float, polygon: tuple[tuple[float, float], ...]) -> float:
    best = float("inf")
    prev = polygon[-1]
    for current in polygon:
        best = min(best, point_to_segment_distance(x, y, prev, current))
        prev = current
    return best


def point_to_segment_distance(px: float, py: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    ax, ay = a
    bx, by = b
    vx = bx - ax
    vy = by - ay
    wx = px - ax
    wy = py - ay
    denom = vx * vx + vy * vy
    ratio = 0.0 if denom == 0 else max(0.0, min(1.0, (wx * vx + wy * vy) / denom))
    cx = ax + ratio * vx
    cy = ay + ratio * vy
    return math.hypot(px - cx, py - cy)


def parse_time(value: str | None) -> float | None:
    if not value:
        return None
    try:
        from datetime import datetime

        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return None


def median_or_none(values: list[float]) -> float | None:
    return round(statistics.median(values), 4) if values else None


def mean_or_none(values: list[float]) -> float | None:
    return round(statistics.mean(values), 4) if values else None


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * q)))
    return round(ordered[idx], 4)


def compact_counter(counter: Counter, limit: int = 12) -> dict[str, int]:
    return {str(key): int(value) for key, value in counter.most_common(limit)}


def classify_msg(locator: ResourceSpatialIndex, msg: dict[str, Any], buffer_m: float) -> str:
    lon = msg.get("longitude")
    lat = msg.get("latitude")
    if not isinstance(lon, (int, float)) or not isinstance(lat, (int, float)):
        return "invalid"
    return locator.classify(float(lon), float(lat), max_distance_m=buffer_m)["category"]


def task_metrics(task: dict[str, Any], locator: ResourceSpatialIndex, buffer_m: float, slow_stride: int) -> dict[str, Any] | None:
    messages = task.get("rt_message") or []
    if len(messages) < 2:
        return None
    first = messages[0]
    last = messages[-1]
    type_id = str(task.get("task_type_id"))
    start_ts = parse_time(task.get("actual_start_time"))
    end_ts = parse_time(task.get("actual_end_time"))
    duration_min = (end_ts - start_ts) / 60.0 if start_ts and end_ts and end_ts >= start_ts else None

    start_category = classify_msg(locator, first, buffer_m)
    end_category = classify_msg(locator, last, buffer_m)

    speeds = [float(msg["speed"]) for msg in messages if isinstance(msg.get("speed"), (int, float))]
    moving_speeds = [value for value in speeds if value >= 0.5]
    slow_categories: Counter = Counter()
    slow_seen = 0
    for msg in messages:
        speed = msg.get("speed")
        if not isinstance(speed, (int, float)) or speed >= 0.5:
            continue
        slow_seen += 1
        if slow_seen % max(1, slow_stride) == 0:
            slow_categories[classify_msg(locator, msg, buffer_m)] += 1

    soc0, soc1 = first.get("soc"), last.get("soc")
    odo0, odo1 = first.get("odometer"), last.get("odometer")
    alt0, alt1 = first.get("altitude"), last.get("altitude")
    soc_delta = soc1 - soc0 if isinstance(soc0, (int, float)) and isinstance(soc1, (int, float)) else None
    odo_delta = odo1 - odo0 if isinstance(odo0, (int, float)) and isinstance(odo1, (int, float)) else None
    alt_delta = alt1 - alt0 if isinstance(alt0, (int, float)) and isinstance(alt1, (int, float)) else None
    soc_drop_per_km = None
    if isinstance(soc_delta, (int, float)) and isinstance(odo_delta, (int, float)) and odo_delta > 0.05 and soc_delta < 0:
        soc_drop_per_km = -soc_delta / odo_delta

    return {
        "task_id": task.get("task_id"),
        "sn": task.get("sn"),
        "task_type_id": type_id,
        "start_time": task.get("actual_start_time"),
        "end_time": task.get("actual_end_time"),
        "duration_min": duration_min,
        "point_count": len(messages),
        "start_category": start_category,
        "end_category": end_category,
        "route_category": f"{start_category}->{end_category}",
        "dominant_slow_category": slow_categories.most_common(1)[0][0] if slow_categories else "none",
        "slow_category_counts": dict(slow_categories),
        "soc_delta_pct": soc_delta,
        "odometer_delta": odo_delta,
        "altitude_delta_m": alt_delta,
        "soc_drop_pct_per_km": soc_drop_per_km,
        "speed_mps_mean_moving": statistics.mean(moving_speeds) if moving_speeds else None,
        "speed_mps_p85_moving": pct(moving_speeds, 0.85),
    }


def infer_label(type_id: str, summary: dict[str, Any]) -> dict[str, Any]:
    route_counts = summary["route_counts"]
    start_counts = summary["start_category_counts"]
    end_counts = summary["end_category_counts"]
    slow_counts = summary["dominant_slow_category_counts"]
    top_route = next(iter(route_counts), "")
    top_start = next(iter(start_counts), "")
    top_end = next(iter(end_counts), "")
    top_slow = next(iter(slow_counts), "")
    mean_energy = summary.get("soc_drop_pct_per_km_mean")

    evidence = []
    label = "unknown"
    confidence = "low"

    if "loading" in top_start and ("dump" in top_end or "unloading" in top_end):
        label = "loaded_haul"
        confidence = "medium"
        evidence.append("most common route starts near loading resource and ends near dump/unloading resource")
    elif ("dump" in top_start or "unloading" in top_start) and "loading" in top_end:
        label = "empty_return_to_loader"
        confidence = "medium"
        evidence.append("most common route starts near dump/unloading resource and ends near loading resource")
    elif "battery" in top_start or "battery" in top_end or "battery" in top_slow:
        label = "battery_service_or_access"
        confidence = "medium"
        evidence.append("task frequently touches battery station/swap position")
    elif "parking" in top_start or "parking" in top_end:
        label = "parking_departure_or_return"
        confidence = "medium"
        evidence.append("task frequently touches parking lot")

    if mean_energy is not None and mean_energy >= 2.0:
        evidence.append("SOC drop per km is much higher than other types, consistent with loaded/uphill/auxiliary-heavy movement")
        if label == "unknown":
            label = "high_energy_transport_leg"
            confidence = "low"
    elif mean_energy is not None and mean_energy < 1.0:
        evidence.append("SOC drop per km is relatively low")

    return {
        "task_type_id": type_id,
        "inferred_label": label,
        "confidence": confidence,
        "top_route": top_route,
        "top_start_category": top_start,
        "top_end_category": top_end,
        "top_slow_category": top_slow,
        "evidence": evidence,
        "needs_business_confirmation": True,
    }


def resolve_gps_dirs(config: dict[str, Any], gps_dirs: list[str] | None) -> list[Path]:
    raw_dirs = gps_dirs or config["raw_data"].get("gps_dirs") or [config["raw_data"]["gps_dir"]]
    resolved = []
    for raw in raw_dirs:
        path = Path(raw)
        if not path.is_absolute():
            cwd_path = Path.cwd() / path
            path = cwd_path if cwd_path.exists() else TASK_ROOT / path
        resolved.append(path.resolve())
    return resolved


def build_report(
    max_files: int | None,
    max_tasks_per_file: int | None,
    buffer_m: float,
    slow_stride: int,
    gps_dirs: list[str] | None = None,
) -> dict[str, Any]:
    config = load_json(TASK_ROOT / "configs" / "real_data_config.json")
    resolved_gps_dirs = resolve_gps_dirs(config, gps_dirs)
    resource_data = load_json(TASK_ROOT / config["outputs"]["real_facilities"])
    segments = load_json(TASK_ROOT / config["outputs"]["real_road_segments"])["segments"]
    ref_lat = sum(float(seg["y1"]) + float(seg["y2"]) for seg in segments) / max(1, len(segments) * 2)
    resources = (resource_data.get("facilities") or []) + (resource_data.get("regions") or [])
    locator = ResourceSpatialIndex(resources, ref_lat=ref_lat, grid_size_m=max(40.0, buffer_m), pad_m=buffer_m)

    gps_files = [
        (gps_dir, path)
        for gps_dir in resolved_gps_dirs
        for path in sorted(gps_dir.glob("*.json"))
    ]
    if max_files is not None:
        gps_files = gps_files[:max_files]

    started = time.time()
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    transitions: Counter = Counter()
    file_reports = []
    seen_tasks: set[tuple[str, str]] = set()
    previous_type_by_sn: dict[str, str] = {}
    global_start: str | None = None
    global_end: str | None = None
    duplicate_tasks = 0

    for gps_dir, gps_file in gps_files:
        file_counter = Counter()
        file_start: str | None = None
        file_end: str | None = None
        for task in iter_json_array(gps_file, limit=max_tasks_per_file):
            task_key = (str(task.get("sn") or gps_file.stem), str(task.get("task_id")))
            if task_key in seen_tasks:
                file_counter["duplicate_tasks_skipped"] += 1
                duplicate_tasks += 1
                continue
            seen_tasks.add(task_key)
            start_value = task.get("actual_start_time")
            end_value = task.get("actual_end_time")
            if isinstance(start_value, str):
                file_start = start_value if file_start is None else min(file_start, start_value)
                global_start = start_value if global_start is None else min(global_start, start_value)
            if isinstance(end_value, str):
                file_end = end_value if file_end is None else max(file_end, end_value)
                global_end = end_value if global_end is None else max(global_end, end_value)
            metrics = task_metrics(task, locator, buffer_m=buffer_m, slow_stride=slow_stride)
            if not metrics:
                continue
            by_type[metrics["task_type_id"]].append(metrics)
            file_counter[metrics["task_type_id"]] += 1
            sn = str(metrics.get("sn") or gps_file.stem)
            previous_type = previous_type_by_sn.get(sn)
            if previous_type is not None:
                transitions[f"{previous_type}->{metrics['task_type_id']}"] += 1
            previous_type_by_sn[sn] = metrics["task_type_id"]
        file_reports.append({
            "file": gps_file.name,
            "source_dir": str(gps_dir),
            "start_time_min": file_start,
            "end_time_max": file_end,
            "task_type_counts": dict(file_counter),
        })

    summaries = {}
    for type_id, items in sorted(by_type.items()):
        duration = [item["duration_min"] for item in items if isinstance(item["duration_min"], (int, float))]
        odo = [item["odometer_delta"] for item in items if isinstance(item["odometer_delta"], (int, float))]
        alt = [item["altitude_delta_m"] for item in items if isinstance(item["altitude_delta_m"], (int, float))]
        soc_drop = [-item["soc_delta_pct"] for item in items if isinstance(item["soc_delta_pct"], (int, float)) and item["soc_delta_pct"] < 0]
        soc_per_km = [item["soc_drop_pct_per_km"] for item in items if isinstance(item["soc_drop_pct_per_km"], (int, float))]
        moving_speed = [item["speed_mps_mean_moving"] * 3.6 for item in items if isinstance(item["speed_mps_mean_moving"], (int, float))]
        start_counts = Counter(item["start_category"] for item in items)
        end_counts = Counter(item["end_category"] for item in items)
        route_counts = Counter(item["route_category"] for item in items)
        slow_counts = Counter(item["dominant_slow_category"] for item in items)
        summaries[type_id] = {
            "task_count": len(items),
            "duration_min_mean": mean_or_none(duration),
            "duration_min_p50": median_or_none(duration),
            "duration_min_p85": pct(duration, 0.85),
            "odometer_delta_mean": mean_or_none(odo),
            "odometer_delta_p50": median_or_none(odo),
            "soc_drop_pct_mean": mean_or_none(soc_drop),
            "soc_drop_pct_per_km_mean": mean_or_none(soc_per_km),
            "soc_drop_pct_per_km_p50": median_or_none(soc_per_km),
            "altitude_delta_m_mean": mean_or_none(alt),
            "altitude_delta_m_p50": median_or_none(alt),
            "moving_speed_kmh_mean": mean_or_none(moving_speed),
            "start_category_counts": compact_counter(start_counts),
            "end_category_counts": compact_counter(end_counts),
            "route_counts": compact_counter(route_counts),
            "dominant_slow_category_counts": compact_counter(slow_counts),
            "examples": items[:5],
        }

    inferred = [infer_label(type_id, summaries[type_id]) for type_id in sorted(summaries)]
    return {
        "metadata": {
            "generated_at_epoch": time.time(),
            "elapsed_sec": round(time.time() - started, 3),
            "gps_files_processed": len(gps_files),
            "source_gps_dirs": [str(path) for path in resolved_gps_dirs],
            "task_count_unique": len(seen_tasks),
            "duplicate_tasks_skipped": duplicate_tasks,
            "start_time_min": global_start,
            "end_time_max": global_end,
            "max_tasks_per_file": max_tasks_per_file,
            "resource_buffer_m": buffer_m,
            "slow_point_stride": slow_stride,
            "note": "Inference is data-driven and should be confirmed with dispatch/business dictionary when available.",
        },
        "file_reports": file_reports,
        "task_type_summary": summaries,
        "transition_counts": compact_counter(transitions, limit=30),
        "inferred_task_type_mapping": inferred,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-files", type=int, default=None)
    parser.add_argument("--max-tasks-per-file", type=int, default=None)
    parser.add_argument("--buffer-m", type=float, default=60.0)
    parser.add_argument("--slow-stride", type=int, default=10)
    parser.add_argument("--gps-dir", action="append", default=None)
    parser.add_argument("--output", default="outputs/task_type_inference.json")
    args = parser.parse_args()
    report = build_report(
        args.max_files,
        args.max_tasks_per_file,
        args.buffer_m,
        args.slow_stride,
        gps_dirs=args.gps_dir,
    )
    output = Path(args.output)
    if not output.is_absolute():
        output = TASK_ROOT / output
    write_json(output, report)
    print(json.dumps(report["inferred_task_type_mapping"], ensure_ascii=False, indent=2))
    print(f"wrote {output}; elapsed_sec={report['metadata']['elapsed_sec']}")


if __name__ == "__main__":
    main()


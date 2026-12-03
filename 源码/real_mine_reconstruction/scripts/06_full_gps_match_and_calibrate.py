"""Full GPS processing with a grid spatial index.

This script streams all GPS task files and aggregates matched moving points. It
intentionally does not write every matched GPS point, because that output would
be very large. It writes compact segment-level speed statistics plus a small
sample for QA.

Run from repository root:
    py real_mine_reconstruction/scripts/06_full_gps_match_and_calibrate.py
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.spatial_index import SegmentSpatialIndex, direction_from_motion
from src.stream_json import iter_json_array, load_json, write_json


@dataclass
class SpeedAgg:
    count: int = 0
    sum_speed: float = 0.0
    min_speed: float = float("inf")
    max_speed: float = 0.0
    hist: list[int] = field(default_factory=lambda: [0] * 81)  # 0..80 km/h
    grade_sum: float = 0.0
    distance_sum: float = 0.0
    match_distance_sum: float = 0.0

    def add(self, speed_kmh: float, grade_pct: float, distance_m: float, match_distance_m: float) -> None:
        self.count += 1
        self.sum_speed += speed_kmh
        self.min_speed = min(self.min_speed, speed_kmh)
        self.max_speed = max(self.max_speed, speed_kmh)
        bin_idx = int(max(0, min(len(self.hist) - 1, round(speed_kmh))))
        self.hist[bin_idx] += 1
        self.grade_sum += grade_pct
        self.distance_sum += distance_m
        self.match_distance_sum += match_distance_m

    def percentile(self, q: float) -> float:
        if self.count <= 0:
            return 0.0
        target = max(1, math.ceil(self.count * q))
        seen = 0
        for idx, value in enumerate(self.hist):
            seen += value
            if seen >= target:
                return float(idx)
        return float(len(self.hist) - 1)

    def to_row(self, key: tuple[str, str, str, str, str], min_samples: int = 1) -> dict[str, Any] | None:
        if self.count < min_samples:
            return None
        segment_id, lane_uid, direction, task_type, payload_state = key
        return {
            "segment_id": segment_id,
            "lane_uid": lane_uid,
            "direction": direction,
            "task_type_id": task_type,
            "truck_type": "unknown",
            "payload_state": payload_state,
            "sample_count": self.count,
            "speed_kmh_mean": round(self.sum_speed / self.count, 3),
            "speed_kmh_min": round(self.min_speed, 3),
            "speed_kmh_max": round(self.max_speed, 3),
            "speed_kmh_p50": round(self.percentile(0.50), 3),
            "speed_kmh_p85": round(self.percentile(0.85), 3),
            "speed_kmh_p95": round(self.percentile(0.95), 3),
            "grade_pct_mean": round(self.grade_sum / self.count, 4),
            "segment_distance_m_mean": round(self.distance_sum / self.count, 3),
            "match_distance_m_mean": round(self.match_distance_sum / self.count, 3),
            "energy_status": "speed_calibrated_only_soc_requires_trip_level_allocation",
        }


def payload_state_from_task(task_type_id: Any) -> str:
    # The business semantics of 101/102/103/104 still need confirmation.
    # Keep the mapping conservative until task records are decoded.
    return "unknown_payload"


def task_delta(task: dict[str, Any]) -> dict[str, Any] | None:
    messages = task.get("rt_message") or []
    if len(messages) < 2:
        return None
    first = messages[0]
    last = messages[-1]
    soc0, soc1 = first.get("soc"), last.get("soc")
    odo0, odo1 = first.get("odometer"), last.get("odometer")
    if not all(isinstance(v, (int, float)) for v in [soc0, soc1, odo0, odo1]):
        return None
    odo_delta = odo1 - odo0
    soc_delta = soc1 - soc0
    return {
        "task_type_id": str(task.get("task_type_id")),
        "soc_delta_pct": soc_delta,
        "odometer_delta": odo_delta,
        "soc_drop_pct": -soc_delta,
        "valid_for_energy": odo_delta > 0.05 and soc_delta < 0,
    }


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * q)))
    return ordered[idx]


def summarize_task_energy(task_energy: dict[str, list[dict[str, float]]]) -> list[dict[str, Any]]:
    rows = []
    for task_type, items in sorted(task_energy.items()):
        valid = [item for item in items if item["valid_for_energy"]]
        soc_per_km = [item["soc_drop_pct"] / item["odometer_delta"] for item in valid if item["odometer_delta"] > 0]
        rows.append({
            "task_type_id": task_type,
            "task_count": len(items),
            "valid_energy_task_count": len(valid),
            "soc_drop_pct_per_km_mean": round(statistics.mean(soc_per_km), 4) if soc_per_km else None,
            "soc_drop_pct_per_km_p50": round(statistics.median(soc_per_km), 4) if soc_per_km else None,
            "soc_drop_pct_per_km_p85": round(pct(soc_per_km, 0.85), 4) if soc_per_km else None,
        })
    return rows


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


def output_path(outputs: dict[str, str], key: str, output_dir: Path | None) -> Path:
    if output_dir is None:
        return TASK_ROOT / outputs[key]
    return output_dir / Path(outputs[key]).name


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * 6_371_000.0 * math.asin(math.sqrt(h))


def process_full(
    max_files: int | None = None,
    max_tasks_per_file: int | None = None,
    progress_every: int = 200_000,
    gps_dirs: list[str] | None = None,
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    config = load_json(TASK_ROOT / "configs" / "real_data_config.json")
    resolved_gps_dirs = resolve_gps_dirs(config, gps_dirs)
    resolved_output_dir = Path(output_dir).resolve() if output_dir is not None else None
    segments = load_json(TASK_ROOT / config["outputs"]["real_road_segments"])["segments"]
    segment_by_id = {str(item["segment_id"]): item for item in segments}
    max_dist = float(config["map_matching"]["max_match_distance_m"])
    radius = float(config["map_matching"]["candidate_search_radius_m"])
    min_speed = float(config["map_matching"]["min_moving_speed_mps"])
    min_samples = int(config["calibration"].get("min_segment_samples", 20))
    outputs = config["outputs"]

    started = time.time()
    print(f"building spatial index for {len(segments)} segments...")
    index = SegmentSpatialIndex(segments, grid_size_m=radius, search_radius_m=radius)
    print(f"index cells: {len(index.cells)}")

    stats: dict[tuple[str, str, str, str, str], SpeedAgg] = defaultdict(SpeedAgg)
    task_energy: dict[str, list[dict[str, float]]] = defaultdict(list)
    file_reports = []
    qa_sample = []
    unmatched_qa_sample = []
    counters = Counter()
    distance_bins = Counter()
    unmatched_cells: dict[tuple[int, int], dict[str, Any]] = {}
    unmatched_transition_counts: Counter = Counter()
    transition_counts: Counter = Counter()
    matched_segment_ids: set[str] = set()
    matched_directed_segments: set[tuple[str, str]] = set()
    seen_tasks: set[tuple[str, str]] = set()
    gps_files = [
        (gps_dir, path)
        for gps_dir in resolved_gps_dirs
        for path in sorted(gps_dir.glob("*.json"))
    ]
    if max_files is not None:
        gps_files = gps_files[:max_files]

    for file_idx, (gps_dir, gps_file) in enumerate(gps_files, 1):
        file_counter = Counter()
        file_started = time.time()
        for task in iter_json_array(gps_file, limit=max_tasks_per_file):
            task_key = (str(task.get("sn") or gps_file.stem), str(task.get("task_id")))
            if task_key in seen_tasks:
                counters["duplicate_tasks_skipped"] += 1
                file_counter["duplicate_tasks_skipped"] += 1
                continue
            seen_tasks.add(task_key)
            counters["tasks"] += 1
            file_counter["tasks"] += 1
            energy = task_delta(task)
            if energy:
                task_energy[energy["task_type_id"]].append(energy)
            prev_msg = None
            prev_matched: tuple[str, str] | None = None
            prev_unmatched_cell: tuple[int, int] | None = None
            for msg in task.get("rt_message") or []:
                counters["points"] += 1
                file_counter["points"] += 1
                speed = msg.get("speed")
                lon = msg.get("longitude")
                lat = msg.get("latitude")
                if not isinstance(speed, (int, float)) or not isinstance(lon, (int, float)) or not isinstance(lat, (int, float)):
                    prev_msg = msg
                    prev_matched = None
                    prev_unmatched_cell = None
                    counters["invalid_points"] += 1
                    continue
                if speed < min_speed:
                    prev_msg = msg
                    prev_matched = None
                    prev_unmatched_cell = None
                    counters["low_speed_points"] += 1
                    file_counter["low_speed_points"] += 1
                    continue
                counters["moving_points"] += 1
                file_counter["moving_points"] += 1
                seg, dist, ratio = index.nearest(lon, lat, max_dist)
                if not seg:
                    counters["unmatched_points"] += 1
                    file_counter["unmatched_points"] += 1
                    cell_size_deg_lat = 30.0 / 111_320.0
                    cell_size_deg_lon = 30.0 / (111_320.0 * max(0.1, math.cos(math.radians(lat))))
                    cell_key = (math.floor(lon / cell_size_deg_lon), math.floor(lat / cell_size_deg_lat))
                    cell = unmatched_cells.setdefault(
                        cell_key,
                        {
                            "count": 0,
                            "lon_sum": 0.0,
                            "lat_sum": 0.0,
                            "speed_mps_sum": 0.0,
                            "task_type_counts": Counter(),
                        },
                    )
                    cell["count"] += 1
                    cell["lon_sum"] += lon
                    cell["lat_sum"] += lat
                    cell["speed_mps_sum"] += speed
                    cell["task_type_counts"][str(task.get("task_type_id"))] += 1
                    if prev_unmatched_cell is not None and prev_unmatched_cell != cell_key:
                        unmatched_transition_counts[(prev_unmatched_cell, cell_key)] += 1
                    prev_unmatched_cell = cell_key
                    if len(unmatched_qa_sample) < 5000:
                        unmatched_qa_sample.append({
                            "sn": task.get("sn"),
                            "task_id": task.get("task_id"),
                            "task_type_id": task.get("task_type_id"),
                            "received_at": msg.get("received_at"),
                            "longitude": lon,
                            "latitude": lat,
                            "speed_mps": speed,
                        })
                    prev_msg = msg
                    prev_matched = None
                    continue
                direction = direction_from_motion(prev_msg, msg, seg, index.ref_lat)
                prev_unmatched_cell = None
                grade = seg.grade_ab_pct if direction != "ba" else seg.grade_ba_pct
                payload_state = payload_state_from_task(task.get("task_type_id"))
                key = (seg.segment_id, str(seg.lane_uid), direction, str(task.get("task_type_id")), payload_state)
                stats[key].add(speed * 3.6, grade, seg.distance_m, float(dist or 0.0))
                counters["matched_points"] += 1
                file_counter["matched_points"] += 1
                matched_segment_ids.add(seg.segment_id)
                matched_directed_segments.add((seg.segment_id, direction))
                current_matched = (seg.segment_id, direction)
                if prev_matched is not None and prev_matched != current_matched:
                    transition_counts[(prev_matched[0], prev_matched[1], current_matched[0], current_matched[1])] += 1
                prev_matched = current_matched
                distance_bins[int(min(100, dist or 0))] += 1
                if len(qa_sample) < 5000:
                    qa_sample.append({
                        "sn": task.get("sn"),
                        "task_id": task.get("task_id"),
                        "task_type_id": task.get("task_type_id"),
                        "received_at": msg.get("received_at"),
                        "longitude": lon,
                        "latitude": lat,
                        "speed_mps": speed,
                        "soc": msg.get("soc"),
                        "odometer": msg.get("odometer"),
                        "segment_id": seg.segment_id,
                        "lane_uid": seg.lane_uid,
                        "direction": direction,
                        "match_distance_m": round(float(dist or 0.0), 3),
                    })
                prev_msg = msg
                if counters["points"] % progress_every == 0:
                    elapsed = time.time() - started
                    rate = counters["points"] / max(elapsed, 1e-9)
                    print(
                        f"progress points={counters['points']:,} matched={counters['matched_points']:,} "
                        f"moving={counters['moving_points']:,} rate={rate:,.0f} pts/s"
                    )
        file_reports.append({
            "file": gps_file.name,
            "source_dir": str(gps_dir),
            "elapsed_sec": round(time.time() - file_started, 3),
            **dict(file_counter),
        })
        print(f"finished {file_idx}/{len(gps_files)} {gps_file.name}: {dict(file_counter)}")

    rows = []
    for key, agg in stats.items():
        row = agg.to_row(key, min_samples=min_samples)
        if row:
            rows.append(row)
    rows.sort(key=lambda item: item["sample_count"], reverse=True)
    table = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "source_gps_dirs": [str(path) for path in resolved_gps_dirs],
            "source_segments": outputs["real_road_segments"],
            "speed_unit_source": "mps",
            "speed_unit_output": "kmh",
            "min_segment_samples": min_samples,
            "payload_state_note": "payload_state is unknown until task semantics and load/unload regions are decoded",
        },
        "rows": rows,
        "task_energy_summary": summarize_task_energy(task_energy),
    }
    transition_rows = []
    for (from_sid, from_direction, to_sid, to_direction), count in transition_counts.items():
        from_seg = segment_by_id[from_sid]
        to_seg = segment_by_id[to_sid]
        from_xy = (
            (float(from_seg["x2"]), float(from_seg["y2"]))
            if from_direction == "ab"
            else (float(from_seg["x1"]), float(from_seg["y1"]))
        )
        to_xy = (
            (float(to_seg["x1"]), float(to_seg["y1"]))
            if to_direction == "ab"
            else (float(to_seg["x2"]), float(to_seg["y2"]))
        )
        transition_rows.append({
            "from_segment_id": from_sid,
            "from_direction": from_direction,
            "from_lane_uid": str(from_seg.get("lane_uid")),
            "to_segment_id": to_sid,
            "to_direction": to_direction,
            "to_lane_uid": str(to_seg.get("lane_uid")),
            "count": count,
            "endpoint_gap_m": round(haversine_m(from_xy[0], from_xy[1], to_xy[0], to_xy[1]), 3),
        })
    transition_rows.sort(key=lambda item: item["count"], reverse=True)
    unmatched_clusters = []
    unmatched_centroids: dict[tuple[int, int], tuple[float, float]] = {}
    for cell_key, cell in unmatched_cells.items():
        count = int(cell["count"])
        longitude = cell["lon_sum"] / count
        latitude = cell["lat_sum"] / count
        unmatched_centroids[cell_key] = (longitude, latitude)
        unmatched_clusters.append({
            "count": count,
            "longitude": round(longitude, 7),
            "latitude": round(latitude, 7),
            "speed_mps_mean": round(cell["speed_mps_sum"] / count, 3),
            "task_type_counts": dict(cell["task_type_counts"]),
        })
    unmatched_clusters.sort(key=lambda item: item["count"], reverse=True)
    unmatched_corridor_edges = []
    for (from_cell, to_cell), count in unmatched_transition_counts.items():
        from_xy = unmatched_centroids.get(from_cell)
        to_xy = unmatched_centroids.get(to_cell)
        if not from_xy or not to_xy:
            continue
        distance = haversine_m(from_xy[0], from_xy[1], to_xy[0], to_xy[1])
        if count < 20 or distance > 90.0:
            continue
        unmatched_corridor_edges.append({
            "count": count,
            "from_longitude": round(from_xy[0], 7),
            "from_latitude": round(from_xy[1], 7),
            "to_longitude": round(to_xy[0], 7),
            "to_latitude": round(to_xy[1], 7),
            "distance_m": round(distance, 3),
        })
    unmatched_corridor_edges.sort(key=lambda item: item["count"], reverse=True)
    topology = {
        "metadata": {
            "generated_at_epoch": time.time(),
            "source_gps_dirs": [str(path) for path in resolved_gps_dirs],
            "static_segment_count": len(segments),
            "matched_segment_count": len(matched_segment_ids),
            "matched_segment_coverage": round(len(matched_segment_ids) / max(1, len(segments)), 6),
            "matched_directed_segment_count": len(matched_directed_segments),
            "transition_count": len(transition_rows),
            "candidate_cross_lane_connector_rule": "count>=20 and 18m<endpoint_gap_m<=60m",
            "unmatched_corridor_rule": "consecutive unmatched 30m cells, count>=20 and edge distance<=90m",
        },
        "observed_transitions": transition_rows,
        "candidate_cross_lane_connectors": [
            item
            for item in transition_rows
            if item["count"] >= 20
            and item["from_lane_uid"] != item["to_lane_uid"]
            and 18.0 < item["endpoint_gap_m"] <= 60.0
        ],
        "unmatched_clusters_top5000": unmatched_clusters[:5000],
        "unmatched_corridor_edges": unmatched_corridor_edges,
    }
    summary = {
        "elapsed_sec": round(time.time() - started, 3),
        "files": file_reports,
        "counters": dict(counters),
        "matched_rate_over_moving": round(counters["matched_points"] / counters["moving_points"], 6) if counters["moving_points"] else None,
        "matched_rate_over_all_points": round(counters["matched_points"] / counters["points"], 6) if counters["points"] else None,
        "aggregated_keys": len(stats),
        "output_rows_after_min_samples": len(rows),
        "matched_segment_count": len(matched_segment_ids),
        "matched_segment_coverage": round(len(matched_segment_ids) / max(1, len(segments)), 6),
        "matched_directed_segment_count": len(matched_directed_segments),
        "observed_transition_count": len(transition_rows),
        "candidate_cross_lane_connector_count": len(topology["candidate_cross_lane_connectors"]),
        "unmatched_corridor_edge_count": len(unmatched_corridor_edges),
        "match_distance_histogram_m_floor": dict(sorted(distance_bins.items())),
    }
    write_json(output_path(outputs, "energy_speed_table_full", resolved_output_dir), table)
    write_json(output_path(outputs, "full_match_summary", resolved_output_dir), summary)
    write_json(output_path(outputs, "matched_gps_full_sample", resolved_output_dir), {
        "matches": qa_sample,
        "unmatched": unmatched_qa_sample,
    })
    topology_path = (
        TASK_ROOT / "outputs" / "gps_observed_topology.json"
        if resolved_output_dir is None
        else resolved_output_dir / "gps_observed_topology.json"
    )
    write_json(topology_path, topology)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-files", type=int, default=None)
    parser.add_argument("--max-tasks-per-file", type=int, default=None)
    parser.add_argument("--progress-every", type=int, default=200_000)
    parser.add_argument(
        "--gps-dir",
        action="append",
        default=None,
        help="GPS directory; repeat to combine multiple periods with task-id deduplication.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional versioned output directory. Defaults to the active outputs directory.",
    )
    args = parser.parse_args()
    summary = process_full(
        args.max_files,
        args.max_tasks_per_file,
        args.progress_every,
        gps_dirs=args.gps_dir,
        output_dir=args.output_dir,
    )
    print(json.dumps(summary["counters"], ensure_ascii=False, indent=2))
    print(f"elapsed_sec={summary['elapsed_sec']}, output_rows={summary['output_rows_after_min_samples']}")


if __name__ == "__main__":
    main()

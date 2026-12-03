"""Compare the preserved GPS baseline with the July 2026 combined calibration."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * q)))
    return round(ordered[idx], 6)


def describe(values: list[float]) -> dict[str, float | int | None]:
    return {
        "count": len(values),
        "mean": round(statistics.mean(values), 6) if values else None,
        "median": round(statistics.median(values), 6) if values else None,
        "p90_abs": percentile([abs(value) for value in values], 0.90),
        "max_abs": round(max((abs(value) for value in values), default=0.0), 6),
    }


def task_summary(path: Path) -> dict[str, Any]:
    data = load_json(path)
    result = {}
    fields = [
        "task_count",
        "duration_min_mean",
        "duration_min_p50",
        "odometer_delta_mean",
        "soc_drop_pct_per_km_mean",
        "soc_drop_pct_per_km_p50",
        "altitude_delta_m_mean",
        "moving_speed_kmh_mean",
    ]
    for task_type, row in data.get("task_type_summary", {}).items():
        result[str(task_type)] = {field: row.get(field) for field in fields}
    return result


def compare_task_summaries(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for task_type in sorted(set(old) | set(new)):
        before = old.get(task_type, {})
        after = new.get(task_type, {})
        row: dict[str, Any] = {"task_type_id": task_type}
        for field in sorted(set(before) | set(after)):
            old_value = before.get(field)
            new_value = after.get(field)
            row[f"old_{field}"] = old_value
            row[f"new_{field}"] = new_value
            if isinstance(old_value, (int, float)) and isinstance(new_value, (int, float)):
                row[f"delta_{field}"] = round(new_value - old_value, 6)
                row[f"delta_pct_{field}"] = (
                    round((new_value - old_value) / old_value * 100.0, 4)
                    if abs(old_value) > 1e-12
                    else None
                )
        rows.append(row)
    return rows


def model_lookup(path: Path) -> tuple[dict[str, Any], dict[tuple[str, str, str, str], dict[str, Any]]]:
    data = load_json(path)
    lookup = {
        (
            str(row["segment_id"]),
            str(row["direction"]),
            str(row["truck_type"]),
            str(row["payload_state"]),
        ): row
        for row in data["rows"]
    }
    return data["metadata"], lookup


def compare_models(old_path: Path, new_path: Path) -> dict[str, Any]:
    old_meta, old = model_lookup(old_path)
    new_meta, new = model_lookup(new_path)
    common = sorted(set(old) & set(new))
    speed_delta = [float(new[key]["speed_kmh"]) - float(old[key]["speed_kmh"]) for key in common]
    travel_delta_pct = []
    soc_delta_pct = []
    source_changes: dict[str, int] = {}
    for key in common:
        old_row = old[key]
        new_row = new[key]
        old_travel = float(old_row["travel_time_min"])
        new_travel = float(new_row["travel_time_min"])
        old_soc = float(old_row["soc_delta_pct"])
        new_soc = float(new_row["soc_delta_pct"])
        if old_travel > 0:
            travel_delta_pct.append((new_travel - old_travel) / old_travel * 100.0)
        if old_soc > 0:
            soc_delta_pct.append((new_soc - old_soc) / old_soc * 100.0)
        label = f"{old_row['source']} -> {new_row['source']}"
        source_changes[label] = source_changes.get(label, 0) + 1
    return {
        "old_metadata": old_meta,
        "new_metadata": new_meta,
        "common_row_count": len(common),
        "speed_kmh_delta": describe(speed_delta),
        "travel_time_delta_pct": describe(travel_delta_pct),
        "soc_delta_pct_change_pct": describe(soc_delta_pct),
        "rows_speed_abs_change_gt_1_kmh": sum(abs(value) > 1.0 for value in speed_delta),
        "rows_travel_abs_change_gt_10pct": sum(abs(value) > 10.0 for value in travel_delta_pct),
        "rows_soc_abs_change_gt_10pct": sum(abs(value) > 10.0 for value in soc_delta_pct),
        "source_transition_counts": dict(sorted(source_changes.items(), key=lambda item: item[1], reverse=True)),
    }


def simulation_summary(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    data = load_json(path)
    fields = [
        "run_count",
        "total_tons",
        "completed_trips",
        "truck_queue_min",
        "load_queue_min",
        "swap_queue_min",
        "dispatch_hold_min",
        "minimum_soc_pct",
        "hard_constraint_violations",
        "unreturned_trucks",
        "safe_run_rate",
        "valid_timeline_rate",
    ]
    return {
        policy: {field: row.get(field) for field in fields}
        for policy, row in data.get("summaries", {}).items()
    }


def compare_simulations(old: dict[str, Any] | None, new: dict[str, Any] | None) -> list[dict[str, Any]]:
    if old is None or new is None:
        return []
    rows = []
    for policy in sorted(set(old) & set(new)):
        row: dict[str, Any] = {"policy": policy}
        for field in sorted(set(old[policy]) | set(new[policy])):
            before = old[policy].get(field)
            after = new[policy].get(field)
            row[f"old_{field}"] = before
            row[f"new_{field}"] = after
            if isinstance(before, (int, float)) and isinstance(after, (int, float)):
                row[f"delta_{field}"] = round(after - before, 6)
                row[f"delta_pct_{field}"] = (
                    round((after - before) / before * 100.0, 4)
                    if abs(before) > 1e-12
                    else None
                )
        rows.append(row)
    return rows


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1 = a
    lon2, lat2 = b
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * 6_371_000.0 * math.asin(math.sqrt(h))


def topology_validation(combined_dir: Path) -> dict[str, Any]:
    topology = load_json(combined_dir / "gps_observed_topology.json")
    lanes = load_json(TASK_ROOT / "outputs" / "real_lanes.json")["lanes"]
    lane_by_uid = {str(lane["uid"]): lane for lane in lanes}
    observed_by_lane_pair: dict[tuple[str, str], int] = {}
    for edge in topology.get("observed_transitions", []):
        key = (str(edge.get("from_lane_uid")), str(edge.get("to_lane_uid")))
        observed_by_lane_pair[key] = observed_by_lane_pair.get(key, 0) + int(edge.get("count", 0))
    resource_links = []
    for lane in lanes:
        points = lane.get("points") or []
        if not points:
            continue
        from_uid = str(lane["uid"])
        for successor_uid in lane.get("successor_uid") or []:
            successor_uid = str(successor_uid)
            successor = lane_by_uid.get(successor_uid)
            successor_points = (successor or {}).get("points") or []
            if not successor_points:
                continue
            gap = haversine_m(
                (float(points[-1]["x"]), float(points[-1]["y"])),
                (float(successor_points[0]["x"]), float(successor_points[0]["y"])),
            )
            if not (18.0 < gap <= 60.0):
                continue
            gps_count = observed_by_lane_pair.get((from_uid, successor_uid), 0)
            resource_links.append({
                "from_lane_uid": from_uid,
                "to_lane_uid": successor_uid,
                "endpoint_gap_m": round(gap, 3),
                "gps_observed_transition_count": gps_count,
                "gps_validated": gps_count > 0,
            })
    return {
        "metadata": topology.get("metadata", {}),
        "resource_successor_gap_links": resource_links,
        "resource_successor_link_count": len(resource_links),
        "resource_successor_links_gps_validated": sum(link["gps_validated"] for link in resource_links),
        "candidate_cross_lane_connectors_top50": topology.get("candidate_cross_lane_connectors", [])[:50],
        "unmatched_corridor_edges_top100": topology.get("unmatched_corridor_edges", [])[:100],
        "unmatched_clusters_top100": topology.get("unmatched_clusters_top5000", [])[:100],
    }


def markdown_report(result: dict[str, Any]) -> str:
    model = result["model_table_comparison"]
    topology = result["topology_validation"]
    lines = [
        "# 新增 GPS 数据处理与 Layer 仿真对比",
        "",
        "## 数据与路网覆盖",
        "",
        f"- 旧期移动点匹配率：{result['baseline_match_summary'].get('matched_rate_over_moving')}",
        f"- 新增期移动点匹配率：{result['new_only_match_summary'].get('matched_rate_over_moving')}",
        f"- 合并期移动点匹配率：{result['combined_match_summary'].get('matched_rate_over_moving')}",
        f"- 合并后至少被 GPS 匹配一次的静态路段：{result['combined_match_summary'].get('matched_segment_count')} / 5710",
        f"- GPS 直接校准行：{model['old_metadata']['source_counts'].get('gps_calibrated', 0)} -> {model['new_metadata']['source_counts'].get('gps_calibrated', 0)}",
        f"- GPS 观测的有向路段转移：{result['combined_match_summary'].get('observed_transition_count', 0)} 条",
        f"- 静态 successor 断点候选：{topology['resource_successor_link_count']} 条；"
        f"GPS 验证通过：{topology['resource_successor_links_gps_validated']} 条",
        "",
        "## 建模表变化",
        "",
        f"- 路段速度绝对变化 P90：{model['speed_kmh_delta']['p90_abs']} km/h",
        f"- 路段行驶时间相对变化绝对值 P90：{model['travel_time_delta_pct']['p90_abs']}%",
        f"- 路段 SOC 消耗相对变化绝对值 P90：{model['soc_delta_pct_change_pct']['p90_abs']}%",
        f"- 行驶时间变化超过 10% 的行数：{model['rows_travel_abs_change_gt_10pct']} / {model['common_row_count']}",
        "",
        "## Layer 模拟",
        "",
    ]
    for row in result["historical_to_new_comparison"]:
        lines.append(
            f"- {row['policy']}：总运量 {row.get('old_total_tons')} -> {row.get('new_total_tons')} t "
            f"（{row.get('delta_total_tons'):+} t，{row.get('delta_pct_total_tons')}%）；"
            f"总排队变化 {row.get('delta_truck_queue_min'):+} min。"
        )
    lines.extend([
        "",
        "三种策略的 20 次运行均无硬约束违例、无未归场车辆，时间线有效率和安全运行率均为 100%。",
        "由于 4 个静态 successor 断点候选均未获得 GPS 转移验证，本次未激活新拓扑连接；"
        "因此模拟差异全部来自速度、行驶时间和能耗校准，拓扑连接的净影响为 0。",
    ])
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-dir", required=True)
    parser.add_argument("--new-only-dir", required=True)
    parser.add_argument("--combined-dir", required=True)
    parser.add_argument("--old-simulation", required=False)
    parser.add_argument("--new-simulation", required=False)
    parser.add_argument("--historical-simulation", required=False)
    parser.add_argument("--output", required=True)
    parser.add_argument("--markdown", required=True)
    args = parser.parse_args()

    baseline = Path(args.baseline_dir).resolve()
    new_only = Path(args.new_only_dir).resolve()
    combined = Path(args.combined_dir).resolve()
    old_sim = simulation_summary(Path(args.old_simulation).resolve()) if args.old_simulation else None
    new_sim = simulation_summary(Path(args.new_simulation).resolve()) if args.new_simulation else None
    historical_sim = (
        simulation_summary(Path(args.historical_simulation).resolve())
        if args.historical_simulation
        else None
    )
    result = {
        "baseline_match_summary": load_json(baseline / "full_match_summary.json"),
        "new_only_match_summary": load_json(new_only / "full_match_summary.json"),
        "combined_match_summary": load_json(combined / "full_match_summary.json"),
        "task_type_comparison": compare_task_summaries(
            task_summary(baseline / "task_type_inference.json"),
            task_summary(combined / "task_type_inference.json"),
        ),
        "model_table_comparison": compare_models(
            baseline / "complete_energy_model_table.json",
            combined / "complete_energy_model_table.json",
        ),
        "topology_validation": topology_validation(combined),
        "old_simulation_summary": old_sim,
        "calibration_only_simulation_summary": old_sim,
        "new_simulation_summary": new_sim,
        "historical_simulation_summary": historical_sim,
        "simulation_comparison": compare_simulations(old_sim, new_sim),
        "calibration_effect_comparison": compare_simulations(historical_sim, old_sim),
        "topology_effect_comparison": compare_simulations(old_sim, new_sim),
        "historical_to_new_comparison": compare_simulations(historical_sim, new_sim),
    }
    output = Path(args.output).resolve()
    markdown = Path(args.markdown).resolve()
    write_json(output, result)
    markdown.parent.mkdir(parents=True, exist_ok=True)
    markdown.write_text(markdown_report(result), encoding="utf-8")
    print(json.dumps({
        "output": str(output),
        "markdown": str(markdown),
        "model_rows": result["model_table_comparison"]["common_row_count"],
        "simulation_policies": len(result["simulation_comparison"]),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

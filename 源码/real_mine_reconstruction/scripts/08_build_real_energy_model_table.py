"""Build a lookup table for the real-data energy_model.

Inputs:
  - outputs/energy_speed_table_full.json
  - outputs/task_type_inference.json

Output:
  - outputs/real_energy_model_table.json

The GPS data calibrates speed at segment level. SOC is only reliable at task
level, so the first usable table assigns task-type SOC/km statistics to each
matched segment row and marks that energy confidence accordingly.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json


TASK_PAYLOAD_MAPPING = {
    "101": {
        "semantic": "empty_return_to_loader",
        "payload_state": "empty",
        "service_state": "haul_cycle_empty_return",
        "confidence": "medium",
    },
    "102": {
        "semantic": "loaded_haul_to_dump",
        "payload_state": "loaded",
        "service_state": "haul_cycle_loaded",
        "confidence": "medium",
    },
    "103": {
        "semantic": "parking_departure_or_return",
        "payload_state": "empty",
        "service_state": "parking_access",
        "confidence": "medium",
    },
    "104": {
        "semantic": "battery_service_or_access",
        "payload_state": "empty",
        "service_state": "battery_service_access",
        "confidence": "medium",
    },
}

TRUCK_ASSUMPTIONS = {
    "dn145": {"battery_kwh": 850.0, "rated_payload_t": 100.0},
    "dn105": {"battery_kwh": 620.0, "rated_payload_t": 60.0},
}


def task_energy_by_type(inference: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result = {}
    for type_id, summary in inference["task_type_summary"].items():
        result[type_id] = {
            "soc_drop_pct_per_km_mean": summary.get("soc_drop_pct_per_km_mean"),
            "soc_drop_pct_per_km_p50": summary.get("soc_drop_pct_per_km_p50"),
            "soc_drop_pct_mean": summary.get("soc_drop_pct_mean"),
            "duration_min_mean": summary.get("duration_min_mean"),
            "odometer_delta_mean": summary.get("odometer_delta_mean"),
            "altitude_delta_m_mean": summary.get("altitude_delta_m_mean"),
            "moving_speed_kmh_mean": summary.get("moving_speed_kmh_mean"),
        }
    return result


def convert_row(row: dict[str, Any], energy_by_type: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    type_id = str(row.get("task_type_id"))
    mapping = TASK_PAYLOAD_MAPPING.get(type_id, {
        "semantic": "unknown",
        "payload_state": "unknown",
        "service_state": "unknown",
        "confidence": "low",
    })
    energy = energy_by_type.get(type_id, {})
    soc_per_km = energy.get("soc_drop_pct_per_km_mean")
    output_rows = []
    for truck_type, truck in TRUCK_ASSUMPTIONS.items():
        energy_kwh_per_km = None
        if isinstance(soc_per_km, (int, float)):
            energy_kwh_per_km = soc_per_km / 100.0 * truck["battery_kwh"]
        output_rows.append({
            "segment_id": row["segment_id"],
            "lane_uid": row["lane_uid"],
            "direction": row["direction"],
            "truck_type": truck_type,
            "task_type_id": type_id,
            "task_semantic": mapping["semantic"],
            "payload_state": mapping["payload_state"],
            "service_state": mapping["service_state"],
            "sample_count": row["sample_count"],
            "speed_kmh_mean": row["speed_kmh_mean"],
            "speed_kmh_p50": row["speed_kmh_p50"],
            "speed_kmh_p85": row["speed_kmh_p85"],
            "speed_kmh_p95": row["speed_kmh_p95"],
            "speed_source": "gps_segment_matched",
            "soc_drop_pct_per_km": soc_per_km,
            "soc_drop_pct_per_km_p50": energy.get("soc_drop_pct_per_km_p50"),
            "energy_kwh_per_km": round(energy_kwh_per_km, 4) if energy_kwh_per_km is not None else None,
            "energy_source": "task_type_soc_per_km_allocated_to_segment",
            "energy_confidence": "medium_for_task_type_low_for_individual_30m_segment",
            "mapping_confidence": mapping["confidence"],
            "grade_pct_mean": row.get("grade_pct_mean"),
            "match_distance_m_mean": row.get("match_distance_m_mean"),
        })
    return output_rows


def build_table(speed_table_path: Path, inference_path: Path) -> dict[str, Any]:
    speed_table = load_json(speed_table_path)
    inference = load_json(inference_path)
    energy_by_type = task_energy_by_type(inference)
    rows = []
    by_key: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    for source_row in speed_table["rows"]:
        for row in convert_row(source_row, energy_by_type):
            rows.append(row)
            key = (row["segment_id"], row["direction"], row["truck_type"], row["payload_state"])
            current = by_key.get(key)
            if current is None or row["sample_count"] > current["sample_count"]:
                by_key[key] = row

    lookup_rows = sorted(by_key.values(), key=lambda item: item["sample_count"], reverse=True)
    task_mapping = TASK_PAYLOAD_MAPPING.copy()
    return {
        "metadata": {
            "generated_at_epoch": time.time(),
            "source_speed_table": str(speed_table_path),
            "source_task_inference": str(inference_path),
            "row_count_by_task_type": len(rows),
            "lookup_row_count_best_by_payload": len(lookup_rows),
            "speed_granularity": "segment_id + direction + task_type_id",
            "energy_granularity": "task_type_id, assigned to segment rows as first calibration",
            "caveat": "Segment-level speed is calibrated from GPS; segment-level energy is not independently observed yet.",
        },
        "task_type_mapping": task_mapping,
        "task_type_energy_summary": energy_by_type,
        "rows": rows,
        "lookup_rows_best_by_payload": lookup_rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--speed-table", default="outputs/energy_speed_table_full.json")
    parser.add_argument("--task-inference", default="outputs/task_type_inference.json")
    parser.add_argument("--output", default="outputs/real_energy_model_table.json")
    args = parser.parse_args()
    speed_table = Path(args.speed_table)
    inference = Path(args.task_inference)
    output = Path(args.output)
    if not speed_table.is_absolute():
        speed_table = TASK_ROOT / speed_table
    if not inference.is_absolute():
        inference = TASK_ROOT / inference
    if not output.is_absolute():
        output = TASK_ROOT / output
    table = build_table(speed_table, inference)
    write_json(output, table)
    print(json.dumps(table["metadata"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

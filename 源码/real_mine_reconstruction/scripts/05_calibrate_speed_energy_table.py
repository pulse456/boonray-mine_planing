"""Build an initial speed/energy table from matched GPS samples.

This script consumes the sample output from 04_map_match_gps_sample.py. It is a
prototype: full calibration should use all matched points, task-state inference,
and robust filtering.
"""

from __future__ import annotations

import statistics
import sys
from collections import defaultdict
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.stream_json import load_json, write_json


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * q)))
    return ordered[idx]


def main() -> None:
    config = load_json(TASK_ROOT / "configs" / "real_data_config.json")
    matched_path = TASK_ROOT / config["outputs"]["matched_gps_sample"]
    matches = load_json(matched_path).get("matches", [])
    grouped = defaultdict(list)
    for item in matches:
        segment_id = item.get("matched_segment_id")
        speed = item.get("speed_mps")
        if not segment_id or not isinstance(speed, (int, float)):
            continue
        # Payload state is unknown at this stage. Keep it explicit so it is not
        # confused with a calibrated empty/loaded table.
        grouped[(segment_id, "unknown_payload")].append(speed * 3.6)
    rows = []
    for (segment_id, payload_state), speeds in grouped.items():
        rows.append({
            "segment_id": segment_id,
            "truck_type": "unknown",
            "payload_state": payload_state,
            "direction": "observed",
            "sample_count": len(speeds),
            "speed_kmh_mean": round(statistics.mean(speeds), 3),
            "speed_kmh_p50": round(statistics.median(speeds), 3),
            "speed_kmh_p85": round(pct(speeds, 0.85), 3),
            "speed_kmh_p95": round(pct(speeds, 0.95), 3),
        })
    write_json(TASK_ROOT / config["outputs"]["energy_speed_table"], {"rows": rows})
    print(f"table rows: {len(rows)}")


if __name__ == "__main__":
    main()

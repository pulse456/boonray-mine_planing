"""Central simulation configuration.

The JSON file produced from DEFAULT_CONFIG is the main place to tune rules and
service times without editing simulator code.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any


DEFAULT_CONFIG: dict[str, Any] = {
    "scenario": {
        "grid_cell_m": 30,
        "road_segment_m": 30,
        "shift_minutes": 1260,
        "dispatch_stop_before_shift_end_min": 60,
    },
    "fleet": {
        "initial_soc_pct": 100.0,
        "truck_counts": {
            "dn145": 60,
            "dn105": 40,
        },
    },
    "basic_rule": {
        "reserve_soc_pct": 15.0,
        "force_swap_soc_pct": 30.0,
        "preventive_swap_soc_pct": 40.0,
        "preventive_queue_limit": 2,
    },
    "service_times": {
        "loading_time_min": 4.0,
        "coal_unload_time_min": 3.0,
        "spoil_unload_time_min": 2.0,
        "swap_entry_min": 2.5,
        "swap_min": 4.0,
        "swap_exit_min": 2.5,
    },
    "swap_station": {
        "swap_bays": 1,
        "battery_slots": 5,
        "initial_full_batteries": 5,
        "charge_parallel_limit": 3,
        "charge_minutes_empty_to_full": 60,
    },
    "smart_policy": {
        "shovel_queue_weight": 1.15,
        "coal_priority_multiplier": 0.94,
        "station_queue_weight": 1.0,
        "station_empty_battery_penalty_min": 15.0,
    },
    "output": {
        "sample_interval_min": 5,
        "max_extra_return_min": 0,
    },
}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config(path: str | Path = "data/simulation_config.json") -> dict[str, Any]:
    config_path = Path(path)
    if not config_path.exists():
        save_config(DEFAULT_CONFIG, config_path)
        return copy.deepcopy(DEFAULT_CONFIG)
    loaded = json.loads(config_path.read_text(encoding="utf-8-sig"))
    return deep_merge(DEFAULT_CONFIG, loaded)


def save_config(config: dict[str, Any], path: str | Path = "data/simulation_config.json") -> None:
    config_path = Path(path)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")



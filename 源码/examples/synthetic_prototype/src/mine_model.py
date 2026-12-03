"""Scenario generation for a GIS-like open-pit mine model."""

from __future__ import annotations

import math
import random
from dataclasses import asdict
from typing import Any

from .energy_model import TRUCK_TYPES, build_speed_layer, query_speed_energy

GRID_CELL_M = 30
MAP_WIDTH_M = 1800
MAP_HEIGHT_M = 1200
ROAD_SEGMENT_M = 30
RANDOM_SEED = 42


def elevation_m(x: float, y: float) -> float:
    return 1080 + 0.028 * x - 0.018 * y + 18 * math.sin(x / 230) + 12 * math.cos(y / 180)


def roughness_at(x: float, y: float) -> float:
    value = 1.04 + 0.16 * (math.sin(x / 155) + 1) / 2 + 0.12 * (math.cos(y / 130) + 1) / 2
    return round(min(1.38, max(1.0, value)), 3)


def make_nodes() -> dict[str, dict[str, Any]]:
    raw = [
        ("DEPOT", 120, 1060, "depot", "停车场"),
        ("G0", 240, 980, "junction", "主路口0"),
        ("G1", 380, 900, "junction", "主路口1"),
        ("G2", 560, 790, "junction", "主路口2"),
        ("G3", 760, 690, "junction", "主路口3"),
        ("G4", 980, 590, "junction", "主路口4"),
        ("G5", 1190, 490, "junction", "主路口5"),
        ("G6", 1430, 360, "junction", "主路口6"),
        ("G7", 1550, 620, "junction", "主路口7"),
        ("G8", 1360, 790, "junction", "主路口8"),
        ("G9", 1080, 910, "junction", "主路口9"),
        ("G10", 820, 1000, "junction", "主路口10"),
        ("G11", 560, 1040, "junction", "主路口11"),
        ("COAL", 1530, 160, "coal_dump", "卸煤点"),
        ("SPOIL", 1620, 1010, "spoil_dump", "排土场"),
        ("B1", 300, 770, "swap_station", "换电站1"),
        ("B2", 670, 600, "swap_station", "换电站2"),
        ("B3", 990, 400, "swap_station", "换电站3"),
        ("B4", 1180, 1010, "swap_station", "换电站4"),
        ("B5", 1560, 760, "swap_station", "换电站5"),
        ("E1", 360, 380, "shovel", "挖机1"),
        ("E2", 520, 270, "shovel", "挖机2"),
        ("E3", 700, 360, "shovel", "挖机3"),
        ("E4", 900, 260, "shovel", "挖机4"),
        ("E5", 1120, 210, "shovel", "挖机5"),
        ("E6", 310, 1110, "shovel", "挖机6"),
        ("E7", 720, 1120, "shovel", "挖机7"),
        ("E8", 1010, 1090, "shovel", "挖机8"),
        ("E9", 1370, 1080, "shovel", "挖机9"),
        ("E10", 1610, 900, "shovel", "挖机10"),
    ]
    nodes = {}
    for node_id, x, y, kind, name in raw:
        nodes[node_id] = {
            "id": node_id,
            "x": x,
            "y": y,
            "kind": kind,
            "name": name,
            "elevation_m": round(elevation_m(x, y), 2),
        }
    return nodes


def road_pairs() -> list[tuple[str, str, str]]:
    return [
        ("DEPOT", "G0", "depot-main"),
        ("G0", "G1", "main"), ("G1", "G2", "main"), ("G2", "G3", "main"),
        ("G3", "G4", "main"), ("G4", "G5", "main"), ("G5", "G6", "main"),
        ("G6", "COAL", "coal-haul"), ("G6", "G7", "main"), ("G7", "G8", "main"),
        ("G8", "G9", "main"), ("G9", "G10", "main"), ("G10", "G11", "main"),
        ("G11", "G0", "main"), ("G8", "SPOIL", "spoil-haul"), ("G11", "SPOIL", "spoil-haul"),
        ("G1", "B1", "station"), ("G2", "B2", "station"), ("G4", "B3", "station"),
        ("G9", "B4", "station"), ("G7", "B5", "station"),
        ("G1", "E1", "pit"), ("E1", "E2", "pit"), ("E2", "G2", "pit"),
        ("G2", "E3", "pit"), ("E3", "G3", "pit"), ("G4", "E4", "pit"),
        ("E4", "E5", "pit"), ("E5", "G5", "pit"), ("G11", "E6", "pit"),
        ("G10", "E7", "pit"), ("G9", "E8", "pit"), ("G9", "E9", "pit"),
        ("G8", "E10", "pit"), ("E10", "SPOIL", "pit"), ("B1", "G2", "station"),
        ("B2", "G3", "station"), ("B3", "G5", "station"), ("B4", "G8", "station"),
        ("B5", "G8", "station"),
    ]


def road_type_factor(kind: str) -> float:
    return {
        "main": 1.00,
        "depot-main": 1.03,
        "coal-haul": 1.05,
        "spoil-haul": 1.12,
        "station": 1.08,
        "pit": 1.18,
    }.get(kind, 1.1)


def split_road(road_id: str, a: dict[str, Any], b: dict[str, Any], road_type: str, road_segment_m: int = ROAD_SEGMENT_M) -> list[dict[str, Any]]:
    dx = b["x"] - a["x"]
    dy = b["y"] - a["y"]
    total = math.hypot(dx, dy)
    pieces = max(1, math.ceil(total / road_segment_m))
    segments = []
    for idx in range(pieces):
        t1 = idx / pieces
        t2 = (idx + 1) / pieces
        x1 = a["x"] + dx * t1
        y1 = a["y"] + dy * t1
        x2 = a["x"] + dx * t2
        y2 = a["y"] + dy * t2
        z1 = elevation_m(x1, y1)
        z2 = elevation_m(x2, y2)
        length = math.hypot(x2 - x1, y2 - y1)
        grade = 100 * (z2 - z1) / max(length, 1.0)
        cx = (x1 + x2) / 2
        cy = (y1 + y2) / 2
        rough = min(1.45, roughness_at(cx, cy) * road_type_factor(road_type))
        segments.append({
            "id": f"{road_id}_S{idx:03d}",
            "road_id": road_id,
            "index": idx,
            "from_node": a["id"],
            "to_node": b["id"],
            "road_type": road_type,
            "x1": round(x1, 2), "y1": round(y1, 2),
            "x2": round(x2, 2), "y2": round(y2, 2),
            "distance_m": round(length, 2),
            "grade_ab_pct": round(grade, 3),
            "grade_ba_pct": round(-grade, 3),
            "roughness": round(rough, 3),
        })
    return segments


def generate_grid_cells(road_segments: list[dict[str, Any]], grid_cell_m: int = GRID_CELL_M) -> list[dict[str, Any]]:
    road_cells = set()
    for seg in road_segments:
        mx = (seg["x1"] + seg["x2"]) / 2
        my = (seg["y1"] + seg["y2"]) / 2
        road_cells.add((int(mx // grid_cell_m), int(my // grid_cell_m)))
    cells = []
    for row, y in enumerate(range(0, MAP_HEIGHT_M, grid_cell_m)):
        for col, x in enumerate(range(0, MAP_WIDTH_M, grid_cell_m)):
            cx = x + grid_cell_m / 2
            cy = y + grid_cell_m / 2
            rough = roughness_at(cx, cy)
            is_road = (col, row) in road_cells
            cells.append({
                "id": f"C{col:02d}_{row:02d}",
                "col": col,
                "row": row,
                "x": x,
                "y": y,
                "size_m": grid_cell_m,
                "elevation_m": round(elevation_m(cx, cy), 2),
                "roughness": rough,
                "kind": "road" if is_road else "terrain",
            })
    return cells


def make_facilities(nodes: dict[str, dict[str, Any]], config: dict[str, Any] | None = None) -> dict[str, list[dict[str, Any]]]:
    config = config or {}
    service = config.get("service_times", {})
    swap_cfg = config.get("swap_station", {})
    shovels = []
    for idx, node_id in enumerate(["E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8", "E9", "E10"]):
        shovels.append({
            "id": f"EX{idx + 1}",
            "node_id": node_id,
            "material": "coal" if idx < 5 else "spoil",
            "loading_time_min": float(service.get("loading_time_min", 4.0)),
        })
    stations = []
    for idx, node_id in enumerate(["B1", "B2", "B3", "B4", "B5"]):
        stations.append({
            "id": f"BS{idx + 1}",
            "node_id": node_id,
            "swap_bays": int(swap_cfg.get("swap_bays", 1)),
            "battery_slots": int(swap_cfg.get("battery_slots", 5)),
            "initial_full_batteries": int(swap_cfg.get("initial_full_batteries", 5)),
            "charge_parallel_limit": int(swap_cfg.get("charge_parallel_limit", 3)),
            "charge_minutes_empty_to_full": float(swap_cfg.get("charge_minutes_empty_to_full", 60)),
            "entry_min": float(service.get("swap_entry_min", 2.5)),
            "swap_min": float(service.get("swap_min", 4.0)),
            "exit_min": float(service.get("swap_exit_min", 2.5)),
        })
    return {
        "depot": [{"id": "DEPOT", "node_id": "DEPOT", "name": "停车场"}],
        "coal_dumps": [{"id": "COAL", "node_id": "COAL", "unload_time_min": float(service.get("coal_unload_time_min", 3.0))}],
        "spoil_dumps": [{"id": "SPOIL", "node_id": "SPOIL", "unload_time_min": float(service.get("spoil_unload_time_min", 2.0))}],
        "shovels": shovels,
        "swap_stations": stations,
    }


def make_trucks(config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    config = config or {}
    fleet = config.get("fleet", {})
    counts = fleet.get("truck_counts", {"dn145": 60, "dn105": 40})
    initial_soc = float(fleet.get("initial_soc_pct", 100.0))
    trucks = []
    idx = 1
    for truck_type, count in counts.items():
        for _ in range(int(count)):
            trucks.append({
                "id": f"T{idx:03d}",
                "truck_type": truck_type,
                "home_node": "DEPOT",
                "start_node": "DEPOT",
                "initial_soc_pct": initial_soc,
                "payload_t": 0.0,
            })
            idx += 1
    return trucks


def generate_scenario(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    scenario_cfg = config.get("scenario", {})
    grid_cell_m = int(scenario_cfg.get("grid_cell_m", GRID_CELL_M))
    road_segment_m = int(scenario_cfg.get("road_segment_m", ROAD_SEGMENT_M))
    random.seed(RANDOM_SEED)
    nodes = make_nodes()
    road_segments: list[dict[str, Any]] = []
    roads = []
    for idx, (a_id, b_id, road_type) in enumerate(road_pairs()):
        road_id = f"R{idx:03d}"
        segments = split_road(road_id, nodes[a_id], nodes[b_id], road_type, road_segment_m)
        road_segments.extend(segments)
        roads.append({
            "id": road_id,
            "from_node": a_id,
            "to_node": b_id,
            "road_type": road_type,
            "segment_ids": [seg["id"] for seg in segments],
            "distance_m": round(sum(seg["distance_m"] for seg in segments), 2),
        })
    scenario = {
        "metadata": {
            "name": "boonray_gis_prototype",
            "grid_cell_m": grid_cell_m,
            "road_segment_m": road_segment_m,
            "map_width_m": MAP_WIDTH_M,
            "map_height_m": MAP_HEIGHT_M,
            "shift_minutes": int(scenario_cfg.get("shift_minutes", 21 * 60)),
            "dispatch_stop_before_shift_end_min": int(scenario_cfg.get("dispatch_stop_before_shift_end_min", 60)),
            "description": "Synthetic GIS-like scenario. Replace energy_model.py with calibrated field data later.",
        },
        "truck_types": {name: asdict(spec) for name, spec in TRUCK_TYPES.items()},
        "nodes": nodes,
        "roads": roads,
        "road_segments": road_segments,
        "grid_cells": generate_grid_cells(road_segments, grid_cell_m),
        "facilities": make_facilities(nodes, config),
        "trucks": make_trucks(config),
        "config": config,
        "speed_layers": {
            "dn145_loaded_ab": build_speed_layer(road_segments, "dn145", "loaded", "ab"),
            "dn145_loaded_ba": build_speed_layer(road_segments, "dn145", "loaded", "ba"),
            "dn105_loaded_ab": build_speed_layer(road_segments, "dn105", "loaded", "ab"),
            "dn105_loaded_ba": build_speed_layer(road_segments, "dn105", "loaded", "ba"),
            "dn145_empty_ab": build_speed_layer(road_segments, "dn145", "empty", "ab"),
            "dn145_empty_ba": build_speed_layer(road_segments, "dn145", "empty", "ba"),
            "dn105_empty_ab": build_speed_layer(road_segments, "dn105", "empty", "ab"),
            "dn105_empty_ba": build_speed_layer(road_segments, "dn105", "empty", "ba"),
        },
    }
    return scenario


def route_segment_cost(segments: list[dict[str, Any]], truck_type: str, payload: str | float, reverse: bool = False) -> dict[str, float]:
    ordered = list(reversed(segments)) if reverse else segments
    direction = "ba" if reverse else "ab"
    time_min = 0.0
    energy_kwh = 0.0
    soc = 0.0
    for seg in ordered:
        result = query_speed_energy(truck_type, payload, seg, direction)
        time_min += result.travel_time_min
        energy_kwh += result.energy_kwh
        soc += result.soc_delta_pct
    return {"time_min": time_min, "energy_kwh": energy_kwh, "soc_delta_pct": soc}



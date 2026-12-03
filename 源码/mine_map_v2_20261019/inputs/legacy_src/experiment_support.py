"""Shared helpers for paired robustness and ablation experiments."""

from __future__ import annotations

import importlib.util
import math
import random
import statistics
import sys
import threading
import time
from pathlib import Path
from typing import Any, Iterable

from src.real_route_network import RealRouteNetwork
from src.stream_json import load_json


TASK_ROOT = Path(__file__).resolve().parents[1]
POLICY_SCRIPT = TASK_ROOT / "src" / "simulator.py"
LAYER7_SCRIPT = TASK_ROOT / "scripts" / "20_tune_ortools_objective.py"

REPORT_METRICS = [
    "total_tons",
    "completed_trips",
    "truck_queue_min",
    "load_queue_min",
    "swap_queue_min",
    "avg_swap_wait_min",
    "p95_swap_wait_min",
    "truck_productive_utilization_pct",
    "truck_queue_pct",
    "minimum_soc_pct",
    "p05_soc_pct",
]

_ROUTE_NETWORK_LOCAL = threading.local()


def get_route_network() -> RealRouteNetwork:
    """Reuse one road graph per worker thread without sharing mutable caches."""
    network = getattr(_ROUTE_NETWORK_LOCAL, "network", None)
    if network is None:
        network = RealRouteNetwork(TASK_ROOT)
        _ROUTE_NETWORK_LOCAL.network = network
    return network


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _stratified_values(rng: random.Random, count: int, low: float, high: float) -> list[float]:
    values = [low + (high - low) * ((idx + rng.random()) / count) for idx in range(count)]
    rng.shuffle(values)
    return values


def generate_scenarios(count: int, seed: int = 20260714) -> list[dict[str, Any]]:
    """Generate paired stratified parameter-uncertainty scenarios."""
    if count < 2:
        raise ValueError("scenario count must be at least 2")
    rng = random.Random(seed)
    factors = {
        "travel_time_factor": _stratified_values(rng, count, 0.90, 1.12),
        "energy_factor": _stratified_values(rng, count, 0.90, 1.15),
        "loading_time_factor": _stratified_values(rng, count, 0.90, 1.15),
        "dump_time_factor": _stratified_values(rng, count, 0.92, 1.10),
        "swap_service_factor": _stratified_values(rng, count, 0.90, 1.15),
        "initial_soc_offset": _stratified_values(rng, count, -3.0, 1.0),
        "initial_soc_jitter": _stratified_values(rng, count, 0.5, 2.0),
    }
    scenarios = []
    for idx in range(count):
        scenario = {"name": f"robust_{idx + 1:02d}"}
        for key, values in factors.items():
            scenario[key] = round(values[idx], 5)
        scenarios.append(scenario)
    return scenarios


def run_rule_policy(
    policy: str,
    truck_count: int,
    scenario: dict[str, Any],
    seed: int,
    tag: str,
) -> dict[str, Any]:
    module = load_module(POLICY_SCRIPT, f"robust_policy_{tag}_{time.time_ns()}")
    inference = load_json(TASK_ROOT / "outputs" / "task_type_inference.json")
    route_network = get_route_network()
    simulator = module.SmallScaleSimulator(
        policy,
        inference["task_type_summary"],
        route_network,
        seed=seed,
        scenario=scenario,
        truck_count=truck_count,
    )
    return simulator.run()


def run_auction_policy(
    config: dict[str, Any],
    truck_count: int,
    scenario: dict[str, Any],
    seed: int,
    tag: str,
) -> dict[str, Any]:
    layer7 = load_module(LAYER7_SCRIPT, f"robust_layer7_{tag}_{time.time_ns()}")
    result = layer7.run_config(
        dict(config),
        truck_count,
        f"{tag}_{time.time_ns()}",
        seed=seed,
        scenario=scenario,
        route_network=get_route_network(),
    )
    return result["kpi"]


def compact_kpi(kpi: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "policy",
        "truck_count",
        *REPORT_METRICS,
        "low_soc_events",
        "swap_count",
        "timeline_overlap_min",
        "time_accounting_error_min",
        "truck_idle_unaccounted_pct",
        "avg_shovel_utilization_pct",
    ]
    return {key: kpi.get(key) for key in keys}


def mean_ci95(values: Iterable[float]) -> dict[str, float]:
    data = [float(value) for value in values]
    mean = statistics.mean(data)
    sd = statistics.stdev(data) if len(data) > 1 else 0.0
    if len(data) > 1:
        # Cornish-Fisher expansion for the two-sided 95% Student-t critical
        # value. It is accurate for the experiment sizes used here and avoids
        # silently treating small samples as an infinite population.
        z = 1.959963984540054
        df = len(data) - 1
        critical = (
            z
            + (z**3 + z) / (4.0 * df)
            + (5.0 * z**5 + 16.0 * z**3 + 3.0 * z) / (96.0 * df**2)
            + (3.0 * z**7 + 19.0 * z**5 + 17.0 * z**3 - 15.0 * z) / (384.0 * df**3)
        )
        half = critical * sd / math.sqrt(len(data))
    else:
        half = 0.0
    return {
        "mean": round(mean, 6),
        "sd": round(sd, 6),
        "ci95_low": round(mean - half, 6),
        "ci95_high": round(mean + half, 6),
    }


def summarize_policy(results: list[dict[str, Any]]) -> dict[str, Any]:
    summary = {
        metric: mean_ci95(item["kpi"][metric] for item in results)
        for metric in REPORT_METRICS
    }
    count = len(results)
    safe = sum(1 for item in results if item["kpi"]["low_soc_events"] == 0)
    valid_timeline = sum(
        1
        for item in results
        if abs(float(item["kpi"].get("timeline_overlap_min", 0.0))) <= 1e-6
        and abs(float(item["kpi"].get("time_accounting_error_min", 0.0))) <= 1e-6
    )
    summary["zero_low_soc_rate"] = round(safe / count, 6)
    summary["valid_timeline_rate"] = round(valid_timeline / count, 6)
    summary["scenario_count"] = count
    return summary


def paired_delta(
    results: list[dict[str, Any]],
    baseline_results: list[dict[str, Any]],
) -> dict[str, Any]:
    baseline_by_scenario = {item["scenario_name"]: item for item in baseline_results}
    deltas: dict[str, list[float]] = {metric: [] for metric in REPORT_METRICS}
    for item in results:
        baseline = baseline_by_scenario[item["scenario_name"]]
        for metric in REPORT_METRICS:
            deltas[metric].append(float(item["kpi"][metric]) - float(baseline["kpi"][metric]))
    return {metric: mean_ci95(values) for metric, values in deltas.items()}

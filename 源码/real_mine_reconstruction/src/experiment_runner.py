"""Unified, versioned experiment runner for rule and centralized policies."""

from __future__ import annotations

import hashlib
import json
import os
import math
import statistics
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from src.centralized_dispatcher import (
    CentralizedDispatchConfig,
    CentralizedMinCostFlowDispatcher,
    LearnedAdaptiveBatchDispatcher,
    LearnedBatchConfig,
    OpportunityCostAdaptiveBatchDispatcher,
    OpportunityCostBatchConfig,
    RobustLearnedBatchConfig,
    RobustLearnedBatchDispatcher,
)
from src.hrl_sota_dispatcher import (
    ZhaoHRLTriggerConfig,
    ZhaoHRLTriggerMCFDispatcher,
)
from src.noriega_ddqn_dispatcher import (
    NoriegaDDQNConfig,
    NoriegaSequentialDDQNDispatcher,
)
from src.zhao_mining_hmarl_dispatcher import (
    ZhaoMiningHMARLConfig,
    ZhaoMiningHMARLDispatcher,
)
from src.dispatch_contract import PolicyParameterSearch
from src.real_route_network import RealRouteNetwork
from src.simulator import RNG_SEED, SHIFT_MIN, SmallScaleSimulator
from src.stream_json import load_json, write_json


SCHEMA_VERSION = "experiment-result.v2"
RULE_POLICIES = {
    "basic",
    "fixed",
    "random",
    "nearest",
    "shortest_queue",
    "sq",
    "sptf",
    "rolling",
    "mpc",
}
CENTRALIZED_POLICIES = {
    "centralized_min_cost_flow",
    "fixed_0p050",
    "layer11_refined",
    "layer12",
    "layer12_adaptive",
    "layer12_learned",
    "layer12_robust",
    "zhao_hrl_d3qn_mcf",
    "noriega_ddqn_safe",
    "zhao_mining_hmarl_safe",
}


def canonical_hash(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class ScenarioConfig:
    name: str = "normal_operation_v2"
    scenario_version: str = "normal-v2"
    travel_time_factor: float = 1.0
    energy_factor: float = 1.0
    true_soh_pct: float = 100.0
    estimated_soh_pct: float = 100.0
    loading_time_factor: float = 1.0
    loading_time_variation_pct: float = 0.10
    dump_time_factor: float = 1.0
    swap_service_factor: float = 1.0
    initial_soc_offset: float = 0.0
    initial_soc_jitter: float = 0.0
    hard_constraints: bool = True
    require_shift_end_return: bool = True
    swap_arrival_safety_soc_pct: float = 19.0
    endgame_direct_return_horizon_min: float = 90.0
    battery_packs_per_station: int = 5
    road_congestion_enabled: bool = False
    road_congestion_max_delay_pct: float = 0.0
    road_congestion_scale: float = 3.0

    def as_payload(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def legacy_deterministic(cls) -> "ScenarioConfig":
        return cls(
            name="legacy_deterministic",
            scenario_version="legacy-v1",
            loading_time_variation_pct=0.0,
            hard_constraints=False,
            require_shift_end_return=False,
        )


@dataclass(frozen=True)
class ExperimentProtocol:
    name: str
    truck_count: int = 100
    shift_min: float = SHIFT_MIN
    seeds: tuple[int, ...] = (RNG_SEED,)
    scenario: ScenarioConfig = field(default_factory=ScenarioConfig)
    policies: tuple[str, ...] = ("rolling", "layer11_refined")


class ExperimentRunner:
    def __init__(self, task_root: Path):
        self.task_root = task_root.resolve()
        inference_path = Path(
            os.environ.get(
                "BOONRAY_TASK_INFERENCE_PATH",
                str(self.task_root / "outputs" / "task_type_inference.json"),
            )
        )
        inference = load_json(inference_path)
        self.task_summary = inference["task_type_summary"]
        self.route_network = RealRouteNetwork(self.task_root)

    @property
    def available_policies(self) -> tuple[str, ...]:
        return tuple(sorted(RULE_POLICIES | CENTRALIZED_POLICIES))

    def run(
        self,
        policy: str,
        *,
        truck_count: int,
        seed: int,
        scenario: ScenarioConfig | Mapping[str, Any],
        dispatch_config: Mapping[str, Any] | None = None,
        include_events: bool = False,
        include_audit_log: bool = False,
    ) -> dict[str, Any]:
        scenario_payload = (
            scenario.as_payload()
            if isinstance(scenario, ScenarioConfig)
            else dict(scenario)
        )
        started = time.perf_counter()
        if policy in RULE_POLICIES:
            simulator = SmallScaleSimulator(
                policy,
                self.task_summary,
                self.route_network,
                seed=seed,
                scenario=scenario_payload,
                truck_count=truck_count,
            )
            engine = simulator
            initial_trucks = {
                truck_id: {
                    "truck_type": truck.truck_type,
                    "location_id": truck.loc_id,
                    "soc_pct": float(truck.soc),
                }
                for truck_id, truck in simulator.trucks.items()
            }
            kpi = simulator.run()
            event_pool = simulator.event_pool
            config_payload: dict[str, Any] = {"name": policy}
        elif policy in CENTRALIZED_POLICIES:
            config_payload = dict(dispatch_config or {})
            if policy == "zhao_hrl_d3qn_mcf":
                config = ZhaoHRLTriggerConfig.from_mapping(config_payload)
                dispatcher_cls = ZhaoHRLTriggerMCFDispatcher
            elif policy == "noriega_ddqn_safe":
                config = NoriegaDDQNConfig.from_mapping(config_payload)
                dispatcher_cls = NoriegaSequentialDDQNDispatcher
            elif policy == "zhao_mining_hmarl_safe":
                config = ZhaoMiningHMARLConfig.from_mapping(config_payload)
                dispatcher_cls = ZhaoMiningHMARLDispatcher
            elif policy == "layer12_learned":
                config = LearnedBatchConfig.from_mapping(config_payload)
                dispatcher_cls = LearnedAdaptiveBatchDispatcher
            elif policy == "layer12_robust":
                config = RobustLearnedBatchConfig.from_mapping(config_payload)
                dispatcher_cls = RobustLearnedBatchDispatcher
            elif policy in {"layer12", "layer12_adaptive"}:
                config = OpportunityCostBatchConfig.from_mapping(config_payload)
                dispatcher_cls = OpportunityCostAdaptiveBatchDispatcher
            else:
                config = CentralizedDispatchConfig.from_mapping(config_payload)
                dispatcher_cls = CentralizedMinCostFlowDispatcher
            simulator = dispatcher_cls(
                __import__("src.simulator", fromlist=["SmallScaleSimulator"]),
                self.task_summary,
                self.route_network,
                seed=seed,
                scenario=scenario_payload,
                truck_count=truck_count,
                config=config,
            )
            engine = simulator.base
            initial_trucks = {
                truck_id: {
                    "truck_type": truck.truck_type,
                    "location_id": truck.loc_id,
                    "soc_pct": float(truck.soc),
                }
                for truck_id, truck in engine.trucks.items()
            }
            kpi = simulator.run()
            event_pool = simulator.base.event_pool
            config_payload = asdict(config)
        else:
            raise KeyError(
                f"unknown policy: {policy}; available={self.available_policies}"
            )
        elapsed = time.perf_counter() - started
        result = {
            "_schema_version": SCHEMA_VERSION,
            "run_id": kpi["run_id"],
            "policy": policy,
            "truck_count": truck_count,
            "seed": seed,
            "scenario": scenario_payload,
            "scenario_hash": canonical_hash(scenario_payload),
            "dispatch_config": config_payload,
            "dispatch_config_hash": canonical_hash(config_payload),
            "elapsed_sec": round(elapsed, 6),
            "kpi": kpi,
        }
        if include_events:
            result["events"] = event_pool.as_dicts()
        if include_audit_log:
            trace_keys = (
                "truck_id", "truck_type", "start", "end", "from", "to",
                "state", "target_id", "segment_ids", "base_travel_time_min",
                "road_delay_min", "road_overlap_equivalent",
                "road_congestion_factor",
                "planned_soc_delta_pct", "realized_soc_delta_pct",
            )
            result["audit_log"] = {
                "shift_min": float(engine.shift_min),
                "scenario": scenario_payload,
                "initial_trucks": initial_trucks,
                "final_trucks": {
                    truck_id: {
                        "truck_type": truck.truck_type,
                        "location_id": truck.loc_id,
                        "soc_pct": float(truck.soc),
                        "state": truck.state,
                    }
                    for truck_id, truck in engine.trucks.items()
                },
                "trace_segments": [
                    {key: segment.get(key) for key in trace_keys}
                    for segment in engine.trace_segments
                ],
                "reservations": [dict(item) for item in engine.reservations],
                "road_travel_reservations": [
                    dict(item) for item in engine.road_travel_reservations
                ],
                "production_events": [dict(item) for item in engine.production_events],
                "swap_events": [dict(item) for item in engine.swap_events],
                "return_events": [dict(item) for item in engine.return_events],
                "hard_constraint_events": [
                    dict(item) for item in engine.hard_constraint_events
                ],
            }
        return result

    def run_protocol(
        self,
        protocol: ExperimentProtocol,
        *,
        dispatch_configs: Mapping[str, Mapping[str, Any]] | None = None,
        include_events: bool = False,
    ) -> dict[str, Any]:
        configs = dict(dispatch_configs or {})
        runs = [
            self.run(
                policy,
                truck_count=protocol.truck_count,
                seed=seed,
                scenario=protocol.scenario,
                dispatch_config=configs.get(policy),
                include_events=include_events,
            )
            for seed in protocol.seeds
            for policy in protocol.policies
        ]
        summaries = {
            policy: summarize_runs(
                [run for run in runs if run["policy"] == policy]
            )
            for policy in protocol.policies
        }
        paired_deltas: dict[str, Any] = {}
        if protocol.policies:
            for policy_idx, policy in enumerate(protocol.policies[1:], start=1):
                policy_runs = [run for run in runs if run["policy"] == policy]
                for baseline in protocol.policies[:policy_idx]:
                    baseline_by_seed = {
                        run["seed"]: run
                        for run in runs
                        if run["policy"] == baseline
                    }
                    paired_deltas[f"{policy}_vs_{baseline}"] = {
                        metric: mean_ci95(
                            float(run["kpi"][metric])
                            - float(
                                baseline_by_seed[run["seed"]]["kpi"][metric]
                            )
                            for run in policy_runs
                        )
                        for metric in (
                            "total_tons",
                            "completed_trips",
                            "truck_queue_min",
                            "load_queue_min",
                            "swap_queue_min",
                            "dispatch_hold_min",
                            "minimum_soc_pct",
                        )
                    }
        acceptance = {}
        comparison_key = "layer11_refined_vs_rolling"
        if comparison_key in paired_deltas:
            delta = paired_deltas[comparison_key]
            acceptance = {
                "all_layer11_runs_safe": summaries["layer11_refined"][
                    "safe_run_rate"
                ]
                == 1.0,
                "all_layer11_timelines_valid": summaries["layer11_refined"][
                    "valid_timeline_rate"
                ]
                == 1.0,
                "production_ci95_above_zero": delta["total_tons"]["ci95_low"]
                > 0.0,
            }
            acceptance["passed"] = all(acceptance.values())
        layer12_key = "layer12_adaptive_vs_layer11_refined"
        if layer12_key not in paired_deltas:
            layer12_key = "layer12_vs_layer11_refined"
        if layer12_key in paired_deltas:
            delta = paired_deltas[layer12_key]
            layer12_name = layer12_key.split("_vs_", 1)[0]
            layer12_summary = summaries[layer12_name]
            acceptance["layer12"] = {
                "all_runs_safe": layer12_summary["safe_run_rate"] == 1.0,
                "all_timelines_valid": layer12_summary["valid_timeline_rate"]
                == 1.0,
                "production_ci95_above_zero": delta["total_tons"]["ci95_low"]
                > 0.0,
                "dispatch_hold_ci95_below_zero": delta["dispatch_hold_min"][
                    "ci95_high"
                ]
                < 0.0,
            }
            acceptance["layer12"]["passed"] = all(
                acceptance["layer12"].values()
            )
            acceptance["passed"] = (
                acceptance.get("passed", True)
                and acceptance["layer12"]["passed"]
            )
        return {
            "_schema_version": SCHEMA_VERSION,
            "protocol": {
                **asdict(protocol),
                "scenario": protocol.scenario.as_payload(),
            },
            "generated_at_epoch": time.time(),
            "summaries": summaries,
            "paired_deltas": paired_deltas,
            "acceptance": acceptance,
            "runs": runs,
        }


def _mean(values: Iterable[float]) -> float:
    data = [float(value) for value in values]
    return statistics.mean(data) if data else 0.0


def mean_ci95(values: Iterable[float]) -> dict[str, float]:
    data = [float(value) for value in values]
    if not data:
        return {"mean": 0.0, "sd": 0.0, "ci95_low": 0.0, "ci95_high": 0.0}
    mean = statistics.mean(data)
    sd = statistics.stdev(data) if len(data) > 1 else 0.0
    if len(data) > 1:
        z = 1.959963984540054
        df = len(data) - 1
        critical = (
            z
            + (z**3 + z) / (4.0 * df)
            + (5.0 * z**5 + 16.0 * z**3 + 3.0 * z)
            / (96.0 * df**2)
            + (3.0 * z**7 + 19.0 * z**5 + 17.0 * z**3 - 15.0 * z)
            / (384.0 * df**3)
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


def summarize_runs(runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not runs:
        return {"run_count": 0}
    metrics = (
        "total_tons",
        "completed_trips",
        "truck_queue_min",
        "load_queue_min",
        "swap_queue_min",
        "dispatch_hold_min",
        "minimum_soc_pct",
        "hard_constraint_violations",
        "unreturned_trucks",
    )
    means = {
        key: round(_mean(run["kpi"][key] for run in runs), 6)
        for key in metrics
    }
    return {
        "run_count": len(runs),
        **means,
        "metric_ci95": {
            key: mean_ci95(run["kpi"][key] for run in runs)
            for key in metrics
        },
        "valid_timeline_rate": round(
            sum(
                1
                for run in runs
                if abs(float(run["kpi"]["timeline_overlap_min"])) <= 1e-6
                and abs(float(run["kpi"]["time_accounting_error_min"])) <= 1e-6
            )
            / len(runs),
            6,
        ),
        "safe_run_rate": round(
            sum(
                1
                for run in runs
                if int(run["kpi"]["hard_constraint_violations"]) == 0
                and int(run["kpi"]["low_soc_events"]) == 0
                and int(run["kpi"]["unreturned_trucks"]) == 0
            )
            / len(runs),
            6,
        ),
    }


def select_best_result(candidates: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    return PolicyParameterSearch().select_best(candidates)


def save_result(path: Path, result: Mapping[str, Any]) -> None:
    write_json(path, dict(result))

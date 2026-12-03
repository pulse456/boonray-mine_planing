"""Run the prospectively frozen fresh-seed Layer12 control confirmation."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
import time
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

import src.centralized_dispatcher as dispatcher_module  # noqa: E402
from scipy.stats import ttest_rel  # noqa: E402
from src.centralized_dispatcher import (  # noqa: E402
    CentralizedDispatchConfig,
    CentralizedMinCostFlowDispatcher,
    OpportunityCostBatchConfig,
)
from src.experiment_runner import (  # noqa: E402
    ExperimentRunner,
    ScenarioConfig,
    canonical_hash,
    mean_ci95,
    save_result,
)
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.stream_json import load_json  # noqa: E402


KPI_FIELDS = (
    "total_tons", "completed_trips", "truck_queue_min", "load_queue_min",
    "swap_queue_min", "dispatch_hold_min", "minimum_soc_pct",
    "hard_constraint_violations", "low_soc_events", "unreturned_trucks",
    "timeline_overlap_min", "time_accounting_error_min", "mean_batch_size",
    "mean_batch_window_min", "decision_time_total_ms", "decision_time_p50_ms",
    "decision_time_p95_ms", "post_assignment_rechecks",
    "post_assignment_repairs",
)
PAIRED_FIELDS = KPI_FIELDS[:7] + ("combined_wait_min",)
BACKEND_CALLS: Counter[str] = Counter()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def instrument_backend() -> dict[str, Any]:
    if dispatcher_module.ortools_min_cost_flow is None:
        raise RuntimeError("OR-Tools min-cost-flow is unavailable")
    import ortools

    methods = {
        "ortools_min_cost_flow": "clear_batch_ortools_min_cost_flow",
        "scipy_hungarian_fallback": "clear_batch_scipy_hungarian",
        "internal_min_cost_flow_fallback": "clear_batch_min_cost_flow",
        "internal_hungarian_fallback": "clear_batch_hungarian",
    }
    for label, name in methods.items():
        original = getattr(CentralizedMinCostFlowDispatcher, name)

        def counted(self, *args, __label=label, __original=original, **kwargs):
            BACKEND_CALLS[__label] += 1
            return __original(self, *args, **kwargs)

        setattr(CentralizedMinCostFlowDispatcher, name, counted)
    return {
        "required_backend": "ortools_min_cost_flow",
        "ortools_version": ortools.__version__,
        "python_version": sys.version,
        "python_executable": Path(sys.executable).name,
    }


def normalized_hash(config: Mapping[str, Any], *, adaptive: bool) -> str:
    cls = OpportunityCostBatchConfig if adaptive else CentralizedDispatchConfig
    return canonical_hash(asdict(cls.from_mapping(config)))


def compact(kpi: Mapping[str, Any]) -> dict[str, Any]:
    result = {field: kpi[field] for field in KPI_FIELDS}
    result["post_assignment_repair_breakdown"] = dict(
        kpi.get("post_assignment_repair_breakdown", {})
    )
    result["combined_wait_min"] = round(
        float(kpi["truck_queue_min"]) + float(kpi["dispatch_hold_min"]), 6
    )
    return result


def summarize(runs: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {"run_count": len(runs)}
    for field in PAIRED_FIELDS:
        values = [float(run["kpi"][field]) for run in runs]
        summary[f"{field}_mean"] = round(statistics.mean(values), 6)
        summary[f"{field}_sd"] = round(statistics.stdev(values), 6)
        summary[f"{field}_mcse"] = round(statistics.stdev(values) / math.sqrt(len(values)), 6)
    summary["all_simulator_checks_zero"] = all(
        int(run["kpi"][key]) == 0
        for run in runs
        for key in ("hard_constraint_violations", "low_soc_events", "unreturned_trucks")
    ) and all(
        abs(float(run["kpi"][key])) <= 1e-6
        for run in runs
        for key in ("timeline_overlap_min", "time_accounting_error_min")
    )
    summary["all_independent_audits_passed"] = all(run["audit"]["passed"] for run in runs)
    return summary


def paired(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> dict[str, Any]:
    second_by_seed = {run["seed"]: run for run in second}
    result: dict[str, Any] = {}
    for field in PAIRED_FIELDS:
        differences = [
            float(run["kpi"][field])
            - float(second_by_seed[run["seed"]]["kpi"][field])
            for run in first
        ]
        stats = mean_ci95(differences)
        stats["mcse"] = statistics.stdev(differences) / math.sqrt(len(differences))
        stats["ci_half_width"] = (stats["ci95_high"] - stats["ci95_low"]) / 2.0
        stats["paired_standardized_effect_dz"] = (
            statistics.mean(differences) / statistics.stdev(differences)
            if statistics.stdev(differences) > 0 else 0.0
        )
        result[field] = stats
    return result


def repair_summary(runs: list[dict[str, Any]]) -> dict[str, Any]:
    breakdown: Counter[str] = Counter()
    for run in runs:
        breakdown.update(run["kpi"].get("post_assignment_repair_breakdown", {}))
    rechecks = sum(int(run["kpi"]["post_assignment_rechecks"]) for run in runs)
    repairs = sum(int(run["kpi"]["post_assignment_repairs"]) for run in runs)
    return {
        "rechecks": rechecks,
        "repairs": repairs,
        "repair_rate": repairs / rechecks if rechecks else 0.0,
        "breakdown": dict(sorted(breakdown.items())),
        "per_seed": {
            str(run["seed"]): {
                "rechecks": int(run["kpi"]["post_assignment_rechecks"]),
                "repairs": int(run["kpi"]["post_assignment_repairs"]),
                "breakdown": run["kpi"].get("post_assignment_repair_breakdown", {}),
            }
            for run in runs
        },
    }


def holm_adjust(raw_p: Mapping[str, float]) -> dict[str, float]:
    ordered = sorted(raw_p.items(), key=lambda item: item[1])
    adjusted: dict[str, float] = {}
    running = 0.0
    total = len(ordered)
    for rank, (name, p_value) in enumerate(ordered):
        running = max(running, min(1.0, p_value * (total - rank)))
        adjusted[name] = running
    return adjusted


def trigger_counts(events: list[dict[str, Any]]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for event in events:
        if event.get("event_type") != "batch_closed":
            continue
        data = event.get("data") or {}
        counts[str(data.get("reason", "unknown"))] += 1
    return dict(sorted(counts.items()))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--protocol",
        type=Path,
        default=TASK_ROOT / "configs" / "layer12_frozen_control_confirmation_202611.json",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    protocol = load_json(args.protocol)
    seeds = [int(seed) for seed in protocol["seeds"]]
    if len(seeds) <= 1:
        raise ValueError("frozen protocol requires more than one seed")
    backend = instrument_backend()
    base_path = TASK_ROOT / "configs" / "layer11_refined_loading_objective.json"
    adaptive_path = TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json"
    base = load_json(base_path)
    adaptive = load_json(adaptive_path)
    fixed_short = {**base, "name": "frozen_confirm_fixed_0p050", "batch_window_min": 0.05}
    zero_wait = {**base, "name": "frozen_confirm_zero_wait", "batch_window_min": 0.0}
    configs = {
        "fixed_0p050": ("layer11_refined", fixed_short, False),
        "zero_wait": ("layer11_refined", zero_wait, False),
        "adaptive": ("layer12_adaptive", adaptive, True),
    }

    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    started = time.perf_counter()
    runs: list[dict[str, Any]] = []
    for seed in seeds:
        for label, (policy, config, is_adaptive) in configs.items():
            run_started = time.perf_counter()
            result = runner.run(
                policy,
                truck_count=int(protocol["truck_count"]),
                seed=seed,
                scenario=scenario,
                dispatch_config=config,
                include_events=True,
                include_audit_log=True,
            )
            audit = audit_serialized_log(
                result["audit_log"],
                runner.route_network,
                transport_reserve_soc_pct=float(config["safety_soc"]),
                swap_arrival_soc_pct=float(scenario.swap_arrival_safety_soc_pct),
            )
            if not audit["passed"]:
                raise RuntimeError(f"independent audit failed for {label} seed {seed}: {audit['violations'][:3]}")
            runs.append({
                "policy": label,
                "seed": seed,
                "config_hash": normalized_hash(config, adaptive=is_adaptive),
                "elapsed_sec": round(time.perf_counter() - run_started, 6),
                "kpi": compact(result["kpi"]),
                "trigger_counts": trigger_counts(result["events"]),
                "audit": {key: value for key, value in audit.items() if key != "violations"},
            })
            print(json.dumps({
                "seed": seed,
                "policy": label,
                "tons": result["kpi"]["total_tons"],
                "repairs": result["kpi"]["post_assignment_repairs"],
                "audit": audit["passed"],
            }), flush=True)

    grouped = {label: [run for run in runs if run["policy"] == label] for label in configs}
    comparisons = {
        "adaptive_minus_zero_wait": paired(grouped["adaptive"], grouped["zero_wait"]),
        "adaptive_minus_fixed_0p050": paired(grouped["adaptive"], grouped["fixed_0p050"]),
        "fixed_0p050_minus_zero_wait": paired(grouped["fixed_0p050"], grouped["zero_wait"]),
    }
    contrast_pairs = {
        "adaptive_minus_zero_wait": (grouped["adaptive"], grouped["zero_wait"]),
        "adaptive_minus_fixed_0p050": (grouped["adaptive"], grouped["fixed_0p050"]),
    }
    raw_p = {}
    for name, (first, second) in contrast_pairs.items():
        second_by_seed = {run["seed"]: run for run in second}
        first_values = [float(run["kpi"]["total_tons"]) for run in first]
        second_values = [float(second_by_seed[run["seed"]]["kpi"]["total_tons"]) for run in first]
        raw_p[name] = float(ttest_rel(first_values, second_values).pvalue)
    adjusted_p = holm_adjust(raw_p)

    all_margins = [run["audit"]["margins"] for run in runs]
    audit_margin_minima = {
        key: min(float(margin[key]) for margin in all_margins if margin.get(key) is not None)
        for key in all_margins[0]
        if any(margin.get(key) is not None for margin in all_margins)
    }
    fallback_calls = sum(value for key, value in BACKEND_CALLS.items() if key != "ortools_min_cost_flow")
    output = {
        "_schema_version": "frozen-control-confirmation-result.v1",
        "description": "Fresh-seed frozen comparison of adaptive, selected short-fixed, and zero-wait clearing on the retained MCF graph",
        "protocol": protocol,
        "protocol_sha256": sha256_file(args.protocol),
        "config_hashes": {
            label: normalized_hash(config, adaptive=is_adaptive)
            for label, (_policy, config, is_adaptive) in configs.items()
        },
        "input_sha256": {
            base_path.name: sha256_file(base_path),
            adaptive_path.name: sha256_file(adaptive_path),
        },
        "summaries": {label: summarize(items) for label, items in grouped.items()},
        "paired_comparisons": comparisons,
        "frozen_contrast_inference": {
            name: {
                "raw_two_sided_p": raw_p[name],
                "holm_adjusted_p": adjusted_p[name],
                "reject_familywise_0p05": adjusted_p[name] < 0.05,
            }
            for name in raw_p
        },
        "precision_check": {
            name: {
                "observed_half_width_t": comparisons[name]["total_tons"]["ci_half_width"],
                "target_max_half_width_t": float(protocol["inference"]["precision_target_max_half_width_t"]),
                "target_met": comparisons[name]["total_tons"]["ci_half_width"]
                <= float(protocol["inference"]["precision_target_max_half_width_t"]),
            }
            for name in raw_p
        },
        "execution_manifest": {
            "planned_runs": len(seeds) * len(configs),
            "completed_runs": len(runs),
            "failed_runs": 0,
            "replaced_runs": 0,
            "excluded_runs": 0,
            "outcome_driven_analysis_changes": 0,
            "completed_utc": datetime.now(timezone.utc).isoformat(),
            "execution_note": (
                "Second deterministic execution after blind review to add repair-type "
                "instrumentation; core KPI identity against the first execution is checked "
                "outside this runner."
            ),
        },
        "repair_diagnostics": {
            label: repair_summary(items) for label, items in grouped.items()
        },
        "independent_audit": {
            "checker": "src.independent_audit.audit_serialized_log",
            "all_runs_passed": all(run["audit"]["passed"] for run in runs),
            "minimum_margins_across_runs": audit_margin_minima,
            "total_post_assignment_rechecks": sum(int(run["kpi"]["post_assignment_rechecks"]) for run in runs),
            "total_post_assignment_repairs": sum(int(run["kpi"]["post_assignment_repairs"]) for run in runs),
            "repair_breakdown_by_policy": {
                label: repair_summary(items) for label, items in grouped.items()
            },
        },
        "runs": runs,
        "solver_backend_proof": {
            **backend,
            "actual_primary_backend": "ortools_min_cost_flow",
            "backend_call_counts": dict(BACKEND_CALLS),
            "fallback_backend_calls_total": fallback_calls,
        },
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    if fallback_calls:
        raise RuntimeError(f"fallback backend used {fallback_calls} times")
    save_result(args.output, output)


if __name__ == "__main__":
    main()

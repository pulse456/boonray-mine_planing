"""Run a 2x2 sensitivity for arc pruning and loader-slot pricing."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping

TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

import src.centralized_dispatcher as dispatcher_module  # noqa: E402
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
    "mean_batch_window_min", "decision_time_total_ms",
    "decision_time_p50_ms", "decision_time_p95_ms",
    "post_assignment_rechecks", "post_assignment_repairs",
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
    return {
        "run_count": len(runs),
        **{
            f"{field}_mean": round(
                statistics.mean(float(run["kpi"][field]) for run in runs), 6
            )
            for field in PAIRED_FIELDS
        },
        "all_internal_checks_zero": all(
            int(run["kpi"][key]) == 0
            for run in runs
            for key in (
                "hard_constraint_violations", "low_soc_events",
                "unreturned_trucks",
            )
        ) and all(
            abs(float(run["kpi"][key])) <= 1e-6
            for run in runs
            for key in ("timeline_overlap_min", "time_accounting_error_min")
        ),
    }


def paired(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> dict[str, Any]:
    second_by_seed = {run["seed"]: run for run in second}
    return {
        field: mean_ci95(
            float(run["kpi"][field])
            - float(second_by_seed[run["seed"]]["kpi"][field])
            for run in first
        )
        for field in PAIRED_FIELDS
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed-start", type=int, default=20261001)
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--truck-count", type=int, default=100)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.seeds <= 1:
        parser.error("--seeds must exceed one")

    backend = instrument_backend()
    base_path = TASK_ROOT / "configs" / "layer11_refined_loading_objective.json"
    adaptive_path = TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json"
    base = load_json(base_path)
    adaptive = load_json(adaptive_path)
    graph_variants = {
        "pruned_unpriced": {
            "top_k_transport": 12, "top_k_swap": 8,
            "duplicate_penalty_weight": 0.0,
        },
        "expanded_unpriced": {
            "top_k_transport": 1000, "top_k_swap": 1000,
            "duplicate_penalty_weight": 0.0,
        },
        "pruned_priced": {
            "top_k_transport": 12, "top_k_swap": 8,
            "duplicate_penalty_weight": 1.0,
        },
        "expanded_priced": {
            "top_k_transport": 1000, "top_k_swap": 1000,
            "duplicate_penalty_weight": 1.0,
        },
    }

    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    started = time.perf_counter()
    runs: list[dict[str, Any]] = []
    config_hashes: dict[str, dict[str, str]] = {}
    for variant, approximation in graph_variants.items():
        fixed_short = {**base, **approximation, "name": f"{variant}_fixed_0p050", "batch_window_min": 0.05}
        zero_wait = {**base, **approximation, "name": f"{variant}_zero_wait", "batch_window_min": 0.0}
        adaptive_config = {**adaptive, **approximation, "name": f"{variant}_adaptive"}
        configs = {
            "fixed_0p050": ("layer11_refined", fixed_short, False),
            "zero_wait": ("layer11_refined", zero_wait, False),
            "adaptive": ("layer12_adaptive", adaptive_config, True),
        }
        config_hashes[variant] = {
            label: normalized_hash(config, adaptive=is_adaptive)
            for label, (_policy, config, is_adaptive) in configs.items()
        }
        for seed in range(args.seed_start, args.seed_start + args.seeds):
            for label, (policy, config, is_adaptive) in configs.items():
                run_started = time.perf_counter()
                result = runner.run(
                    policy,
                    truck_count=args.truck_count,
                    seed=seed,
                    scenario=scenario,
                    dispatch_config=config,
                    include_audit_log=True,
                )
                audit = audit_serialized_log(
                    result["audit_log"], runner.route_network,
                    transport_reserve_soc_pct=float(config["safety_soc"]),
                    swap_arrival_soc_pct=float(scenario.swap_arrival_safety_soc_pct),
                )
                if not audit["passed"]:
                    raise RuntimeError(
                        f"replay failed for {variant}/{label}/{seed}: "
                        f"{audit['violations'][:3]}"
                    )
                runs.append({
                    "graph_variant": variant,
                    "policy": label,
                    "seed": seed,
                    "config_hash": normalized_hash(config, adaptive=is_adaptive),
                    "elapsed_sec": round(time.perf_counter() - run_started, 6),
                    "kpi": compact(result["kpi"]),
                    "audit": {key: value for key, value in audit.items() if key != "violations"},
                })
                print(json.dumps({"variant": variant, "seed": seed, "policy": label, "tons": result["kpi"]["total_tons"], "audit": audit["passed"]}), flush=True)

    grouped = {
        variant: {
            label: [run for run in runs if run["graph_variant"] == variant and run["policy"] == label]
            for label in ("fixed_0p050", "zero_wait", "adaptive")
        }
        for variant in graph_variants
    }
    factorial_summaries = {
        variant: {label: summarize(items) for label, items in policies.items()}
        for variant, policies in grouped.items()
    }
    factorial_paired = {
        variant: {
            "adaptive_minus_fixed_0p050": paired(policies["adaptive"], policies["fixed_0p050"]),
            "adaptive_minus_zero_wait": paired(policies["adaptive"], policies["zero_wait"]),
            "fixed_0p050_minus_zero_wait": paired(policies["fixed_0p050"], policies["zero_wait"]),
        }
        for variant, policies in grouped.items()
    }
    legacy = "expanded_priced"
    fallback_calls = sum(value for key, value in BACKEND_CALLS.items() if key != "ortools_min_cost_flow")
    output = {
        "_schema_version": "mcf-approximation-sensitivity.v2",
        "description": "Post-analysis 2x2 arc-pruning by loader-slot-pricing sensitivity; no parameter tuning",
        "protocol": {
            "seed_start": args.seed_start,
            "seeds": list(range(args.seed_start, args.seed_start + args.seeds)),
            "truck_count": args.truck_count,
            "scenario": "normal-v2",
            "status": "exploratory sensitivity",
        },
        "graph_variants": {
            name: {
                **values,
                "arc_set": "retained top-k" if values["top_k_transport"] == 12 else "all generated arcs (observed maximum below 1,000)",
                "loader_slot_price": "zero" if values["duplicate_penalty_weight"] == 0 else "one nominal loading duration per successive slot",
            }
            for name, values in graph_variants.items()
        },
        "approximation": {
            **graph_variants[legacy],
            "interpretation": "Compatibility view for the expanded-priced cell of the 2x2 design",
        },
        "config_hashes": config_hashes,
        "input_sha256": {base_path.name: sha256_file(base_path), adaptive_path.name: sha256_file(adaptive_path)},
        "factorial_summaries": factorial_summaries,
        "factorial_paired_comparisons": factorial_paired,
        "summaries": factorial_summaries[legacy],
        "paired_comparisons": factorial_paired[legacy],
        "independent_audit": {
            "checker": "src.independent_audit.audit_serialized_log",
            "all_runs_passed": all(run["audit"]["passed"] for run in runs),
            "runs_passed": sum(bool(run["audit"]["passed"]) for run in runs),
            "runs_total": len(runs),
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
        raise RuntimeError(f"Fallback backend used {fallback_calls} times")
    save_result(args.output, output)


if __name__ == "__main__":
    main()

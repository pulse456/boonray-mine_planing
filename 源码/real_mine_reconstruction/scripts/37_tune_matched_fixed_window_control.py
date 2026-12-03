"""Tune fixed micro-batch windows and compare them with Layer12.

This control keeps the inherited min-cost-flow assignment objective unchanged.
Only the fixed clearing window is screened.  The selected fixed-window policy
and a fixed 0.464 min policy (the observed Layer12 mean window in the original
holdout) are then paired with Layer12 on independent seeds.
"""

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
from typing import Any, Iterable, Mapping

TASK_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TASK_ROOT.parent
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
from src.stream_json import load_json  # noqa: E402


DEFAULT_WINDOWS = (0.15, 0.30, 0.45, 0.60, 0.90, 1.20, 1.50, 1.80, 2.10)
DEFAULT_MATCHED_WINDOW = 0.464
DEFAULT_SCREENING_SEEDS = tuple(range(20260708, 20260713))
DEFAULT_HOLDOUT_SEEDS = tuple(range(20260801, 20260821))

BACKEND_CALLS: Counter[str] = Counter()

KPI_FIELDS = (
    "total_tons",
    "completed_trips",
    "truck_queue_min",
    "load_queue_min",
    "swap_queue_min",
    "dispatch_hold_min",
    "minimum_soc_pct",
    "hard_constraint_violations",
    "low_soc_events",
    "unreturned_trucks",
    "timeline_overlap_min",
    "time_accounting_error_min",
    "mean_batch_size",
    "mean_batch_window_min",
    "decision_time_total_ms",
    "decision_time_p50_ms",
    "decision_time_p95_ms",
)

PAIRED_FIELDS = (
    "total_tons",
    "completed_trips",
    "truck_queue_min",
    "load_queue_min",
    "swap_queue_min",
    "dispatch_hold_min",
    "combined_wait_min",
    "minimum_soc_pct",
    "mean_batch_size",
    "mean_batch_window_min",
    "decision_time_total_ms",
    "decision_time_p50_ms",
    "decision_time_p95_ms",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def instrument_and_verify_ortools() -> dict[str, Any]:
    """Fail closed unless OR-Tools is importable, and count backend calls."""
    if dispatcher_module.ortools_min_cost_flow is None:
        raise RuntimeError(
            "OR-Tools min-cost-flow is unavailable. Set PYTHONPATH to the "
            "Python 3.12 site-packages directory before running this script."
        )
    import ortools

    backend_methods = {
        "ortools_min_cost_flow": "clear_batch_ortools_min_cost_flow",
        "scipy_hungarian_fallback": "clear_batch_scipy_hungarian",
        "internal_min_cost_flow_fallback": "clear_batch_min_cost_flow",
        "internal_hungarian_fallback": "clear_batch_hungarian",
    }
    for label, method_name in backend_methods.items():
        original = getattr(CentralizedMinCostFlowDispatcher, method_name)

        def counted(self, *args, __label=label, __original=original, **kwargs):
            BACKEND_CALLS[__label] += 1
            return __original(self, *args, **kwargs)

        setattr(CentralizedMinCostFlowDispatcher, method_name, counted)

    return {
        "required_backend": "ortools_min_cost_flow",
        "ortools_version": ortools.__version__,
        "ortools_module_path": "ortools/__init__.py",
        "dispatcher_ortools_import_available": True,
        "python_executable": Path(sys.executable).name,
        "python_version": sys.version,
    }


def config_hash(config: Mapping[str, Any], *, adaptive: bool) -> str:
    cls = OpportunityCostBatchConfig if adaptive else CentralizedDispatchConfig
    return canonical_hash(asdict(cls.from_mapping(config)))


def fixed_config(base: Mapping[str, Any], window: float) -> dict[str, Any]:
    return {
        **base,
        "name": f"fixed_window_{window:.3f}min".replace(".", "p"),
        "batch_window_min": float(window),
    }


def compact_kpi(kpi: Mapping[str, Any]) -> dict[str, Any]:
    result = {field: kpi[field] for field in KPI_FIELDS}
    result["combined_wait_min"] = round(
        float(kpi["truck_queue_min"]) + float(kpi["dispatch_hold_min"]), 6
    )
    result["safe"] = (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
    )
    result["timeline_valid"] = (
        abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )
    return result


def mean(items: Iterable[float]) -> float:
    data = [float(item) for item in items]
    return statistics.mean(data) if data else 0.0


def summarize(runs: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "run_count": len(runs),
        "safe": all(run["kpi"]["safe"] for run in runs),
        "all_timelines_valid": all(
            run["kpi"]["timeline_valid"] for run in runs
        ),
        **{
            f"{field}_mean": round(
                mean(run["kpi"][field] for run in runs), 6
            )
            for field in PAIRED_FIELDS
        },
    }


def paired_comparison(
    layer12_runs: list[dict[str, Any]],
    fixed_runs: list[dict[str, Any]],
) -> dict[str, Any]:
    fixed_by_seed = {run["seed"]: run for run in fixed_runs}
    fixed_summary = summarize(fixed_runs)
    metrics: dict[str, Any] = {}
    for field in PAIRED_FIELDS:
        deltas = [
            float(run["kpi"][field])
            - float(fixed_by_seed[run["seed"]]["kpi"][field])
            for run in layer12_runs
        ]
        ci = mean_ci95(deltas)
        denominator = float(fixed_summary[f"{field}_mean"])
        ci["effect_pct_of_fixed_mean"] = (
            round(100.0 * ci["mean"] / denominator, 6)
            if abs(denominator) > 1e-12
            else None
        )
        metrics[field] = ci
    return {
        "direction": "Layer12 minus fixed-window control",
        "paired_seed_count": len(layer12_runs),
        "student_t_two_sided_ci": 0.95,
        "metrics": metrics,
    }


def audit(runs: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "run_count": len(runs),
        "hard_constraint_violations_total": sum(
            int(run["kpi"]["hard_constraint_violations"]) for run in runs
        ),
        "low_soc_events_total": sum(
            int(run["kpi"]["low_soc_events"]) for run in runs
        ),
        "unreturned_trucks_total": sum(
            int(run["kpi"]["unreturned_trucks"]) for run in runs
        ),
        "timeline_overlap_abs_max_min": max(
            abs(float(run["kpi"]["timeline_overlap_min"])) for run in runs
        ),
        "time_accounting_error_abs_max_min": max(
            abs(float(run["kpi"]["time_accounting_error_min"]))
            for run in runs
        ),
        "all_safe": all(run["kpi"]["safe"] for run in runs),
        "all_timelines_valid": all(
            run["kpi"]["timeline_valid"] for run in runs
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Screen fixed windows and compare the best and matched controls with Layer12."
    )
    parser.add_argument("--truck-count", type=int, default=100)
    parser.add_argument("--screen-seed-start", type=int, default=20260708)
    parser.add_argument("--screen-seeds", type=int, default=5)
    parser.add_argument("--seed-start", type=int, default=20260801)
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--matched-window", type=float, default=DEFAULT_MATCHED_WINDOW)
    parser.add_argument(
        "--windows",
        type=float,
        nargs="+",
        default=DEFAULT_WINDOWS,
        help="Nonnegative nominal fixed windows screened on development seeds.",
    )
    parser.add_argument(
        "--output",
        default="../paper/final/results/layer12_matched_fixed_window_control_20260801_20260820.json",
        help="Path relative to real_mine_reconstruction, or an absolute path.",
    )
    args = parser.parse_args()
    if args.screen_seeds <= 0 or args.seeds <= 0:
        parser.error("--screen-seeds and --seeds must be positive")
    if args.matched_window <= 0:
        parser.error("--matched-window must be positive")
    if not args.windows or any(window < 0 for window in args.windows):
        parser.error("--windows must contain one or more nonnegative values")
    if len(set(args.windows)) != len(args.windows):
        parser.error("--windows must not contain duplicates")

    backend_proof = instrument_and_verify_ortools()

    screen_seeds = tuple(
        args.screen_seed_start + index for index in range(args.screen_seeds)
    )
    holdout_seeds = tuple(args.seed_start + index for index in range(args.seeds))
    if set(screen_seeds).intersection(holdout_seeds):
        parser.error("screening and holdout seeds must be disjoint")

    base_path = TASK_ROOT / "configs" / "layer11_refined_loading_objective.json"
    layer12_path = TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json"
    base = load_json(base_path)
    layer12 = load_json(layer12_path)
    configured_screening = tuple(int(seed) for seed in layer12["screening_seeds"])
    if screen_seeds != configured_screening:
        raise ValueError(
            "fixed-window screening seeds must equal the Layer12 screening seeds: "
            f"expected={configured_screening}, got={screen_seeds}"
        )

    scenario = ScenarioConfig()
    runner = ExperimentRunner(TASK_ROOT)
    started = time.perf_counter()
    phase_started = started
    screen_runs: list[dict[str, Any]] = []
    screen_configs = {
        f"fixed_{window:.3f}": fixed_config(base, window)
        for window in args.windows
    }
    for label, config in screen_configs.items():
        for seed in screen_seeds:
            run_started = time.perf_counter()
            result = runner.run(
                "layer11_refined",
                truck_count=args.truck_count,
                seed=seed,
                scenario=scenario,
                dispatch_config=config,
            )
            screen_runs.append(
                {
                    "control": label,
                    "window_min": config["batch_window_min"],
                    "seed": seed,
                    "config_hash": config_hash(config, adaptive=False),
                    "elapsed_sec": round(time.perf_counter() - run_started, 6),
                    "kpi": compact_kpi(result["kpi"]),
                }
            )
            print(
                json.dumps(
                    {
                        "phase": "screen",
                        "control": label,
                        "seed": seed,
                        "tons": result["kpi"]["total_tons"],
                        "facility_queue": result["kpi"]["truck_queue_min"],
                        "hold": result["kpi"]["dispatch_hold_min"],
                    }
                ),
                flush=True,
            )
    screening_elapsed = time.perf_counter() - phase_started
    screen_summaries = {
        label: summarize(
            [run for run in screen_runs if run["control"] == label]
        )
        for label in screen_configs
    }
    winner = min(
        screen_summaries,
        key=lambda label: (
            not screen_summaries[label]["safe"],
            -screen_summaries[label]["total_tons_mean"],
            screen_summaries[label]["truck_queue_min_mean"],
            screen_summaries[label]["dispatch_hold_min_mean"],
        ),
    )
    winner_config = screen_configs[winner]

    validation_configs = {"tuned_fixed": winner_config}
    if abs(float(winner_config["batch_window_min"]) - args.matched_window) > 1e-12:
        validation_configs["matched_0p464_fixed"] = fixed_config(
            base, args.matched_window
        )

    phase_started = time.perf_counter()
    validation_runs: list[dict[str, Any]] = []
    for seed in holdout_seeds:
        for label, config in validation_configs.items():
            run_started = time.perf_counter()
            result = runner.run(
                "layer11_refined",
                truck_count=args.truck_count,
                seed=seed,
                scenario=scenario,
                dispatch_config=config,
            )
            validation_runs.append(
                {
                    "policy": label,
                    "window_min": config["batch_window_min"],
                    "seed": seed,
                    "config_hash": config_hash(config, adaptive=False),
                    "elapsed_sec": round(time.perf_counter() - run_started, 6),
                    "kpi": compact_kpi(result["kpi"]),
                }
            )
        run_started = time.perf_counter()
        result = runner.run(
            "layer12_adaptive",
            truck_count=args.truck_count,
            seed=seed,
            scenario=scenario,
            dispatch_config=layer12,
        )
        validation_runs.append(
            {
                "policy": "layer12_adaptive",
                "window_min": layer12["batch_window_min"],
                "seed": seed,
                "config_hash": config_hash(layer12, adaptive=True),
                "elapsed_sec": round(time.perf_counter() - run_started, 6),
                "kpi": compact_kpi(result["kpi"]),
            }
        )
        print(
            json.dumps(
                {
                    "phase": "holdout",
                    "seed": seed,
                    "tons": {
                        run["policy"]: run["kpi"]["total_tons"]
                        for run in validation_runs
                        if run["seed"] == seed
                    },
                }
            ),
            flush=True,
        )
    validation_elapsed = time.perf_counter() - phase_started

    labels = [*validation_configs, "layer12_adaptive"]
    validation_summaries = {
        label: summarize(
            [run for run in validation_runs if run["policy"] == label]
        )
        for label in labels
    }
    layer12_runs = [
        run for run in validation_runs if run["policy"] == "layer12_adaptive"
    ]
    comparisons = {
        f"layer12_vs_{label}": paired_comparison(
            layer12_runs,
            [run for run in validation_runs if run["policy"] == label],
        )
        for label in validation_configs
    }

    input_paths = {
        "layer11_config": base_path,
        "layer12_config": layer12_path,
        "task_type_inference": TASK_ROOT / "outputs" / "task_type_inference.json",
        "road_segments": TASK_ROOT / "outputs" / "real_road_segments.json",
        "energy_table": TASK_ROOT / "outputs" / "complete_energy_model_table.json",
        "viewer_data": TASK_ROOT / "web" / "viewer_data.json",
        "experiment_runner": TASK_ROOT / "src" / "experiment_runner.py",
        "centralized_dispatcher": TASK_ROOT / "src" / "centralized_dispatcher.py",
    }
    result = {
        "_schema_version": "layer12-matched-fixed-control.v1",
        "description": (
            "Safety-first fixed-window tuning on the Layer12 screening seeds, "
            "followed by an independent paired comparison with Layer12."
        ),
        "command": [Path(sys.executable).name, *sys.argv],
        "selection_rule": [
            "all runs safe",
            "maximum mean total_tons",
            "minimum mean facility queue (truck_queue_min)",
            "minimum mean dispatch_hold_min",
        ],
        "protocol": {
            "truck_count": args.truck_count,
            "scenario": scenario.as_payload(),
            "scenario_hash": canonical_hash(scenario.as_payload()),
            "screening_seeds": list(screen_seeds),
            "holdout_seeds": list(holdout_seeds),
            "fixed_window_grid_min": list(args.windows),
            "matched_fixed_window_min": args.matched_window,
        },
        "config_hashes": {
            "base_layer11_normalized": config_hash(base, adaptive=False),
            "layer12_normalized": config_hash(layer12, adaptive=True),
            "screening_candidates": {
                label: config_hash(config, adaptive=False)
                for label, config in screen_configs.items()
            },
            "validation_controls": {
                label: config_hash(config, adaptive=False)
                for label, config in validation_configs.items()
            },
        },
        "solver_backend_proof": {
            **backend_proof,
            "backend_method_call_counts": dict(BACKEND_CALLS),
            "actual_primary_backend": (
                "ortools_min_cost_flow"
                if BACKEND_CALLS["ortools_min_cost_flow"] > 0
                else "ERROR_no_ortools_calls_observed"
            ),
            "fallback_backend_calls_total": sum(
                count
                for label, count in BACKEND_CALLS.items()
                if label != "ortools_min_cost_flow"
            ),
        },
        "input_sha256": {
            label: {
                "path": path.resolve().relative_to(REPO_ROOT.resolve()).as_posix(),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
            for label, path in input_paths.items()
        },
        "screening": {
            "selected": winner,
            "selected_window_min": winner_config["batch_window_min"],
            "summaries": screen_summaries,
            "runs": screen_runs,
        },
        "holdout": {
            "summaries": validation_summaries,
            "paired_comparisons": comparisons,
            "safety_time_audits": {
                label: audit(
                    [run for run in validation_runs if run["policy"] == label]
                )
                for label in labels
            },
            "runs": validation_runs,
        },
        "timing": {
            "screening_elapsed_sec": round(screening_elapsed, 6),
            "holdout_elapsed_sec": round(validation_elapsed, 6),
            "total_elapsed_sec": round(time.perf_counter() - started, 6),
            "screening_simulation_count": len(screen_runs),
            "holdout_simulation_count": len(validation_runs),
        },
    }
    output = Path(args.output)
    if not output.is_absolute():
        output = TASK_ROOT / output
    save_result(output.resolve(), result)
    print(
        json.dumps(
            {
                "selected": winner,
                "selected_window_min": winner_config["batch_window_min"],
                "holdout_summaries": validation_summaries,
                "paired_comparisons": comparisons,
                "output": str(output.resolve()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

"""Train and test the Zhao et al. D3QN trigger adapted to mine dispatch.

The experiment transfers the upper-agent wait/reschedule decision while
holding the paper's safety-screened minimum-cost-flow assignment layer fixed.
Training, model selection, and testing use disjoint random seeds.  Existing
paper baselines are read from their frozen confirmation artifact so they are
not needlessly rerun or retuned after the test set has been opened.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping


TASK_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TASK_ROOT.parent
sys.path.insert(0, str(TASK_ROOT))

from src.centralized_dispatcher import OpportunityCostBatchConfig  # noqa: E402
from src.experiment_runner import (  # noqa: E402
    ExperimentRunner,
    ScenarioConfig,
    canonical_hash,
    mean_ci95,
    save_result,
)
from src.hrl_sota_dispatcher import (  # noqa: E402
    D3QNAgent,
    ZhaoHRLTriggerConfig,
    ZhaoHRLTriggerMCFDispatcher,
)
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.stream_json import load_json, write_json  # noqa: E402
import src.simulator as simulator_module  # noqa: E402


TRAINING_SEEDS = tuple(range(20271601, 20271607))
SELECTION_SEEDS = tuple(range(20271621, 20271627))
TEST_SEEDS = tuple(range(20271441, 20271461))
MODEL_SEEDS = (20271681, 20271682, 20271683)
METRICS = (
    "total_tons",
    "completed_trips",
    "truck_queue_min",
    "load_queue_min",
    "swap_queue_min",
    "dispatch_hold_min",
    "minimum_soc_pct",
    "decision_time_total_ms",
    "decision_time_p50_ms",
    "decision_time_p95_ms",
    "mean_batch_size",
    "mean_batch_window_min",
    "batch_count",
    "post_assignment_repairs",
    "hard_constraint_violations",
    "low_soc_events",
    "unreturned_trucks",
    "timeline_overlap_min",
    "time_accounting_error_min",
)


def safe(kpi: Mapping[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def compact(kpi: Mapping[str, Any]) -> dict[str, Any]:
    result = {key: kpi[key] for key in METRICS}
    for key in (
        "d3qn_wait_count",
        "d3qn_clear_count",
        "d3qn_override_count",
        "d3qn_q_margin_mean",
        "d3qn_state_count",
        "d3qn_training_steps",
        "d3qn_epsilon",
    ):
        result[key] = kpi.get(key, 0)
    return result


def train_worker(
    payload: tuple[int, dict[str, Any], tuple[int, ...], int]
) -> dict[str, Any]:
    model_seed, base_config, training_seeds, passes = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    agent = D3QNAgent(
        seed=model_seed,
        gamma=0.99,
        learning_rate=1e-2,
        target_ema_decay=5e-3,
        epsilon_start=1.0,
        epsilon_end=1e-2,
        epsilon_decay_steps=max(6000, passes * len(training_seeds) * 900),
        replay_capacity=50000,
        batch_size=64,
    )
    history = []
    started = time.perf_counter()
    for pass_index in range(passes):
        ordered = list(training_seeds)
        agent.rng.shuffle(ordered)
        for episode_index, seed in enumerate(ordered):
            dispatcher = ZhaoHRLTriggerMCFDispatcher(
                simulator_module,
                runner.task_summary,
                runner.route_network,
                seed=seed,
                scenario=scenario.as_payload(),
                truck_count=100,
                config=base_config,
                training_agent=agent,
            )
            kpi = dispatcher.run()
            history.append(
                {
                    "pass": pass_index + 1,
                    "episode": episode_index + 1,
                    "seed": seed,
                    "total_tons": kpi["total_tons"],
                    "wait": kpi["d3qn_wait_count"],
                    "clear": kpi["d3qn_clear_count"],
                    "override": kpi["d3qn_override_count"],
                    "epsilon": kpi["d3qn_epsilon"],
                    "training_steps": kpi["d3qn_training_steps"],
                    "safe": safe(kpi),
                }
            )
    config = agent.export_config(base_config)
    config["d3qn_training_model_seed"] = model_seed
    config["d3qn_training_passes"] = passes
    config["d3qn_training_seeds"] = list(training_seeds)
    return {
        "model_seed": model_seed,
        "config": config,
        "history": history,
        "all_training_runs_safe": all(row["safe"] for row in history),
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }


def selection_worker(
    payload: tuple[int, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    seed, candidates = payload
    runner = ExperimentRunner(TASK_ROOT)
    rows = []
    for candidate in candidates:
        output = runner.run(
            "zhao_hrl_d3qn_mcf",
            truck_count=100,
            seed=seed,
            scenario=ScenarioConfig(),
            dispatch_config=candidate["config"],
        )
        rows.append(
            {
                "model_seed": candidate["model_seed"],
                "seed": seed,
                "kpi": compact(output["kpi"]),
                "safe": safe(output["kpi"]),
            }
        )
    return rows


def test_worker(payload: tuple[int, dict[str, Any]]) -> dict[str, Any]:
    seed, config = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    started = time.perf_counter()
    output = runner.run(
        "zhao_hrl_d3qn_mcf",
        truck_count=100,
        seed=seed,
        scenario=scenario,
        dispatch_config=config,
        include_audit_log=True,
    )
    audit = audit_serialized_log(
        output["audit_log"],
        runner.route_network,
        transport_reserve_soc_pct=float(config["safety_soc"]),
        swap_arrival_soc_pct=float(scenario.swap_arrival_safety_soc_pct),
    )
    return {
        "policy": "zhao_hrl_d3qn_mcf",
        "seed": seed,
        "config_hash": canonical_hash(
            asdict(ZhaoHRLTriggerConfig.from_mapping(config))
        ),
        "elapsed_sec": round(time.perf_counter() - started, 6),
        "kpi": compact(output["kpi"]),
        "safe": safe(output["kpi"]),
        "audit_passed": bool(audit["passed"]),
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {"run_count": len(rows)}
    for metric in METRICS:
        result[f"{metric}_mean"] = round(
            statistics.mean(float(row["kpi"][metric]) for row in rows), 6
        )
    for metric in (
        "d3qn_wait_count",
        "d3qn_clear_count",
        "d3qn_override_count",
        "d3qn_q_margin_mean",
        "d3qn_state_count",
    ):
        result[f"{metric}_mean"] = round(
            statistics.mean(float(row["kpi"].get(metric, 0)) for row in rows), 6
        )
    result["elapsed_sec_mean"] = round(
        statistics.mean(float(row.get("elapsed_sec", 0)) for row in rows), 6
    )
    result["all_safe"] = all(bool(row.get("safe", False)) for row in rows)
    result["all_audits_passed"] = all(
        bool(row.get("audit_passed", False)) for row in rows
    )
    return result


def paired(first: list[dict[str, Any]], second: list[dict[str, Any]]) -> dict[str, Any]:
    other = {int(row["seed"]): row for row in second}
    return {
        metric: mean_ci95(
            float(row["kpi"][metric])
            - float(other[int(row["seed"])]["kpi"][metric])
            for row in first
        )
        for metric in (
            "total_tons",
            "completed_trips",
            "truck_queue_min",
            "load_queue_min",
            "swap_queue_min",
            "dispatch_hold_min",
            "decision_time_total_ms",
            "mean_batch_size",
            "mean_batch_window_min",
            "batch_count",
        )
    }


def candidate_diagnostics(
    candidates: list[dict[str, Any]], selection_rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    diagnostics = []
    for candidate in candidates:
        rows = [
            row
            for row in selection_rows
            if row["model_seed"] == candidate["model_seed"]
        ]
        wait = statistics.mean(float(row["kpi"]["d3qn_wait_count"]) for row in rows)
        clear = statistics.mean(float(row["kpi"]["d3qn_clear_count"]) for row in rows)
        denominator = wait + clear
        clear_fraction = clear / denominator if denominator else 0.0
        tons = statistics.mean(float(row["kpi"]["total_tons"]) for row in rows)
        decision_ms = statistics.mean(
            float(row["kpi"]["decision_time_total_ms"]) for row in rows
        )
        eligible = (
            all(row["safe"] for row in rows)
            and wait > 0
            and clear > 0
            and 0.05 <= clear_fraction <= 0.95
        )
        diagnostics.append(
            {
                "model_seed": candidate["model_seed"],
                "selection_total_tons_mean": round(tons, 6),
                "selection_decision_time_total_ms_mean": round(decision_ms, 6),
                "wait_count_mean": round(wait, 6),
                "clear_count_mean": round(clear, 6),
                "clear_fraction": round(clear_fraction, 6),
                "eligible": eligible,
                "selection_score": round(tons - 0.15 * decision_ms, 6),
            }
        )
    return diagnostics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--passes", type=int, default=3)
    parser.add_argument("--replicates", type=int, default=3)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument(
        "--baseline-result",
        type=Path,
        default=REPO_ROOT
        / "paper"
        / "final"
        / "results"
        / "layer12_learned_active_confirmation_20271441_20271460.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT
        / "paper"
        / "final"
        / "results"
        / "zhao_hrl_sota_comparison_20271441_20271460.json",
    )
    parser.add_argument(
        "--config-output",
        type=Path,
        default=TASK_ROOT / "configs" / "zhao_hrl_d3qn_mcf.json",
    )
    args = parser.parse_args()
    if args.passes < 1 or args.replicates < 1:
        parser.error("passes and replicates must be positive")
    os.environ["PYTHONHASHSEED"] = "0"

    training_seeds = TRAINING_SEEDS[:2] if args.smoke else TRAINING_SEEDS
    selection_seeds = SELECTION_SEEDS[:2] if args.smoke else SELECTION_SEEDS
    test_seeds = TEST_SEEDS[:2] if args.smoke else TEST_SEEDS
    model_seeds = MODEL_SEEDS[:1] if args.smoke else MODEL_SEEDS[: args.replicates]
    passes = 1 if args.smoke else args.passes

    source_config = load_json(TASK_ROOT / "configs" / "layer12_learned_active.json")
    base_config = asdict(OpportunityCostBatchConfig.from_mapping(source_config))
    base_config.update(
        {
            "name": "zhao_hrl_d3qn_mcf",
            # Domain calibration: one clear should not be cheaper than holding
            # a typical small batch for only a fraction of a minute.  The
            # value is fixed before selection and never tuned on test seeds.
            "d3qn_reschedule_cost": 0.020,
            "d3qn_hold_cost_weight": 0.010,
            "d3qn_tons_reward_weight": 1.0,
            "d3qn_queue_cost_weight": 0.001,
            "d3qn_hard_violation_cost": 1000.0,
        }
    )
    started = time.perf_counter()

    candidates = []
    with ProcessPoolExecutor(max_workers=min(args.workers, len(model_seeds))) as executor:
        futures = {
            executor.submit(
                train_worker,
                (seed, base_config, training_seeds, passes),
            ): seed
            for seed in model_seeds
        }
        for future in as_completed(futures):
            candidate = future.result()
            candidates.append(candidate)
            print(
                json.dumps(
                    {
                        "stage": "training",
                        "model_seed": candidate["model_seed"],
                        "elapsed_sec": candidate["elapsed_sec"],
                        "final": candidate["history"][-1],
                    }
                ),
                flush=True,
            )
    candidates.sort(key=lambda row: row["model_seed"])

    selection_rows = []
    candidate_payload = [
        {"model_seed": row["model_seed"], "config": row["config"]}
        for row in candidates
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(selection_worker, (seed, candidate_payload)): seed
            for seed in selection_seeds
        }
        for future in as_completed(futures):
            rows = future.result()
            selection_rows.extend(rows)
            print(
                json.dumps(
                    {
                        "stage": "selection",
                        "seed": futures[future],
                        "tons": {
                            str(row["model_seed"]): row["kpi"]["total_tons"]
                            for row in rows
                        },
                    }
                ),
                flush=True,
            )
    diagnostics = candidate_diagnostics(candidates, selection_rows)
    eligible = [row for row in diagnostics if row["eligible"]]
    print(json.dumps({"stage": "selection_gate", "candidates": diagnostics}), flush=True)
    if not eligible and args.smoke:
        eligible = [row for row in diagnostics if all(
            selection_row["safe"]
            for selection_row in selection_rows
            if selection_row["model_seed"] == row["model_seed"]
        )]
    if not eligible:
        raise RuntimeError(
            "No safe, behaviorally non-degenerate D3QN candidate on selection seeds"
        )
    selected_diag = max(
        eligible,
        key=lambda row: (row["selection_score"], row["selection_total_tons_mean"]),
    )
    selected_training = next(
        row for row in candidates if row["model_seed"] == selected_diag["model_seed"]
    )
    selected_config = dict(selected_training["config"])
    selected_config["selection_reason"] = (
        "Among safe D3QN replicas that used both wait and clear actions and had "
        "a selection clear fraction in [0.05, 0.95], maximize held-out tonnage "
        "minus 0.15 times cumulative decision milliseconds."
    )
    normalized_hash = canonical_hash(
        asdict(ZhaoHRLTriggerConfig.from_mapping(selected_config))
    )
    selected_config["_config_hash"] = normalized_hash
    selected_config["_config_hash_scope"] = "normalized ZhaoHRLTriggerConfig"
    args.config_output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.config_output, selected_config)

    test_rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(test_worker, (seed, selected_config)): seed
            for seed in test_seeds
        }
        for future in as_completed(futures):
            row = future.result()
            test_rows.append(row)
            print(
                json.dumps(
                    {
                        "stage": "test",
                        "seed": row["seed"],
                        "tons": row["kpi"]["total_tons"],
                        "wait": row["kpi"]["d3qn_wait_count"],
                        "clear": row["kpi"]["d3qn_clear_count"],
                        "safe": row["safe"],
                        "audit": row["audit_passed"],
                    }
                ),
                flush=True,
            )
    test_rows.sort(key=lambda row: row["seed"])

    frozen = load_json(args.baseline_result)
    expected = list(test_seeds)
    if list(frozen["protocol"]["test_seeds"])[: len(expected)] != expected:
        raise RuntimeError("frozen baseline artifact does not match test seeds")
    baseline_labels = (
        "adaptive_learned_active",
        "fixed_0p050",
        "zero_wait",
        "adaptive_analytic",
    )
    baseline_rows = {
        label: [
            row
            for row in frozen["runs"]
            if row["policy"] == label and int(row["seed"]) in test_seeds
        ]
        for label in baseline_labels
    }
    summaries = {"zhao_hrl_d3qn_mcf": summarize(test_rows)}
    summaries.update(
        {
            label: frozen["summaries"][label]
            if not args.smoke
            else summarize(rows)
            for label, rows in baseline_rows.items()
        }
    )
    comparisons = {
        f"zhao_hrl_d3qn_mcf_minus_{label}": paired(test_rows, rows)
        for label, rows in baseline_rows.items()
    }
    result = {
        "_schema_version": "zhao-hrl-trigger-sota-comparison.v1",
        "description": (
            "Controlled cross-domain reproduction of the upper D3QN trigger "
            "from Zhao et al. (IJPR), with the common safety-screened MCF lower "
            "layer retained for mine dispatch."
        ),
        "source": {
            "title": "Large-scale dynamic surgical scheduling under uncertainty by hierarchical reinforcement learning",
            "doi": "10.1080/00207543.2024.2361449",
            "transferred": (
                "Upper dueling Double-DQN binary rescheduling trigger, aggregate "
                "state representation, replay, epsilon-greedy exploration, "
                "Double-DQN target, and source hyperparameters."
            ),
            "not_transferred": (
                "The surgical PPO-guided local-search lower agent, because its "
                "OR-specific operators are not homologous to truck assignment; "
                "the unchanged MCF isolates release-timing performance."
            ),
        },
        "protocol": {
            "truck_count": 100,
            "training_seeds": list(training_seeds),
            "selection_seeds": list(selection_seeds),
            "test_seeds": list(test_seeds),
            "model_seeds": list(model_seeds),
            "training_passes": passes,
            "seed_sets_disjoint": not (
                set(training_seeds) & set(selection_seeds)
                or set(training_seeds) & set(test_seeds)
                or set(selection_seeds) & set(test_seeds)
            ),
            "assignment_layer_control": (
                "All compared centralized release policies use the same "
                "safety-screened MCF assignment parameters."
            ),
            "test_baseline_artifact": str(args.baseline_result.resolve()),
            "python_hash_seed": 0,
            "smoke": bool(args.smoke),
        },
        "training_candidates": candidates,
        "selection_rows": sorted(
            selection_rows, key=lambda row: (row["seed"], row["model_seed"])
        ),
        "selection_diagnostics": diagnostics,
        "selected_model_seed": selected_diag["model_seed"],
        "selected_config": selected_config,
        "selected_config_hash": normalized_hash,
        "summaries": summaries,
        "paired_comparisons": comparisons,
        "test_runs": test_rows,
        "all_test_runs_safe": all(row["safe"] for row in test_rows),
        "all_test_audits_passed": all(row["audit_passed"] for row in test_rows),
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    print(
        json.dumps(
            {
                "selected_model_seed": selected_diag["model_seed"],
                "selection": diagnostics,
                "summaries": summaries,
                "comparisons": comparisons,
                "output": str(args.output),
                "config_output": str(args.config_output),
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()

"""Train, select, and test the adapted Noriega open-pit DDQN baseline."""

from __future__ import annotations

import argparse
import json
import math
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

from src.centralized_dispatcher import CentralizedDispatchConfig  # noqa: E402
from src.experiment_runner import (  # noqa: E402
    ExperimentRunner,
    ScenarioConfig,
    canonical_hash,
    mean_ci95,
    save_result,
)
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.noriega_ddqn_dispatcher import (  # noqa: E402
    NoriegaDDQNAgent,
    NoriegaDDQNConfig,
    NoriegaSequentialDDQNDispatcher,
)
from src.stream_json import load_json, write_json  # noqa: E402
import src.simulator as simulator_module  # noqa: E402


TRAINING_SEED_BASE = 2027180100
SELECTION_SEEDS = tuple(range(20271821, 20271827))
TEST_SEEDS = tuple(range(20271441, 20271461))
MODEL_SEEDS = (20271881, 20271882, 20271883)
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
        "ddqn_action_counts",
        "ddqn_transport_count",
        "ddqn_shield_count",
        "ddqn_q_margin_mean",
        "ddqn_reward_mean",
        "ddqn_transition_count",
        "ddqn_training_steps",
        "ddqn_action_steps",
        "ddqn_target_updates",
        "ddqn_epsilon",
        "ddqn_loss_tail_mean",
    ):
        result[key] = kpi.get(key, 0)
    return result


def train_worker(
    payload: tuple[int, dict[str, Any], int, int]
) -> dict[str, Any]:
    model_seed, base_config, episodes, log_every = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    agent = NoriegaDDQNAgent(
        seed=model_seed,
        gamma=0.99,
        learning_rate=2.5e-6,
        replay_capacity=200000,
        batch_size=32,
        target_update_frequency=25000,
        update_frequency=1,
        warmup_transitions=2000,
        epsilon_start=1.0,
        epsilon_end=0.01,
        # The source reports convergence after roughly 1,500 episodes with
        # about 600 decisions per episode.  Use that disclosed interaction
        # count instead of tying exploration decay to an arbitrary local
        # episode budget.
        epsilon_decay_steps=900000,
    )
    history = []
    started = time.perf_counter()
    for episode in range(episodes):
        seed = TRAINING_SEED_BASE + episode
        dispatcher = NoriegaSequentialDDQNDispatcher(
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
        action_counts = list(kpi["ddqn_action_counts"].values())
        total_actions = sum(action_counts)
        probabilities = [count / total_actions for count in action_counts if count]
        entropy = -sum(p * math.log(p) for p in probabilities) / math.log(
            len(action_counts)
        )
        row = {
            "episode": episode + 1,
            "seed": seed,
            "total_tons": kpi["total_tons"],
            "completed_trips": kpi["completed_trips"],
            "queue_min": kpi["truck_queue_min"],
            "shield": kpi["ddqn_shield_count"],
            "action_entropy": round(entropy, 6),
            "training_steps": agent.training_steps,
            "target_updates": agent.target_updates,
            "epsilon": round(agent.epsilon, 8),
            "loss_tail_mean": kpi["ddqn_loss_tail_mean"],
            "reward_mean": kpi["ddqn_reward_mean"],
            "safe": safe(kpi),
        }
        history.append(row)
        if (episode + 1) % log_every == 0 or episode + 1 == episodes:
            tail = history[-min(log_every, len(history)) :]
            print(
                json.dumps(
                    {
                        "stage": "training_progress",
                        "model_seed": model_seed,
                        "episode": episode + 1,
                        "tons_tail_mean": round(
                            statistics.mean(item["total_tons"] for item in tail), 3
                        ),
                        "entropy_tail_mean": round(
                            statistics.mean(item["action_entropy"] for item in tail), 4
                        ),
                        "epsilon": row["epsilon"],
                        "training_steps": row["training_steps"],
                        "elapsed_sec": round(time.perf_counter() - started, 1),
                    }
                ),
                flush=True,
            )

    model_rel = Path("models") / f"noriega_ddqn_seed_{model_seed}.pt"
    model_path = TASK_ROOT / model_rel
    metadata = {
        "source_doi": "10.1016/j.cor.2024.106815",
        "model_seed": model_seed,
        "training_episodes": episodes,
        "training_seed_base": TRAINING_SEED_BASE,
        "state_size": 68,
        "action_size": 10,
        "hidden_layers": 6,
        "hidden_size": 600,
        "training_steps": agent.training_steps,
        "target_updates": agent.target_updates,
        "final_epsilon": agent.epsilon,
    }
    sha256 = agent.save(model_path, metadata)
    config = dict(base_config)
    config.update(
        {
            "name": "noriega_ddqn_safe",
            "model_path": model_rel.as_posix(),
            "model_sha256": sha256,
            "state_size": 68,
            "action_size": 10,
            "hidden_size": 600,
            "hidden_layers": 6,
            "ddqn_gamma": 0.99,
            "ddqn_learning_rate": 2.5e-6,
            "ddqn_replay_capacity": 200000,
            "ddqn_batch_size": 32,
            "ddqn_target_update_frequency": 25000,
            "ddqn_update_frequency": 1,
            "ddqn_warmup_transitions": 2000,
            "training_model_seed": model_seed,
            "training_episodes": episodes,
            "training_seed_base": TRAINING_SEED_BASE,
            "training_steps": agent.training_steps,
            "target_updates": agent.target_updates,
            "final_epsilon": agent.epsilon,
        }
    )
    return {
        "model_seed": model_seed,
        "config": config,
        "history": history,
        "all_training_runs_safe": all(row["safe"] for row in history),
        "elapsed_sec": round(time.perf_counter() - started, 6),
    }


def evaluate_worker(
    payload: tuple[int, list[tuple[int, dict[str, Any]]], bool]
) -> list[dict[str, Any]]:
    seed, candidates, audit_required = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = ScenarioConfig()
    rows = []
    for model_seed, config in candidates:
        started = time.perf_counter()
        output = runner.run(
            "noriega_ddqn_safe",
            truck_count=100,
            seed=seed,
            scenario=scenario,
            dispatch_config=config,
            include_audit_log=audit_required,
        )
        audit_passed = None
        if audit_required:
            audit = audit_serialized_log(
                output["audit_log"],
                runner.route_network,
                transport_reserve_soc_pct=float(config["safety_soc"]),
                swap_arrival_soc_pct=float(scenario.swap_arrival_safety_soc_pct),
            )
            audit_passed = bool(audit["passed"])
        rows.append(
            {
                "policy": "noriega_ddqn_safe",
                "model_seed": model_seed,
                "seed": seed,
                "config_hash": canonical_hash(
                    asdict(NoriegaDDQNConfig.from_mapping(config))
                ),
                "elapsed_sec": round(time.perf_counter() - started, 6),
                "kpi": compact(output["kpi"]),
                "safe": safe(output["kpi"]),
                "audit_passed": audit_passed,
            }
        )
    return rows


def action_diagnostics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    aggregate: dict[str, float] = {}
    for row in rows:
        for key, value in row["kpi"].get("ddqn_action_counts", {}).items():
            aggregate[key] = aggregate.get(key, 0.0) + float(value)
    total = sum(aggregate.values())
    probabilities = [value / total for value in aggregate.values() if value > 0]
    entropy = (
        -sum(p * math.log(p) for p in probabilities) / math.log(len(aggregate))
        if total and len(aggregate) > 1
        else 0.0
    )
    return {
        "nonzero_action_count": sum(value > 0 for value in aggregate.values()),
        "maximum_action_fraction": max(aggregate.values(), default=0.0) / max(1.0, total),
        "normalized_action_entropy": entropy,
        "aggregate_action_counts": dict(sorted(aggregate.items())),
    }


def selection_diagnostics(
    candidates: list[dict[str, Any]], rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    diagnostics = []
    for candidate in candidates:
        subset = [
            row for row in rows if row["model_seed"] == candidate["model_seed"]
        ]
        action = action_diagnostics(subset)
        tons = statistics.mean(float(row["kpi"]["total_tons"]) for row in subset)
        decision_ms = statistics.mean(
            float(row["kpi"]["decision_time_total_ms"]) for row in subset
        )
        eligible = (
            all(row["safe"] for row in subset)
            and action["nonzero_action_count"] >= 4
            and action["maximum_action_fraction"] <= 0.75
            and action["normalized_action_entropy"] >= 0.25
        )
        diagnostics.append(
            {
                "model_seed": candidate["model_seed"],
                "total_tons_mean": round(tons, 6),
                "decision_time_total_ms_mean": round(decision_ms, 6),
                **action,
                "eligible": eligible,
                "selection_score": round(tons - 0.05 * decision_ms, 6),
            }
        )
    return diagnostics


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {"run_count": len(rows)}
    for metric in METRICS:
        result[f"{metric}_mean"] = round(
            statistics.mean(float(row["kpi"][metric]) for row in rows), 6
        )
    for metric in (
        "ddqn_transport_count",
        "ddqn_shield_count",
        "ddqn_q_margin_mean",
        "ddqn_transition_count",
    ):
        result[f"{metric}_mean"] = round(
            statistics.mean(float(row["kpi"].get(metric, 0)) for row in rows), 6
        )
    result["action_diagnostics"] = action_diagnostics(rows)
    result["elapsed_sec_mean"] = round(
        statistics.mean(float(row.get("elapsed_sec", 0.0)) for row in rows), 6
    )
    result["all_safe"] = all(row["safe"] for row in rows)
    audits = [row.get("audit_passed") for row in rows]
    result["all_audits_passed"] = all(value is True for value in audits)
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
            "batch_count",
        )
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episodes", type=int, default=400)
    parser.add_argument("--replicates", type=int, default=3)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--log-every", type=int, default=10)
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
        "--zhao-result",
        type=Path,
        default=REPO_ROOT
        / "paper"
        / "final"
        / "results"
        / "zhao_hrl_sota_comparison_20271441_20271460.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT
        / "paper"
        / "final"
        / "results"
        / "noriega_ddqn_sota_comparison_20271441_20271460.json",
    )
    parser.add_argument(
        "--config-output",
        type=Path,
        default=TASK_ROOT / "configs" / "noriega_ddqn_safe.json",
    )
    args = parser.parse_args()
    if args.episodes < 1 or args.replicates < 1 or args.log_every < 1:
        parser.error("episodes, replicates, and log-every must be positive")
    os.environ["PYTHONHASHSEED"] = "0"
    episodes = 3 if args.smoke else args.episodes
    model_seeds = MODEL_SEEDS[:1] if args.smoke else MODEL_SEEDS[: args.replicates]
    selection_seeds = SELECTION_SEEDS[:2] if args.smoke else SELECTION_SEEDS
    test_seeds = TEST_SEEDS[:2] if args.smoke else TEST_SEEDS

    source = load_json(TASK_ROOT / "configs" / "layer12_learned_active.json")
    base = asdict(CentralizedDispatchConfig.from_mapping(source))
    base.update(
        {
            "name": "noriega_ddqn_safe",
            "target_total_tons": 216000.0,
            "reward_loader_shortfall_weight": 1.0,
            "reward_destination_shortfall_weight": 1.0,
            "reward_goal": 100.0,
        }
    )
    started = time.perf_counter()
    candidates = []
    with ProcessPoolExecutor(max_workers=min(args.workers, len(model_seeds))) as executor:
        futures = {
            executor.submit(
                train_worker,
                (model_seed, base, episodes, min(args.log_every, episodes)),
            ): model_seed
            for model_seed in model_seeds
        }
        for future in as_completed(futures):
            candidate = future.result()
            candidates.append(candidate)
            print(
                json.dumps(
                    {
                        "stage": "training_complete",
                        "model_seed": candidate["model_seed"],
                        "elapsed_sec": candidate["elapsed_sec"],
                        "final": candidate["history"][-1],
                    }
                ),
                flush=True,
            )
    candidates.sort(key=lambda row: row["model_seed"])

    candidate_payload = [
        (candidate["model_seed"], candidate["config"])
        for candidate in candidates
    ]
    selection_rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(evaluate_worker, (seed, candidate_payload, False)): seed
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
    diagnostics = selection_diagnostics(candidates, selection_rows)
    print(
        json.dumps({"stage": "selection_gate", "candidates": diagnostics}),
        flush=True,
    )
    eligible = [item for item in diagnostics if item["eligible"]]
    if not eligible and args.smoke:
        eligible = diagnostics
    if not eligible:
        raise RuntimeError("No safe, behaviorally non-degenerate DDQN candidate")
    selected_diag = max(
        eligible, key=lambda item: (item["selection_score"], item["total_tons_mean"])
    )
    selected = next(
        item for item in candidates if item["model_seed"] == selected_diag["model_seed"]
    )
    selected_config = dict(selected["config"])
    selected_config["selection_reason"] = (
        "Among safe replicas using at least four production actions, with maximum "
        "action share <= 0.75 and normalized action entropy >= 0.25, maximize "
        "held-out tonnage minus 0.05 times cumulative decision milliseconds."
    )
    normalized_hash = canonical_hash(
        asdict(NoriegaDDQNConfig.from_mapping(selected_config))
    )
    selected_config["_config_hash"] = normalized_hash
    selected_config["_config_hash_scope"] = "normalized NoriegaDDQNConfig"
    args.config_output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.config_output, selected_config)

    test_rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        payload = [(selected_diag["model_seed"], selected_config)]
        futures = {
            executor.submit(evaluate_worker, (seed, payload, True)): seed
            for seed in test_seeds
        }
        for future in as_completed(futures):
            row = future.result()[0]
            test_rows.append(row)
            print(
                json.dumps(
                    {
                        "stage": "test",
                        "seed": row["seed"],
                        "tons": row["kpi"]["total_tons"],
                        "queue": row["kpi"]["truck_queue_min"],
                        "shield": row["kpi"]["ddqn_shield_count"],
                        "safe": row["safe"],
                        "audit": row["audit_passed"],
                    }
                ),
                flush=True,
            )
    test_rows.sort(key=lambda row: row["seed"])

    frozen = load_json(args.baseline_result)
    zhao = load_json(args.zhao_result)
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
    zhao_rows = [
        row for row in zhao["test_runs"] if int(row["seed"]) in test_seeds
    ]
    comparison_rows = {**baseline_rows, "zhao_hrl_d3qn_mcf": zhao_rows}
    summaries = {"noriega_ddqn_safe": summarize(test_rows)}
    for label, rows in comparison_rows.items():
        if args.smoke:
            summaries[label] = summarize(rows)
        elif label == "zhao_hrl_d3qn_mcf":
            summaries[label] = zhao["summaries"][label]
        else:
            summaries[label] = frozen["summaries"][label]
    comparisons = {
        f"noriega_ddqn_safe_minus_{label}": paired(test_rows, rows)
        for label, rows in comparison_rows.items()
    }
    result = {
        "_schema_version": "noriega-ddqn-sota-comparison.v1",
        "description": (
            "End-to-end, direct-domain reproduction of the Noriega et al. "
            "sequential DDQN dispatching method with the minimum BEV safety shield."
        ),
        "source": {
            "title": "Deep Reinforcement Learning based real-time open-pit mining truck dispatching system",
            "doi": "10.1016/j.cor.2024.106815",
            "retained": (
                "Sequential production-path action, source state layout, six "
                "600-unit hidden layers, DDQN, uniform replay, epsilon-greedy, "
                "and reported principal hyperparameters."
            ),
            "adapted": (
                "External SOC/swap/return action shield; grade term omitted because "
                "the target system has no ore-grade variable; quantity reward mapped "
                "to the paper's shovel/destination production outputs."
            ),
        },
        "protocol": {
            "truck_count": 100,
            "training_seed_base": TRAINING_SEED_BASE,
            "training_episodes": episodes,
            "selection_seeds": list(selection_seeds),
            "test_seeds": list(test_seeds),
            "model_seeds": list(model_seeds),
            "seed_sets_disjoint": not (
                {TRAINING_SEED_BASE + index for index in range(episodes)}
                & set(selection_seeds)
                or {TRAINING_SEED_BASE + index for index in range(episodes)}
                & set(test_seeds)
                or set(selection_seeds) & set(test_seeds)
            ),
            "test_baseline_artifact": str(args.baseline_result.resolve()),
            "zhao_baseline_artifact": str(args.zhao_result.resolve()),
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

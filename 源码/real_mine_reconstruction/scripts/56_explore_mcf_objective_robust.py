"""Time-boxed exploration: retune the shared MCF bid-cost weights (bonus).

Extends the script-20 tuning idea with a distributionally robust objective
over the four stress profiles.  The search only touches the eleven bid-cost
weights; every safety threshold (safety_soc, swap_arrival_safety_soc) and the
clearing pipeline stay frozen.  The tuned weights are kept only if they beat
the incumbent on the selection seeds in every profile and by at least the
--keep-threshold tonnes in the mean; otherwise the exploration is reported as
inconclusive and dropped.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.centralized_dispatcher import CentralizedDispatchConfig  # noqa: E402
from src.experiment_runner import (  # noqa: E402
    ExperimentRunner,
    canonical_hash,
    mean_ci95,
    save_result,
)
from src.stream_json import load_json, write_json  # noqa: E402


def _fill_defaults(base: dict[str, Any]) -> dict[str, Any]:
    """Overlay dataclass defaults so every searched key exists explicitly."""
    filled = {
        field: getattr(CentralizedDispatchConfig, field)
        for field in CentralizedDispatchConfig.__dataclass_fields__
    }
    filled.update({key: value for key, value in base.items() if not key.startswith("_")})
    return filled


def _load_stress_module():
    path = TASK_ROOT / "scripts" / "42_run_random_event_stress_test.py"
    spec = importlib.util.spec_from_file_location("stress42", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


stress = _load_stress_module()
PROFILES = ("nominal", "mild", "moderate", "compound_severe")

TRAIN_SEEDS = tuple(range(20273101, 20273113))
SELECTION_SEEDS = tuple(range(20273201, 20273209))

WEIGHT_SPECS: dict[str, dict[str, Any]] = {
    "load_wait_weight": {"lo": 0.80, "hi": 1.90},
    "dump_wait_weight": {"lo": 0.70, "hi": 1.60},
    "shovel_balance_weight": {"lo": 0.00, "hi": 0.35},
    "duplicate_penalty_weight": {"lo": 0.00, "hi": 1.60},
    "soc_reward_weight": {"lo": 0.005, "hi": 0.060},
    "payload_reward_weight": {"lo": 0.000, "hi": 0.060},
    "swap_wait_weight": {"lo": 1.00, "hi": 2.40},
    "station_balance_weight": {"lo": 0.80, "hi": 2.00},
    "swap_service_cost": {"lo": 2.50, "hi": 5.50},
    "swap_slot_penalty": {"lo": 6.00, "hi": 12.00},
    "top_k_transport": {"lo": 10, "hi": 16, "kind": "int"},
}

CEM_RNG_SEED = 20260818


def seeds_per_profile(seeds: tuple[int, ...]) -> dict[str, tuple[int, ...]]:
    n = len(seeds) // len(PROFILES)
    return {profile: seeds[i * n:(i + 1) * n] for i, profile in enumerate(PROFILES)}


def safe(kpi: dict[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def evaluate_config(
    config: dict[str, Any],
    profile_seeds: dict[str, tuple[int, ...]],
    reference: dict[str, float],
) -> dict[str, Any]:
    runner = ExperimentRunner(TASK_ROOT)
    per_profile: dict[str, dict[str, float]] = {}
    unsafe = 0
    decision_ms: list[float] = []
    for profile in PROFILES:
        tons: list[float] = []
        for seed in profile_seeds[profile]:
            scenario = stress.generate_risk_scenario(
                profile, replicate=1, seed=seed, truck_count=100
            )
            output = runner.run(
                "layer11_refined",
                truck_count=100,
                seed=seed,
                scenario=scenario,
                dispatch_config=config,
            )
            kpi = output["kpi"]
            tons.append(float(kpi["total_tons"]))
            decision_ms.append(float(kpi["decision_time_total_ms"]))
            if not safe(kpi):
                unsafe += 1
        tons_mean = statistics.mean(tons)
        per_profile[profile] = {
            "tons_mean": round(tons_mean, 3),
            "delta_vs_incumbent": round(tons_mean - reference[profile], 3),
        }
    deltas = [per_profile[p]["delta_vs_incumbent"] for p in PROFILES]
    score = (
        -1_000_000_000.0 - unsafe
        if unsafe
        else min(deltas) + 0.5 * (sum(deltas) / len(deltas)) - 0.05 * statistics.mean(decision_ms)
    )
    return {
        "config": config,
        "score": round(score, 4),
        "unsafe_run_count": unsafe,
        "per_profile": per_profile,
        "decision_ms_overall": round(statistics.mean(decision_ms), 3),
    }


def worker(payload: tuple[dict[str, Any], dict[str, tuple[int, ...]], dict[str, float]]) -> dict[str, Any]:
    return evaluate_config(*payload)


def vector_to_config(base: dict[str, Any], vector: np.ndarray, name: str) -> dict[str, Any]:
    config = dict(base)
    config["name"] = name
    config["batch_window_min"] = 0.05
    for index, (key, spec) in enumerate(WEIGHT_SPECS.items()):
        value = min(spec["hi"], max(spec["lo"], float(vector[index])))
        config[key] = int(round(value)) if spec.get("kind") == "int" else round(value, 6)
    return config


def config_vector(config: dict[str, Any]) -> np.ndarray:
    return np.asarray([float(config[key]) for key in WEIGHT_SPECS], dtype=float)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config-output", type=Path, default=None)
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument("--initial", type=int, default=14)
    parser.add_argument("--generations", type=int, default=3)
    parser.add_argument("--generation-size", type=int, default=10)
    parser.add_argument("--keep-threshold", type=float, default=200.0)
    args = parser.parse_args()

    layer11 = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    layer11 = _fill_defaults(layer11)
    incumbent = dict(layer11)
    incumbent["batch_window_min"] = 0.05
    incumbent["name"] = "mcf_incumbent_0p050"

    train_split = seeds_per_profile(TRAIN_SEEDS)
    selection_split = seeds_per_profile(SELECTION_SEEDS)
    started = time.perf_counter()

    def evaluate(configs, split, reference, tag):
        results = []
        with ProcessPoolExecutor(max_workers=args.workers) as executor:
            futures = {
                executor.submit(worker, (config, split, reference)): config["name"]
                for config in configs
            }
            for future in as_completed(futures):
                item = future.result()
                results.append(item)
                print(
                    json.dumps(
                        {
                            "tag": tag,
                            "candidate": item["config"]["name"],
                            "score": item["score"],
                            "deltas": {
                                p: item["per_profile"][p]["delta_vs_incumbent"]
                                for p in PROFILES
                            },
                        }
                    ),
                    flush=True,
                )
        return results

    incumbent_vector = config_vector({**layer11})
    incumbent_train = evaluate_config(incumbent, train_split, {p: 0.0 for p in PROFILES})
    reference_train = {
        p: incumbent_train["per_profile"][p]["tons_mean"] for p in PROFILES
    }
    incumbent_selection = evaluate_config(incumbent, selection_split, {p: 0.0 for p in PROFILES})
    reference_selection = {
        p: incumbent_selection["per_profile"][p]["tons_mean"] for p in PROFILES
    }

    rng = random.Random(CEM_RNG_SEED)
    span = np.asarray([s["hi"] - s["lo"] for s in WEIGHT_SPECS.values()], dtype=float)
    population = [vector_to_config(layer11, incumbent_vector, "mcf_anchor_incumbent")]
    for index in range(args.initial - 1):
        noise = np.asarray(
            [rng.gauss(0.0, 0.12 * float(s)) for s in span], dtype=float
        )
        population.append(
            vector_to_config(layer11, incumbent_vector + noise, f"mcf_g0_{index:02d}")
        )
    observations = evaluate(population, train_split, reference_train, "train")

    for generation in range(1, args.generations + 1):
        ranked = sorted(observations, key=lambda item: item["score"], reverse=True)
        elite = np.vstack([config_vector(item["config"]) for item in ranked[:5]])
        mean, std = elite.mean(axis=0), elite.std(axis=0)
        configs = []
        used = {tuple(np.round(config_vector(item["config"]), 4)) for item in observations}
        attempts = 0
        while len(configs) < args.generation_size and attempts < 5000:
            attempts += 1
            vector = np.asarray(
                [
                    rng.gauss(float(mean[i]), max(float(std[i]), float(span[i]) * (0.10 if generation == 1 else 0.06)))
                    for i in range(len(span))
                ],
                dtype=float,
            )
            signature = tuple(np.round(vector, 4))
            if signature in used:
                continue
            used.add(signature)
            configs.append(vector_to_config(layer11, vector, f"mcf_g{generation}_{len(configs):02d}"))
        observations.extend(evaluate(configs, train_split, reference_train, "train"))

    ranked = sorted(observations, key=lambda item: item["score"], reverse=True)
    best_vector = config_vector(ranked[0]["config"])
    selection_candidates = [
        vector_to_config(layer11, best_vector, "mcf_best"),
        vector_to_config(layer11, incumbent_vector, "mcf_incumbent_selection"),
    ]
    selection_results = evaluate(selection_candidates, selection_split, reference_selection, "selection")
    best_selection = next(item for item in selection_results if item["config"]["name"] == "mcf_best")
    deltas = {p: best_selection["per_profile"][p]["delta_vs_incumbent"] for p in PROFILES}
    mean_delta = sum(deltas.values()) / len(deltas)
    keep = (
        best_selection["unsafe_run_count"] == 0
        and min(deltas.values()) > 0
        and mean_delta >= args.keep_threshold
    )

    result = {
        "_schema_version": "layer12-mcf-objective-exploration.v1",
        "description": "Distributionally robust retuning of shared MCF bid-cost weights (time-boxed).",
        "protocol": {
            "train_seeds": {p: list(s) for p, s in train_split.items()},
            "selection_seeds": {p: list(s) for p, s in selection_split.items()},
            "weight_specs": WEIGHT_SPECS,
            "keep_threshold_t": args.keep_threshold,
        },
        "incumbent_train_tons": reference_train,
        "incumbent_selection_tons": reference_selection,
        "best_selection_deltas": deltas,
        "keep_decision": keep,
        "training_observations": [
            {
                "candidate": item["config"]["name"],
                "score": item["score"],
                "per_profile": item["per_profile"],
            }
            for item in ranked
        ],
        "elapsed_sec": round(time.perf_counter() - started, 3),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    if keep and args.config_output:
        config = dict(ranked[0]["config"])
        config["name"] = "layer11_robust_tuned_objective"
        config["selection_reason"] = (
            "CEM-retuned MCF bid weights under a worst+mean regime objective; "
            "kept only when every profile improves on the selection seeds."
        )
        payload = {k: v for k, v in config.items() if not k.startswith("_")}
        args.config_output.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.config_output, payload)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "keep": keep,
                "best_selection_deltas": deltas,
                "elapsed_sec": result["elapsed_sec"],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()

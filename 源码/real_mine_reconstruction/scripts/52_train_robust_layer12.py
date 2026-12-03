"""Train the DR-SS-AMBC policy (layer12_robust) under mixed disruption regimes.

Pipeline:
  A. reference: fixed 0.050-min MCF on train/selection seeds x 4 stress profiles;
  B. logging:   analytical-rule runs with causal feature logging for the ETA net;
  C. ETA net:   quantile (median/p80) prediction of the next-arrival gap, trained
                with pinball loss on log-gaps (torch CPU, numpy export);
  D. CEM:       cross-entropy search over the policy MLP + cost-shaping head with
                a distributionally robust objective (worst-regime + mean margin
                over the 0.050-min reference), safety-gated;
  E. selection: top candidates re-evaluated on disjoint selection seeds; the
                winner is written to configs/layer12_robust_trained.json.

Seeds are disjoint from every previously used range (train 20272701+,
selection 20272801+, test 20272901+); the Table-8 stress seeds 20260901-20 are
never touched during training.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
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

from src.centralized_dispatcher import (  # noqa: E402
    ROBUST_ETA_FEATURES,
    ROBUST_POLICY_FEATURES,
    ROBUST_SHAPE_FEATURES,
    ROBUST_HIDDEN1,
    ROBUST_HIDDEN2,
    ROBUST_ETA_OUTPUTS,
    ROBUST_SHAPE_OUTPUTS,
    RobustLearnedBatchConfig,
    ortools_min_cost_flow,
)
from src.experiment_runner import (  # noqa: E402
    ExperimentRunner,
    ScenarioConfig,
    canonical_hash,
    save_result,
)
from src.stream_json import load_json, write_json  # noqa: E402


def _load_stress_module():
    path = TASK_ROOT / "scripts" / "42_run_random_event_stress_test.py"
    spec = importlib.util.spec_from_file_location("stress42", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


stress = _load_stress_module()
PROFILES = ("nominal", "mild", "moderate", "compound_severe")

TRAIN_SEEDS = tuple(range(20272701, 20272713))  # 12 seeds: 3 per profile
SELECTION_SEEDS = tuple(range(20272801, 20272817))  # 16 seeds: 4 per profile
TEST_SEEDS = tuple(range(20272901, 20272921))  # 20 fresh nominal seeds

SCALAR_SPECS: dict[str, dict[str, Any]] = {
    "batch_window_min": {"lo": 0.02, "hi": 0.60, "kind": "float"},
    "adaptive_min_batch_size": {"lo": 1, "hi": 3, "kind": "int"},
    "adaptive_target_batch_size": {"lo": 3, "hi": 8, "kind": "int"},
}

NET_SHAPES = {
    "robust_mlp": (len(ROBUST_POLICY_FEATURES), 1),
    "robust_shape": (len(ROBUST_SHAPE_FEATURES), ROBUST_SHAPE_OUTPUTS),
    "robust_window": (len(ROBUST_SHAPE_FEATURES), 1),
}
PARAM_DIMS = {
    name: (fin * ROBUST_HIDDEN1 + ROBUST_HIDDEN1
           + ROBUST_HIDDEN1 * ROBUST_HIDDEN2 + ROBUST_HIDDEN2
           + ROBUST_HIDDEN2 * fout + fout)
    for name, (fin, fout) in NET_SHAPES.items()
}

CEM_RNG_SEED = 20260816


def seeds_per_profile(seeds: tuple[int, ...]) -> dict[str, tuple[int, ...]]:
    """Split a seed tuple evenly across the four stress profiles."""
    n = len(seeds) // len(PROFILES)
    if n == 0:
        raise ValueError("need at least 4 seeds")
    return {profile: seeds[i * n:(i + 1) * n] for i, profile in enumerate(PROFILES)}


def safe_kpi(kpi: dict[str, Any]) -> bool:
    return (
        int(kpi["hard_constraint_violations"]) == 0
        and int(kpi["low_soc_events"]) == 0
        and int(kpi["unreturned_trucks"]) == 0
        and abs(float(kpi["timeline_overlap_min"])) <= 1e-6
        and abs(float(kpi["time_accounting_error_min"])) <= 1e-6
    )


def scenario_for(profile: str, seed: int, truck_count: int) -> dict[str, Any]:
    return stress.generate_risk_scenario(
        profile, replicate=1, seed=seed, truck_count=truck_count
    )


# ---------------------------------------------------------------------------
# Stage A/B worker: one (policy, config, profile, seed) simulation.
# ---------------------------------------------------------------------------

def sim_worker(payload: tuple[str, dict[str, Any], str, int, int, bool]) -> dict[str, Any]:
    policy, config, profile, seed, truck_count, log_features = payload
    runner = ExperimentRunner(TASK_ROOT)
    scenario = scenario_for(profile, seed, truck_count)
    output = runner.run(
        policy,
        truck_count=truck_count,
        seed=seed,
        scenario=scenario,
        dispatch_config=config,
    )
    kpi = output["kpi"]
    item = {
        "policy": policy,
        "profile": profile,
        "seed": seed,
        "total_tons": float(kpi["total_tons"]),
        "decision_time_total_ms": float(kpi["decision_time_total_ms"]),
        "batch_count": int(kpi["batch_count"]),
        "mean_batch_window_min": float(kpi.get("mean_batch_window_min", 0.0)),
        "robust_wait_count": int(kpi.get("robust_wait_count", 0)),
        "robust_clear_count": int(kpi.get("robust_clear_count", 0)),
        "safe": safe_kpi(kpi),
    }
    if log_features:
        item["feature_log"] = kpi.get("robust_feature_log", [])
    return item


def run_matrix(
    jobs: list[tuple[str, dict[str, Any], str, int, int, bool]],
    workers: int,
) -> list[dict[str, Any]]:
    results = []
    with ProcessPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(sim_worker, job) for job in jobs]
        for future in as_completed(futures):
            results.append(future.result())
    return results


# ---------------------------------------------------------------------------
# Stage C: ETA quantile net (torch CPU).
# ---------------------------------------------------------------------------

def train_eta_net(
    rows: list[dict[str, Any]],
    seed: int,
) -> dict[str, Any]:
    import torch
    import torch.nn as nn

    torch.manual_seed(seed)
    torch.set_num_threads(max(1, (os.cpu_count() or 2) // 2))

    run_ids = sorted({(item["profile"], item["seed"]) for item in rows})
    rng = random.Random(seed)
    rng.shuffle(run_ids)
    val_runs = set(run_ids[: max(1, len(run_ids) // 6)])

    def tensors(items: list[dict[str, Any]]):
        x = np.asarray([item["eta_features"] for item in items], dtype=np.float64)
        y = np.asarray([math.log1p(max(0.0, item["true_gap"])) for item in items], dtype=np.float64)
        return x, y

    train_items = [item for item in rows if (item["profile"], item["seed"]) not in val_runs]
    val_items = [item for item in rows if (item["profile"], item["seed"]) in val_runs]
    x_train, y_train = tensors(train_items)
    x_val, y_val = tensors(val_items)

    mu = x_train.mean(axis=0)
    sigma = x_train.std(axis=0)
    sigma[sigma < 1e-6] = 1.0
    y_mu = float(y_train.mean())
    y_sigma = float(max(1e-6, y_train.std()))

    def norm(x: np.ndarray, y: np.ndarray | None):
        xn = (x - mu) / sigma
        yn = None if y is None else (y - y_mu) / y_sigma
        return (
            torch.tensor(xn, dtype=torch.float32),
            None if yn is None else torch.tensor(yn, dtype=torch.float32),
        )

    xt, yt = norm(x_train, y_train)
    xv, yv = norm(x_val, y_val)

    net = nn.Sequential(
        nn.Linear(len(ROBUST_ETA_FEATURES), ROBUST_HIDDEN1),
        nn.Tanh(),
        nn.Linear(ROBUST_HIDDEN1, ROBUST_HIDDEN2),
        nn.Tanh(),
        nn.Linear(ROBUST_HIDDEN2, ROBUST_ETA_OUTPUTS),
    )
    optimizer = torch.optim.Adam(net.parameters(), lr=5e-3)

    def pinball(pred: torch.Tensor, target: torch.Tensor, quantile: float) -> torch.Tensor:
        error = target - pred
        return torch.mean(
            torch.maximum(quantile * error, (quantile - 1.0) * error)
        )

    def val_loss() -> float:
        net.eval()
        with torch.no_grad():
            pred = net(xv)
            loss = pinball(pred[:, 0], yv, 0.5) + pinball(pred[:, 1], yv, 0.8)
        net.train()
        return float(loss)

    best_loss = float("inf")
    best_state = None
    patience = 0
    for epoch in range(300):
        net.train()
        optimizer.zero_grad()
        pred = net(xt)
        loss = pinball(pred[:, 0], yt, 0.5) + pinball(pred[:, 1], yt, 0.8)
        loss.backward()
        optimizer.step()
        current = val_loss()
        if current < best_loss - 1e-5:
            best_loss = current
            best_state = {key: value.detach().clone() for key, value in net.state_dict().items()}
            patience = 0
        else:
            patience += 1
            if patience >= 30:
                break
    if best_state is not None:
        net.load_state_dict(best_state)

    # Fold standardization into the first layer and de-standardize the output so
    # the deployed numpy network maps raw features to log-gap directly.
    raw_w1 = net[0].weight.detach().numpy()
    w1 = raw_w1 / sigma[None, :]
    b1 = net[0].bias.detach().numpy() - (raw_w1 @ (mu / sigma))
    w2 = net[2].weight.detach().numpy()
    b2 = net[2].bias.detach().numpy()
    w3 = net[4].weight.detach().numpy() * y_sigma
    b3 = net[4].bias.detach().numpy() * y_sigma + y_mu

    with torch.no_grad():
        val_pred = net(xv).numpy() * y_sigma + y_mu
    gap_val = np.expm1(val_pred[:, 0])
    gap_true = np.expm1(y_val)
    mae = float(np.mean(np.abs(gap_val - gap_true)))
    ema_feature = x_val[:, 3]
    ema_baseline = float(np.mean(np.abs(np.clip(ema_feature, 0.0, 5.0) - gap_true)))

    weights = {
        "robust_eta_w1": [round(float(v), 6) for v in w1.ravel()],
        "robust_eta_b1": [round(float(v), 6) for v in b1],
        "robust_eta_w2": [round(float(v), 6) for v in w2.ravel()],
        "robust_eta_b2": [round(float(v), 6) for v in b2],
        "robust_eta_w3": [round(float(v), 6) for v in w3.ravel()],
        "robust_eta_b3": [round(float(v), 6) for v in b3],
    }
    return {
        "weights": weights,
        "val_pinball_loss": round(best_loss, 6),
        "val_median_gap_mae_min": round(mae, 6),
        "ema_feature_baseline_mae_min": round(ema_baseline, 6),
        "train_rows": len(train_items),
        "val_rows": len(val_items),
        "epochs_run": epoch + 1,
    }


# ---------------------------------------------------------------------------
# Stage D: CEM over scalar params + policy MLP + shape head (ETA frozen).
# ---------------------------------------------------------------------------

def vector_to_config(base: dict[str, Any], vector: np.ndarray, eta_weights: dict[str, Any], name: str) -> dict[str, Any]:
    config = dict(base)
    config["name"] = name
    config["robust_decision_mode"] = "mlp"
    config["robust_use_eta_prediction"] = True
    config["robust_use_cost_shaping"] = True
    config["robust_use_context_features"] = True
    config["robust_log_features"] = False
    config.update(eta_weights)
    offset = 0
    for key, spec in SCALAR_SPECS.items():
        value = min(spec["hi"], max(spec["lo"], float(vector[offset])))
        config[key] = int(round(value)) if spec["kind"] == "int" else round(value, 6)
        offset += 1
    config["adaptive_target_batch_size"] = max(
        int(config["adaptive_min_batch_size"]), int(config["adaptive_target_batch_size"])
    )
    config["endgame_min_window_min"] = min(
        float(config["batch_window_min"]), float(config.get("endgame_min_window_min", 0.15))
    )
    for net_name, (fin, fout) in NET_SHAPES.items():
        dims = PARAM_DIMS[net_name]
        chunk = vector[offset:offset + dims]
        offset += dims
        shapes = [
            (fin, ROBUST_HIDDEN1), (ROBUST_HIDDEN1,),
            (ROBUST_HIDDEN1, ROBUST_HIDDEN2), (ROBUST_HIDDEN2,),
            (ROBUST_HIDDEN2, fout), (fout,),
        ]
        suffixes = ("w1", "b1", "w2", "b2", "w3", "b3")
        pos = 0
        for shape, suffix in zip(shapes, suffixes):
            rows = shape[0]
            cols = shape[1] if len(shape) == 2 else 1
            size = rows * cols
            config[f"{net_name}_{suffix}"] = [round(float(v), 6) for v in chunk[pos:pos + size]]
            pos += size
    return config


def candidate_vector(config: dict[str, Any]) -> np.ndarray:
    parts = [float(config[key]) for key in SCALAR_SPECS]
    for net_name in NET_SHAPES:
        for suffix in ("w1", "b1", "w2", "b2", "w3", "b3"):
            parts.extend(float(v) for v in config[f"{net_name}_{suffix}"])
    return np.asarray(parts, dtype=float)


TOTAL_DIMS = len(SCALAR_SPECS) + sum(PARAM_DIMS.values())


def initial_population(
    base: dict[str, Any],
    eta_weights: dict[str, Any],
    count: int,
    rng: random.Random,
) -> list[dict[str, Any]]:
    """Anchors emulate fixed windows through the contextual-window head.

    With the policy MLP idle, a positive output bias admits every candidate up
    to the window cap, so a constant contextual window reproduces a fixed
    window.  The window head's sigmoid maps its scalar bias to a window in
    [robust_window_min_min, robust_window_max_min] = [0.01, 0.60] min; the
    corresponding bias values are the inverse-sigmoid of each target window.
    Random anchors let CEM discover context-dependent windows.
    """
    window_lo, window_hi = 0.01, 0.60

    def window_logit(window: float) -> float:
        fraction = (window - window_lo) / (window_hi - window_lo)
        fraction = min(0.98, max(0.02, fraction))
        return math.log(fraction / (1.0 - fraction))

    mlp_dims = PARAM_DIMS["robust_mlp"]
    shape_dims = PARAM_DIMS["robust_shape"]
    window_dims = PARAM_DIMS["robust_window"]
    anchors: list[list[float]] = []
    for window in (0.02, 0.05, 0.10, 0.30):
        for mlp_bias in (0.5, -0.3):
            vector = [window, 2, 5]
            vector.extend([0.0] * (mlp_dims - 1))
            vector.append(mlp_bias)
            vector.extend([0.0] * shape_dims)
            vector.extend([0.0] * (window_dims - 1))
            vector.append(window_logit(window))
            anchors.append(vector)
    configs = [
        vector_to_config(base, np.asarray(item, dtype=float), eta_weights, f"robust_anchor_{idx}")
        for idx, item in enumerate(anchors)
    ]
    while len(configs) < count:
        vector = np.zeros(TOTAL_DIMS)
        vector[0] = rng.uniform(0.05, 0.60)
        vector[1] = rng.randint(1, 3)
        vector[2] = rng.randint(3, 8)
        noise = np.asarray(
            [rng.gauss(0.0, 0.25) for _ in range(TOTAL_DIMS - len(SCALAR_SPECS))],
            dtype=float,
        )
        noise[mlp_dims - 1] = rng.gauss(0.0, 0.5)
        noise[mlp_dims + shape_dims + window_dims - 1] = window_logit(
            rng.uniform(0.02, 0.40)
        ) + rng.gauss(0.0, 1.0)
        vector[len(SCALAR_SPECS):] = noise
        configs.append(
            vector_to_config(base, vector, eta_weights, f"robust_g0_{len(configs):02d}")
        )
    return configs


def next_population(
    base: dict[str, Any],
    eta_weights: dict[str, Any],
    observations: list[dict[str, Any]],
    generation: int,
    count: int,
    rng: random.Random,
) -> list[dict[str, Any]]:
    ranked = sorted(observations, key=lambda item: item["score"], reverse=True)
    elite = np.vstack([candidate_vector(item["config"]) for item in ranked[:8]])
    mean, std = elite.mean(axis=0), elite.std(axis=0)
    used = {tuple(np.round(candidate_vector(item["config"]), 4)) for item in observations}
    configs = []
    attempts = 0
    floor_full = 0.12 if generation == 1 else 0.06
    while len(configs) < count and attempts < 20000:
        attempts += 1
        vector = []
        for index, spec in enumerate(SCALAR_SPECS.values()):
            span = float(spec["hi"]) - float(spec["lo"])
            sigma = max(float(std[index]), span * floor_full)
            value = rng.gauss(float(mean[index]), sigma)
            value = min(spec["hi"], max(spec["lo"], value))
            vector.append(int(round(value)) if spec["kind"] == "int" else value)
        net_scale = 0.30 if generation == 1 else 0.18
        for index in range(len(SCALAR_SPECS), TOTAL_DIMS):
            sigma = max(float(std[index]), net_scale * floor_full / 0.12)
            vector.append(rng.gauss(float(mean[index]), sigma))
        array = np.asarray(vector, dtype=float)
        signature = tuple(np.round(array, 4))
        if signature in used:
            continue
        used.add(signature)
        configs.append(
            vector_to_config(base, array, eta_weights, f"robust_g{generation}_{len(configs):02d}")
        )
    return configs


def candidate_eval(
    config: dict[str, Any],
    profile_seeds: dict[str, tuple[int, ...]],
    truck_count: int,
    reference: dict[str, float],
) -> dict[str, Any]:
    runner = ExperimentRunner(TASK_ROOT)
    results = []
    nominal_shape_log_mult: list[list[float]] = []
    nominal_shape_surcharge: list[list[float]] = []
    for profile in PROFILES:
        for seed in profile_seeds[profile]:
            scenario = scenario_for(profile, seed, truck_count)
            output = runner.run(
                "layer12_robust",
                truck_count=truck_count,
                seed=seed,
                scenario=scenario,
                dispatch_config=config,
            )
            kpi = output["kpi"]
            results.append(
                {
                    "profile": profile,
                    "seed": seed,
                    "total_tons": float(kpi["total_tons"]),
                    "decision_time_total_ms": float(kpi["decision_time_total_ms"]),
                    "safe": safe_kpi(kpi),
                }
            )
            if profile == "nominal":
                nominal_shape_log_mult.append(
                    list(kpi.get("robust_shape_log_mult_mean", [0.0, 0.0, 0.0]))
                )
                nominal_shape_surcharge.append(
                    list(kpi.get("robust_shape_surcharge_mean", [0.0, 0.0]))
                )
    per_profile: dict[str, dict[str, float]] = {}
    unsafe = 0
    for profile in PROFILES:
        items = [item for item in results if item["profile"] == profile]
        tons_mean = statistics.mean(item["total_tons"] for item in items)
        decision_ms = statistics.mean(item["decision_time_total_ms"] for item in items)
        unsafe += sum(not item["safe"] for item in items)
        nominal_shape_penalty = 0.0
        per_profile[profile] = {
            "tons_mean": round(tons_mean, 3),
            "delta_vs_fixed_0p050": round(tons_mean - reference[profile], 3),
            "decision_ms_mean": round(decision_ms, 3),
        }
    decision_ms_overall = statistics.mean(
        item["decision_time_total_ms"] for item in results
    )
    deltas = [per_profile[p]["delta_vs_fixed_0p050"] for p in PROFILES]
    if unsafe:
        score = -1_000_000_000.0 - unsafe
    else:
        # Penalize shaping that deviates from identity in NOMINAL runs: constant
        # reshaping is baseline weight tuning (handled by the shared MCF layer),
        # while context-dependent shaping that stays near identity in nominal
        # operation pays no penalty.
        if nominal_shape_log_mult:
            mean_mult = np.asarray(nominal_shape_log_mult).mean(axis=0)
            mean_surcharge = np.asarray(nominal_shape_surcharge).mean(axis=0)
            shape_idle_penalty = (
                1500.0 * float(np.abs(mean_mult[:3]).sum())
                + 300.0 * float(np.clip(mean_surcharge, 0.0, None).sum())
            )
        else:
            shape_bias = np.asarray(
                config.get("robust_shape_b3", [0.0] * ROBUST_SHAPE_OUTPUTS)
            )
            shape_idle_penalty = (
                1500.0 * float(np.abs(shape_bias[:3]).sum())
                + 300.0 * float(np.clip(shape_bias[3:], 0.0, None).sum())
            )
        score = (
            min(deltas)
            + 0.5 * (sum(deltas) / len(deltas))
            - 0.05 * decision_ms_overall
            - shape_idle_penalty
        )
    return {
        "config": config,
        "score": round(score, 4),
        "unsafe_run_count": unsafe,
        "per_profile": per_profile,
        "decision_ms_overall": round(decision_ms_overall, 3),
    }


def candidate_worker(
    payload: tuple[dict[str, Any], dict[str, tuple[int, ...]], int, dict[str, float]],
) -> dict[str, Any]:
    config, profile_seeds, truck_count, reference = payload
    return candidate_eval(config, profile_seeds, truck_count, reference)


def evaluate_candidates(
    configs: list[dict[str, Any]],
    profile_seeds: dict[str, tuple[int, ...]],
    truck_count: int,
    reference: dict[str, float],
    workers: int,
) -> list[dict[str, Any]]:
    results = []
    with ProcessPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(
                candidate_worker,
                (config, profile_seeds, truck_count, reference),
            ): config["name"]
            for config in configs
        }
        for future in as_completed(futures):
            item = future.result()
            results.append(item)
            print(
                json.dumps(
                    {
                        "candidate": item["config"]["name"],
                        "score": item["score"],
                        "unsafe": item["unsafe_run_count"],
                        "deltas": {
                            p: item["per_profile"][p]["delta_vs_fixed_0p050"]
                            for p in PROFILES
                        },
                    }
                ),
                flush=True,
            )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config-output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument("--initial", type=int, default=24)
    parser.add_argument("--generation-count", type=int, default=4)
    parser.add_argument("--generation-size", type=int, default=20)
    parser.add_argument("--log-seeds", type=int, default=8, help="seeds used for ETA data collection")
    parser.add_argument("--eta-seed", type=int, default=20260817)
    args = parser.parse_args()
    if ortools_min_cost_flow is None:
        raise RuntimeError("OR-Tools min-cost-flow is required")
    if (
        set(TRAIN_SEEDS) & set(SELECTION_SEEDS)
        or set(TRAIN_SEEDS) & set(TEST_SEEDS)
        or set(SELECTION_SEEDS) & set(TEST_SEEDS)
    ):
        raise RuntimeError("seed partitions overlap")

    layer11 = load_json(TASK_ROOT / "configs" / "layer11_refined_loading_objective.json")
    base = dict(layer11)
    base.update(
        {
            "learned_use_return_guard": True,
            "learned_use_soc_urgency_guard": True,
            "learned_use_endgame_guard": True,
            "urgent_soc_margin_pct": 4.0,
            "urgent_max_wait_min": 0.20,
            "endgame_horizon_min": 120.0,
        }
    )
    fixed_0p050 = dict(layer11)
    fixed_0p050["name"] = "robust_train_fixed_0p050"
    fixed_0p050["batch_window_min"] = 0.05

    train_split = seeds_per_profile(TRAIN_SEEDS)
    selection_split = seeds_per_profile(SELECTION_SEEDS)
    started = time.perf_counter()

    # Stage A: references on train + selection seeds.
    ref_jobs = [
        ("layer11_refined", fixed_0p050, profile, seed, 100, False)
        for split in (train_split, selection_split)
        for profile, seeds in split.items()
        for seed in seeds
    ]
    print(json.dumps({"stage": "reference", "runs": len(ref_jobs)}), flush=True)
    ref_results = run_matrix(ref_jobs, args.workers)
    reference_train = {
        profile: statistics.mean(
            item["total_tons"]
            for item in ref_results
            if item["profile"] == profile and item["seed"] in train_split[profile]
        )
        for profile in PROFILES
    }
    reference_selection = {
        profile: statistics.mean(
            item["total_tons"]
            for item in ref_results
            if item["profile"] == profile and item["seed"] in selection_split[profile]
        )
        for profile in PROFILES
    }

    # Stage B: causal feature logging with the analytical teacher.
    log_split = {profile: train_split[profile][: max(1, args.log_seeds // 4)] for profile in PROFILES}
    log_config = dict(base)
    log_config["robust_decision_mode"] = "analytical"
    log_config["robust_log_features"] = True
    log_config["name"] = "robust_eta_logging_teacher"
    log_jobs = [
        ("layer12_robust", log_config, profile, seed, 100, True)
        for profile, seeds in log_split.items()
        for seed in seeds
    ]
    print(json.dumps({"stage": "eta_logging", "runs": len(log_jobs)}), flush=True)
    log_results = run_matrix(log_jobs, args.workers)
    rows = []
    for item in log_results:
        for entry in item.pop("feature_log"):
            rows.append(
                {
                    "profile": item["profile"],
                    "seed": item["seed"],
                    "decision_time": entry["decision_time"],
                    "batch_len": entry["batch_len"],
                    "true_gap": entry["true_gap"],
                    "eta_features": entry["eta_features"],
                    "policy_features": entry["policy_features"],
                }
            )
    print(json.dumps({"stage": "eta_rows", "rows": len(rows)}), flush=True)

    # Stage C: ETA net training.
    eta_report = train_eta_net(rows, seed=args.eta_seed)
    print(
        json.dumps(
            {
                "stage": "eta_trained",
                "val_mae": eta_report["val_median_gap_mae_min"],
                "baseline_mae": eta_report["ema_feature_baseline_mae_min"],
            }
        ),
        flush=True,
    )
    eta_weights = eta_report["weights"]

    # Stage D: CEM.
    rng = random.Random(CEM_RNG_SEED)
    observations = evaluate_candidates(
        initial_population(base, eta_weights, args.initial, rng),
        train_split,
        100,
        reference_train,
        args.workers,
    )
    for generation in range(1, args.generation_count + 1):
        observations.extend(
            evaluate_candidates(
                next_population(base, eta_weights, observations, generation, args.generation_size, rng),
                train_split,
                100,
                reference_train,
                args.workers,
            )
        )

    ranked = sorted(observations, key=lambda item: item["score"], reverse=True)
    shortlist = [dict(item["config"]) for item in ranked[:6]]
    selection_results = evaluate_candidates(
        shortlist, selection_split, 100, reference_selection, args.workers
    )
    safe_selection = [item for item in selection_results if item["unsafe_run_count"] == 0]
    selected = max(
        safe_selection or selection_results,
        key=lambda item: (
            item["score"],
            -item["decision_ms_overall"],
        ),
    )
    config = dict(selected["config"])
    config.pop("name", None)
    config["name"] = "layer12_robust_trained"
    config["selection_reason"] = (
        "DR-SS-AMBC: CEM-trained contextual policy + cost shaping with a "
        "worst-regime-plus-mean robust objective over four stress profiles."
    )
    robust_config = RobustLearnedBatchConfig.from_mapping(config)
    config_hash = canonical_hash(asdict(robust_config))
    config["_config_hash"] = config_hash
    config["_config_hash_scope"] = "normalized RobustLearnedBatchConfig"

    result = {
        "_schema_version": "layer12-robust-training.v1",
        "description": "DR-SS-AMBC training: causal ETA net + robust CEM policy search.",
        "protocol": {
            "truck_count": 100,
            "profiles": list(PROFILES),
            "train_seeds": {p: list(s) for p, s in train_split.items()},
            "selection_seeds": {p: list(s) for p, s in selection_split.items()},
            "test_seeds_nominal": list(TEST_SEEDS),
            "reference_fixed_0p050_train_tons": {p: round(v, 3) for p, v in reference_train.items()},
            "reference_fixed_0p050_selection_tons": {p: round(v, 3) for p, v in reference_selection.items()},
            "robust_objective": "min_profile(delta) + 0.5*mean(delta) - 0.05*decision_ms - shape_idle_penalty",
        },
        "feature_names": {
            "eta": list(ROBUST_ETA_FEATURES),
            "policy": list(ROBUST_POLICY_FEATURES),
            "shape": list(ROBUST_SHAPE_FEATURES),
        },
        "eta_report": eta_report,
        "selected_config": config,
        "selected_config_hash": config_hash,
        "selected_train_eval": next(
            (item for item in observations if item["config"]["name"] == selected["config"]["name"]),
            None,
        ),
        "selection_results": selection_results,
        "training_observations": [
            {
                "candidate": item["config"]["name"],
                "score": item["score"],
                "unsafe_run_count": item["unsafe_run_count"],
                "per_profile": item["per_profile"],
            }
            for item in ranked
        ],
        "elapsed_sec": round(time.perf_counter() - started, 3),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_result(args.output, result)
    args.config_output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.config_output, config)
    print(
        json.dumps(
            {
                "stage": "done",
                "output": str(args.output),
                "config_output": str(args.config_output),
                "selected": selected["config"]["name"],
                "selection_deltas": selected["per_profile"],
                "elapsed_sec": result["elapsed_sec"],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()

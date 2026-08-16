"""Add reproducible robust and factorial diagnostics to completed experiment JSON.

This script does not rerun the simulator. It derives paired statistics only from
the frozen run-level records already stored in the two formal result files.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import random
import statistics
from pathlib import Path


T_CRITICAL_DF19 = 2.093024054


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def t_summary(values: list[float]) -> dict:
    if len(values) != 20:
        raise ValueError("formal paired diagnostics require exactly 20 seeds")
    mean = statistics.mean(values)
    sd = statistics.stdev(values)
    half = T_CRITICAL_DF19 * sd / math.sqrt(len(values))
    return {
        "n": len(values),
        "mean": mean,
        "paired_sd": sd,
        "ci95_low": mean - half,
        "ci95_high": mean + half,
        "ci_method": "marginal paired Student's t interval, df=19",
    }


def robust_summary(values: list[float], *, bootstrap_seed: int, reps: int) -> dict:
    rng = random.Random(bootstrap_seed)
    boot = sorted(statistics.mean(rng.choices(values, k=len(values))) for _ in range(reps))
    low = boot[int(0.025 * reps)]
    high = boot[int(0.975 * reps) - 1]
    observed = abs(sum(values))
    extreme = 0
    for signs in itertools.product((-1.0, 1.0), repeat=len(values)):
        if abs(sum(sign * value for sign, value in zip(signs, values))) >= observed - 1e-12:
            extreme += 1
    return {
        **t_summary(values),
        "bootstrap_seed": bootstrap_seed,
        "bootstrap_replicates": reps,
        "bootstrap_percentile_ci95_low": low,
        "bootstrap_percentile_ci95_high": high,
        "exact_sign_flip_two_sided_p": extreme / (2 ** len(values)),
        "positive_pairs": sum(value > 0 for value in values),
        "zero_pairs": sum(value == 0 for value in values),
        "minimum_difference": min(values),
        "maximum_difference": max(values),
    }


def postprocess_confirmation(payload: dict, reps: int) -> None:
    by_key = {
        (run["policy"], int(run["seed"])): float(run["kpi"]["total_tons"])
        for run in payload["runs"]
    }
    seeds = sorted({seed for _policy, seed in by_key})
    controls = {
        "adaptive_minus_fixed_0p050": "fixed_0p050",
        "adaptive_minus_zero_wait": "zero_wait",
    }
    payload["robust_confirmation_diagnostics"] = {
        name: robust_summary(
            [by_key[("adaptive", seed)] - by_key[(control, seed)] for seed in seeds],
            bootstrap_seed=20261201 + index,
            reps=reps,
        )
        for index, (name, control) in enumerate(controls.items())
    }
    payload["execution_manifest"].update({
        "reported_kpi_execution": "second deterministic execution with repair instrumentation",
        "first_execution_role": "identity check for all non-timing KPIs",
        "run_order": "seed-major; fixed_0p050, zero_wait, adaptive within each seed",
        "run_order_randomized": False,
        "state_reset": "a new simulator, fleet, event heap, and resource calendar are constructed for every run",
        "cross_run_state": "none; the shared route network is read-only and stochastic streams are seed-indexed",
        "run_level_substitutions": 0,
    })


def postprocess_factorial(payload: dict) -> None:
    by_key = {
        (run["graph_variant"], run["policy"], int(run["seed"])):
        float(run["kpi"]["total_tons"])
        for run in payload["runs"]
    }
    seeds = sorted({seed for _variant, _policy, seed in by_key})

    def gap(variant: str, seed: int) -> float:
        return by_key[(variant, "adaptive", seed)] - by_key[(variant, "fixed_0p050", seed)]

    contrasts = {
        "expansion_effect_when_unpriced": [
            gap("expanded_unpriced", seed) - gap("pruned_unpriced", seed) for seed in seeds
        ],
        "expansion_effect_when_priced": [
            gap("expanded_priced", seed) - gap("pruned_priced", seed) for seed in seeds
        ],
        "slot_pricing_effect_when_pruned": [
            gap("pruned_priced", seed) - gap("pruned_unpriced", seed) for seed in seeds
        ],
        "slot_pricing_effect_when_expanded": [
            gap("expanded_priced", seed) - gap("expanded_unpriced", seed) for seed in seeds
        ],
        "expansion_by_pricing_interaction": [
            gap("expanded_priced", seed) - gap("pruned_priced", seed)
            - gap("expanded_unpriced", seed) + gap("pruned_unpriced", seed)
            for seed in seeds
        ],
    }
    payload["factorial_effects_on_adaptive_minus_fixed_gap"] = {
        name: t_summary(values) for name, values in contrasts.items()
    }
    payload["protocol"]["cross_cell_pairing"] = (
        "All four graph cells use the same 20 loading-time seeds; factorial effects are paired by seed."
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirmation", type=Path, required=True)
    parser.add_argument("--sensitivity", type=Path, required=True)
    parser.add_argument("--bootstrap-replicates", type=int, default=20_000)
    args = parser.parse_args()
    confirmation = load(args.confirmation)
    sensitivity = load(args.sensitivity)
    postprocess_confirmation(confirmation, args.bootstrap_replicates)
    postprocess_factorial(sensitivity)
    save(args.confirmation, confirmation)
    save(args.sensitivity, sensitivity)


if __name__ == "__main__":
    main()

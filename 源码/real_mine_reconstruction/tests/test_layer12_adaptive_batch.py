from __future__ import annotations

import json
import sys
import unittest
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace


TASK_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TASK_ROOT.parent
sys.path.insert(0, str(TASK_ROOT))

from src.centralized_dispatcher import (
    LearnedAdaptiveBatchDispatcher,
    LearnedBatchConfig,
    OpportunityCostAdaptiveBatchDispatcher,
    OpportunityCostBatchConfig,
)
from src.experiment_runner import ExperimentRunner, canonical_hash


def dispatcher_for_unit_test(
    *,
    soc: float = 90.0,
) -> OpportunityCostAdaptiveBatchDispatcher:
    dispatcher = OpportunityCostAdaptiveBatchDispatcher.__new__(
        OpportunityCostAdaptiveBatchDispatcher
    )
    dispatcher.config = OpportunityCostBatchConfig(
        batch_window_min=2.1,
        adaptive_min_batch_size=3,
        adaptive_target_batch_size=7,
        coordination_value_truck_min=1.2,
        congestion_value_weight=0.0,
        urgent_soc_margin_pct=4.0,
        urgent_max_wait_min=0.2,
    )
    dispatcher.base = SimpleNamespace(
        hard_constraints_enabled=False,
        return_required=False,
        shift_min=1260.0,
        trucks={
            f"T{idx}": SimpleNamespace(soc=soc)
            for idx in range(1, 6)
        },
        shovels=[],
        stations=[],
    )
    dispatcher.adaptive_include_count = 0
    dispatcher.adaptive_early_close_count = 0
    dispatcher.adaptive_close_reasons = {}
    dispatcher.adaptive_hold_avoided_truck_min = 0.0
    return dispatcher


def learned_dispatcher_for_unit_test(
    *,
    bias: float,
    hold_weight: float = 1.0,
    soc: float = 90.0,
    use_soc_urgency_guard: bool = True,
) -> LearnedAdaptiveBatchDispatcher:
    dispatcher = LearnedAdaptiveBatchDispatcher.__new__(
        LearnedAdaptiveBatchDispatcher
    )
    dispatcher.config = LearnedBatchConfig(
        batch_window_min=2.1,
        adaptive_min_batch_size=2,
        adaptive_target_batch_size=4,
        learned_bias=bias,
        learned_hold_weight=hold_weight,
        learned_gap_weight=0.0,
        learned_pressure_weight=0.0,
        learned_underfill_weight=0.0,
        learned_soc_margin_weight=0.0,
        learned_remaining_shift_weight=0.0,
        learned_use_soc_urgency_guard=use_soc_urgency_guard,
    )
    dispatcher.base = SimpleNamespace(
        hard_constraints_enabled=False,
        return_required=False,
        shift_min=1260.0,
        trucks={f"T{idx}": SimpleNamespace(soc=soc) for idx in range(1, 5)},
        shovels=[],
        stations=[],
    )
    dispatcher.adaptive_include_count = 0
    dispatcher.adaptive_early_close_count = 0
    dispatcher.adaptive_close_reasons = {}
    dispatcher.adaptive_hold_avoided_truck_min = 0.0
    dispatcher.learned_score_sum = 0.0
    dispatcher.learned_score_count = 0
    dispatcher.learned_wait_count = 0
    dispatcher.learned_clear_count = 0
    return dispatcher


class Layer12OpportunityCostTests(unittest.TestCase):
    def test_marginal_hold_cost_closes_batch(self) -> None:
        dispatcher = dispatcher_for_unit_test()
        batch = [(0.0, "T1"), (0.0, "T2"), (0.0, "T3")]
        included, reason = dispatcher.can_include_batch_candidate(
            batch,
            1.0,
            "T4",
            0.0,
        )
        self.assertFalse(included)
        self.assertEqual(reason, "marginal_hold_cost")
        self.assertAlmostEqual(
            dispatcher.adaptive_hold_avoided_truck_min,
            3.0,
        )

    def test_small_marginal_wait_is_accepted(self) -> None:
        dispatcher = dispatcher_for_unit_test()
        batch = [(0.0, "T1"), (0.0, "T2"), (0.0, "T3")]
        included, reason = dispatcher.can_include_batch_candidate(
            batch,
            0.2,
            "T4",
            0.0,
        )
        self.assertTrue(included)
        self.assertEqual(reason, "coordination_value")

    def test_soc_urgency_forces_early_clear(self) -> None:
        dispatcher = dispatcher_for_unit_test(soc=34.0)
        batch = [(0.0, "T1"), (0.0, "T2"), (0.0, "T3")]
        included, reason = dispatcher.can_include_batch_candidate(
            batch,
            0.3,
            "T4",
            0.0,
        )
        self.assertFalse(included)
        self.assertEqual(reason, "soc_urgency")

    def test_layer12_config_hash_and_registry(self) -> None:
        payload = json.loads(
            (
                TASK_ROOT / "configs" / "layer12_adaptive_microbatch.json"
            ).read_text(encoding="utf-8")
        )
        normalized = asdict(
            OpportunityCostBatchConfig.from_mapping(payload)
        )
        self.assertEqual(payload["_config_hash"], canonical_hash(normalized))
        runner = ExperimentRunner.__new__(ExperimentRunner)
        self.assertIn("layer12_adaptive", runner.available_policies)

    def test_screening_and_holdout_artifacts_are_independent_and_pass(self) -> None:
        screening = json.loads(
            (
                REPO_ROOT
                / "paper"
                / "final"
                / "results"
                / "layer12_screening_20260724.json"
            ).read_text(encoding="utf-8")
        )
        validation = json.loads(
            (
                REPO_ROOT
                / "paper"
                / "final"
                / "results"
                / "layer12_validation_20260801_20260820.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(
            screening["selected"],
            "layer12_adaptive_m2_c0p6",
        )
        self.assertEqual(len(screening["runs"]), 15)
        self.assertTrue(
            set(screening["screening_seeds"]).isdisjoint(
                validation["protocol"]["seeds"]
            )
        )
        self.assertEqual(len(validation["runs"]), 60)
        self.assertTrue(validation["acceptance"]["layer12"]["passed"])
        delta = validation["paired_deltas"][
            "layer12_adaptive_vs_layer11_refined"
        ]
        self.assertGreater(delta["total_tons"]["ci95_low"], 0.0)
        self.assertLess(delta["dispatch_hold_min"]["ci95_high"], 0.0)

        ablation = json.loads(
            (
                REPO_ROOT
                / "paper"
                / "final"
                / "results"
                / "layer12_ablation_20260901_20260920.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(len(ablation["runs"]), 100)
        self.assertTrue(
            all(
                summary["safe"]
                for summary in ablation["summaries"].values()
            )
        )
        fixed_delta = ablation["summaries"]["fixed_window_timing"][
            "paired_vs_full"
        ]["dispatch_hold_min"]
        self.assertGreater(fixed_delta["ci95_low"], 0.0)

    def test_learned_score_can_wait_or_clear_under_same_guards(self) -> None:
        batch = [(0.0, "T1"), (0.0, "T2")]
        waits = learned_dispatcher_for_unit_test(bias=1.0)
        included, reason = waits.can_include_batch_candidate(
            batch, 0.2, "T3", 0.0
        )
        self.assertTrue(included)
        self.assertEqual(reason, "learned_wait")

        clears = learned_dispatcher_for_unit_test(bias=0.1)
        included, reason = clears.can_include_batch_candidate(
            batch, 0.2, "T3", 0.0
        )
        self.assertFalse(included)
        self.assertEqual(reason, "learned_clear")

    def test_learned_policy_is_registered(self) -> None:
        runner = ExperimentRunner.__new__(ExperimentRunner)
        self.assertIn("layer12_learned", runner.available_policies)

    def test_learned_soc_guard_can_be_ablated_without_disabling_action_masks(self) -> None:
        batch = [(0.0, "T1"), (0.0, "T2")]
        guarded = learned_dispatcher_for_unit_test(bias=1.0, soc=34.0)
        included, reason = guarded.can_include_batch_candidate(
            batch, 0.3, "T3", 0.0
        )
        self.assertFalse(included)
        self.assertEqual(reason, "soc_urgency")

        ablated = learned_dispatcher_for_unit_test(
            bias=1.0,
            soc=34.0,
            use_soc_urgency_guard=False,
        )
        included, reason = ablated.can_include_batch_candidate(
            batch, 0.3, "T3", 0.0
        )
        self.assertTrue(included)
        self.assertEqual(reason, "learned_wait")


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import sys
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.dispatch_contract import (
    ActionMask,
    ActionType,
    ActionValidator,
    DispatchAssignment,
    DispatchRequest,
    DispatchSnapshot,
    FacilityView,
    PolicyParameterSearch,
    RLObservationAdapter,
    TruckView,
)


def snapshot() -> DispatchSnapshot:
    return DispatchSnapshot(
        snapshot_id="s1",
        now_min=10.0,
        shift_end_min=100.0,
        trucks=(
            TruckView("T1", "dn145", "waiting_dispatch", "PARK", 80.0, 10.0),
        ),
        facilities=(
            FacilityView("EX01", "shovel", 10.0),
        ),
    )


class DispatchContractTests(unittest.TestCase):
    def test_snapshot_is_immutable(self) -> None:
        state = snapshot()
        with self.assertRaises(FrozenInstanceError):
            state.now_min = 11.0  # type: ignore[misc]

    def test_validator_accepts_one_feasible_action_per_request(self) -> None:
        requests = [DispatchRequest("T1", 10.0, "shift_start")]
        assignment = DispatchAssignment("T1", ActionType.TRANSPORT, "EX01")
        masks = {
            "T1": ActionMask(
                "T1",
                frozenset({(ActionType.TRANSPORT.value, "EX01")}),
            )
        }
        accepted = ActionValidator().validate(requests, [assignment], masks)
        self.assertEqual(accepted, (assignment,))

    def test_validator_rejects_infeasible_and_missing_actions(self) -> None:
        requests = [DispatchRequest("T1", 10.0, "shift_start")]
        masks = {
            "T1": ActionMask(
                "T1",
                frozenset({(ActionType.RETURN.value, "PARK")}),
            )
        }
        with self.assertRaises(ValueError):
            ActionValidator().validate(
                requests,
                [DispatchAssignment("T1", ActionType.TRANSPORT, "EX01")],
                masks,
            )
        with self.assertRaises(ValueError):
            ActionValidator().validate(requests, [], masks)

    def test_policy_search_is_feasibility_first_then_lexicographic(self) -> None:
        candidates = [
            {
                "name": "unsafe_high",
                "kpi": {
                    "hard_constraint_violations": 1,
                    "total_tons": 1000,
                    "truck_queue_min": 0,
                    "swap_queue_min": 0,
                },
            },
            {
                "name": "safe_high",
                "kpi": {
                    "hard_constraint_violations": 0,
                    "total_tons": 900,
                    "truck_queue_min": 20,
                    "swap_queue_min": 5,
                },
            },
            {
                "name": "safe_low",
                "kpi": {
                    "hard_constraint_violations": 0,
                    "total_tons": 850,
                    "truck_queue_min": 0,
                    "swap_queue_min": 0,
                },
            },
        ]
        best = PolicyParameterSearch().select_best(candidates)
        self.assertEqual(best["name"], "safe_high")

    def test_rl_adapter_exposes_snapshot_without_gym_dependency(self) -> None:
        observation = RLObservationAdapter().observe(snapshot())
        self.assertEqual(observation["remaining_shift_min"], 90.0)
        self.assertEqual(observation["trucks"][0]["truck_id"], "T1")


if __name__ == "__main__":
    unittest.main()

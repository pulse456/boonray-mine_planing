from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import ExperimentRunner
from src.hrl_sota_dispatcher import (
    STATE_NAMES,
    ZhaoHRLTriggerConfig,
    ZhaoHRLTriggerMCFDispatcher,
)


def unit_dispatcher(*, action: int, soc: float = 90.0):
    dispatcher = ZhaoHRLTriggerMCFDispatcher.__new__(
        ZhaoHRLTriggerMCFDispatcher
    )
    hidden = 16
    # Zero weights plus an advantage bias select the requested action.
    advantage_bias = [0.0, 0.0]
    advantage_bias[action] = 1.0
    dispatcher.config = ZhaoHRLTriggerConfig(
        batch_window_min=1.0,
        max_batch_size=20,
        d3qn_w1=(0.0,) * (hidden * len(STATE_NAMES)),
        d3qn_b1=(0.0,) * hidden,
        d3qn_w2=(0.0,) * (hidden * hidden),
        d3qn_b2=(0.0,) * hidden,
        d3qn_value_w=(0.0,) * hidden,
        d3qn_value_b=(0.0,),
        d3qn_advantage_w=(0.0,) * (2 * hidden),
        d3qn_advantage_b=tuple(advantage_bias),
    )
    dispatcher.base = SimpleNamespace(
        hard_constraints_enabled=False,
        return_required=False,
        shift_min=1260.0,
        trucks={f"T{i}": SimpleNamespace(soc=soc) for i in range(1, 5)},
        shovels=[SimpleNamespace(available_at=0.0)],
        stations=[
            SimpleNamespace(service_available_at=0.0, full_battery_ready=[0.0])
        ],
        kpi={"total_tons": 0.0, "truck_queue_min": 0.0},
    )
    dispatcher.training_agent = None
    dispatcher.adaptive_include_count = 0
    dispatcher.adaptive_early_close_count = 0
    dispatcher.adaptive_close_reasons = {}
    dispatcher.adaptive_hold_avoided_truck_min = 0.0
    dispatcher.d3qn_wait_count = 0
    dispatcher.d3qn_clear_count = 0
    dispatcher.d3qn_override_count = 0
    dispatcher.d3qn_q_margin_sum = 0.0
    dispatcher.d3qn_q_count = 0
    dispatcher.d3qn_state_count = 0
    return dispatcher


class ZhaoHRLTriggerTests(unittest.TestCase):
    def test_registry_contains_adapted_hrl_baseline(self):
        runner = ExperimentRunner.__new__(ExperimentRunner)
        self.assertIn("zhao_hrl_d3qn_mcf", runner.available_policies)

    def test_frozen_network_can_wait(self):
        dispatcher = unit_dispatcher(action=0)
        include, reason = dispatcher.can_include_batch_candidate(
            [(0.0, "T1")], 0.1, "T2", 0.0
        )
        self.assertTrue(include)
        self.assertEqual(reason, "d3qn_wait")

    def test_frozen_network_can_clear(self):
        dispatcher = unit_dispatcher(action=1)
        include, reason = dispatcher.can_include_batch_candidate(
            [(0.0, "T1")], 0.1, "T2", 0.0
        )
        self.assertFalse(include)
        self.assertEqual(reason, "d3qn_clear")

    def test_soc_guard_overrides_wait_action(self):
        dispatcher = unit_dispatcher(action=0, soc=34.0)
        include, reason = dispatcher.can_include_batch_candidate(
            [(0.0, "T1")], 0.3, "T2", 0.0
        )
        self.assertFalse(include)
        self.assertEqual(reason, "d3qn_soc_urgency")
        self.assertEqual(dispatcher.d3qn_override_count, 1)

    def test_state_is_fixed_dimensional_and_finite(self):
        dispatcher = unit_dispatcher(action=0)
        state = dispatcher.state_vector([(0.0, "T1")], 0.1)
        self.assertEqual(state.shape, (len(STATE_NAMES),))
        self.assertTrue(np.isfinite(state).all())


if __name__ == "__main__":
    unittest.main()

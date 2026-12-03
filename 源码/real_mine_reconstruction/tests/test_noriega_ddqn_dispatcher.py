from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import torch


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import ExperimentRunner, ScenarioConfig
from src.noriega_ddqn_dispatcher import (
    DEFAULT_ACTION_SIZE,
    DEFAULT_STATE_SIZE,
    NoriegaDDQNAgent,
    NoriegaDDQNConfig,
    NoriegaQNetwork,
    NoriegaSequentialDDQNDispatcher,
)
import src.simulator as simulator_module


class NoriegaDDQNTests(unittest.TestCase):
    def test_source_network_shape_and_capacity(self):
        network = NoriegaQNetwork()
        output = network(torch.zeros(2, DEFAULT_STATE_SIZE))
        self.assertEqual(tuple(output.shape), (2, DEFAULT_ACTION_SIZE))
        linear_layers = [
            layer for layer in network.model if isinstance(layer, torch.nn.Linear)
        ]
        self.assertEqual(len(linear_layers), 7)
        self.assertTrue(all(layer.out_features == 600 for layer in linear_layers[:-1]))

    def test_agent_never_selects_masked_path(self):
        agent = NoriegaDDQNAgent(
            seed=17,
            epsilon_start=0.01,
            epsilon_end=0.01,
            epsilon_decay_steps=1,
        )
        with torch.no_grad():
            for parameter in agent.online.parameters():
                parameter.zero_()
            final = [
                layer
                for layer in agent.online.model
                if isinstance(layer, torch.nn.Linear)
            ][-1]
            final.bias.copy_(torch.arange(DEFAULT_ACTION_SIZE, dtype=torch.float32))
        mask = np.zeros(DEFAULT_ACTION_SIZE, dtype=np.bool_)
        mask[[1, 4]] = True
        action = agent.act(
            np.zeros(DEFAULT_STATE_SIZE, dtype=np.float32),
            mask,
            explore=False,
        )
        self.assertEqual(action, 4)

    def test_registry_and_state_contract(self):
        runner = ExperimentRunner(TASK_ROOT)
        self.assertIn("noriega_ddqn_safe", runner.available_policies)
        agent = NoriegaDDQNAgent(seed=19, warmup_transitions=100000)
        dispatcher = NoriegaSequentialDDQNDispatcher(
            simulator_module,
            runner.task_summary,
            runner.route_network,
            seed=20271801,
            scenario=ScenarioConfig().as_payload(),
            truck_count=4,
            config=NoriegaDDQNConfig(),
            training_agent=agent,
        )
        truck = dispatcher.base.trucks["T01"]
        state = dispatcher.state_vector(truck, 0.0)
        mask = dispatcher.production_mask(truck, 0.0)
        self.assertEqual(state.shape, (DEFAULT_STATE_SIZE,))
        self.assertEqual(mask.shape, (DEFAULT_ACTION_SIZE,))
        self.assertTrue(np.isfinite(state).all())
        self.assertTrue(mask.any())
        self.assertGreater(float(dispatcher.normalized_path_distances.min()), 0.0)
        self.assertAlmostEqual(
            float(dispatcher.normalized_path_distances.max()), 1.0
        )

    def test_source_quantity_reward_uses_productivity_shortfall(self):
        runner = ExperimentRunner(TASK_ROOT)
        agent = NoriegaDDQNAgent(seed=23, warmup_transitions=100000)
        dispatcher = NoriegaSequentialDDQNDispatcher(
            simulator_module,
            runner.task_summary,
            runner.route_network,
            seed=20271802,
            scenario=ScenarioConfig().as_payload(),
            truck_count=4,
            config=NoriegaDDQNConfig(),
            training_agent=agent,
        )
        now = dispatcher.base.shift_min / 2.0
        loader_shortfall, destination_shortfall, loader_met, destination_met = (
            dispatcher._profile(now)
        )
        self.assertAlmostEqual(loader_shortfall, 10.0)
        self.assertAlmostEqual(destination_shortfall, 2.0)
        self.assertFalse(loader_met)
        self.assertFalse(destination_met)

        dispatcher.loader_completed_tons = dispatcher.loader_targets / 2.0
        dispatcher.destination_completed_tons = (
            dispatcher.destination_targets / 2.0
        )
        truck = dispatcher.base.trucks["T01"]
        reward = dispatcher.transition_reward(
            truck,
            now,
            {"capacity_ratio": 1.0},
        )
        self.assertAlmostEqual(reward, 3.0)


if __name__ == "__main__":
    unittest.main()

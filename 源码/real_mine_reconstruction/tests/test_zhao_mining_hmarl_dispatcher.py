from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pytest


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.experiment_runner import ExperimentRunner, ScenarioConfig  # noqa: E402
from src.independent_audit import audit_serialized_log  # noqa: E402
from src.zhao_mining_hmarl_dispatcher import (  # noqa: E402
    ZhaoMiningHMARLConfig,
    ZhaoMiningHMARLDispatcher,
    ZhaoMiningHMARLTrainingAgent,
    ZhaoMiningQNetwork,
)
import src.simulator as simulator_module  # noqa: E402


torch = pytest.importorskip("torch")


def build_dispatcher(truck_count: int = 5):
    runner = ExperimentRunner(TASK_ROOT)
    config = ZhaoMiningHMARLConfig(
        hidden_size=16,
        ddqn_batch_size=100000,
        ddqn_warmup_transitions=100000,
        epsilon_initial=0.0,
        epsilon_final=0.0,
    )
    agent = ZhaoMiningHMARLTrainingAgent(seed=7, config=config)
    dispatcher = ZhaoMiningHMARLDispatcher(
        simulator_module,
        runner.task_summary,
        runner.route_network,
        seed=20271441,
        scenario=ScenarioConfig().as_payload(),
        truck_count=truck_count,
        config=config,
        training_agent=agent,
    )
    return dispatcher


def test_reported_five_fc_layer_network_and_sigmoid_output():
    network = ZhaoMiningQNetwork(49, 10, hidden_size=16, hidden_layers=4)
    linear = [module for module in network.modules() if isinstance(module, torch.nn.Linear)]
    assert len(linear) == 5
    output = network(torch.zeros((2, 49)))
    assert output.shape == (2, 10)
    assert bool(torch.all((output >= 0.0) & (output <= 1.0)))


def test_state_shapes_masks_and_three_route_hierarchy():
    dispatcher = build_dispatcher()
    truck = dispatcher.base.trucks[sorted(dispatcher.base.trucks)[0]]
    lower_state = dispatcher.lower_state(truck, 0.0)
    lower_mask = dispatcher.production_mask(truck, 0.0)
    assert lower_state.shape == (49,)
    assert lower_mask.shape == (10,)
    assert lower_mask.any()
    action = int(np.flatnonzero(lower_mask)[0])
    pairs, upper_mask = dispatcher._route_pairs(
        truck, dispatcher.shovels_ordered[action]
    )
    assert 1 <= len(pairs) <= 3
    assert upper_mask.shape == (3,)
    assert dispatcher.upper_state(truck, action, pairs).shape == (11,)


def test_route_candidates_are_bounded_and_physically_distinct():
    dispatcher = build_dispatcher()
    routes = dispatcher.base.route_candidates(
        "COAL_DUMP", "EX04", "NTE150", "empty", 3
    )
    assert len(routes) == 3
    assert len({tuple(item.segment_ids) for item in routes}) == 3
    assert max(item.travel_time_min for item in routes) <= (
        routes[0].travel_time_min * 1.5 + 1e-9
    )


def test_registered_policy_and_safe_short_run():
    dispatcher = build_dispatcher(truck_count=3)
    kpi = dispatcher.run()
    assert kpi["hard_constraint_violations"] == 0
    assert kpi["low_soc_events"] == 0
    assert kpi["unreturned_trucks"] == 0
    assert kpi["timeline_overlap_min"] == 0.0
    assert kpi["time_accounting_error_min"] == 0.0
    assert kpi["hmarl_lower_decisions"] == kpi["hmarl_upper_decisions"]
    runner = ExperimentRunner(TASK_ROOT)
    assert "zhao_mining_hmarl_safe" in runner.available_policies


def test_independent_audit_accepts_declared_alternative_routes():
    dispatcher = build_dispatcher(truck_count=3)
    dispatcher.run()
    engine = dispatcher.base
    trace_keys = (
        "truck_id", "truck_type", "start", "end", "from", "to", "state",
        "target_id", "segment_ids", "base_travel_time_min", "road_delay_min",
    )
    log = {
        "shift_min": engine.shift_min,
        "scenario": dict(engine.scenario),
        "initial_trucks": {
            truck_id: {
                "truck_type": truck.truck_type,
                "location_id": "PARK",
                "soc_pct": 100.0,
            }
            for truck_id, truck in engine.trucks.items()
        },
        "final_trucks": {
            truck_id: {
                "truck_type": truck.truck_type,
                "location_id": truck.loc_id,
                "soc_pct": truck.soc,
                "state": truck.state,
            }
            for truck_id, truck in engine.trucks.items()
        },
        "trace_segments": [
            {key: item.get(key) for key in trace_keys}
            for item in engine.trace_segments
        ],
        "reservations": list(engine.reservations),
        "production_events": list(engine.production_events),
        "swap_events": list(engine.swap_events),
        "return_events": list(engine.return_events),
        "hard_constraint_events": list(engine.hard_constraint_events),
    }
    audit = audit_serialized_log(
        log,
        dispatcher.route_network,
        transport_reserve_soc_pct=dispatcher.config.safety_soc,
        swap_arrival_soc_pct=19.0,
    )
    assert audit["passed"], audit["violations"][:3]

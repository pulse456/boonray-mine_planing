from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.simulator import SmallScaleSimulator  # noqa: E402


class _RouteNetwork:
    def shortest_route(self, *_args):
        return SimpleNamespace(
            from_id="A",
            to_id="B",
            truck_type="dn145",
            payload_state="empty",
            travel_time_min=10.0,
            soc_delta_pct=8.0,
            distance_m=1000.0,
            points=(),
            segment_ids=("S1",),
            source_distance_m={"gps_calibrated": 1000.0},
        )


def make_simulator(true_soh: float, estimated_soh: float) -> SmallScaleSimulator:
    simulator = SmallScaleSimulator.__new__(SmallScaleSimulator)
    simulator.scenario = {
        "energy_factor": 1.0,
        "travel_time_factor": 1.0,
        "true_soh_pct": true_soh,
        "estimated_soh_pct": estimated_soh,
    }
    simulator.route_network = _RouteNetwork()
    return simulator


class HealthAwareBridgeTests(unittest.TestCase):
    def test_planning_route_reads_estimated_soh_only(self):
        first = make_simulator(true_soh=80.0, estimated_soh=90.0)
        second = make_simulator(true_soh=100.0, estimated_soh=90.0)
        self.assertAlmostEqual(
            first.route("A", "B", "dn145", "empty").soc_delta_pct,
            second.route("A", "B", "dn145", "empty").soc_delta_pct,
        )
        self.assertAlmostEqual(
            first.route("A", "B", "dn145", "empty").soc_delta_pct,
            8.0 * 100.0 / 90.0,
        )

    def test_execution_delta_reads_true_soh(self):
        simulator = make_simulator(true_soh=80.0, estimated_soh=90.0)
        planned = simulator.route("A", "B", "dn145", "empty").soc_delta_pct
        realized = simulator.realized_soc_delta(planned)
        self.assertAlmostEqual(realized, 8.0 * 100.0 / 80.0)

    def test_positive_error_underpredicts_soc_consumption(self):
        simulator = make_simulator(true_soh=90.0, estimated_soh=93.279)
        planned = simulator.route("A", "B", "dn145", "empty").soc_delta_pct
        self.assertGreater(simulator.realized_soc_delta(planned), planned)

    def test_oracle_estimate_preserves_original_energy_factor(self):
        simulator = make_simulator(true_soh=100.0, estimated_soh=100.0)
        route = simulator.route("A", "B", "dn145", "empty")
        self.assertAlmostEqual(route.soc_delta_pct, 8.0)
        self.assertAlmostEqual(simulator.realized_soc_delta(route.soc_delta_pct), 8.0)


if __name__ == "__main__":
    unittest.main()

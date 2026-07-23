from __future__ import annotations

import sys
import unittest
from pathlib import Path


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.event_pool import EventPool
from src.energy_model import query_speed_energy
from src.experiment_runner import ScenarioConfig
from src.real_route_network import RealRouteNetwork
from src.simulator import Shovel, SmallScaleSimulator
from src.stream_json import load_json


class EventPoolTests(unittest.TestCase):
    def test_output_is_time_ordered_and_structured(self) -> None:
        pool = EventPool()
        pool.add(
            time_min=5.0,
            event_type="later",
            entity_type="truck",
            entity_id="T1",
        )
        pool.add(
            time_min=2.0,
            event_type="earlier",
            entity_type="truck",
            entity_id="T1",
        )
        payload = pool.as_dicts()
        self.assertEqual([item["event_type"] for item in payload], ["earlier", "later"])
        self.assertEqual(payload[0]["entity_id"], "T1")


class RandomStreamTests(unittest.TestCase):
    def test_loading_draw_is_reproducible_by_shovel_job(self) -> None:
        simulator = SmallScaleSimulator.__new__(SmallScaleSimulator)
        simulator.seed = 123
        simulator.scenario = {"loading_time_variation_pct": 0.1}
        shovel = Shovel("EX01", "coal", 5.0, 1.0, 1.0, jobs=3)
        first = simulator.sample_loading_time(shovel)
        second = simulator.sample_loading_time(shovel)
        self.assertEqual(first, second)
        self.assertGreaterEqual(first, 4.5)
        self.assertLessEqual(first, 5.5)
        shovel.jobs = 4
        self.assertNotEqual(first, simulator.sample_loading_time(shovel))


class EnergySourceTests(unittest.TestCase):
    def test_query_reports_calibrated_or_inferred_and_formula_sources(self) -> None:
        segment_payload = load_json(
            TASK_ROOT / "outputs" / "real_road_segments.json"
        )
        segment = segment_payload["segments"][0]
        table = load_json(TASK_ROOT / "outputs" / "complete_energy_model_table.json")
        known = next(
            item
            for item in table["rows"]
            if item["segment_id"] == segment["segment_id"]
            and item["truck_type"] == "dn145"
            and item["payload_state"] == "empty"
        )
        result = query_speed_energy(
            "dn145",
            "empty",
            segment,
            known["direction"],
        )
        self.assertIn(
            result.source,
            {
                "gps_calibrated",
                "reverse_direction_inferred",
                "payload_state_inferred",
                "formula_fallback",
            },
        )
        fallback = query_speed_energy(
            "dn145",
            "empty",
            {
                "segment_id": "definitely-not-calibrated",
                "distance_m": 30.0,
                "grade_ab_pct": 0.0,
            },
            "ab",
        )
        self.assertEqual(fallback.source, "formula_fallback")


class HardConstraintIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.network = RealRouteNetwork(TASK_ROOT)
        cls.task_summary = load_json(
            TASK_ROOT / "outputs" / "task_type_inference.json"
        )["task_type_summary"]

    def test_normal_mode_returns_every_truck_and_closes_timeline(self) -> None:
        simulator = SmallScaleSimulator(
            "rolling",
            self.task_summary,
            self.network,
            seed=20260708,
            scenario=ScenarioConfig().as_payload(),
            truck_count=4,
            shift_min=240.0,
        )
        kpi = simulator.run()
        self.assertEqual(kpi["hard_constraint_violations"], 0)
        self.assertEqual(kpi["unreturned_trucks"], 0)
        self.assertEqual(kpi["timeline_overlap_min"], 0.0)
        self.assertAlmostEqual(kpi["time_accounting_error_min"], 0.0, places=6)
        self.assertIn("formula_fallback", kpi["route_source_distance_pct"])

    def test_resource_reservations_do_not_overlap(self) -> None:
        simulator = SmallScaleSimulator(
            "rolling",
            self.task_summary,
            self.network,
            seed=20260709,
            scenario=ScenarioConfig().as_payload(),
            truck_count=6,
            shift_min=300.0,
        )
        simulator.run()
        by_resource: dict[str, list[dict]] = {}
        for reservation in simulator.reservations:
            by_resource.setdefault(reservation["resource_id"], []).append(reservation)
        for reservations in by_resource.values():
            ordered = sorted(reservations, key=lambda item: item["start"])
            for previous, current in zip(ordered, ordered[1:]):
                self.assertLessEqual(previous["end"], current["start"] + 1e-9)

    def test_full_chain_soc_mask_rejects_unsafe_transport(self) -> None:
        simulator = SmallScaleSimulator(
            "rolling",
            self.task_summary,
            self.network,
            seed=20260710,
            scenario=ScenarioConfig().as_payload(),
            truck_count=1,
            shift_min=240.0,
        )
        truck = next(iter(simulator.trucks.values()))
        truck.soc = 1.0
        mask = simulator.build_action_mask(truck, 0.0)
        self.assertFalse(
            any(action == "transport" for action, _target in mask.allowed)
        )


if __name__ == "__main__":
    unittest.main()

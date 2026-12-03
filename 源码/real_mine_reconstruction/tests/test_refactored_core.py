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


class RiskEventTests(unittest.TestCase):
    def test_facility_service_is_shifted_past_outage(self) -> None:
        simulator = SmallScaleSimulator.__new__(SmallScaleSimulator)
        simulator.risk_events = [
            {
                "event_id": "outage-1",
                "type": "shovel_outage",
                "resource_id": "EX01",
                "start_min": 100.0,
                "duration_min": 30.0,
                "end_min": 130.0,
            }
        ]
        simulator.realized_risk_event_ids = set()
        simulator.risk_event_impacts = []
        simulator.facility_outage_delay_min = 0.0
        start = simulator.resource_service_start(
            "EX01",
            90.0,
            20.0,
            record=True,
            entity_id="T01",
        )
        self.assertEqual(start, 130.0)
        self.assertEqual(simulator.facility_outage_delay_min, 40.0)
        self.assertEqual(simulator.realized_risk_event_ids, {"outage-1"})

    def test_invalid_risk_event_is_rejected(self) -> None:
        simulator = SmallScaleSimulator.__new__(SmallScaleSimulator)
        with self.assertRaises(ValueError):
            simulator._normalize_risk_events(
                [
                    {
                        "type": "unknown_event",
                        "resource_id": "EX01",
                        "start_min": 10,
                        "duration_min": 5,
                    }
                ]
            )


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

    def test_station_pack_inventory_is_scenario_controlled(self) -> None:
        scenario = ScenarioConfig(battery_packs_per_station=3).as_payload()
        simulator = SmallScaleSimulator(
            "rolling",
            self.task_summary,
            self.network,
            seed=20260708,
            scenario=scenario,
            truck_count=2,
            shift_min=60.0,
        )
        self.assertTrue(
            all(len(station.full_battery_ready) == 3 for station in simulator.stations)
        )

        invalid = ScenarioConfig().as_payload()
        invalid["battery_packs_per_station"] = 0
        with self.assertRaises(ValueError):
            SmallScaleSimulator(
                "rolling",
                self.task_summary,
                self.network,
                seed=20260708,
                scenario=invalid,
                truck_count=2,
                shift_min=60.0,
            )

    def test_road_congestion_delay_is_bounded_and_time_local(self) -> None:
        scenario = ScenarioConfig(
            road_congestion_enabled=True,
            road_congestion_max_delay_pct=0.25,
            road_congestion_scale=3.0,
        ).as_payload()
        simulator = SmallScaleSimulator(
            "rolling",
            self.task_summary,
            self.network,
            seed=20260708,
            scenario=scenario,
            truck_count=2,
            shift_min=60.0,
        )
        base = simulator.route("PARK", "EX01", "dn145", "empty")
        first = simulator.apply_road_congestion(
            base,
            0.0,
            commit=True,
            truck_id="T01",
        )
        second = simulator.apply_road_congestion(
            base,
            0.0,
            commit=True,
            truck_id="T02",
        )
        after_clear = simulator.apply_road_congestion(base, second.travel_time_min + 1.0)

        self.assertEqual(first.road_delay_min, 0.0)
        self.assertGreater(second.road_delay_min, 0.0)
        self.assertLessEqual(second.road_delay_min, 0.25 * base.travel_time_min)
        self.assertEqual(second.soc_delta_pct, base.soc_delta_pct)
        self.assertEqual(after_clear.road_delay_min, 0.0)

    def test_road_congestion_can_be_disabled(self) -> None:
        simulator = SmallScaleSimulator(
            "rolling",
            self.task_summary,
            self.network,
            seed=20260708,
            scenario=ScenarioConfig().as_payload(),
            truck_count=2,
            shift_min=60.0,
        )
        base = simulator.route("PARK", "EX01", "dn145", "empty")
        simulator.apply_road_congestion(base, 0.0, commit=True, truck_id="T01")
        second = simulator.apply_road_congestion(base, 0.0, commit=True, truck_id="T02")
        self.assertEqual(second.travel_time_min, base.travel_time_min)
        self.assertEqual(second.road_delay_min, 0.0)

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

    def test_truck_breakdown_is_accounted_without_timeline_gap(self) -> None:
        scenario = ScenarioConfig().as_payload()
        scenario["risk_events"] = [
            {
                "event_id": "truck-1",
                "type": "truck_breakdown",
                "resource_id": "T01",
                "start_min": 0.0,
                "duration_min": 15.0,
            }
        ]
        simulator = SmallScaleSimulator(
            "rolling",
            self.task_summary,
            self.network,
            seed=20260711,
            scenario=scenario,
            truck_count=4,
            shift_min=240.0,
        )
        kpi = simulator.run()
        self.assertEqual(kpi["scheduled_risk_event_count"], 1)
        self.assertEqual(kpi["realized_risk_event_count"], 1)
        self.assertEqual(kpi["risk_delay_min"], 15.0)
        self.assertEqual(kpi["timeline_overlap_min"], 0.0)
        self.assertAlmostEqual(kpi["time_accounting_error_min"], 0.0, places=6)


if __name__ == "__main__":
    unittest.main()

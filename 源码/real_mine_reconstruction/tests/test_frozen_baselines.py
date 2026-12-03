from __future__ import annotations

import json
import sys
import unittest
from dataclasses import asdict
from pathlib import Path


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.centralized_dispatcher import CentralizedDispatchConfig
from src.experiment_runner import canonical_hash


EXPECTED_TONS = {
    20: {"basic": 70200.0, "rolling": 73580.0, "layer11_refined": 68300.0},
    50: {"basic": 164120.0, "rolling": 169720.0, "layer11_refined": 150300.0},
    100: {
        "basic": 209260.0,
        "rolling": 213180.0,
        "layer11_refined": 218740.0,
    },
}


class FrozenBaselineTests(unittest.TestCase):
    def test_versioned_legacy_baselines_are_complete_and_frozen(self) -> None:
        for truck_count, expected in EXPECTED_TONS.items():
            path = (
                TASK_ROOT
                / "outputs"
                / f"refactored_legacy_baseline_{truck_count}.json"
            )
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["_schema_version"], "experiment-result.v2")
            self.assertEqual(payload["protocol"]["truck_count"], truck_count)
            self.assertEqual(
                payload["protocol"]["scenario"]["scenario_version"],
                "legacy-v1",
            )
            self.assertEqual(set(payload["summaries"]), set(expected))
            for policy, tons in expected.items():
                self.assertEqual(payload["summaries"][policy]["total_tons"], tons)
                self.assertEqual(
                    payload["summaries"][policy]["valid_timeline_rate"],
                    1.0,
                )

    def test_refined_config_declares_100_truck_scope(self) -> None:
        config = json.loads(
            (
                TASK_ROOT
                / "configs"
                / "layer11_refined_loading_objective.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(config["_schema_version"], "dispatch-config.v2")
        self.assertEqual(config["valid_for"]["truck_count"], 100)
        self.assertEqual(
            config["_config_hash"],
            canonical_hash(asdict(CentralizedDispatchConfig.from_mapping(config))),
        )


if __name__ == "__main__":
    unittest.main()

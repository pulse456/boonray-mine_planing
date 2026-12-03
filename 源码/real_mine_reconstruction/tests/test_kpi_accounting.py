from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))


def load_script(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


policy = load_script(TASK_ROOT / "scripts" / "13_run_small_scale_policy_comparison.py", "test_policy_module")
auction = load_script(TASK_ROOT / "scripts" / "19_centralized_auction_assignment.py", "test_auction_module")


class TraceAccountingTests(unittest.TestCase):
    def test_clipped_duration_respects_both_horizon_boundaries(self) -> None:
        self.assertEqual(policy.clipped_duration(-5.0, 4.0, 10.0), 4.0)
        self.assertEqual(policy.clipped_duration(8.0, 14.0, 10.0), 2.0)
        self.assertEqual(policy.clipped_duration(11.0, 14.0, 10.0), 0.0)

    def test_non_overlapping_timeline_closes_exactly(self) -> None:
        traces = [
            {"truck_id": "T1", "state": "to_loader", "start": 0.0, "end": 4.0},
            {"truck_id": "T1", "state": "queue_load", "start": 4.0, "end": 7.0},
            {"truck_id": "T1", "state": "loading", "start": 7.0, "end": 12.0},
        ]
        result = policy.summarize_trace_accounting(traces, ["T1"], horizon=15.0)
        self.assertEqual(result["covered_min"], 12.0)
        self.assertEqual(result["idle_unaccounted_min"], 3.0)
        self.assertEqual(result["overlap_min"], 0.0)
        self.assertEqual(result["state_minutes"]["queue_load"], 3.0)

    def test_overlap_is_reported_instead_of_hidden(self) -> None:
        traces = [
            {"truck_id": "T1", "state": "to_loader", "start": 0.0, "end": 8.0},
            {"truck_id": "T1", "state": "queue_load", "start": 6.0, "end": 10.0},
        ]
        result = policy.summarize_trace_accounting(traces, ["T1"], horizon=10.0)
        self.assertEqual(result["covered_min"], 10.0)
        self.assertEqual(result["overlap_min"], 2.0)


class BatchTimingTests(unittest.TestCase):
    def test_batch_clears_when_last_included_truck_is_available(self) -> None:
        batch = [(100.0, "T1"), (101.5, "T2"), (100.7, "T3")]
        self.assertEqual(auction.batch_decision_time(batch), 101.5)

    def test_empty_batch_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            auction.batch_decision_time([])


if __name__ == "__main__":
    unittest.main()

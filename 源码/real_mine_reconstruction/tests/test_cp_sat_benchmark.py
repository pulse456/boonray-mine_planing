from __future__ import annotations

import sys
import unittest
from pathlib import Path


TASK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK_ROOT))

from src.cp_sat_benchmark import (
    RollingWindowCpSatBenchmark,
    WindowCandidate,
    cp_model,
)


@unittest.skipIf(cp_model is None, "OR-Tools CP-SAT unavailable")
class CpSatBenchmarkTests(unittest.TestCase):
    def test_selects_one_task_per_truck_without_resource_overlap(self) -> None:
        candidates = [
            WindowCandidate("T1", "A", "transport", 1.0, "EX1", 0.0, 5.0),
            WindowCandidate("T1", "B", "transport", 3.0, "EX2", 0.0, 5.0),
            WindowCandidate("T2", "C", "transport", 1.0, "EX1", 2.0, 6.0),
            WindowCandidate("T2", "D", "transport", 2.0, "EX2", 5.0, 8.0),
        ]
        result = RollingWindowCpSatBenchmark().solve(["T1", "T2"], candidates)
        self.assertEqual(result.status, "OPTIMAL")
        self.assertEqual(len(result.assignments), 2)
        self.assertEqual({item.task_id for item in result.assignments}, {"A", "D"})
        self.assertEqual(result.optimality_gap, 0.0)


if __name__ == "__main__":
    unittest.main()

"""Small rolling-window CP-SAT benchmark for reporting assignment gaps.

This is intentionally an offline benchmark, not the default online policy.
Candidates have fixed predicted intervals, allowing exact no-overlap resource
constraints for a 5--15 minute dispatch window.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

try:
    from ortools.sat.python import cp_model
except Exception:  # pragma: no cover - optional solver dependency
    cp_model = None


@dataclass(frozen=True)
class WindowCandidate:
    truck_id: str
    task_id: str
    action: str
    cost: float
    resource_id: str | None = None
    start_min: float = 0.0
    end_min: float = 0.0

    def overlaps(self, other: "WindowCandidate") -> bool:
        return (
            self.resource_id is not None
            and self.resource_id == other.resource_id
            and self.start_min < other.end_min
            and other.start_min < self.end_min
        )


@dataclass(frozen=True)
class WindowBenchmarkResult:
    status: str
    objective: float | None
    assignments: tuple[WindowCandidate, ...]
    best_bound: float | None
    solve_time_sec: float

    @property
    def optimality_gap(self) -> float | None:
        if self.objective is None or self.best_bound is None:
            return None
        denominator = max(1.0, abs(self.objective))
        return max(0.0, (self.objective - self.best_bound) / denominator)


class RollingWindowCpSatBenchmark:
    def __init__(self, cost_scale: int = 1000, max_solve_sec: float = 10.0):
        self.cost_scale = int(cost_scale)
        self.max_solve_sec = float(max_solve_sec)

    def solve(
        self,
        truck_ids: Sequence[str],
        candidates: Sequence[WindowCandidate],
    ) -> WindowBenchmarkResult:
        if cp_model is None:
            raise RuntimeError("OR-Tools CP-SAT is unavailable")
        by_truck = {
            truck_id: [
                (idx, candidate)
                for idx, candidate in enumerate(candidates)
                if candidate.truck_id == truck_id
            ]
            for truck_id in truck_ids
        }
        missing = [truck_id for truck_id, items in by_truck.items() if not items]
        if missing:
            raise ValueError(f"trucks without candidates: {missing}")

        model = cp_model.CpModel()
        selected = [
            model.new_bool_var(f"x_{idx}")
            for idx in range(len(candidates))
        ]
        for items in by_truck.values():
            model.add_exactly_one(selected[idx] for idx, _candidate in items)
        for left in range(len(candidates)):
            for right in range(left + 1, len(candidates)):
                if candidates[left].overlaps(candidates[right]):
                    model.add(selected[left] + selected[right] <= 1)
        model.minimize(
            sum(
                int(round(candidate.cost * self.cost_scale)) * selected[idx]
                for idx, candidate in enumerate(candidates)
            )
        )
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = self.max_solve_sec
        solver.parameters.num_search_workers = 1
        status_code = solver.solve(model)
        status = solver.status_name(status_code)
        feasible = status_code in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        chosen = (
            tuple(
                candidate
                for idx, candidate in enumerate(candidates)
                if solver.boolean_value(selected[idx])
            )
            if feasible
            else ()
        )
        return WindowBenchmarkResult(
            status=status,
            objective=(
                solver.objective_value / self.cost_scale
                if feasible
                else None
            ),
            assignments=chosen,
            best_bound=(
                solver.best_objective_bound / self.cost_scale
                if feasible
                else None
            ),
            solve_time_sec=solver.wall_time,
        )

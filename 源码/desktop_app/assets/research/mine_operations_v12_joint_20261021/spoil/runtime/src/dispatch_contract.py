"""Stable, simulator-independent dispatch contracts.

Dispatchers receive immutable snapshots and return assignments.  They never
receive mutable Truck/Shovel/Station instances from the simulation engine.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping, Protocol, Sequence


class ActionType(str, Enum):
    TRANSPORT = "transport"
    SWAP = "swap"
    RETURN = "return"
    HOLD = "hold"


class TruckState(str, Enum):
    WAITING_DISPATCH = "waiting_dispatch"
    DISPATCH_HOLD = "dispatch_hold"
    TO_LOADER = "to_loader"
    QUEUE_LOAD = "queue_load"
    LOADING = "loading"
    LOADED_HAUL = "loaded_haul"
    DUMPING = "dumping"
    TO_SWAP = "to_swap"
    QUEUE_SWAP = "queue_swap"
    SWAPPING = "swapping"
    RETURNING = "returning"
    PARKED = "parked"
    SAFE_STOP = "safe_stop"


@dataclass(frozen=True)
class TruckView:
    truck_id: str
    truck_type: str
    state: str
    location_id: str
    soc_pct: float
    available_at_min: float


@dataclass(frozen=True)
class FacilityView:
    facility_id: str
    facility_type: str
    available_at_min: float
    queue_size: int = 0
    service_count: int = 0


@dataclass(frozen=True)
class ReservationView:
    resource_id: str
    truck_id: str
    start_min: float
    end_min: float
    kind: str


@dataclass(frozen=True)
class DispatchSnapshot:
    snapshot_id: str
    now_min: float
    shift_end_min: float
    trucks: tuple[TruckView, ...]
    facilities: tuple[FacilityView, ...]
    reservations: tuple[ReservationView, ...] = ()
    kpi_items: tuple[tuple[str, float], ...] = ()

    @property
    def remaining_shift_min(self) -> float:
        return max(0.0, self.shift_end_min - self.now_min)


@dataclass(frozen=True)
class DispatchRequest:
    truck_id: str
    available_at_min: float
    trigger: str


@dataclass(frozen=True)
class DispatchAssignment:
    truck_id: str
    action: ActionType
    target_id: str | None = None
    secondary_target_id: str | None = None
    reason: str = ""
    estimated_cost: float | None = None

    @property
    def action_key(self) -> tuple[str, str | None]:
        return (self.action.value, self.target_id)


@dataclass(frozen=True)
class ActionMask:
    truck_id: str
    allowed: frozenset[tuple[str, str | None]]
    rejected_reasons: tuple[tuple[tuple[str, str | None], str], ...] = ()

    def permits(self, assignment: DispatchAssignment) -> bool:
        return assignment.action_key in self.allowed


class Dispatcher(Protocol):
    name: str

    def decide(
        self,
        snapshot: DispatchSnapshot,
        requests: Sequence[DispatchRequest],
        action_masks: Mapping[str, ActionMask],
    ) -> Sequence[DispatchAssignment]:
        ...


@dataclass
class DecisionMetrics:
    calls: int = 0
    requested_trucks: int = 0
    candidate_actions: int = 0
    feasible_actions: int = 0
    elapsed_ms: list[float] = field(default_factory=list)
    rejected_assignments: int = 0

    def as_dict(self) -> dict[str, Any]:
        ordered = sorted(self.elapsed_ms)

        def percentile(q: float) -> float:
            if not ordered:
                return 0.0
            idx = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * q)))
            return ordered[idx]

        return {
            "decision_calls": self.calls,
            "decision_requested_trucks": self.requested_trucks,
            "decision_candidate_actions": self.candidate_actions,
            "decision_feasible_actions": self.feasible_actions,
            "decision_time_total_ms": round(sum(ordered), 6),
            "decision_time_mean_ms": round(statistics.mean(ordered), 6) if ordered else 0.0,
            "decision_time_p50_ms": round(percentile(0.50), 6),
            "decision_time_p95_ms": round(percentile(0.95), 6),
            "decision_rejected_assignments": self.rejected_assignments,
        }


class MeasuredDispatcher:
    """Decorator that measures every dispatcher through one common path."""

    def __init__(self, delegate: Dispatcher):
        self.delegate = delegate
        self.name = delegate.name
        self.metrics = DecisionMetrics()

    def decide(
        self,
        snapshot: DispatchSnapshot,
        requests: Sequence[DispatchRequest],
        action_masks: Mapping[str, ActionMask],
    ) -> Sequence[DispatchAssignment]:
        self.metrics.calls += 1
        self.metrics.requested_trucks += len(requests)
        self.metrics.feasible_actions += sum(len(mask.allowed) for mask in action_masks.values())
        started = time.perf_counter()
        assignments = tuple(self.delegate.decide(snapshot, requests, action_masks))
        self.metrics.elapsed_ms.append((time.perf_counter() - started) * 1000.0)
        return assignments


class ActionValidator:
    """Validate coverage, uniqueness and action masks before state mutation."""

    def validate(
        self,
        requests: Sequence[DispatchRequest],
        assignments: Sequence[DispatchAssignment],
        action_masks: Mapping[str, ActionMask],
    ) -> tuple[DispatchAssignment, ...]:
        requested = {request.truck_id for request in requests}
        seen: set[str] = set()
        accepted: list[DispatchAssignment] = []
        for assignment in assignments:
            if assignment.truck_id not in requested:
                raise ValueError(f"assignment for unrequested truck: {assignment.truck_id}")
            if assignment.truck_id in seen:
                raise ValueError(f"duplicate assignment: {assignment.truck_id}")
            mask = action_masks.get(assignment.truck_id)
            if mask is None or not mask.permits(assignment):
                raise ValueError(
                    f"infeasible assignment: {assignment.truck_id} {assignment.action_key}"
                )
            seen.add(assignment.truck_id)
            accepted.append(assignment)
        missing = requested - seen
        if missing:
            raise ValueError(f"missing assignments: {sorted(missing)}")
        return tuple(accepted)


class PolicyRegistry:
    def __init__(self) -> None:
        self._factories: dict[str, Callable[..., Dispatcher]] = {}

    def register(self, name: str, factory: Callable[..., Dispatcher]) -> None:
        key = name.strip().lower()
        if not key:
            raise ValueError("policy name must not be empty")
        if key in self._factories:
            raise ValueError(f"policy already registered: {key}")
        self._factories[key] = factory

    def create(self, name: str, **kwargs: Any) -> Dispatcher:
        key = name.strip().lower()
        if key not in self._factories:
            raise KeyError(f"unknown policy: {name}; available={sorted(self._factories)}")
        return self._factories[key](**kwargs)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._factories))


class PolicyParameterSearch:
    """Shared feasibility-first selection rule for offline policy searches."""

    @staticmethod
    def lexicographic_key(kpi: Mapping[str, Any]) -> tuple[float, float, float, float]:
        violations = (
            float(kpi.get("hard_constraint_violations", 0))
            + float(kpi.get("low_soc_events", 0))
            + float(kpi.get("unreturned_trucks", 0))
        )
        return (
            violations,
            -float(kpi.get("total_tons", 0.0)),
            float(kpi.get("truck_queue_min", 0.0)),
            float(kpi.get("swap_queue_min", 0.0)),
        )

    def select_best(self, candidates: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
        if not candidates:
            raise ValueError("candidate list must not be empty")
        return min(candidates, key=lambda item: self.lexicographic_key(item["kpi"]))


class RLObservationAdapter:
    """Gym-independent observation/action-mask contract reserved for later RL."""

    def observe(self, snapshot: DispatchSnapshot) -> dict[str, Any]:
        return {
            "time_min": snapshot.now_min,
            "remaining_shift_min": snapshot.remaining_shift_min,
            "trucks": [
                {
                    "truck_id": truck.truck_id,
                    "truck_type": truck.truck_type,
                    "state": truck.state,
                    "location_id": truck.location_id,
                    "soc_pct": truck.soc_pct,
                    "available_at_min": truck.available_at_min,
                }
                for truck in snapshot.trucks
            ],
            "facilities": [
                {
                    "facility_id": facility.facility_id,
                    "facility_type": facility.facility_type,
                    "available_at_min": facility.available_at_min,
                    "queue_size": facility.queue_size,
                }
                for facility in snapshot.facilities
            ],
        }

    def encode_action_masks(self, masks: Mapping[str, ActionMask]) -> dict[str, list[tuple[str, str | None]]]:
        return {truck_id: sorted(mask.allowed) for truck_id, mask in masks.items()}

"""Structured event and interval storage for auditable simulation runs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Iterable


@dataclass(frozen=True)
class SimulationEvent:
    event_id: int
    time_min: float
    event_type: str
    entity_type: str
    entity_id: str
    from_state: str | None = None
    to_state: str | None = None
    resource_id: str | None = None
    batch_id: str | None = None
    soc_pct: float | None = None
    data: dict[str, Any] = field(default_factory=dict)


class EventPool:
    def __init__(self) -> None:
        self._events: list[SimulationEvent] = []
        self._next_id = 1

    def add(
        self,
        *,
        time_min: float,
        event_type: str,
        entity_type: str,
        entity_id: str,
        from_state: str | None = None,
        to_state: str | None = None,
        resource_id: str | None = None,
        batch_id: str | None = None,
        soc_pct: float | None = None,
        data: dict[str, Any] | None = None,
    ) -> SimulationEvent:
        event = SimulationEvent(
            event_id=self._next_id,
            time_min=round(float(time_min), 6),
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            from_state=from_state,
            to_state=to_state,
            resource_id=resource_id,
            batch_id=batch_id,
            soc_pct=None if soc_pct is None else round(float(soc_pct), 6),
            data=dict(data or {}),
        )
        self._next_id += 1
        self._events.append(event)
        return event

    def record_interval(
        self,
        *,
        entity_id: str,
        start_min: float,
        end_min: float,
        state: str,
        resource_id: str | None,
        data: dict[str, Any],
        batch_id: str | None = None,
    ) -> None:
        if end_min <= start_min:
            return
        payload = dict(data)
        payload["end_min"] = round(float(end_min), 6)
        payload["duration_min"] = round(float(end_min - start_min), 6)
        self.add(
            time_min=start_min,
            event_type="state_interval",
            entity_type="truck",
            entity_id=entity_id,
            to_state=state,
            resource_id=resource_id,
            batch_id=batch_id,
            data=payload,
        )

    @property
    def events(self) -> tuple[SimulationEvent, ...]:
        return tuple(self._events)

    def as_dicts(self) -> list[dict[str, Any]]:
        return [
            asdict(event)
            for event in sorted(
                self._events,
                key=lambda item: (item.time_min, item.event_id),
            )
        ]

    def by_type(self, event_type: str) -> Iterable[SimulationEvent]:
        return (event for event in self._events if event.event_type == event_type)

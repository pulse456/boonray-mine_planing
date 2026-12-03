"""Directional approach queues and arrival-conditioned loader credits for research."""

from bisect import bisect_right
from collections import deque
from dataclasses import dataclass
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SUPPLY = HERE.parent / "research_traffic_supply_20261201"
sys.path.insert(0, str(SUPPLY))
from spillback_dispatch import (
    SpillbackDispatch, CalendarDispatch, HORIZON_S, HISTORY_S, PARAM, RECEIVERS,
    COAL_IDLE_WEIGHT, SPOIL_IDLE_WEIGHT, WEIGHTS, insertion_effect,
)
from narrow_study import incremental_conflict
from traffic_followup import PLATOON_CAP, OPPOSITE_LIMIT

FOCUS = "S00071@96:left"
HEADWAY = PARAM["headway_s"]
PHASE_LOOKAHEAD = HISTORY_S
EPS = 1e-8


@dataclass(frozen=True)
class Entry:
    eta: float
    key: str
    owner: str
    direction: str
    span: float


def schedule_entries(now, active, known):
    """Project same-direction joins and handovers on a public copy of the queue."""
    queues = {
        direction: deque(sorted((r for r in known if r.direction == direction),
                               key=lambda r: (r.eta, r.key)))
        for direction in ("ab", "ba")
    }
    phase, last, clear, with_opposition = active
    clock = now
    starts = {}
    while queues["ab"] or queues["ba"]:
        if phase and clock < clear - EPS:
            opposing = "ba" if phase == "ab" else "ab"
            same = queues[phase][0] if queues[phase] else None
            other = queues[opposing][0] if queues[opposing] else None
            if same is None:
                clock = clear
                continue
            at = max(clock, same.eta, last + HEADWAY, clear + HEADWAY - same.span)
            if at >= clear - EPS or (
                other is not None and other.eta <= at
                and (with_opposition >= PLATOON_CAP or at - other.eta >= OPPOSITE_LIMIT)
            ):
                clock = clear
                continue
            request = queues[phase].popleft()
            with_opposition = with_opposition + 1 if other is not None and other.eta <= at else 0
        else:
            request = min((rows[0] for rows in queues.values() if rows), key=lambda r: (r.eta, r.key))
            queues[request.direction].popleft()
            at = max(clock, request.eta)
            phase = request.direction
            with_opposition = 0
        starts[request.key] = at
        last, clear, clock = at, at + request.span, at
    return starts


def nearest_gap_credit(calendar, eta, upper_eta, duration, shift_end):
    """Check that the same service gap survives the late arrival forecast."""
    arrivals = calendar["etas"]
    index = bisect_right(arrivals, eta)
    previous = calendar["finishes"][index - 1] if index else calendar["initial_cursor"]
    following = min(shift_end, arrivals[index]) if index < len(arrivals) else shift_end
    return min(duration, max(0., following - max(previous, upper_eta)))


def far_pressure(raw, lead, observed_gap):
    if lead <= HORIZON_S:
        return raw
    age = min(1., (lead - HORIZON_S) / (PHASE_LOOKAHEAD - HORIZON_S))
    return min(raw, observed_gap) * (1 - age)


class PhaseDispatch(SpillbackDispatch):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.phase_token = None
        self.phase_last_enter = 0.
        self.phase_forecast = ()
        self.phase_initial = (None, 0., 0., 0)
        self.phase_cache = {}
        self.phase_samples = []

    def traffic_admitted(self, trip, edge, record):
        super().traffic_admitted(trip, edge, record)
        if edge["road"] in ("S00071@96:T1", "S00071@96:T3"):
            span = self.public_road_trips.get(trip)
            if span is not None:
                _, (_, _, blocks), _, index, _ = span
                if any(block == FOCUS and index == first for block, _, first, _ in blocks):
                    self.phase_last_enter = record["entry_s"]

    def refresh_traffic(self):
        super().refresh_traffic()
        token = self.calendar_token
        if self.phase_token == token:
            return
        self.phase_token = token
        self.phase_cache = {}
        now = self.engine.now
        ready = {}
        for item in self.engine.pending:
            trip = item["vid"]
            v = self.engine.vehicles[trip]
            route, i = v["route"], v["i"]
            if i < len(route) and self.engine.blocks.get(route[i]["road"]) == FOCUS:
                current = v["current"]
                if current is None or self.engine.blocks.get(current["road"]) != FOCUS:
                    ready[trip] = item["ready"]

        forecast = []
        clear = now
        active = self.engine.active[FOCUS]
        for trip, (owner, (_, starts, spans), _, index, last_seen) in self.public_road_trips.items():
            for block, direction, first, last in spans:
                if block != FOCUS or last < index:
                    continue
                if first <= index <= last:
                    nominal_left = starts[last + 1] - starts[index]
                    clear = max(clear, now + HEADWAY, last_seen + 1.1 * nominal_left)
                else:
                    eta = ready.get(trip, max(now, last_seen + starts[first] - starts[max(index, 0)]))
                    if eta <= now + PHASE_LOOKAHEAD:
                        forecast.append(Entry(eta, trip, owner, direction, starts[last+1]-starts[first]))
        for owner, ((_, starts, spans), depart) in self.public_loaded_legs.items():
            if self.v[owner]["status"] not in ("loader", "queue_loading"):
                continue
            for block, direction, first, last in spans:
                eta = max(now, depart) + starts[first]
                if block == FOCUS and eta <= now + PHASE_LOOKAHEAD:
                    forecast.append(Entry(eta, owner + "#loaded", owner, direction, starts[last+1]-starts[first]))
        direction = next(iter(active.values()))["direction"] if active else None
        phase = self.engine.gate.get(FOCUS, {})
        self.phase_initial = (direction, self.phase_last_enter, clear, phase.get("opposing_admissions", 0))
        self.phase_forecast = tuple(forecast)

    def phase_cost(self, eta, direction, span):
        now = self.engine.now
        key = self.subject, eta, direction, span
        if key in self.phase_cache:
            return self.phase_cache[key]
        others = tuple(r for r in self.phase_forecast if r.owner != self.subject)
        directions = {r.direction for r in others}
        if (eta > now + PHASE_LOOKAHEAD or not any(r.eta <= eta + span for r in others)
                or len(directions | {direction}) < 2 and self.phase_initial[0] in (None, direction)):
            self.phase_cache[key] = None
            return None
        test = Entry(eta, "~candidate", "", direction, span)
        baseline = schedule_entries(now, self.phase_initial, others)
        proposal = schedule_entries(now, self.phase_initial, (*others, test))
        own = max(0., proposal[test.key] - eta)
        end = now + PHASE_LOOKAHEAD + span
        external = sum(max(0., min(end, proposal[r.key]) - min(end, baseline[r.key])) for r in others)
        self.phase_cache[key] = own, external
        self.road_counts["phase_competing_forecasts"] += 1
        self.road_counts["phase_candidate_waits"] += own > 0
        if len(self.phase_samples) < 200 and (own or external):
            self.phase_samples.append(dict(time_s=now, vehicle=self.subject, direction=direction, eta_s=eta,
                                           forecast_wait_s=own, other_wait_s=external))
        return own, external

    def directional_cost(self, a, b, q, t):
        edges, starts, spans = self.route_blocks(a, b, q)
        delay = external = 0.
        for block, direction, first, last in spans:
            original = self.directional_state.get(block)
            if original is None:
                continue
            eta = t + starts[first] + delay
            duration = starts[last + 1] - starts[first]
            projected = self.phase_cost(eta, direction, duration) if block == FOCUS else None
            own, other = projected if projected is not None else incremental_conflict(
                eta, direction, duration, *original)
            proxy = sum(len(self.engine.occupancy.get(self.engine.pool(e), {})) for e in edges[first:last+1])
            delay += max(0., own - proxy * PARAM["forecast_queue_s_per_occupant"])
            external += other
        return delay, external

    def persistent_delay(self, owner, a, b, payload, departure):
        raw = super().persistent_delay(owner, a, b, payload, departure)
        if not raw:
            return 0.
        now = self.engine.now
        edges, times = self.route_profile(a, b, payload)
        arrival = [(departure + times[i], self.pressure[lane][1])
                   for i, edge in enumerate(edges) if (lane := self.engine.pool(edge)) in self.pressure]
        at, gap = min(arrival)
        limited = far_pressure(raw, at - now, gap)
        self.road_counts["receiving_applied"] += limited > 0.
        self.road_counts["receiving_tapered"] += limited < raw
        return limited

    def supply_delta(self, v, loader, old_eta, eta, depart_request):
        duration = self.loading_minutes(v, loader)
        calendar = self.calendar_cache[loader["fid"]]
        old_wait, old_external, old_idle = insertion_effect(calendar, old_eta, duration, self.T)
        wait, external, _ = insertion_effect(calendar, eta, duration, self.T)
        upper_eta = eta + self.eta_error * max(0., eta - depart_request)
        idle = nearest_gap_credit(calendar, eta, upper_eta, duration, self.T)
        marginal = WEIGHTS["committed_delay"] * (external - old_external)
        marginal += WEIGHTS["own_wait_above_one_cycle"] * (max(0., wait-duration) - max(0., old_wait-duration))
        credit = COAL_IDLE_WEIGHT * (idle - old_idle) if v["material"] == "coal" else SPOIL_IDLE_WEIGHT * idle
        return marginal - credit, idle

    def offers(self, v, t):
        # Reuse the original traffic/pricing pipeline. Apply the new arrival
        # corrections once here, replacing the prior spillback/supply score.
        rows = CalendarDispatch.offers(self, v, t)
        revised = []
        by_loader = {}
        for row in rows:
            cost, lid, did, old_eta, old_dump, point, completion, old_depart, road = row
            loader, dump = self.loaders[lid], self.unloads[did]
            a, b = (self.net.fac[fid]["node_id"] for fid in (lid, did))
            if lid not in by_loader:
                inbound = self.persistent_delay(v["id"], v["node"], a, 0., t)
                eta = old_eta + inbound
                supply, idle = self.supply_delta(v, loader, old_eta, eta, t)
                depart = old_depart + inbound + self.service_wait(loader, eta) - self.service_wait(loader, old_eta)
                by_loader[lid] = eta, depart, inbound, supply
                self.road_counts["reachable_gap_candidates"] += idle > 0
            eta, depart, inbound, supply = by_loader[lid]
            outbound = self.persistent_delay(v["id"], a, b, v["q"], depart)
            arrive_dump = old_dump + depart - old_depart + outbound
            extra = arrive_dump - old_dump + self.service_wait(dump, arrive_dump) - self.service_wait(dump, old_dump)
            point -= max(0., extra) * PARAM["aux_kw"] / 3600 / (PARAM["battery_kwh"] / 100)
            revised.append((cost + extra + supply, lid, did, eta, arrive_dump, point,
                            completion + extra, depart, road + inbound + outbound))
        ranked = sorted(revised)
        self.road_counts["changed_first_after_supply"] += bool(rows and ranked[0][1:3] != rows[0][1:3])
        return ranked

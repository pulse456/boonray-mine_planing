"""Short road calendars for the existing narrow-road research dispatcher."""

from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "research_reserved_slots_20261130"))
from slots import APPROACHES
from refinement import GuardedDiversion, project_insertion
from immediate import assign
from microbatch import PARAM, STEP

HORIZON_S = 300.
EXTERNAL_WEIGHT = .5
CONTEXT_BONUS = .05


@dataclass(frozen=True, order=True)
class Request:
    eta: float
    owner: str
    duration: float


def capacity_insertion(releases, requests, eta, duration, horizon):
    """FIFO forecast with shared storage and the waiting imposed on known jobs."""
    releases = tuple(sorted(releases))
    index = bisect_right([r.eta for r in requests], eta)
    serial = requests[:index]

    def book(state, at, span):
        start = max(at, state[0])
        return start, tuple(sorted((*state[1:], start + span)))

    for request in serial:
        _, releases = book(releases, request.eta, request.duration)
    baseline = releases
    start, with_candidate = book(releases, eta, duration)
    external = 0.
    for request in requests[index:]:
        old, baseline = book(baseline, request.eta, request.duration)
        new, with_candidate = book(with_candidate, request.eta, request.duration)
        external += max(0., min(new, horizon) - min(old, horizon))
        if baseline == with_candidate:
            break
    return max(0., start - eta), external


class CalendarDispatch(GuardedDiversion):
    def __init__(self, *args, release, **kwargs):
        super().__init__(*args, **kwargs)
        self.release_policy = release
        self.method = "d3qn" if release == "d3qn" else "selective"
        self.road_counts = Counter()
        self.public_trips = set()
        self.load_forecasts = {}
        self.traffic_revision = 0
        self.calendar_token = None
        self.calendar_requests = {}
        self.lane_releases = {}
        self.lanes = {self.engine.pool(e) for e in self.net.edges.values()
                      if e["road"] in APPROACHES or e.get("conflict_group")}

    def gain(self, vid, t, end):
        gain, reason = super().gain(vid, t, end)
        if self.release_policy != "d3qn" or gain is None:
            return gain, reason
        # The transferred constant +0.5 WAIT adjustment saturated the gate in
        # the separate engineering probe. Reuse network scores and apply a
        # smaller adjustment only for a positive public coordination forecast.
        state = self.features([vid], t, min(STEP, end - t))
        wait, clear = map(float, self.gate.scores(state))
        bonus = CONTEXT_BONUS * gain["probability"]
        self.gate_counts["d3qn_scored_positive_gain"] += 1
        if len(self.gate_samples) < 50:
            self.gate_samples.append(dict(time=t, raw_margin=clear-wait, bias=bonus,
                                          net_expected_s=gain["net_expected_s"]))
        if wait + bonus >= clear:
            self.gate_counts["d3qn_wait"] += 1
            return gain, reason
        self.gate_counts["d3qn_clear"] += 1
        return None, "d3qn_early_release"

    @lru_cache(maxsize=12000)
    def route_profile(self, a, b, payload):
        edges = self.net.route(a, b, payload)["edges"]
        times = [0.]
        for edge in edges:
            times.append(times[-1] + self.net.motion(edge, payload)[0])
        return edges, tuple(times)

    def dispatch(self, vid, target, kind, q, t, **extra):
        super().dispatch(vid, target, kind, q, t, **extra)
        self.public_trips.add(f"{vid}:{self.v[vid]['trips']}")
        if kind in ("unload", "home", "swap"):
            self.load_forecasts.pop(vid, None)
        self.traffic_revision += 1

    def arrive(self, trip, t):
        self.public_trips.discard(trip)
        self.traffic_revision += 1
        super().arrive(trip, t)

    def publish_loaded(self, v, lid, did, departure):
        super().publish_loaded(v, lid, did, departure)
        a, b = (self.net.fac[fid]["node_id"] for fid in (lid, did))
        self.load_forecasts[v["id"]] = (*self.route_profile(a, b, v["q"]), departure)
        self.traffic_revision += 1

    def refresh_traffic(self):
        super().refresh_traffic()
        now = self.engine.now
        token = now, self.engine.order, self.traffic_revision
        if token == self.calendar_token:
            return
        self.calendar_token = token
        self.lane_releases = {}
        horizon = now + HORIZON_S
        known = defaultdict(list)
        pending = {p["vid"]: p["ready"] for p in self.engine.pending}

        def publish(owner, edges, times, first, at):
            if at >= horizon:
                return
            for i in range(first, len(edges)):
                edge = edges[i]
                eta = at + times[i] - times[first]
                if eta >= horizon:
                    break
                lane = self.engine.pool(edge)
                junction = edge.get("conflict_group")
                span = times[i + 1] - times[i]
                if lane in self.lanes:
                    known[("lane", lane)].append(Request(eta, owner, span * (1 + self.eta_error)))
                if junction:
                    known[("junction", junction)].append(Request(eta, owner, self.engine.crossing_s[junction]))

        for trip in sorted(self.public_trips):
            info = self.trips[trip]
            v = self.engine.vehicles[trip]
            edges = v["route"]
            first = v["i"]
            if first >= len(edges):
                continue
            _, duration = self.route_profile(edges[0]["from"], edges[-1]["to"], info["q"])
            assert len(duration) == len(edges) + 1
            if v["current"] is None:
                at = max(now, v["start"] + v["hold_s"])
            elif trip in pending:
                at = max(now, pending[trip])
            else:
                cur = v["current"]
                observed = self.engine.occupancy[self.engine.pool(cur)][trip]["record"]["entry_s"]
                at = max(now, observed + (duration[first] - duration[first - 1]) * (1 + self.eta_error))
            publish(info["vehicle"], edges, duration, first, at)
        for owner, (edges, duration, at) in sorted(self.load_forecasts.items()):
            if self.v[owner]["status"] in ("loader", "queue_loading"):
                publish(owner, edges, duration, 0, max(now, at))
        self.calendar_requests = {key: tuple(sorted(rows)) for key, rows in known.items()}
        self.road_counts["snapshots"] += 1

    def lane_release(self, lane):
        if lane in self.lane_releases:
            return self.lane_releases[lane]
        now = self.engine.now
        engine = self.engine
        releases = []
        for trip, item in engine.occupancy.get(lane, {}).items():
            record = item["record"]
            v = engine.vehicles[trip]
            current = v["current"]
            nominal = self.net.motion(current, record["payload_t"])[0]
            due = max(now + PARAM["headway_s"], record["entry_s"] + nominal * 1.1)
            if v["i"] < len(v["route"]):
                next_edge = v["route"][v["i"]]
                block = engine.blocks.get(next_edge["road"])
                if block and any(old["direction"] != next_edge["direction"] for old in engine.active[block].values()):
                    # Clearance from current public block occupants and nominal
                    # movement, never from scheduled realized exits.
                    for other, active in engine.active[block].items():
                        if active["direction"] == next_edge["direction"]:
                            continue
                        v2 = engine.vehicles[other]
                        occupied = v2["current"]
                        if occupied is None:
                            continue
                        r2 = engine.occupancy[engine.pool(occupied)][other]["record"]
                        remaining = self.net.motion(occupied, r2["payload_t"])[0]
                        for edge in v2["route"][v2["i"]:]:
                            if engine.blocks.get(edge["road"]) != block:
                                break
                            remaining += self.net.motion(edge, r2["payload_t"])[0]
                        due = max(due, r2["entry_s"] + 1.1 * remaining)
            releases.append(due)
        room = engine.roads[lane[0]].capacity_per_direction - len(releases)
        result = releases + [now] * max(0, room)
        self.lane_releases[lane] = result
        return result

    def impacts(self, owner, a, b, payload, depart):
        now = self.engine.now
        horizon = now + HORIZON_S
        if depart >= horizon:
            return (0., 0., 0.)
        edges, starts = self.route_profile(a, b, payload)
        delay = junction_external = opposing_external = storage_external = 0.
        added = 0.
        block_wait = {}
        for i, edge in enumerate(edges):
            at = depart + starts[i] + delay
            if at >= horizon:
                break
            block = self.engine.blocks.get(edge["road"])
            if block and (i == 0 or self.engine.blocks.get(edges[i - 1]["road"]) != block):
                block_wait[block] = i, at
            lane = self.engine.pool(edge)
            junction = edge.get("conflict_group")
            if not (junction or lane in self.lanes):
                continue
            own = 0.
            if junction:
                key = ("junction", junction)
                rows = tuple(r for r in self.calendar_requests.get(key, ()) if r.owner != owner)
                _, ext = capacity_insertion([max(now, self.engine.cross_busy.get(junction, now))],
                                            rows, at, self.engine.crossing_s[junction], horizon)
                junction_external += ext
                own = max(0., self.calendar_time(junction, at) - at)
            if lane in self.lanes:
                key = ("lane", lane)
                rows = tuple(r for r in self.calendar_requests.get(key, ()) if r.owner != owner)
                span = starts[i + 1] - starts[i]
                waiting, ext = capacity_insertion(self.lane_release(lane), rows, at, span, horizon)
                proxy = len(self.engine.occupancy.get(lane, ())) * PARAM["forecast_queue_s_per_occupant"]
                extra = max(0., min(waiting, horizon - at) - max(proxy, own))
                delay += extra
                added += extra
                storage_external += ext
                if i > 0 and extra:
                    prior = self.engine.blocks.get(edges[i - 1]["road"])
                    projected = self.directional_state.get(prior)
                    if prior in block_wait and projected:
                        first, entry = block_wait[prior]
                        duration = starts[i] - starts[first]
                        direction = edges[first]["direction"]
                        _, original = project_insertion(projected, entry, direction, duration)
                        _, blocked = project_insertion(projected, entry, direction, duration + extra)
                        opposing_external += sum(max(0., d - original.get(k, 0.)) for k, d in blocked.items())
            # Junction and receiving delays can overlap. Charge own residual
            # once and use the larger of the two queued-traffic effects.
        return added, max(junction_external, storage_external), opposing_external

    def offers(self, v, t):
        rows = super().offers(v, t)
        if not rows:
            return rows
        empty = {}
        revised = []
        for row in rows:
            _, lid, did, _, _, _, _, departure, _ = row
            a, b = (self.net.fac[fid]["node_id"] for fid in (lid, did))
            if lid not in empty:
                empty[lid] = self.impacts(v["id"], v["node"], a, 0., t)
            out = self.impacts(v["id"], a, b, v["q"], departure)
            own, other, opposing = (x + y for x, y in zip(empty[lid], out))
            self.road_counts["priced_candidates"] += bool(own or other or opposing)
            self.road_counts["receiving_wait_candidates"] += own > 0
            self.road_counts["other_wait_candidates"] += other > 0
            self.road_counts["backpressure_opposing_candidates"] += opposing > 0
            # Narrow-road direction waiting is already in the inherited
            # objective. Add residual storage wait and marginal extra delays.
            revised.append((row[0] + own + EXTERNAL_WEIGHT * (other + opposing), *row[1:]))
        ranked = sorted(revised)
        self.road_counts["changed_first_candidate"] += ranked[0][1:3] != rows[0][1:3]
        return ranked

    def flush(self, requests, t):
        if len(requests) == 1:
            return super().flush(requests, t)
        remaining = dict.fromkeys(requests)
        self.assignment_counts["release_epochs"] += 1
        self.assignment_counts["requests"] += len(requests)
        self.assignment_counts["multi_epochs"] += 1
        self.assignment_counts["multi_requests"] += len(requests)
        self.assignment_counts["largest_batch"] = max(self.assignment_counts["largest_batch"], len(requests))
        rounds = []
        while remaining:
            evaluated = {vid: self.choices(vid, t) for vid in remaining}
            groups = {vid: choices for vid, (choices, _) in evaluated.items()}
            assigned = assign(groups, self.T)
            self.assignment_counts["mcf_solves"] += 1
            self.assignment_counts["same_time_deferrals"] += len(groups) - len(assigned)
            vid, proposal = min(assigned.items(), key=lambda item: (item[1].start, item[0]))
            if proposal.key[0] == "transport":
                self.commit_transport(proposal, t, evaluated[vid][1])
            else:
                self.decide(vid, t)
            rounds.append([{"vehicle": vid, "action": list(proposal.key), "cost_s": proposal.cost}])
            del remaining[vid]
            if remaining:
                self.road_counts["batch_public_reprices"] += 1
        self.batch_log.append({"time_s": t, "requests": requests, "rounds": rounds})

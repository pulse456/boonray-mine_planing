"""Use observed lane discharge and predicted shovel coverage in candidate prices."""

from collections import deque
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / "research_traffic_mcf_20261201"
sys.path.insert(0, str(PARENT))
from traffic_policy import CalendarDispatch, HORIZON_S, EXTERNAL_WEIGHT, PARAM, capacity_insertion
from balance import WEIGHTS, insertion_effect

HISTORY_S = 900.
OBSERVATIONS = 12
RECEIVERS = frozenset((("S00110@99:T4", "ba"), ("S00110@99:T0", "ab")))
FEED = ("S00071@96:T4", "ab")
COAL_IDLE_WEIGHT = WEIGHTS["coal_idle_recovery"]
SPOIL_IDLE_WEIGHT = COAL_IDLE_WEIGHT


def episode_wait(first_slot, gap, queued, ahead, eta):
    """Admit the observed FIFO queue at the observed saturated discharge rate."""
    cursor = first_slot + queued * gap
    for at in ahead:
        if at > eta or at > cursor:
            break
        cursor += gap
    return max(0., cursor - eta)


class SpillbackDispatch(CalendarDispatch):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, release="selective", **kwargs)
        self.saturated_gaps = {lane: deque(maxlen=OBSERVATIONS) for lane in RECEIVERS}
        self.last_lane_exit = {}
        self.full_since = {}
        self.vacant_since = {}
        self.pressure_token = None
        self.pressure = {}
        self.pressure_rows = []
        self.receiver_edges = {(e["road"], e["direction"]): e for e in self.net.edges.values()
                               if (e["road"], e["direction"]) in RECEIVERS}

    def traffic_admitted(self, trip, edge, record):
        super().traffic_admitted(trip, edge, record)
        lane = self.engine.pool(edge)
        if lane in RECEIVERS:
            if len(self.engine.occupancy[lane]) == self.engine.roads[lane[0]].capacity_per_direction:
                vacancy = self.vacant_since.pop(lane, None)
                if vacancy is not None and vacancy < self.engine.now:
                    self.full_since.pop(lane, None)
                self.full_since.setdefault(lane, self.engine.now)

    def road_exit(self, trip, edge, record, t):
        lane = self.engine.pool(edge)
        if lane in RECEIVERS:
            cap = self.engine.roads[lane[0]].capacity_per_direction
            saturated = len(self.engine.occupancy[lane]) + 1 == cap
            previous = self.last_lane_exit.get(lane)
            if (previous and saturated and previous[1] and self.full_since.get(lane, t) <= previous[0]
                    and 0 < t - previous[0] <= HISTORY_S):
                self.saturated_gaps[lane].append((t, t - previous[0]))
            self.last_lane_exit[lane] = t, saturated
            if saturated:
                self.vacant_since[lane] = t
        super().road_exit(trip, edge, record, t)

    def refresh_traffic(self):
        super().refresh_traffic()
        now = self.engine.now
        token = self.calendar_token
        if token == self.pressure_token:
            return
        self.pressure_token = token
        direct = {lane: set() for lane in RECEIVERS}
        upstream = {lane: set() for lane in RECEIVERS}
        for pending in self.engine.pending:
            trip = pending["vid"]
            v = self.engine.vehicles[trip]
            edges = v["route"]
            i = v["i"]
            if i >= len(edges):
                continue
            first = self.engine.pool(edges[i])
            owner = self.trips[trip]["vehicle"]
            if first in RECEIVERS:
                direct[first].add(owner)
            current = v["current"]
            on_feeder = current and self.engine.pool(current) == FEED
            if first == FEED or on_feeder:
                for edge in edges[i:]:
                    lane = self.engine.pool(edge)
                    if lane in RECEIVERS:
                        upstream[lane].add(owner)
                        break
        self.pressure = {}
        for lane in sorted(RECEIVERS):
            cap = self.engine.roads[lane[0]].capacity_per_direction
            if len(self.engine.occupancy.get(lane, ())) < cap:
                continue
            queue = direct[lane] | upstream[lane]
            if not queue:
                continue
            self.full_since.setdefault(lane, now)
            observed = [gap for t, gap in self.saturated_gaps[lane] if t >= now - HISTORY_S]
            releases = self.lane_release(lane)
            headway = self.engine.roads[lane[0]].headway_s
            ordinary = max(headway, (max(releases) - min(releases)) / max(1, cap - 1))
            configured = self.receiver_edges[lane]
            ordinary = max(ordinary, self.net.motion(configured, 0.)[0] / cap)
            elapsed_full = now - self.full_since[lane]
            last_exit = self.last_lane_exit.get(lane, (now, False))[0]
            censored = min(elapsed_full, max(0., now - last_exit), HISTORY_S)
            gap = max(headway, median(observed) if observed else ordinary, censored)
            first = max(min(releases), last_exit + gap, now + min(gap * .5, censored))
            self.pressure[lane] = first, gap, queue, len(observed)
            self.road_counts["full_queued_snapshots"] += 1
            self.road_counts["observed_discharge_snapshots"] += bool(observed)

    def persistent_delay(self, owner, a, b, payload, departure):
        if not self.pressure:
            return 0.
        edges, times = self.route_profile(a, b, payload)
        delay = 0.
        horizon = self.engine.now + HORIZON_S
        for i, edge in enumerate(edges):
            lane = self.engine.pool(edge)
            if lane not in self.pressure:
                continue
            first, gap, queue, observed = self.pressure[lane]
            eta = departure + times[i] + delay
            known = tuple(req for req in self.calendar_requests.get(("lane", lane), ())
                          if req.owner != owner and req.owner not in queue)
            wait = episode_wait(first, gap, len(queue - {owner}), [req.eta for req in known], eta)
            if wait <= 0:
                continue
            # Existing near-term capacity and occupancy charges stay in the
            # inherited candidate score. Price only the extra queue tail.
            prior = 0.
            if eta < horizon:
                without_owner = tuple(req for req in self.calendar_requests.get(("lane", lane), ())
                                      if req.owner != owner)
                nominal, _ = capacity_insertion(self.lane_release(lane), without_owner, eta,
                                                 times[i + 1] - times[i], horizon)
                proxy = len(self.engine.occupancy.get(lane, ())) * PARAM["forecast_queue_s_per_occupant"]
                prior = max(proxy, min(nominal, horizon - eta))
            increment = max(0., wait - prior)
            if not increment:
                continue
            delay += increment
            self.road_counts["persistent_priced_legs"] += 1
            self.road_counts["persistent_beyond_short_window"] += eta >= horizon
            self.road_counts["persistent_observed_rate_legs"] += observed > 0
            if len(self.pressure_rows) < 200:
                self.pressure_rows.append(dict(time_s=self.engine.now, lane=lane, vehicle=owner,
                                               eta_s=eta, gap_s=gap, live_queue=len(queue),
                                               recency_samples=observed, residual_s=increment))
        return delay

    def supply_delta(self, v, loader, old_eta, eta):
        lid = loader["fid"]
        duration = self.loading_minutes(v, loader)
        calendar = self.calendar_cache[lid]
        old_wait, old_external, old_idle = insertion_effect(calendar, old_eta, duration, self.T)
        wait, external, idle = insertion_effect(calendar, eta, duration, self.T)
        # Apply changed marginal queue cost at the revised ETA, plus the
        # shovel service that can actually be recovered for either material.
        queue_weight = WEIGHTS["committed_delay"]
        marginal = queue_weight * (external - old_external)
        marginal += WEIGHTS["own_wait_above_one_cycle"] * (
            max(0., wait - duration) - max(0., old_wait - duration))
        if v["material"] == "coal":
            credit = COAL_IDLE_WEIGHT * (idle - old_idle)
        else:
            credit = SPOIL_IDLE_WEIGHT * idle
        return wait, marginal - credit, idle

    def offers(self, v, t):
        rows = super().offers(v, t)
        if not rows:
            return rows
        revised = []
        by_loader = {}
        for row in rows:
            cost, lid, did, old_eta, old_dump, point, completion, old_depart, road = row
            loader, dump = self.loaders[lid], self.unloads[did]
            a, b = (self.net.fac[fid]["node_id"] for fid in (lid, did))
            if lid not in by_loader:
                inbound = self.persistent_delay(v["id"], v["node"], a, 0., t)
                eta = old_eta + inbound
                _, supply, idle = self.supply_delta(v, loader, old_eta, eta)
                depart = old_depart + inbound + self.service_wait(loader, eta) - self.service_wait(loader, old_eta)
                by_loader[lid] = eta, depart, inbound, supply
                self.road_counts["catchable_idle_shovel_candidates"] += idle > 0
            eta, depart, inbound, supply = by_loader[lid]
            outbound = self.persistent_delay(v["id"], a, b, v["q"], depart)
            arrive_dump = old_dump + depart - old_depart + outbound
            added = (arrive_dump - old_dump + self.service_wait(dump, arrive_dump)
                     - self.service_wait(dump, old_dump))
            penalty = EXTERNAL_WEIGHT * (inbound + outbound)
            point -= max(0., added) * PARAM["aux_kw"] / 3600 / (PARAM["battery_kwh"] / 100)
            revised.append((cost + added + penalty + supply, lid, did, eta, arrive_dump, point,
                            completion + added, depart, road + inbound + outbound))
        ranked = sorted(revised)
        self.road_counts["changed_first_by_pressure_and_supply"] += ranked[0][1:3] != rows[0][1:3]
        return ranked

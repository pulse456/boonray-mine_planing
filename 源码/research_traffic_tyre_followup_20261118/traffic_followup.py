"""Paired traffic scenarios for the isolated research controller."""
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
import argparse
import bisect
import gzip
import hashlib
import json
import math

from frozen_network import Network, ResearchRun, PARAM
from traffic_event_base import Traffic

HERE = Path(__file__).resolve().parent
ARMS = ("reference", "calendar", "platoon", "bay")
JUNCTION_SPAN = 5.
HOLD_LIMIT = 30.
PLATOON_CAP = 3
OPPOSITE_LIMIT = 45.


class TrafficZones(Traffic):
    def __init__(self, roads, crossing, blocks, refuges, platoon, **kwargs):
        super().__init__(roads, crossing, **kwargs)
        self.blocks = blocks
        self.refuges = refuges
        self.platoon = platoon
        self.block_members = defaultdict(list)
        for road, block in blocks.items():
            self.block_members[block].append(road)
        self.active = defaultdict(dict)
        self.gate = {}
        self.entries = []
        self.admission_callback = None

    def opposing(self, block, direction):
        times = []
        for pending in self.pending:
            vehicle = self.vehicles[pending["vid"]]
            i = vehicle["i"]
            if i == len(vehicle["route"]):
                continue
            target = vehicle["route"][i]
            if self.blocks.get(target["road"]) != block or target["direction"] == direction:
                continue
            if vehicle["current"] and self.blocks.get(vehicle["current"]["road"]) == block:
                continue
            refuge = self.receiving_refuge(vehicle, target)
            if refuge and len(self.occupancy[refuge]) >= self.roads[refuge[0]].capacity_per_direction:
                continue
            if self.front_and_time(pending["vid"])[0]:
                times.append(pending["ready"])
        return min(times, default=math.inf)

    def receiving_refuge(self, vehicle, first):
        block = self.blocks[first["road"]]
        for edge in vehicle["route"][vehicle["i"]:]:
            if self.blocks.get(edge["road"]) == block:
                continue
            return (edge["road"], edge["direction"]) if edge["road"] in self.refuges else None
        return None

    def admit_extra(self, pending, vehicle, step):
        block = self.blocks.get(step["road"])
        vehicle["next_zone"] = None
        if not block:
            return True
        current = vehicle["current"]
        if current and self.blocks.get(current["road"]) == block:
            return True
        direction = step["direction"]
        in_use = self.active[block]
        if any(z["direction"] != direction for z in in_use.values()):
            return False
        refuge = self.receiving_refuge(vehicle, step)
        if refuge:
            occupied = len(self.occupancy[refuge])
            claimed = sum(z["refuge"] == refuge for z in in_use.values())
            if occupied + claimed >= self.roads[refuge[0]].capacity_per_direction:
                return False
        opposite = self.opposing(block, direction)
        turn = self.gate.get(block)
        if not in_use or not self.platoon:
            if opposite + 1e-9 < pending["ready"]:
                return False
        elif turn and opposite < math.inf:
            if turn["opposing_admissions"] >= PLATOON_CAP or self.now - opposite >= OPPOSITE_LIMIT:
                return False
        vehicle["next_zone"] = (block, direction, refuge, opposite, bool(in_use))
        return True

    def wait_breakdown(self, pending, vehicle, step, time_s, earliest):
        return {
            "origin_hold_s": vehicle["hold_s"] if vehicle["current"] is None else 0.,
            "node_wait_before_release_s": max(0., time_s-pending["ready"]),
            "upstream_road": vehicle["current"]["road"] if vehicle["current"] else None,
        }

    def after_admission(self, pending, vehicle, step, record):
        decision = vehicle.pop("next_zone")
        uid = pending["vid"]
        if decision:
            block, direction, refuge, opposite, occupied = decision
            turn = self.gate.get(block)
            if not occupied or turn is None:
                turn = self.gate[block] = {"direction": direction, "opposing_admissions": 0}
            turn["opposing_admissions"] = turn["opposing_admissions"]+1 if opposite < math.inf else 0
            self.active[block][uid] = {"direction": direction, "refuge": refuge}
            self.entries.append({"vehicle": uid, "block": block, "time_s": self.now, "direction": direction,
                                 "refuge": refuge, "oldest_opposite_s": None if math.isinf(opposite) else opposite,
                                 "committed_with_opposition": turn["opposing_admissions"]})
        if self.admission_callback:
            self.admission_callback(uid, step, record)

    def release(self, uid, time_s):
        v = self.vehicles[uid]
        cur = v["current"]
        block = self.blocks.get(cur["road"]) if cur else None
        next_step = v["route"][v["i"]] if v["i"] < len(v["route"]) else None
        if block and (not next_step or self.blocks.get(next_step["road"]) != block):
            self.active[block].pop(uid)
        super().release(uid, time_s)


def configure(arm):
    n = Network("narrow", 300, paired_geometry=True)
    blocks, refuges = {}, {}
    candidates = defaultdict(list)
    for road in n.roads:
        if road.narrow:
            edge = n.edges[road.id, "ab"]
            candidates[edge["parent"]].append(road)
    assert len(candidates) == 3
    for parent, roads in candidates.items():
        nlo, nhi = parent+":NARROW2", parent+":NARROW3"
        inside = False
        for road in roads:
            edge = n.edges[road.id, "ab"]
            if edge["from"] == nlo:
                inside = True
            if arm == "bay" and inside:
                refuges[road.id] = parent
            else:
                split = "right" if arm == "bay" and edge["from"] == nhi else "left"
                if arm == "bay" and any(block == parent+":right" for block in blocks.values()):
                    split = "right"
                blocks[road.id] = parent + ":" + split
            if edge["to"] == nhi:
                inside = False
    if arm == "bay":
        assert len(refuges) == 3 and len(set(blocks.values())) == 6
        n.roads = [replace(r, narrow=False, capacity_per_direction=1) if r.id in refuges else r for r in n.roads]
    return n, blocks, refuges


class PairedRun(ResearchRun):
    def __init__(self, network, blocks, refuges, arm, **kwargs):
        super().__init__(network, **kwargs)
        old = self.engine
        self.engine = TrafficZones(network.roads, old.crossing_s, blocks, refuges, arm in ("platoon", "bay"),
                                   noise=0, seed=self.seed, on_finish=self.arrive,
                                   on_road_exit=self.road_exit, on_external=self.external, execution_model=self.execution)
        self.engine.events, self.engine.seq = old.events, old.seq
        self.engine.admission_callback = self.traffic_admitted
        self.arm = arm
        self.use_calendar = arm != "reference"
        self.public_intents = {}
        self.published = defaultdict(list)
        self.origin_holders = defaultdict(set)
        self.calendar_stats = Counter()

    def known_slots(self, key):
        now = self.engine.now
        rows = [(max(now, self.engine.cross_busy.get(key, now)), None)]
        for (eta, owner) in self.published[key]:
            if self.public_intents.get((owner,key)) != eta:
                continue
            # Use observed non-passage to retain a near-term reservation.
            rows.append((max(now, eta), owner))
        return rows

    def calendar_time(self, key, eta):
        slots = self.slot_snapshot.get(key, ())
        for start, end in slots:
            if eta + JUNCTION_SPAN <= start + 1e-8:
                break
            if eta < end:
                eta = end
        return eta

    def refresh_slots(self):
        self.slot_snapshot = {}
        now = self.engine.now
        for node in self.net.junctions:
            key = "J:" + node
            rows = self.known_slots(key)
            cursor = rows[0][0]
            slots = [(now,cursor)] if cursor > now else []
            for eta, owner in sorted(rows[1:]):
                start = max(cursor, eta)
                cursor = start + JUNCTION_SPAN
                slots.append((start, cursor))
            self.slot_snapshot[key] = slots

    def preview(self, route, t, q):
        time_s, energy, first_gap = 0., 0., 0.
        itinerary = []
        for edge in route["edges"]:
            dt, en, _ = self.net.motion(edge, q)
            key = edge["parent"]+"|"+edge["direction"]
            eta = t + time_s
            pred = self.field("forecast_travel", key, eta if self.use_calendar else t, .05)
            count = len(self.engine.occupancy[self.engine.pool(edge)])
            gap = count * PARAM["forecast_queue_s_per_occupant"]
            cross = edge.get("conflict_group")
            if cross and self.use_calendar:
                ready = eta + gap
                start = self.calendar_time(cross, ready)
                if not itinerary:
                    first_gap = max(0., start-ready)
                gap += start-ready + JUNCTION_SPAN
                itinerary.append((cross,start))
            time_s += dt*pred + gap
            energy += max(0,en) + PARAM["aux_kw"]*gap/3600
            if gap >= 15:
                _, _, speed = self.net.motion(edge, q)
                energy += .5 * (58+q) * 1000 * speed**2 / 3600000 / PARAM["traction_efficiency"]
        od = str((route["edges"][0]["from"], route["edges"][-1]["to"])) if route["edges"] else "zero"
        energy *= self.field("forecast_energy", od, t, .1)
        return time_s, energy, first_gap, itinerary

    def prepare_public_calendars(self):
        if self.use_calendar:
            self.refresh_slots()
        super().prepare_public_calendars()

    def estimate_route(self, route, t, q):
        if not self.use_calendar:
            return super().estimate_route(route,t,q)
        dt, energy, _, _ = self.preview(route, t, q)
        return dt, energy

    def planned(self, a, b, q, t):
        if not self.use_calendar:
            return super().planned(a,b,q,t)
        # Match the resolution of a published junction slot, with a cache per decision.
        key = (a, b, q, math.floor(t/JUNCTION_SPAN))
        if key not in self.plan_cache:
            r = self.net.route(a,b,q)
            dt,en = self.estimate_route(r,t,q)
            self.plan_cache[key] = (r,dt*1.1/.95,en/.9)
        return self.plan_cache[key]

    def dispatch(self, vid, target, kind, q, t, **extra):
        v = self.v[vid]
        route = self.net.route(v["node"],target,q)
        if not self.use_calendar or not route["edges"]:
            super().dispatch(vid,target,kind,q,t,**extra)
            return
        self.refresh_slots()
        dt, en, gap, slots = self.preview(route,t,q)
        hold = 0.
        node = v["node"]
        if kind == "loader" and node in self.net.node_fac and len(self.origin_holders[node]) < 2 and gap >= JUNCTION_SPAN:
            proposed = min(HOLD_LIMIT,gap)
            dt2, en2, _, slots2 = self.preview(route,t+proposed,q)
            # Use holding only when it does not postpone predicted arrival.
            if proposed+dt2 <= dt+1e-8 and en2+PARAM["aux_kw"]*proposed/3600 <= en + 1e-6:
                hold, dt, slots = proposed, proposed+dt2, slots2
        if kind == "swap":
            v["public_intent"] = {"station":extra["station"],"station_eta_s":t+dt,"station_arrival_soc_pred":v["soc"]-en/8}
        elif kind == "unload":
            v["public_intent"]["unload_eta_s"] = t+dt
        v["trips"] += 1
        trip = f'{vid}:{v["trips"]}'
        self.trips[trip] = {"vehicle":vid,"target":target,"kind":kind,"q":q,"depart_s":t,"route":route,**extra}
        v["status"] = kind
        if hold:
            self.origin_holders[node].add(trip)
            self.trips[trip]["origin_hold_node"] = node
        for key, eta in slots:
            self.public_intents[trip,key] = eta
            self.published[key].append((eta,trip))
        # Compact stale published records periodically, without consulting true event times.
        for key in self.published:
            if len(self.published[key]) > 120:
                self.published[key] = [(a,b) for a,b in self.published[key] if self.public_intents.get((b,key)) == a]
        self.engine.add(trip,route["edges"],start=t,hold_s=hold)

    def traffic_admitted(self, trip, edge, record):
        if edge.get("conflict_group"):
            eta = self.public_intents.pop((trip,edge["conflict_group"]),None)
            if eta is not None:
                record["public_slot_s"] = eta
        origin = self.trips[trip].pop("origin_hold_node",None)
        if origin:
            self.origin_holders[origin].remove(trip)


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def run(arm, seed, trucks, shift, destination):
    n, blocks, refuges = configure(arm)
    manifest = {
        "edges": list(n.edges.values()), "traffic_roads":[r.__dict__ for r in n.roads],
        "facilities": list(n.fac.values()), "blocks": blocks, "refuges": refuges,
        "junctions": sorted(n.junctions), "intersection_s": JUNCTION_SPAN,
        "platoon_cap": PLATOON_CAP, "opposite_wait_gate_s": OPPOSITE_LIMIT,
        "hold_max_s": HOLD_LIMIT, "arm": arm, "source": n.source_sha,
    }
    sim = PairedRun(n,blocks,refuges,arm,seed=seed,trucks=trucks,payload_fraction=1.,case="mixed",shift_min=shift)
    result = sim.run()
    result.update(arm=arm, manifest=manifest, zone_entries=sim.engine.entries, run_config={"narrow_m":300},
                  implementation_sha256={n:digest(HERE/n) for n in ("frozen_network.py","traffic_event_base.py","traffic_followup.py","original_traffic.py")})
    temp = destination.with_suffix(".partial")
    if destination.exists():
        raise FileExistsError(destination)
    with gzip.open(temp,"wt",encoding="utf8",compresslevel=4) as stream:
        json.dump(result,stream,ensure_ascii=False,separators=(",",":"))
    temp.replace(destination)
    print(arm,seed,result["kpi"]["total_tons"],result["kpi"]["returned"],result["audit"]["passed"],result["pending_traffic"],flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("arm",choices=ARMS)
    parser.add_argument("seed",type=int)
    parser.add_argument("destination",type=Path)
    parser.add_argument("--trucks",type=int,default=100)
    parser.add_argument("--shift",type=int,default=1260)
    a=parser.parse_args()
    if a.seed not in (20883001,20883002,20883003):
        parser.error("This experiment uses the three registered exploration seeds")
    run(a.arm,a.seed,a.trucks,a.shift,a.destination)

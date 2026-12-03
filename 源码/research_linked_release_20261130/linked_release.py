"""Research controller for the shared node between two narrow-road blocks."""

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
from functools import lru_cache
import gzip
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "research_coal_spoil_guard_20261130"
sys.path.insert(0, str(PREVIOUS))
from refinement import (APPROACHES, ARM, EPS, FOCUS, HEADWAY, HOLD_LIMIT, OPPOSITE_LIMIT,
                        PLATOON_CAP, SAFETY, SCENARIOS, SETTINGS, SOURCE, WEIGHTS,
                        GuardedDiversion, hash_file, road_setup)
from flow import FocusGate

METHOD = "linked_release"
TARGET_LOADERS = frozenset(("FAC_006", "FAC_009", "FAC_010"))
FIRST, SECOND = "S00071@96", "S00110@99"
APPROACH = {name: f"{name}:T4" for name in FOCUS}
RECEIVER = {APPROACH[FIRST]: APPROACH[SECOND], APPROACH[SECOND]: APPROACH[FIRST]}
CASES = ("entry_capacity", "combined")
MAX_HOLD_S = OPPOSITE_LIMIT
SUPPLY_HOLD_S = HOLD_LIMIT / 2
EXECUTION_BOUND = .10


def forecast_room(occupant_release, committed_arrival, eta, capacity):
    occupied_at_eta = sum(release > eta + EPS for release in occupant_release)
    booked_before_eta = sum(arrival <= eta + HEADWAY for arrival in committed_arrival)
    return capacity - occupied_at_eta - booked_before_eta


class LinkedGate(FocusGate):
    def __init__(self, *args, motion, trip_info, supply_urgency, **kwargs):
        super().__init__(*args, **kwargs)
        self.motion = motion
        self.trip_info = trip_info
        self.supply_urgency = supply_urgency
        self.claims = {}
        self.holds = {}
        self.counts = Counter()
        self.linked_events = []

    @lru_cache(maxsize=16384)
    def motion_s(self, road, direction, payload):
        return self.motion(road, direction, payload)

    def nominal(self, edge, payload):
        return self.motion_s(edge["road"], edge["direction"], payload)

    def link_from_core(self, vehicle):
        route, i = vehicle["route"], vehicle["i"]
        block = self.blocks.get(route[i]["road"])
        if not block or block.split(":", 1)[0] not in FOCUS or route[i]["direction"] != "ab":
            return None
        j = i
        while j < len(route) and self.blocks.get(route[j]["road"]) == block:
            j += 1
        if j + 1 >= len(route):
            return None
        exit_approach, receiving = route[j:j + 2]
        if RECEIVER.get(exit_approach["road"]) != receiving["road"] or receiving["direction"] != "ba":
            return None
        return (receiving["road"], receiving["direction"]), j + 1

    def receiving_release(self, receiver):
        """Approximate FIFO releases using public phase, starts and queued opposing requests."""
        lane = self.occupancy[receiver]
        if not lane:
            return []
        first_uid = next(iter(lane))
        head = self.vehicles[first_uid]
        if head["i"] >= len(head["route"]):
            return [max(self.now, item["record"]["entry_s"] + (1 + EXECUTION_BOUND)
                        * self.motion_s(*receiver, self.trip_info(uid)["q"]))
                    for uid, item in lane.items()]
        core = self.blocks.get(head["route"][head["i"]]["road"])
        if not core:
            return [self.now + HEADWAY for _ in lane]
        direction = receiver[1]
        active = self.active[core]
        opposed = list(item for uid, item in active.items() if item["direction"] != direction)
        clear = self.now
        if opposed:
            for uid, item in active.items():
                if item["direction"] == direction:
                    continue
                v = self.vehicles[uid]
                occupied = v["current"]
                record = self.occupancy[self.pool(occupied)][uid]["record"]
                remaining = [occupied]
                for edge in v["route"][v["i"]:]:
                    if self.blocks.get(edge["road"]) != core:
                        break
                    remaining.append(edge)
                clear = max(clear, self.now + HEADWAY, record["entry_s"] + (1 + EXECUTION_BOUND)
                            * sum(self.nominal(edge, record["payload_t"]) for edge in remaining))
        opposite_ready = super().opposing(core, direction)
        phase_s = sum(self.motion_s(road, "ab", 87.) for road in self.block_members[core])
        if not opposed and opposite_ready < self.now - OPPOSITE_LIMIT:
            clear += phase_s
        separation = HEADWAY if opposite_ready == float("inf") else max(HEADWAY, phase_s)
        releases = []
        for uid, item in lane.items():
            record = item["record"]
            ready = record["entry_s"] + (1 + EXECUTION_BOUND) * self.motion_s(*receiver, record["payload_t"])
            clear = max(clear, ready)
            releases.append(clear)
            clear += separation
        return releases

    def admit_extra(self, pending, vehicle, step):
        if not super().admit_extra(pending, vehicle, step):
            return False
        uid = pending["vid"]
        link = self.link_from_core(vehicle) if vehicle["next_zone"] else None
        if link is None:
            return True
        receiver, index = link
        trip = self.trip_info(uid)
        # Time-critical swap and return legs keep the original release rule.
        if trip["kind"] in ("swap", "home"):
            return True
        route, i, payload = vehicle["route"], vehicle["i"], trip["q"]
        eta = self.now + (1 - EXECUTION_BOUND) * sum(self.nominal(edge, payload) for edge in route[i:index])
        bookings = [pred for target, _, pred in self.claims.values() if target == receiver]
        capacity = self.roads[receiver[0]].capacity_per_direction
        room = forecast_room(self.receiving_release(receiver), bookings, eta, capacity)
        key = uid, i
        hold = self.holds.get(key)
        urgent = self.supply_urgency(trip, route[i:], self.now)
        allowance = SUPPLY_HOLD_S if urgent else MAX_HOLD_S
        if room <= 0 and hold is None:
            hold = {"started_s": self.now, "wake_s": self.now + allowance}
            self.holds[key] = hold
            self.event(hold["wake_s"], "wake", uid)
        if room <= 0 and self.now + EPS < hold["started_s"] + allowance:
            if urgent and hold["wake_s"] > hold["started_s"] + allowance:
                hold["wake_s"] = hold["started_s"] + allowance
                self.event(hold["wake_s"], "wake", uid)
            return False
        # Base engine may still defer for headway or slot occupancy. Commit
        # the projected slot only in after_admission.
        vehicle["linked_grant"] = (receiver, index, eta, hold, urgent, room)
        return True

    def after_admission(self, pending, vehicle, step, record):
        uid = pending["vid"]
        super().after_admission(pending, vehicle, step, record)
        index = vehicle["i"] - 1
        claim = self.claims.get(uid)
        if claim:
            receiver, target, eta = claim
            if index == target:
                self.claims.pop(uid)
            else:
                remaining = vehicle["route"][index:target]
                eta = record["entry_s"] + (1 - EXECUTION_BOUND) * sum(
                    self.nominal(edge, record["payload_t"]) for edge in remaining)
                self.claims[uid] = receiver, target, eta
        grant = vehicle.pop("linked_grant", None)
        if grant is None:
            return
        receiver, index_target, eta, hold, urgent, room = grant
        self.holds.pop((uid, index), None)
        self.claims[uid] = receiver, index_target, eta
        self.counts["linked_admissions"] += 1
        if urgent:
            self.counts["supply_priority_admissions"] += 1
        if hold is not None:
            reason = "forecast_room" if room > 0 else "priority_bound" if urgent else "normal_bound"
            self.counts[reason] += 1
            self.linked_events.append({
                "vehicle": uid, "origin_road": step["road"], "destination_road": receiver[0],
                "ready_s": pending["ready"], "hold_start_s": hold["started_s"], "admitted_s": self.now,
                "projected_receiver_eta_s": eta, "projected_free_slots": room, "reason": reason,
            })


class LinkedRelease(GuardedDiversion):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        old = self.engine
        self.engine = LinkedGate(
            self.net.roads, old.crossing_s, old.blocks, old.refuges, old.platoon,
            noise=0, seed=self.seed, on_finish=self.arrive, on_road_exit=self.road_exit,
            on_external=self.external, execution_model=self.execution,
            motion=lambda road, direction, payload: self.net.motion(self.net.edges[road, direction], payload)[0],
            trip_info=self.trips.__getitem__, supply_urgency=self.supply_urgency,
        )
        self.engine.events, self.engine.seq = old.events, old.seq
        self.engine.admission_callback = self.traffic_admitted

    def supply_urgency(self, trip, remaining, now):
        if trip["kind"] != "loader":
            return False
        vid = trip["vehicle"]
        vehicle = self.v[vid]
        lid = vehicle["intent"][0]
        if vehicle["material"] != "spoil" or lid not in TARGET_LOADERS:
            return False
        loader = self.loaders[lid]
        eta = now + sum(self.engine.nominal(edge, 0.) for edge in remaining)
        cursor = max(now, loader["expected_end"]) if loader["active"] else now
        cursor += sum(self.loading_minutes(self.v[other], loader) for other, _ in loader["queue"])
        other_arrivals = sorted(
            (max(now, other["public_intent"]["loader_eta_s"]), self.loading_minutes(other, loader))
            for other_id, other in self.v.items()
            if other_id != vid and other["status"] == "loader"
            and other.get("public_intent", {}).get("loader") == lid
        )
        next_eta = self.T
        for arrival, duration in other_arrivals:
            if arrival > max(cursor, eta):
                next_eta = arrival
                break
            cursor = max(cursor, arrival) + duration
        return eta <= cursor + loader["base_s"] and next_eta - max(eta, cursor) >= SUPPLY_HOLD_S


def simulate(seed, path, scenario):
    if path.exists():
        raise FileExistsError(path)
    capacity, eta_error = SCENARIOS[scenario]
    net, blocks, refuges = road_setup("narrow")
    approaches = [road for road in net.roads if road.id in APPROACHES]
    assert len(approaches) == 2 and all(road.capacity_per_direction == 4 and not road.narrow for road in approaches)
    net.roads = [replace(road, capacity_per_direction=capacity) if road.id in APPROACHES else road
                 for road in net.roads]
    sim = LinkedRelease(net, blocks, refuges, ARM, seed=seed, trucks=100, payload_fraction=1,
                        case="mixed", shift_min=1260, eta_error=eta_error)
    data = sim.run()
    assert not sim.pending_dispatch
    manifest = {
        "edges": list(net.edges.values()), "traffic_roads": [road.__dict__ for road in net.roads],
        "facilities": list(net.fac.values()), "blocks": blocks, "refuges": refuges, "arm": ARM,
        "platoon_cap": PLATOON_CAP, "opposite_wait_gate_s": OPPOSITE_LIMIT,
        "hold_max_s": HOLD_LIMIT, "junctions": sorted(net.junctions), "source": net.source_sha,
    }
    data.update(
        method=METHOD, road_scenario="narrow", arm=ARM, stage="full", manifest=manifest,
        zone_entries=sim.engine.entries, launch_schedule_s=sim.launch, run_config={"narrow_m": 300},
        stage_settings=SETTINGS, guard_log=sim.guard_log, guard_counts=dict(sim.guard_counts),
        canceled_loading=sim.canceled_loading, guard_assumptions=SAFETY,
        study_sha256=hash_file(Path(__file__)), config_sha256=hash_file(SOURCE),
        assignment=dict(sim.assignment_counts), batch_log=sim.batch_log, gating=dict(sim.gate_counts),
        wait_estimates=sim.wait_estimates, release_log=sim.releases, microbatch_hold=sim.hold_events,
        challenge={"name": scenario, "entry_capacity_per_direction": capacity,
                   "forecast_travel_fraction": eta_error},
        allocation_weights=WEIGHTS,
        allocation_diagnostics={
            **{f"{material}_{kind}": n for (material, kind), n in sim.balance_counts.items()},
            **{f"spoil_{name}": n for name, n in sim.spoil_checks.items()},
        },
        linked_release_counts=dict(sim.engine.counts), linked_release_events=sim.engine.linked_events,
        unresolved_link_claims=sorted(sim.engine.claims), unresolved_link_holds=len(sim.engine.holds),
    )
    pending = path.with_suffix(".partial")
    with gzip.open(pending, "wt", encoding="utf8", compresslevel=3) as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
    pending.replace(path)
    print(scenario, seed, data["kpi"]["total_tons"], data["kpi"]["returned"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", type=int)
    parser.add_argument("scenario", choices=CASES)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    simulate(args.seed, args.output, args.scenario)

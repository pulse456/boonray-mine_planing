"""Hard receiving-slot reservations for the two linked narrow-road approaches."""

import argparse
from collections import Counter
from dataclasses import replace
import gzip
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LINKED = HERE.parent / "research_linked_release_20261130"
sys.path.insert(0, str(LINKED))
from linked_release import (APPROACH, APPROACHES, ARM, CASES, EPS, FOCUS, HEADWAY, HOLD_LIMIT,
                            OPPOSITE_LIMIT, PLATOON_CAP, PREVIOUS, SAFETY, SCENARIOS, SETTINGS,
                            SOURCE, TARGET_LOADERS, WEIGHTS, FocusGate, LinkedGate, LinkedRelease,
                            hash_file, road_setup)

METHOD = "reserved_receiving_slots"


class SlotGate(LinkedGate):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.slot_actions = []
        self.receiving_pools = frozenset((road, "ba") for road in APPROACH.values())
        self.priority_yields = set()

    def free_slots(self, receiver):
        live_claims = sum(pool == receiver for pool, _ in self.claims.values())
        return self.roads[receiver[0]].capacity_per_direction - len(self.occupancy[receiver]) - live_claims

    def opposing(self, block, direction):
        if block.split(":", 1)[0] not in FOCUS:
            return super().opposing(block, direction)
        oldest = float("inf")
        for pending in self.pending:
            uid = pending["vid"]
            vehicle = self.vehicles[uid]
            route, i = vehicle["route"], vehicle["i"]
            if i == len(route):
                continue
            target = route[i]
            if target["direction"] == direction or self.blocks.get(target["road"]) != block:
                continue
            current = vehicle["current"]
            if current and self.blocks.get(current["road"]) == block:
                continue
            if not self.front_and_time(uid)[0]:
                continue
            request = self.link_from_core(vehicle)
            if request and self.free_slots(request[0]) <= 0:
                continue
            oldest = min(oldest, pending["ready"])
        return oldest

    def supply(self, uid, vehicle):
        return self.supply_urgency(self.trip_info(uid), vehicle["route"][vehicle["i"]:], self.now)

    def competing_priority(self, uid, receiver):
        """Detect a ready contender on a different lane without passing a queue head."""
        if self.supply(uid, self.vehicles[uid]):
            return False
        for pending in self.pending:
            other = pending["vid"]
            if other == uid or pending["ready"] > self.now:
                continue
            vehicle = self.vehicles[other]
            i = vehicle["i"]
            if i == len(vehicle["route"]):
                continue
            target = vehicle["route"][i]
            if self.pool(target) != receiver or other in self.claims:
                continue
            front, ready = self.front_and_time(other)
            if not front:
                continue
            cross = target.get("conflict_group")
            crossing = self.crossing_s.get(cross, 0.)
            ready = max(ready, self.last_entry[receiver] + HEADWAY - crossing,
                        self.cross_busy[cross] if cross else 0.)
            if ready <= self.now + EPS and self.supply(other, vehicle):
                self.priority_yields.add((uid, self.vehicles[uid]["i"]))
                return True
        return False

    def admit_extra(self, pending, vehicle, step):
        uid = pending["vid"]
        vehicle.pop("slot_grant", None)
        if not FocusGate.admit_extra(self, pending, vehicle, step):
            return False
        receiver = self.pool(step)
        if receiver in self.receiving_pools:
            claim = self.claims.get(uid)
            if claim:
                assert claim == (receiver, vehicle["i"])
            elif self.free_slots(receiver) <= 0 or self.competing_priority(uid, receiver):
                return False
            return True
        link = self.link_from_core(vehicle) if vehicle["next_zone"] else None
        if link is None:
            return True
        receiver, target = link
        key = uid, vehicle["i"]
        if self.free_slots(receiver) <= 0:
            if key not in self.holds:
                self.holds[key] = self.now
                self.counts["no_slot_holds"] += 1
            return False
        vehicle["slot_grant"] = receiver, target
        return True

    def log_slot(self, action, receiver, uid, record):
        self.slot_actions.append({
            "action": action, "vehicle": uid, "pool": list(receiver),
            "time_s": self.now, "order": record["order"],
            "physical_occupancy": len(self.occupancy[receiver]),
            "active_claims": sum(pool == receiver for pool, _ in self.claims.values()),
        })

    def after_admission(self, pending, vehicle, step, record):
        uid = pending["vid"]
        idx = vehicle["i"] - 1
        FocusGate.after_admission(self, pending, vehicle, step, record)
        receiver = self.pool(step)
        if receiver in self.receiving_pools:
            claim = self.claims.pop(uid, None)
            if claim:
                assert claim == (receiver, idx)
            self.log_slot("redeem" if claim else "local_entry", receiver, uid, record)
            return
        grant = vehicle.pop("slot_grant", None)
        if not grant:
            return
        receiver, target = grant
        assert self.free_slots(receiver) > 0 and uid not in self.claims
        self.claims[uid] = receiver, target
        self.log_slot("reserve", receiver, uid, record)
        self.counts["linked_admissions"] += 1
        if self.supply(uid, vehicle):
            self.counts["supply_priority_admissions"] += 1
        held = self.holds.pop((uid, idx), None)
        if held is not None:
            self.linked_events.append({
                "vehicle": uid, "origin_road": step["road"], "destination_road": receiver[0],
                "ready_s": pending["ready"], "hold_start_s": held, "admitted_s": self.now,
                "reason": "reserved_slot", "physical_occupancy": len(self.occupancy[receiver]),
            })


class ReservedSlots(LinkedRelease):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        old = self.engine
        self.engine = SlotGate(
            self.net.roads, old.crossing_s, old.blocks, old.refuges, old.platoon,
            noise=0, seed=self.seed, on_finish=self.arrive, on_road_exit=self.road_exit,
            on_external=self.external, execution_model=self.execution, motion=old.motion,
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
        arrivals = sorted(
            (max(now, other["public_intent"]["loader_eta_s"]), self.loading_minutes(other, loader))
            for other_id, other in self.v.items()
            if other_id != vid and other["status"] == "loader"
            and other.get("public_intent", {}).get("loader") == lid
        )
        deadline = self.T
        for arrival, duration in arrivals:
            if arrival > max(cursor, eta):
                deadline = arrival
                break
            cursor = max(cursor, arrival) + duration
        return eta <= cursor + loader["base_s"] and deadline > max(eta, cursor) + HEADWAY


def simulate(seed, path, scenario):
    if path.exists():
        raise FileExistsError(path)
    capacity, eta_error = SCENARIOS[scenario]
    net, blocks, refuges = road_setup("narrow")
    approaches = [road for road in net.roads if road.id in APPROACHES]
    assert len(approaches) == 2 and all(road.capacity_per_direction == 4 and not road.narrow for road in approaches)
    net.roads = [replace(road, capacity_per_direction=capacity) if road.id in APPROACHES else road
                 for road in net.roads]
    sim = ReservedSlots(net, blocks, refuges, ARM, seed=seed, trucks=100, payload_fraction=1,
                        case="mixed", shift_min=1260, eta_error=eta_error)
    data = sim.run()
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
        linked_release_counts={**sim.engine.counts, "requests_yielding_to_supply": len(sim.engine.priority_yields)},
        linked_release_events=sim.engine.linked_events,
        slot_actions=sim.engine.slot_actions,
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

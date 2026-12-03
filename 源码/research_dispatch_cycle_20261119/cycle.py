"""Staged dispatcher study on the frozen narrow-road research scenario."""
from bisect import bisect_right
from collections import defaultdict
from hashlib import sha256
import heapq
from pathlib import Path
import argparse
import gzip
import json
import sys

HERE = Path(__file__).resolve().parent
FLOW = HERE.parent / "research_narrow_flow_20261119"
sys.path.insert(0, str(FLOW))
from flow import FlowRun, configure, PLATOON_CAP, OPPOSITE_LIMIT, HOLD_LIMIT
from flow import PARAM, FLOOR, SAFETY
from return_guard import KWH_PER_POINT

ARM = "platoon"
STAGES = ("dispatch", "full")
SETTINGS = {
    "release_per_park": 5,
    "release_interval_s": 60,
    "loader_queue_reference_cycles": 2,
    "loader_queue_excess_weight": 0.5,
    "loader_queue_penalty_cap_s": 600,
    "dynamic_min_pad_s": 900,
    "known_inbound_swap_eta_guard_s": 120,
    "incoming_swap_soc_guard_points": 3,
}


def hash_file(path):
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stagger_vehicles(vehicles):
    groups = defaultdict(lambda: defaultdict(list))
    for vid, data in sorted(vehicles.items()):
        groups[data["home"]][data["material"]].append(vid)
    result = {}
    for materials in groups.values():
        sequence = sorted((i / len(ids), vid) for ids in materials.values() for i, vid in enumerate(ids))
        for i, (_, vid) in enumerate(sequence):
            result[vid] = i // SETTINGS["release_per_park"] * SETTINGS["release_interval_s"]
    return result


def station_calendar(now, bay, packs, jobs, duration):
    """Track the next free bay and charged pack together in FIFO order."""
    heap = list(packs)
    heapq.heapify(heap)
    points = [(bay, heap[0])]
    for eta, soc in jobs:
        start = max(eta, bay, heapq.heappop(heap))
        bay = start + duration
        depleted_soc = max(0, min(100, soc - PARAM["aux_kw"] * (start - max(now, eta)) / 3600 / KWH_PER_POINT))
        heapq.heappush(heap, bay + PARAM["charge_empty_to_full_min"] * 60 * (1 - depleted_soc / 100))
        points.append((bay, heap[0]))
    return points


class CycleRun(FlowRun):
    def __init__(self, *args, stage, **kwargs):
        super().__init__(*args, **kwargs)
        self.stage = stage
        self.launch = stagger_vehicles(self.v)
        for i, (time, seq, kind, key) in enumerate(self.engine.events):
            action, vid = self.callbacks[key]
            assert kind == "external" and action == "decide" and time == 0
            self.engine.events[i] = (self.launch[vid], seq, kind, key)
        heapq.heapify(self.engine.events)

    def offers(self, v, t):
        rows = []
        for lid, loader in self.loaders.items():
            if loader["material"] != v["material"] or lid == self.blocked_loader.get(v["id"]):
                continue
            a = self.net.fac[lid]["node_id"]
            _, empty_s, empty_e = self.planned(v["node"], a, 0, t)
            hold_e = self.slot_delay(v["node"], a, 0, t)
            load_s = self.loading_minutes(v, loader)
            eta_load = t + empty_s + hold_e
            wait_load = self.service_wait(loader, eta_load)
            depart = eta_load + wait_load + load_s
            excess = max(0., wait_load - SETTINGS["loader_queue_reference_cycles"] * load_s)
            penalty = min(SETTINGS["loader_queue_penalty_cap_s"], SETTINGS["loader_queue_excess_weight"] * excess)
            for did, dump in self.unloads.items():
                if dump["material"] != v["material"]:
                    continue
                b = self.net.fac[did]["node_id"]
                _, haul_s, haul_e = self.planned(a, b, v["q"], depart)
                hold_h = self.slot_delay(a, b, v["q"], depart)
                eta_dump = depart + haul_s + hold_h
                wait_dump = self.service_wait(dump, eta_dump)
                point_soc = v["soc"] - (.9 * (empty_e + haul_e)
                    + PARAM["aux_kw"] * (wait_load + load_s + wait_dump + dump["base_s"]) / 3600) / KWH_PER_POINT
                completion = eta_dump + wait_dump - t + .1 * load_s + 1.1 * dump["base_s"]
                rows.append((completion + penalty, lid, did, eta_load, eta_dump, point_soc,
                             completion, depart, hold_e + hold_h))
        return sorted(rows)

    def prepare_public_calendars(self):
        super().prepare_public_calendars()
        if self.stage != "full":
            return
        now = self.engine.now
        self.swap_calendars = {}
        incoming = defaultdict(list)
        for vid, v in self.v.items():
            it = v.get("public_intent", {})
            if v["status"] == "swap" and "station" in it:
                incoming[it["station"]].append((max(now, it["station_eta_s"]), vid, it["station_arrival_soc_pred"]))
        for fid, station in self.stations.items():
            arrived = [(now, self.v[vid]["soc"] - PARAM["aux_kw"] * (now - ready) / 3600 / KWH_PER_POINT)
                       for vid, ready in station["queue"]]
            committed = sorted(incoming[fid])
            for mode in ("point", "guard"):
                guarded = mode == "guard"
                duration = station["base_s"] * (1.1 if guarded else 1.)
                active = station["active"]
                bay = max(now, active["start_s"] + duration) if active else now
                packs = [now] * station["full"] + list(station["charging_public"])
                if active:
                    packs.append(bay + PARAM["charge_empty_to_full_min"] * 60 * (1 - active["returned_soc"] / 100))
                assert len(packs) == PARAM["packs_per_station"]
                jobs = arrived + [
                    (eta, soc - SETTINGS["incoming_swap_soc_guard_points"] if guarded else soc)
                    for eta, _, soc in committed
                ]
                times = [eta for eta, _ in jobs]
                self.swap_calendars[fid, mode] = (times, station_calendar(now, bay, packs, jobs, duration))

    def swap_slot(self, station, eta, guarded=False):
        times, points = self.swap_calendars[station["fid"], "guard" if guarded else "point"]
        window = SETTINGS["known_inbound_swap_eta_guard_s"] if guarded else 0
        bay, battery = points[bisect_right(times, eta + window)]
        return max(eta, bay, battery), bay, battery

    def service_wait(self, service, t):
        if self.stage == "full" and service["kind"] == "swapping":
            return self.swap_slot(service, t)[0] - t
        return super().service_wait(service, t)

    def wait_envelope(self, service, t, nominal_s):
        if self.stage == "full" and service["kind"] == "swapping":
            wait = self.swap_slot(service, t, guarded=True)[0] - t
            return wait * (1 + SAFETY["service_wait_fraction"]) + nominal_s * SAFETY["additional_service_slots"]
        return super().wait_envelope(service, t, nominal_s)

    def guarded_candidate(self, v, loader, dump, t, check_on_site=False):
        if self.stage != "full":
            return super().guarded_candidate(v, loader, dump, t, check_on_site)
        a = self.net.fac[loader["fid"]]["node_id"]
        b = self.net.fac[dump["fid"]]["node_id"]
        empty_e, empty_t, _ = self.road_envelope(v["node"], a, 0)
        haul_e, haul_t, _ = self.road_envelope(a, b, v["q"])
        load_s = self.loading_minutes(v, loader)
        wait_load = 0 if check_on_site else self.wait_envelope(loader, t + empty_t, load_s)
        eta_dump = t + empty_t + wait_load + 1.1 * load_s + haul_t
        wait_dump = self.wait_envelope(dump, eta_dump, dump["base_s"])
        services_s = wait_load + wait_dump + 1.1 * (load_s + dump["base_s"])
        low_soc = v["soc"] - (empty_e + haul_e + PARAM["aux_kw"] * services_s / 3600) / KWH_PER_POINT
        finished = t + empty_t + haul_t + services_s
        if low_soc < PARAM["transport_soc_floor"]:
            return None, low_soc
        cert = self.exit_options(b, low_soc, finished, v, SETTINGS["dynamic_min_pad_s"])
        if cert is None:
            return None, low_soc
        target = v["home"] if cert["kind"] == "home" else self.net.fac[cert["target"]]["node_id"]
        additional_delay = max(0., self.slot_delay(b, target, 0, finished))
        pad = min(PARAM["exit_margin_min"] * 60, SETTINGS["dynamic_min_pad_s"] + additional_delay)
        if finished + cert["seconds"] + pad > self.T:
            return None, low_soc
        return dict(cert, projected_unload_end_s=finished, dynamic_pad_s=pad), low_soc

    def start_service(self, service, t):
        if self.stage == "full" and service["kind"] == "loading" and not service["active"] and service["queue"]:
            self.subject = service["queue"][0][0]
            self.refresh_traffic()
        super().start_service(service, t)

    def choose_swap(self, v, t):
        if self.stage != "full":
            return super().choose_swap(v, t)
        if v["soc"] >= 80:
            return None
        candidates = []
        for fid, station in self.stations.items():
            node = self.net.fac[fid]["node_id"]
            energy, travel, _ = self.road_envelope(v["node"], node, 0)
            if v["soc"] - energy / KWH_PER_POINT < FLOOR:
                continue
            home_e, home_s, _ = self.road_envelope(node, v["home"], 0)
            if 100 - home_e / KWH_PER_POINT < FLOOR:
                continue
            due = t + travel
            ready = due + self.wait_envelope(station, due, station["base_s"]) + 1.1 * station["base_s"]
            if ready + home_s + SETTINGS["dynamic_min_pad_s"] > self.T:
                continue
            eta = t + self.planned(v["node"], node, 0, t)[1] + min(self.slot_delay(v["node"], node, 0, t), travel)
            start, _, battery = self.swap_slot(station, eta)
            point_ready = start + station["base_s"]
            view = dict(v, node=node, soc=100.)
            offers = self.offers(view, max(point_ready, ready))
            row, _, _, _ = self.best_eligible(view, max(point_ready, ready), offers)
            if row:
                first_unload = max(point_ready, ready) + row[6]
                candidates.append((first_unload, max(eta, battery), fid, ready, row[6], row[2]))
        if not candidates:
            return None
        first_unload, pack, fid, ready, cycle, outlet = min(candidates)
        self.guard_log.append({"time_s": t, "vehicle": v["id"], "action": "swap_comparison",
                               "station": fid, "predicted_pack_s": pack,
                               "station_options": len(candidates), "point_and_guard_unload_s": first_unload})
        return first_unload, fid, ready, cycle, outlet


def run(stage, seed, output, trucks, shift):
    net, blocks, refuges = configure(ARM)
    sim = CycleRun(net, blocks, refuges, ARM, stage=stage, seed=seed, trucks=trucks,
                   payload_fraction=1, case="mixed", shift_min=shift)
    data = sim.run()
    manifest = {"edges": list(net.edges.values()), "traffic_roads": [r.__dict__ for r in net.roads],
                "facilities": list(net.fac.values()), "blocks": blocks, "refuges": refuges,
                "arm": ARM, "platoon_cap": PLATOON_CAP, "opposite_wait_gate_s": OPPOSITE_LIMIT,
                "hold_max_s": HOLD_LIMIT, "junctions": sorted(net.junctions), "source": net.source_sha}
    data.update(arm=ARM, stage=stage, manifest=manifest, zone_entries=sim.engine.entries,
                launch_schedule_s=sim.launch, run_config={"narrow_m": 300},
                guard_log=sim.guard_log, guard_counts=dict(sim.guard_counts),
                canceled_loading=sim.canceled_loading, guard_assumptions=SAFETY,
                stage_settings=SETTINGS, study_sha256=hash_file(Path(__file__)))
    if output.exists():
        raise FileExistsError(output)
    part = output.with_suffix(".partial")
    with gzip.open(part, "wt", encoding="utf8", compresslevel=3) as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    part.replace(output)
    print(stage, seed, data["kpi"]["returned"], data["kpi"]["coal_tons"],
          data["kpi"]["spoil_tons"], data["audit"]["passed"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("seed", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trucks", type=int, default=100)
    parser.add_argument("--shift", type=int, default=1260)
    args = parser.parse_args()
    run(args.stage, args.seed, args.output, args.trucks, args.shift)

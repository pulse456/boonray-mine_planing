"""Same-time min-cost-flow assignment in the frozen dispatch-cycle environment."""
from collections import defaultdict, Counter
from dataclasses import dataclass
from pathlib import Path
import argparse
import gzip
import json
import sys

from ortools.graph.python import min_cost_flow

HERE = Path(__file__).resolve().parent
CYCLE = HERE.parent / "research_dispatch_cycle_20261119"
sys.path.insert(0, str(CYCLE))
from cycle import CycleRun, ARM, SETTINGS, PARAM, SAFETY, PLATOON_CAP, OPPOSITE_LIMIT
from cycle import HOLD_LIMIT, configure, hash_file

TICK_EPS = 1e-8
COST_SCALE = 1_000_000


@dataclass
class Choice:
    vid: str
    key: tuple
    cost: float
    resource: str
    start: float = 0.
    duration: float = 0.
    row: tuple = ()
    certificate: dict | None = None
    low_soc: float = 0.


def assign(groups, horizon):
    """Match requests to non-overlapping forecast primary service opportunities."""
    resources = defaultdict(list)
    for choices in groups.values():
        for choice in choices:
            resources[choice.resource].append(choice)

    solver = min_cost_flow.SimpleMinCostFlow()
    source, sink = 0, 1
    vehicle_nodes = {vid: i for i, vid in enumerate(groups, start=2)}
    next_node = 2 + len(groups)
    for node in vehicle_nodes.values():
        solver.add_arc_with_capacity_and_unit_cost(source, node, 1, 0)
        # A deferred request re-enters the next solve at this same timestamp.
        solver.add_arc_with_capacity_and_unit_cost(node, sink, 1, round(COST_SCALE * (len(groups) + 1) * horizon))
    choices_for_arc = {}
    for resource, choices in sorted(resources.items()):
        until, slot = -float("inf"), None
        for c in sorted(choices, key=lambda a: (a.start, a.vid, a.key)):
            if slot is None or c.start + TICK_EPS >= until:
                slot = next_node
                next_node += 1
                until = c.start + c.duration
                solver.add_arc_with_capacity_and_unit_cost(slot, sink, 1, 0)
            arc = solver.add_arc_with_capacity_and_unit_cost(vehicle_nodes[c.vid], slot, 1, round(COST_SCALE * c.cost))
            choices_for_arc[arc] = c
    solver.set_node_supply(source, len(groups))
    solver.set_node_supply(sink, -len(groups))
    if solver.solve() != solver.OPTIMAL:
        raise RuntimeError("No optimal assignment for the registered batch")
    selected = {c.vid: c for arc, c in choices_for_arc.items() if solver.flow(arc)}
    if not selected:
        raise RuntimeError("A nonempty batch must admit at least one action")
    return selected


class ImmediateRun(CycleRun):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, stage="full", **kwargs)
        self.dispatch_batch = []
        self.batch_log = []
        self.assignment_counts = Counter()

    def external(self, t, kind, key):
        task = self.callbacks[key]
        if task[0] == "decide":
            self.callbacks.pop(key)
            if not self.dispatch_batch:
                self.schedule(t, ("flush_immediately",))
            self.dispatch_batch.append(task[1])
        elif task[0] == "flush_immediately":
            self.callbacks.pop(key)
            if self.engine.events and self.engine.events[0][0] == t:
                self.schedule(t, ("flush_immediately",))
                return
            requests, self.dispatch_batch = self.dispatch_batch, []
            self.flush(requests, t)
        else:
            super().external(t, kind, key)

    def choices(self, vid, t):
        v = self.v[vid]
        self.subject = vid
        self.plan_cache = {}
        self.prepare_public_calendars()
        self.refresh_traffic()
        candidates = []
        rows = self.offers(v, t)
        rejected = 0
        before_first = True
        for row in rows:
            cost, lid, did, eta, *_ = row
            loader = self.loaders[lid]
            certificate, low = self.guarded_candidate(v, loader, self.unloads[did], t)
            if certificate is None:
                rejected += before_first
                continue
            before_first = False
            start = eta + self.service_wait(loader, eta)
            candidates.append(Choice(vid, ("transport", lid, did), cost, lid, start,
                                     self.loading_minutes(v, loader), row, certificate, low))
        if not candidates or (rejected and v["soc"] < 80):
            # The inherited swap probe only writes diagnostic rows. Keep
            # transaction planning free of effects on the actual event log.
            index = len(self.guard_log)
            exclusion = self.blocked_loader.pop(vid, None)
            try:
                swap = self.choose_swap(v, t)
            finally:
                del self.guard_log[index:]
                if exclusion is not None:
                    self.blocked_loader[vid] = exclusion
            if swap and (not candidates or swap[0] < t + candidates[0].cost):
                due, station, *_ = swap
                node = self.net.fac[station]["node_id"]
                travel = self.road_envelope(v["node"], node, 0)[1]
                eta = t + self.planned(v["node"], node, 0, t)[1] + min(self.slot_delay(v["node"], node, 0, t), travel)
                s = self.stations[station]
                start = self.swap_slot(s, eta)[0]
                return [Choice(vid, ("swap", station), due - t, station, start, s["base_s"])], rejected
        if not candidates:
            # Carry forward the previous deterministic exit rule.
            return [Choice(vid, ("exit",), 0., vid)], rejected
        return candidates, rejected

    def commit_transport(self, choice, t, rejected):
        vid = choice.vid
        v = self.v[vid]
        _, lid, did, eta_l, eta_d, point, _, departure, corridor = choice.row
        self.hold_exit[vid] = choice.certificate
        self.blocked_loader.pop(vid, None)
        self.guard_counts["higher_ranked_candidates_filtered"] += rejected
        self.guard_counts["production_rerouted"] += bool(rejected)
        v["intent"] = (lid, did)
        v["public_intent"] = {"loader":lid, "unload":did, "loader_eta_s":eta_l, "unload_eta_s":eta_d}
        self.publish_loaded(v, lid, did, departure)
        self.decisions.append({"time_s":t, "vehicle":vid, "action":"transport", "loader":lid, "unload":did,
                               "soc":v["soc"], "point_unload_soc":point, "lower_unload_soc":choice.low_soc,
                               "exit":choice.certificate, "higher_ranked_rejections":rejected,
                               "corridor_penalty_s":corridor})
        self.dispatch(vid, self.net.fac[lid]["node_id"], "loader", 0, t)

    def flush(self, requests, t):
        remaining = dict.fromkeys(requests)
        if len(remaining) != len(requests):
            raise RuntimeError("Duplicate pending dispatch request at an immediate release")
        self.assignment_counts["release_epochs"] += 1
        self.assignment_counts["requests"] += len(requests)
        if len(requests) == 1:
            self.assignment_counts["singleton_epochs"] += 1
            super().decide(requests[0], t)
            return
        self.assignment_counts["multi_epochs"] += 1
        self.assignment_counts["multi_requests"] += len(requests)
        self.assignment_counts["largest_batch"] = max(self.assignment_counts["largest_batch"], len(requests))
        events = []
        while remaining:
            groups = {vid:self.choices(vid, t)[0] for vid in remaining}
            assigned = assign(groups, self.T)
            self.assignment_counts["mcf_solves"] += 1
            self.assignment_counts["same_time_deferrals"] += len(groups) - len(assigned)
            round_log = []
            for vid, proposal in assigned.items():
                options, rejected = self.choices(vid, t)
                fresh = next((option for option in options if option.key == proposal.key), None)
                if not fresh:
                    self.assignment_counts["commit_recheck_rejections"] += 1
                    continue
                self.assignment_counts["different_from_local_first"] += fresh.key != options[0].key
                if fresh.key[0] == "transport":
                    self.commit_transport(fresh, t, rejected)
                else:
                    super().decide(vid, t)
                round_log.append({"vehicle":vid, "action":list(fresh.key), "cost_s":fresh.cost})
                del remaining[vid]
            if not round_log:
                raise RuntimeError("No same-time progress after the assignment safety recheck")
            events.append(round_log)
        self.batch_log.append({"time_s":t, "requests":requests, "rounds":events})


def run(seed, output, trucks, shift):
    net, blocks, refuges = configure(ARM)
    sim = ImmediateRun(net, blocks, refuges, ARM, seed=seed, trucks=trucks, payload_fraction=1,
                       case="mixed", shift_min=shift)
    data = sim.run()
    manifest = {"edges":list(net.edges.values()), "traffic_roads":[r.__dict__ for r in net.roads],
                "facilities":list(net.fac.values()), "blocks":blocks, "refuges":refuges, "arm":ARM,
                "platoon_cap":PLATOON_CAP, "opposite_wait_gate_s":OPPOSITE_LIMIT,
                "hold_max_s":HOLD_LIMIT, "junctions":sorted(net.junctions), "source":net.source_sha}
    data.update(arm=ARM, stage="full", manifest=manifest, zone_entries=sim.engine.entries,
                launch_schedule_s=sim.launch, run_config={"narrow_m":300}, stage_settings=SETTINGS,
                guard_log=sim.guard_log, guard_counts=dict(sim.guard_counts), canceled_loading=sim.canceled_loading,
                guard_assumptions=SAFETY, assignment=dict(sim.assignment_counts), batch_log=sim.batch_log,
                study_sha256=hash_file(Path(__file__)), reference_controller="zero-window min-cost-flow with inherited dispatch checks")
    if output.exists():
        raise FileExistsError(output)
    temporary = output.with_suffix(".partial")
    with gzip.open(temporary, "wt", encoding="utf8", compresslevel=3) as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
    temporary.replace(output)
    print(seed, data["kpi"]["returned"], data["kpi"]["coal_tons"], data["kpi"]["spoil_tons"],
          data["assignment"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trucks", type=int, default=100)
    parser.add_argument("--shift", type=int, default=1260)
    args = parser.parse_args()
    run(args.seed, args.output, args.trucks, args.shift)

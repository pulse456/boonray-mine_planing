"""Research-only allocation with a directional guard on spoil diversion."""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import replace
import gzip
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "research_coal_balance_20261130"
sys.path.insert(0, str(PRIOR))
from balance import (APPROACHES, ARM, HOLD_LIMIT, OPPOSITE_LIMIT, PLATOON_CAP, SAFETY,
                     SCENARIOS, SETTINGS, SOURCE, WEIGHTS, CoalBalance, DirectionalWait,
                     hash_file, road_setup)
from narrow_study import HEADWAY

METHOD = "coal_spoil_guard"
FOCUS = frozenset(("S00071@96", "S00110@99"))
WAIT_WEIGHT = WEIGHTS["own_wait_above_one_cycle"]
EPS = 1e-8


def project_slot(state, eta, direction, duration):
    previous, last, clear = state
    start = (max(eta, last + HEADWAY, clear + HEADWAY - duration)
             if previous == direction else max(eta, clear))
    return direction, start, max(clear, start + duration)


def project_insertion(calendar, eta, direction, duration):
    """Return own wait and induced delays to each known opposite request."""
    times, states, initial, requests = calendar
    index = bisect_right(times, eta)
    before = states[index - 1] if index else initial
    state = project_slot(before, eta, direction, duration)
    wait = state[1] - eta
    opposite = {}
    for i in range(index, len(requests)):
        state = project_slot(state, *requests[i])
        extra = state[1] - states[i][1]
        if requests[i][1] != direction and extra > EPS:
            opposite[i] = extra
        if state == states[i]:
            break
    return wait, opposite


def delay_increase(reference, candidate):
    return sum(max(0., value - reference.get(key, 0.)) for key, value in candidate.items())


class GuardedDiversion(CoalBalance):
    def __init__(self, *args, **kwargs):
        self.spoil_checks = Counter()
        super().__init__(*args, **kwargs)

    def leg_impact(self, a, b, payload, depart, timing_offset, own, opposite):
        _, starts, spans = self.route_blocks(a, b, payload)
        delay = 0.
        for block, direction, first, last in spans:
            forecast = self.directional_state.get(block)
            if forecast is None:
                continue
            eta = max(self.engine.now, depart + starts[first] * (1 + timing_offset) + delay)
            own_wait, shifted = project_insertion(forecast, eta, direction, starts[last + 1] - starts[first])
            delay += own_wait
            own[block] += own_wait
            for i, added in shifted.items():
                opposite[block, i] += added

    def row_impacts(self, v, row, t):
        _, lid, did, _, _, _, _, loaded_depart, _ = row
        a, b = (self.net.fac[fid]["node_id"] for fid in (lid, did))
        estimates = []
        for offset in (0., -self.eta_error, self.eta_error):
            own, opposing = defaultdict(float), defaultdict(float)
            self.leg_impact(v["node"], a, 0., t, offset, own, opposing)
            # The loaded-leg release time already includes predicted waiting and loading.
            # Apply the arrival variation to the travelling portion, not service or queue time.
            loaded_start = loaded_depart + self.route_blocks(v["node"], a, 0.)[1][-1] * offset
            self.leg_impact(a, b, v["q"], loaded_start, offset, own, opposing)
            estimates.append((own, opposing))
        return estimates

    def offers(self, v, t):
        if v["material"] == "coal":
            return super().offers(v, t)
        rows = DirectionalWait.offers(self, v, t)
        if not rows:
            return rows
        default, *_ = self.best_eligible(v, t, rows)
        if default is None:
            return rows
        base_cost, default_lid, _, eta, *_ = default
        default_wait = self.service_wait(self.loaders[default_lid], eta)
        # Rank relative to the first feasible direction-aware choice. Preserve
        # the existing batch assignment alternatives and the execution guard.
        default_impacts = None
        promoted = False
        ranked = []
        self.spoil_checks["eligible_evaluations"] += 1
        for row in rows:
            cost, lid, did, eta, *_ = row
            saved = default_wait - self.service_wait(self.loaders[lid], eta)
            if lid == default_lid or saved <= EPS or cost - base_cost >= WAIT_WEIGHT * saved:
                ranked.append(row)
                continue
            certificate, _ = self.guarded_candidate(v, self.loaders[lid], self.unloads[did], t)
            if certificate is None:
                ranked.append(row)
                continue
            self.spoil_checks["diversion_candidates"] += 1
            if default_impacts is None:
                default_impacts = self.row_impacts(v, default, t)
            candidate = self.row_impacts(v, row, t)
            worst_added_wait = max(delay_increase(old[0], new[0]) for old, new in zip(default_impacts, candidate))
            if saved <= worst_added_wait + EPS:
                self.spoil_checks["rejected_wait"] += 1
                ranked.append(row)
                continue
            adverse = set()
            for (_, old), (_, new) in zip(default_impacts, candidate):
                by_block = Counter()
                for key, added in new.items():
                    by_block[key[0]] += max(0., added - old.get(key, 0.))
                for block, tail in by_block.items():
                    name = block.split(":", 1)[0]
                    limit = 0. if name in FOCUS else HEADWAY
                    if tail > limit + EPS:
                        adverse.add(name)
            if adverse:
                self.spoil_checks["rejected_opposing"] += 1
                for name in adverse:
                    self.spoil_checks[f"rejected_opposing_{name}"] += 1
                ranked.append(row)
                continue
            revised = cost - WAIT_WEIGHT * (saved - worst_added_wait)
            if revised < base_cost - EPS:
                self.spoil_checks["promoted_candidates"] += 1
                promoted = True
                ranked.append((revised, *row[1:]))
            else:
                self.spoil_checks["rejected_net_ranking"] += 1
                ranked.append(row)
        if promoted:
            self.spoil_checks["evaluations_with_promotion"] += 1
            return sorted(ranked)
        return rows


def simulate(seed, path, trucks, shift, scenario):
    if path.exists():
        raise FileExistsError(path)
    capacity, eta_error = SCENARIOS[scenario]
    net, blocks, refuges = road_setup("narrow")
    approaches = [road for road in net.roads if road.id in APPROACHES]
    assert len(approaches) == 2 and all(road.capacity_per_direction == 4 and not road.narrow for road in approaches)
    net.roads = [replace(road, capacity_per_direction=capacity)
                 if capacity != 4 and road.id in APPROACHES else road for road in net.roads]
    sim = GuardedDiversion(net, blocks, refuges, ARM, seed=seed, trucks=trucks, payload_fraction=1,
                           case="mixed", shift_min=shift, eta_error=eta_error)
    data = sim.run()
    assert not sim.pending_dispatch
    manifest = {
        "edges": list(net.edges.values()), "traffic_roads": [road.__dict__ for road in net.roads],
        "facilities": list(net.fac.values()), "blocks": blocks, "refuges": refuges, "arm": ARM,
        "platoon_cap": PLATOON_CAP, "opposite_wait_gate_s": OPPOSITE_LIMIT, "hold_max_s": HOLD_LIMIT,
        "junctions": sorted(net.junctions), "source": net.source_sha,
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
    )
    pending = path.with_suffix(".partial")
    with gzip.open(pending, "wt", encoding="utf8", compresslevel=3) as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
    pending.replace(path)
    print(scenario, seed, data["kpi"]["total_tons"], data["kpi"]["returned"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scenario", choices=SCENARIOS, default="nominal")
    parser.add_argument("--trucks", type=int, default=100)
    parser.add_argument("--shift", type=int, default=1260)
    args = parser.parse_args()
    simulate(args.seed, args.output, args.trucks, args.shift, args.scenario)

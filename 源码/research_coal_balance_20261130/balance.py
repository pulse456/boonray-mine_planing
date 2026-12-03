"""Research-only shovel allocation on the direction-aware narrow-road controller."""

import argparse
from bisect import bisect_right
from collections import Counter
from dataclasses import replace
import gzip
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
NARROW = HERE.parent / "research_narrow_adaptive_20261130"
sys.path.insert(0, str(NARROW))
from narrow_study import (ARM, HOLD_LIMIT, OPPOSITE_LIMIT, PLATOON_CAP, SAFETY,
                          SETTINGS, SOURCE, DirectionalWait, hash_file, road_setup)

METHOD = "coal_balance"
APPROACHES = frozenset(("S00110@99:T0", "S00110@99:T4"))
SCENARIOS = {
    "nominal": (4, .05),
    "entry_capacity": (3, .05),
    "eta_error": (4, .10),
    "combined": (3, .10),
}
WEIGHTS = {
    "own_wait_above_one_cycle": .35,
    "committed_delay": .35,
    "coal_idle_recovery": .50,
    "look_ahead_load_cycles": 2,
}


def insertion_effect(calendar, eta, duration, shift_end):
    """Compute useful idle coverage and added wait to near-term committed loads."""
    etas, finishes = calendar["etas"], calendar["finishes"]
    index = bisect_right(etas, eta)
    prior = finishes[index - 1] if index else calendar["initial_cursor"]
    start = max(eta, prior)
    next_eta = etas[index] if index < len(etas) else shift_end
    idle_covered = min(duration, max(0., min(next_eta, shift_end) - start))
    added_wait = 0.
    cursor = start + duration
    horizon = start + WEIGHTS["look_ahead_load_cycles"] * duration
    for k in range(index, len(etas)):
        old_start = max(etas[k], prior)
        if old_start >= horizon or old_start >= cursor:
            break
        new_start = max(etas[k], cursor)
        added_wait += new_start - old_start
        prior = finishes[k]
        cursor = prior + new_start - old_start
    return start - eta, added_wait, idle_covered


class CoalBalance(DirectionalWait):
    def __init__(self, *args, eta_error, **kwargs):
        self.eta_error = eta_error
        self.balance_counts = Counter()
        super().__init__(*args, **kwargs)

    def field(self, field, key, t, amp):
        if field == "forecast_travel":
            amp = self.eta_error
        return super().field(field, key, t, amp)

    def offers(self, v, t):
        inherited = super().offers(v, t)
        effects = {}
        rows = []
        for row in inherited:
            score, lid, _, eta, *_ = row
            if lid not in effects:
                duration = self.loading_minutes(v, self.loaders[lid])
                own_wait, extra_wait, idle = insertion_effect(
                    self.calendar_cache[lid], eta, duration, self.T
                )
                adjustment = WEIGHTS["own_wait_above_one_cycle"] * max(0., own_wait - duration)
                adjustment += WEIGHTS["committed_delay"] * extra_wait
                if v["material"] == "coal":
                    adjustment -= WEIGHTS["coal_idle_recovery"] * idle
                effects[lid] = adjustment
            rows.append((score + effects[lid], *row[1:]))
        rows.sort()
        if rows:
            self.balance_counts[v["material"], "evaluations"] += 1
            if rows[0][1] != inherited[0][1]:
                self.balance_counts[v["material"], "preferred_shovel_changed"] += 1
        return rows


def simulate(seed, output, trucks, shift, scenario):
    if output.exists():
        raise FileExistsError(output)
    capacity, eta_error = SCENARIOS[scenario]
    net, blocks, refuges = road_setup("narrow")
    approaches = [road for road in net.roads if road.id in APPROACHES]
    assert len(approaches) == len(APPROACHES)
    assert all(road.capacity_per_direction == 4 and not road.narrow for road in approaches)
    if capacity != 4:
        net.roads = [replace(road, capacity_per_direction=capacity)
                     if road.id in APPROACHES else road for road in net.roads]
    sim = CoalBalance(net, blocks, refuges, ARM, seed=seed, trucks=trucks, payload_fraction=1,
                      case="mixed", shift_min=shift, eta_error=eta_error)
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
        allocation_diagnostics={f"{material}_{kind}": n
                                for (material, kind), n in sim.balance_counts.items()},
    )
    pending = output.with_suffix(".partial")
    with gzip.open(pending, "wt", encoding="utf8", compresslevel=3) as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
    pending.replace(output)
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

"""Change width rules while preserving the surveyed-map geometry and policies."""
import argparse
from dataclasses import replace
import gzip
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MCF = HERE.parent / "research_immediate_mcf_20261119"
sys.path.insert(0, str(MCF))
from immediate import ImmediateRun, CycleRun, CYCLE, configure, ARM, SETTINGS, SAFETY
from immediate import PLATOON_CAP, OPPOSITE_LIMIT, HOLD_LIMIT, hash_file

METHODS = ("single", "mcf")


def road_setup(mode):
    net, blocks, refuges = configure(ARM)
    if mode == "ordinary":
        net.roads = [replace(road, narrow=False) if road.narrow else road for road in net.roads]
        blocks, refuges = {}, {}
        net.mode = "ordinary_same_geometry"
    return net, blocks, refuges


def run(method, seed, output, trucks, shift, mode):
    if output.exists():
        raise FileExistsError(output)
    net, blocks, refuges = road_setup(mode)
    cls, options = (CycleRun, {"stage": "full"}) if method == "single" else (ImmediateRun, {})
    sim = cls(net, blocks, refuges, ARM, seed=seed, trucks=trucks, payload_fraction=1,
              case="mixed", shift_min=shift, **options)
    data = sim.run()
    manifest = {"edges": list(net.edges.values()), "traffic_roads": [r.__dict__ for r in net.roads],
                "facilities": list(net.fac.values()), "blocks": blocks, "refuges": refuges, "arm": ARM,
                "platoon_cap": PLATOON_CAP, "opposite_wait_gate_s": OPPOSITE_LIMIT,
                "hold_max_s": HOLD_LIMIT, "junctions": sorted(net.junctions), "source": net.source_sha}
    data.update(method=method, road_scenario=mode, arm=ARM, stage="full", manifest=manifest,
                zone_entries=sim.engine.entries, launch_schedule_s=sim.launch, run_config={"narrow_m":300},
                stage_settings=SETTINGS, guard_log=sim.guard_log, guard_counts=dict(sim.guard_counts),
                canceled_loading=sim.canceled_loading, guard_assumptions=SAFETY,
                study_sha256=hash_file(Path(__file__)))
    if method == "mcf":
        data.update(assignment=dict(sim.assignment_counts), batch_log=sim.batch_log,
                    reference_controller="zero-window min-cost-flow with inherited dispatch checks")
    part = output.with_suffix(".partial")
    with gzip.open(part, "wt", encoding="utf8", compresslevel=3) as file:
        json.dump(data, file, ensure_ascii=False, separators=(",",":"))
    part.replace(output)
    print(method, seed, data["kpi"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("method", choices=METHODS)
    parser.add_argument("seed", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trucks", type=int, default=100)
    parser.add_argument("--shift", type=int, default=1260)
    parser.add_argument("--road-mode", choices=("ordinary","narrow"), default="ordinary")
    a = parser.parse_args()
    run(a.method, a.seed, a.output, a.trucks, a.shift, a.road_mode)

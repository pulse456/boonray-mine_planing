"""Run only the phase-aware variant against the three compatible archives."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from hashlib import file_digest
from pathlib import Path
import argparse
import gzip
import importlib.util
import json
import subprocess
import sys

from phase_dispatch import (PhaseDispatch, CalendarDispatch, SUPPLY, PHASE_LOOKAHEAD,
                            FOCUS, Entry, schedule_entries, nearest_gap_credit, far_pressure)

HERE = Path(__file__).resolve().parent
METHOD = "phase_supply"
spec = importlib.util.spec_from_file_location("supply_archive_campaign", SUPPLY / "campaign.py")
supply = importlib.util.module_from_spec(spec)
spec.loader.exec_module(supply)
base = supply.base
read_json, write_json, read_archive = supply.read_json, supply.write_json, supply.read_archive
ARCHIVES = ("reference", "calendar_selective", "spillback_supply")


def digest(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def simulate(seed, path, trucks, shift):
    if path.exists():
        raise FileExistsError(path)
    capacity, eta_error = base.SCENARIOS[base.SCENARIO]
    net, blocks, refuges = base.road_setup("narrow")
    net.roads = [replace(road, capacity_per_direction=capacity) if road.id in base.APPROACHES else road
                 for road in net.roads]
    sim = PhaseDispatch(net, blocks, refuges, base.ARM, seed=seed, trucks=trucks, payload_fraction=1,
                        case="mixed", shift_min=shift, eta_error=eta_error)
    data = sim.run()
    manifest = {
        "edges": list(net.edges.values()), "traffic_roads": [road.__dict__ for road in net.roads],
        "facilities": list(net.fac.values()), "blocks": blocks, "refuges": refuges, "arm": base.ARM,
        "platoon_cap": base.PLATOON_CAP, "opposite_wait_gate_s": base.OPPOSITE_LIMIT, "hold_max_s": base.HOLD_LIMIT,
        "junctions": sorted(net.junctions), "source": net.source_sha,
    }
    data.update(
        method=METHOD, road_scenario="narrow", arm=base.ARM, stage="full", manifest=manifest,
        zone_entries=sim.engine.entries, launch_schedule_s=sim.launch, run_config={"narrow_m": 300},
        stage_settings=base.SETTINGS, guard_log=sim.guard_log, guard_counts=dict(sim.guard_counts),
        canceled_loading=sim.canceled_loading, guard_assumptions=base.SAFETY,
        study_sha256=digest(HERE / "phase_dispatch.py"), entrypoint_sha256=digest(__file__),
        config_sha256=digest(base.SOURCE), assignment=dict(sim.assignment_counts),
        batch_log=sim.batch_log, gating=dict(sim.gate_counts), wait_estimates=sim.wait_estimates,
        release_log=sim.releases, microbatch_hold=sim.hold_events,
        challenge={"name": base.SCENARIO, "entry_capacity_per_direction": capacity,
                   "forecast_travel_fraction": eta_error}, allocation_weights=base.WEIGHTS,
        forecast_counts=dict(sim.road_counts), pressure_samples=sim.pressure_rows,
        phase_samples=sim.phase_samples, remaining_requests=len(sim.pending_dispatch),
    )
    temporary = path.with_suffix(".partial")
    with gzip.open(temporary, "wt", encoding="utf8", compresslevel=3) as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
    temporary.replace(path)
    print(seed, data["kpi"]["total_tons"], data["kpi"]["returned"], flush=True)


def references():
    previous_path = SUPPLY / "design.json"
    previous = read_json(previous_path)
    results = read_json(SUPPLY / "results.json")
    protocol = read_json(HERE.parent / "experiment_protocol_20261023" / "protocol.json")
    assert previous["seeds"] == protocol["validation_seeds"][1:]
    assert previous["resources"] == protocol["resources"]
    assert previous["noise"] == protocol["joint_noise_spec"]
    assert base.FLOOR == base.PARAM["home_soc_floor"] == base.PARAM["swap_arrival_soc_floor"] == 19.
    assert PhaseDispatch.flush is CalendarDispatch.flush and PhaseDispatch.review is CalendarDispatch.review
    assert all(digest(path) == sha for path, sha in previous["sources"].items())
    contexts, pointers = {}, {}
    for seed in previous["seeds"]:
        for method in ARCHIVES:
            row, = (r for r in results[method]["rows"] if r["seed"] == seed)
            if method == "spillback_supply":
                ref = dict(run=row["path"], audit=str(SUPPLY / "replay" / f"{method}_{seed}_audit.json"),
                           sha256=row["run_sha256"], audit_sha256=row["audit_sha256"])
            else:
                ref = previous["archives"][f"{method}/{seed}"]
            assert digest(ref["run"]) == ref["sha256"] and digest(ref["audit"]) == ref["audit_sha256"]
            archived, audit = read_archive(Path(ref["run"])), read_json(Path(ref["audit"]))
            assert archived["seed"] == seed and audit["passed"] and archived["kpi"]["returned"] == 100
            assert archived["challenge"] == {"name": base.SCENARIO, "entry_capacity_per_direction": 3,
                                              "forecast_travel_fraction": .05}
            setup = {key: archived[key] for key in base.MATCH_FIELDS}
            if method == "reference":
                contexts[seed] = setup
            else:
                assert setup == contexts[seed]
            pointers[f"{method}/{seed}"] = ref
    design = dict(
        seeds=previous["seeds"], scenario=previous["scenario"], resources=previous["resources"],
        noise=previous["noise"], archives=pointers, previous_design_sha256=digest(previous_path),
        prior_results_sha256=digest(SUPPLY / "results.json"),
        sources={str(p): digest(p) for p in (HERE / "phase_dispatch.py", Path(__file__))},
        block=FOCUS, phase_lookahead_s=PHASE_LOOKAHEAD,
        fixed_batch_policy="CalendarDispatch.flush", fixed_gate="selective",
    )
    return contexts, results, design


def run(seed, setup, design, probe=False):
    folder = HERE / ("engineering" if probe else "runs")
    path = folder / f"{METHOD}_{seed}.json.gz"
    if not path.is_file():
        opts = ["--trucks", "45", "--shift", "180"] if probe else []
        with (HERE / "logs" / f"{METHOD}_{seed}.log").open("a", encoding="utf8") as log:
            subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__)), "simulate",
                            str(seed), str(path), *opts], check=True, stderr=subprocess.STDOUT, stdout=log)
    data = read_archive(path)
    assert data["method"] == METHOD and data["seed"] == seed
    assert data["study_sha256"] == design["sources"][str(HERE / "phase_dispatch.py")]
    assert data["entrypoint_sha256"] == design["sources"][str(Path(__file__))]
    if not probe:
        assert all(data[key] == value for key, value in setup.items()), seed
    audit = base.review(path, data)
    if data["remaining_requests"]:
        audit["guard_checks"]["unfinished_dispatch_requests"] = data["remaining_requests"]
        audit["passed"] = False
    audit_path = HERE / "replay" / f"{METHOD}_{seed}_audit.json"
    write_json(audit_path, audit)
    row = base.diagnostics(data, audit)
    row.update(path=str(path), run_sha256=digest(path), audit_sha256=digest(audit_path),
               forecast_counts=data["forecast_counts"], gate_counts=data["gating"], audit=audit)
    return row


def check_policy():
    demand = (Entry(1., "ab", "", "ab", 120.), Entry(1., "ba", "", "ba", 120.))
    assert schedule_entries(0., ("ab", 0., 120., 3), demand) == {"ab": 120., "ba": 240.}
    demand = (Entry(30., "ab", "", "ab", 120.), Entry(10., "ba", "", "ba", 120.))
    assert schedule_entries(0., ("ab", 0., 120., 3), demand) == {"ba": 120., "ab": 240.}
    demand = (Entry(20., "ab", "", "ab", 120.), Entry(30., "ba", "", "ba", 120.))
    assert schedule_entries(0., ("ab", 0., 120., 0), demand) == {"ab": 20., "ba": 140.}
    gap = {"initial_cursor": 100., "etas": [130.], "finishes": [160.]}
    assert nearest_gap_credit(gap, 115., 132., 25., 200.) == 0.
    assert nearest_gap_credit(gap, 115., 120., 25., 200.) == 10.
    assert far_pressure(400., 600., 120.) == 60. and far_pressure(400., 900., 120.) == 0.


def main(workers, probe):
    check_policy()
    contexts, old_results, design = references()
    for directory in ("engineering", "runs", "logs", "replay"):
        (HERE / directory).mkdir(exist_ok=True)
    path = HERE / "design.json"
    if path.is_file():
        assert read_json(path) == design
    else:
        write_json(path, design)
    base.install_hold_replay()
    print("Verified 12 paired archives and unchanged release/MCF recomputation.", flush=True)
    seeds = [20884001] if probe else design["seeds"]
    output = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(run, seed, contexts.get(seed), design, probe): seed for seed in seeds}
        for future in as_completed(jobs):
            row = future.result()
            output.append(row)
            write_json(HERE / ("engineering/progress.json" if probe else "progress.json"), output)
            print(jobs[future], *(round(row[k], 3) for k in ("coal_tons", "spoil_tons", "traffic_wait_truck_min",
                        "total_wait_truck_min", "returned")), row["audit_passed"], flush=True)
    if probe:
        assert output[0]["returned"] == 45 and output[0]["audit_passed"], output[0]["check_flags"]
        return
    output.sort(key=lambda r: r["seed"])
    old_results[METHOD] = base.summarize_case(output, old_results["reference"]["rows"])
    write_json(HERE / "results.json", old_results)


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    commands = args.add_subparsers(dest="command", required=True)
    study = commands.add_parser("run")
    study.add_argument("--workers", type=int, default=4)
    study.add_argument("--probe", action="store_true")
    case = commands.add_parser("simulate")
    case.add_argument("seed", type=int)
    case.add_argument("path", type=Path)
    case.add_argument("--trucks", type=int, default=100)
    case.add_argument("--shift", type=int, default=1260)
    selected = args.parse_args()
    if selected.command == "run":
        main(selected.workers, selected.probe)
    else:
        simulate(selected.seed, selected.path, selected.trucks, selected.shift)

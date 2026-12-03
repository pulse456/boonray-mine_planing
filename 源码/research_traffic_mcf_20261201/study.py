"""Run two new narrow-road policies and verify the matching archived controls."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path
import argparse
import gzip
import json
import subprocess
import sys

from traffic_policy import CalendarDispatch, HORIZON_S, EXTERNAL_WEIGHT, CONTEXT_BONUS, capacity_insertion, Request
from slots import (APPROACHES, ARM, HOLD_LIMIT, OPPOSITE_LIMIT, PLATOON_CAP, PREVIOUS, SAFETY,
                   SCENARIOS, SETTINGS, SOURCE, WEIGHTS, hash_file, road_setup)
from run_slots import read_archive, read_json, write_json
from run_linked import FIELDS, FLOOR, PARAM, diagnostics, install_hold_replay, review, summarize_case

HERE = Path(__file__).resolve().parent
RESERVED = HERE.parent / "research_reserved_slots_20261130"
LINKED = HERE.parent / "research_linked_release_20261130"
SCENARIO = "entry_capacity"
METHODS = ("calendar_selective", "calendar_d3qn")
MATCH_FIELDS = (*FIELDS, "challenge", "allocation_weights", "config_sha256", "road_scenario", "stage",
                "payload_fraction")


def simulate(method, seed, path, trucks, shift):
    capacity, eta_error = SCENARIOS[SCENARIO]
    net, blocks, refuges = road_setup("narrow")
    net.roads = [replace(road, capacity_per_direction=capacity) if road.id in APPROACHES else road
                 for road in net.roads]
    simulator = CalendarDispatch(net, blocks, refuges, ARM, seed=seed, trucks=trucks, payload_fraction=1,
                                 case="mixed", shift_min=shift, eta_error=eta_error,
                                 release="d3qn" if method == METHODS[1] else "selective")
    data = simulator.run()
    manifest = {
        "edges": list(net.edges.values()), "traffic_roads": [r.__dict__ for r in net.roads],
        "facilities": list(net.fac.values()), "blocks": blocks, "refuges": refuges, "arm": ARM,
        "platoon_cap": PLATOON_CAP, "opposite_wait_gate_s": OPPOSITE_LIMIT, "hold_max_s": HOLD_LIMIT,
        "junctions": sorted(net.junctions), "source": net.source_sha,
    }
    data.update(
        method=method, road_scenario="narrow", arm=ARM, stage="full", manifest=manifest,
        zone_entries=simulator.engine.entries, launch_schedule_s=simulator.launch, run_config={"narrow_m": 300},
        stage_settings=SETTINGS, guard_log=simulator.guard_log, guard_counts=dict(simulator.guard_counts),
        canceled_loading=simulator.canceled_loading, guard_assumptions=SAFETY,
        study_sha256=hash_file(HERE / "traffic_policy.py"), entrypoint_sha256=hash_file(Path(__file__)),
        config_sha256=hash_file(SOURCE), assignment=dict(simulator.assignment_counts),
        batch_log=simulator.batch_log, gating=dict(simulator.gate_counts), gate_samples=simulator.gate_samples,
        wait_estimates=simulator.wait_estimates, release_log=simulator.releases, microbatch_hold=simulator.hold_events,
        challenge={"name": SCENARIO, "entry_capacity_per_direction": capacity,
                   "forecast_travel_fraction": eta_error}, allocation_weights=WEIGHTS,
        forecast_counts=dict(simulator.road_counts), remaining_requests=len(simulator.pending_dispatch),
    )
    temporary = path.with_suffix(".partial")
    with gzip.open(temporary, "wt", encoding="utf8", compresslevel=3) as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
    temporary.replace(path)
    print(method, seed, data["kpi"]["total_tons"], data["kpi"]["returned"], flush=True)


def references():
    archive_plan = read_json(RESERVED / "plan.json")
    original = read_json(PREVIOUS / "plan.json")
    protocol = read_json(HERE.parent / "experiment_protocol_20261023" / "protocol.json")
    seeds = archive_plan["seeds"]
    assert seeds == original["independent_seeds"] == protocol["validation_seeds"][1:]
    assert archive_plan["noise"] == original["noise"] == protocol["joint_noise_spec"]
    assert archive_plan["resources"] == original["resources"] == protocol["resources"]
    assert hash_file(PREVIOUS / "results.json") == archive_plan["archive_summary_sha256"]
    assert hash_file(LINKED / "results.json") == archive_plan["previous_linked_results_sha256"]
    assert hash_file(PREVIOUS / "refinement.py") == original["implementation"]
    assert FLOOR == PARAM["home_soc_floor"] == PARAM["swap_arrival_soc_floor"] == 19.
    source = read_json(RESERVED / "results.json")[SCENARIO]
    refs, rows, provenance = {}, {"reference": [], "linked": [], "reserved": []}, {}
    for i, seed in enumerate(seeds):
        stem = f"{SCENARIO}_{seed}"
        expected = archive_plan["archive_sources"][stem]
        for key, method, root in (("reference", "reference", PREVIOUS), ("linked", "previous_linked", LINKED),
                                  ("reserved", "reserved", RESERVED)):
            label = source[method]["rows"][i]
            assert label["seed"] == seed
            if key == "reference":
                path = root / "independent" / f"{stem}.json.gz"
                audit_path = root / "independent" / f"{stem}_audit.json"
                label = dict(label, **expected)
            else:
                path = root / "runs" / f"{stem}.json.gz"
                audit_path = root / "replay" / f"{stem}_audit.json"
            assert hash_file(path) == label["run_sha256"] and hash_file(audit_path) == label["audit_sha256"]
            data, check = read_archive(path), read_json(audit_path)
            assert data["seed"] == seed and check["passed"] and data["kpi"]["returned"] == 100
            assert data["challenge"] == {"name": SCENARIO, "entry_capacity_per_direction": 3,
                                          "forecast_travel_fraction": .05}
            env = {k: data[k] for k in MATCH_FIELDS}
            if key == "reference":
                refs[seed] = env
            else:
                assert env == refs[seed], (key, seed, "incompatible archive")
            rows[key].append(diagnostics(data, check))
            provenance[f"{key}/{seed}"] = {"run": str(path), "audit": str(audit_path),
                                            "sha256": label["run_sha256"], "audit_sha256": label["audit_sha256"]}
    design = {
        "seeds": seeds, "scenario": SCENARIO, "resources": archive_plan["resources"], "noise": archive_plan["noise"],
        "methods": list(METHODS), "policy_sha256": hash_file(HERE / "traffic_policy.py"),
        "entrypoint_sha256": hash_file(Path(__file__)), "archives": provenance,
        "horizon_s": HORIZON_S, "external_weight": EXTERNAL_WEIGHT, "d3qn_positive_gain_bonus_cap": CONTEXT_BONUS,
    }
    return refs, rows, design


def verify_run(method, seed, reference, plan, probe=False):
    folder = HERE / ("engineering" if probe else "runs")
    stem = f"{method}_{seed}"
    path = folder / f"{stem}.json.gz"
    if not path.is_file():
        opts = ["--trucks", "45", "--shift", "180"] if probe else []
        log_path = HERE / "logs" / f"{stem}.log"
        with log_path.open("a", encoding="utf8") as log:
            subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__)), "simulate",
                            method, str(seed), str(path), *opts], check=True, stdout=log, stderr=subprocess.STDOUT)
    result = read_archive(path)
    assert result["study_sha256"] == plan["policy_sha256"] and result["entrypoint_sha256"] == plan["entrypoint_sha256"]
    assert result["method"] == method and result["seed"] == seed
    if not probe:
        assert all(result[k] == v for k, v in reference.items())
    verdict = review(path, result)
    if result["remaining_requests"]:
        verdict["guard_checks"]["unfinished_dispatch_requests"] = result["remaining_requests"]
        verdict["passed"] = False
    replay = HERE / "replay" / f"{stem}_audit.json"
    write_json(replay, verdict)
    row = diagnostics(result, verdict)
    row.update(run_sha256=hash_file(path), audit_sha256=hash_file(replay),
               forecast_counts=result["forecast_counts"], gate_counts=result["gating"],
               assignment_counts=result["assignment"], path=str(path))
    return row


def main(workers, probe=False):
    assert capacity_insertion([120., 130.], (), 114., 40., 200.) == (6., 0.)
    assert capacity_insertion([100.], (Request(120., "queued", 10.),), 110., 20., 200.) == (0., 10.)
    refs, rows, plan = references()
    print("Verified 12 matching archived runs with original replays.", flush=True)
    for name in ("engineering", "runs", "logs", "replay"):
        (HERE / name).mkdir(exist_ok=True)
    path = HERE / "design.json"
    if path.is_file():
        assert read_json(path) == plan
    else:
        write_json(path, plan)
    install_hold_replay()
    seeds = [20884001] if probe else plan["seeds"]
    jobs = [(method, seed) for method in METHODS for seed in seeds]
    collected = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(verify_run, method, seed, refs.get(seed), plan, probe): (method, seed)
                   for method, seed in jobs}
        for task in as_completed(pending):
            result = task.result()
            method, seed = pending[task]
            collected.append(dict(result, method=method))
            write_json(HERE / ("engineering/progress.json" if probe else "progress.json"), collected)
            print(method, seed, result["returned"], result["audit_passed"], result["total_tons"],
                  result["traffic_wait_truck_min"], result["total_wait_truck_min"], flush=True)
    if probe:
        assert all(r["audit_passed"] and r["returned"] == 45 for r in collected), collected
        return
    out = {key: summarize_case(value, rows["reference"]) for key, value in rows.items()}
    for method in METHODS:
        selected = sorted((r for r in collected if r["method"] == method), key=lambda r: r["seed"])
        assert [r["seed"] for r in selected] == seeds
        out[method] = summarize_case(selected, rows["reference"])
    write_json(HERE / "results.json", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="command", required=True)
    run = subs.add_parser("run")
    run.add_argument("--workers", type=int, default=4)
    run.add_argument("--probe", action="store_true")
    case = subs.add_parser("simulate")
    case.add_argument("method", choices=METHODS)
    case.add_argument("seed", type=int)
    case.add_argument("path", type=Path)
    case.add_argument("--trucks", type=int, default=100)
    case.add_argument("--shift", type=int, default=1260)
    args = parser.parse_args()
    if args.command == "run":
        main(args.workers, args.probe)
    else:
        simulate(args.method, args.seed, args.path, args.trucks, args.shift)

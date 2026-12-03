"""Execute only the new dispatch controller and reuse audited paired runs."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import argparse
import gzip
import importlib.util
import json
import subprocess
import sys

from spillback_dispatch import (
    SpillbackDispatch, CalendarDispatch, HISTORY_S, OBSERVATIONS, RECEIVERS,
    COAL_IDLE_WEIGHT, SPOIL_IDLE_WEIGHT, PARENT, episode_wait,
)

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("prior_traffic_campaign", PARENT / "study.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
read_json, write_json, read_archive = base.read_json, base.write_json, base.read_archive
METHOD = "spillback_supply"


def digest(path):
    with Path(path).open("rb") as stream:
        from hashlib import file_digest
        return file_digest(stream, sha256).hexdigest()


def simulate(seed, path, trucks, shift):
    if path.exists():
        raise FileExistsError(path)
    capacity, eta_error = base.SCENARIOS[base.SCENARIO]
    net, blocks, refuges = base.road_setup("narrow")
    net.roads = [
        replace(road, capacity_per_direction=capacity) if road.id in base.APPROACHES else road
        for road in net.roads
    ]
    sim = SpillbackDispatch(net, blocks, refuges, base.ARM, seed=seed, trucks=trucks, payload_fraction=1,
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
        study_sha256=digest(HERE / "spillback_dispatch.py"), entrypoint_sha256=digest(__file__),
        config_sha256=digest(base.SOURCE), assignment=dict(sim.assignment_counts),
        batch_log=sim.batch_log, gating=dict(sim.gate_counts), wait_estimates=sim.wait_estimates,
        release_log=sim.releases, microbatch_hold=sim.hold_events,
        challenge={"name": base.SCENARIO, "entry_capacity_per_direction": capacity,
                   "forecast_travel_fraction": eta_error}, allocation_weights=base.WEIGHTS,
        forecast_counts=dict(sim.road_counts), pressure_samples=sim.pressure_rows,
        remaining_requests=len(sim.pending_dispatch),
    )
    pending = path.with_suffix(".partial")
    with gzip.open(pending, "wt", encoding="utf8", compresslevel=3) as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
    pending.replace(path)
    print(seed, data["kpi"]["total_tons"], data["kpi"]["returned"], flush=True)


def references():
    old = read_json(PARENT / "design.json")
    summary = read_json(PARENT / "results.json")
    protocol = read_json(HERE.parent / "experiment_protocol_20261023" / "protocol.json")
    assert old["seeds"] == protocol["validation_seeds"][1:]
    assert old["scenario"] == base.SCENARIO and old["resources"] == protocol["resources"]
    assert old["noise"] == protocol["joint_noise_spec"]
    assert old["policy_sha256"] == digest(PARENT / "traffic_policy.py")
    assert old["entrypoint_sha256"] == digest(PARENT / "study.py")
    assert base.FLOOR == base.PARAM["home_soc_floor"] == base.PARAM["swap_arrival_soc_floor"] == 19.
    assert SpillbackDispatch.flush is CalendarDispatch.flush
    assert SpillbackDispatch.review is CalendarDispatch.review
    compatibility = {}
    recorded = {}
    for seed in old["seeds"]:
        ref = old["archives"][f"reference/{seed}"]
        current, = (r for r in summary["calendar_selective"]["rows"] if r["seed"] == seed)
        match = (("reference", Path(ref["run"]), Path(ref["audit"]), ref["sha256"], ref["audit_sha256"]),
                 ("calendar_selective", PARENT / "runs" / f"calendar_selective_{seed}.json.gz",
                  PARENT / "replay" / f"calendar_selective_{seed}_audit.json",
                  current["run_sha256"], current["audit_sha256"]))
        for method, path, audit, run_hash, audit_hash in match:
            assert digest(path) == run_hash and digest(audit) == audit_hash
            log, check = read_archive(path), read_json(audit)
            assert log["seed"] == seed and check["passed"] and log["kpi"]["returned"] == 100
            assert log["challenge"] == {"name": base.SCENARIO, "entry_capacity_per_direction": 3,
                                        "forecast_travel_fraction": .05}
            env = {key: log[key] for key in base.MATCH_FIELDS}
            if method == "reference":
                compatibility[seed] = env
            else:
                assert env == compatibility[seed]
                assert log["study_sha256"] == old["policy_sha256"]
            recorded[f"{method}/{seed}"] = dict(run=str(path), audit=str(audit), sha256=run_hash,
                                                audit_sha256=audit_hash)
    plan = dict(
        seeds=old["seeds"], scenario=old["scenario"], resources=old["resources"], noise=old["noise"],
        archives=recorded, previous_design_sha256=digest(PARENT / "design.json"),
        previous_results_sha256=digest(PARENT / "results.json"),
        sources={str(p): digest(p) for p in (HERE / "spillback_dispatch.py", Path(__file__))},
        history_s=HISTORY_S, observations=OBSERVATIONS, receivers=sorted(map(list, RECEIVERS)),
        idle_weights={"coal": COAL_IDLE_WEIGHT, "spoil": SPOIL_IDLE_WEIGHT},
        fixed_gate="selective", fixed_batch_policy="CalendarDispatch.flush",
    )
    return compatibility, plan


def run(seed, context, plan, probe=False):
    folder = HERE / ("engineering" if probe else "runs")
    path = folder / f"{METHOD}_{seed}.json.gz"
    if not path.is_file():
        options = ["--trucks", "45", "--shift", "180"] if probe else []
        with (HERE / "logs" / f"{METHOD}_{seed}.log").open("a", encoding="utf8") as out:
            subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__)), "simulate", str(seed), str(path),
                            *options], stderr=subprocess.STDOUT, stdout=out, check=True)
    data = read_archive(path)
    assert data["method"] == METHOD and data["seed"] == seed
    assert data["study_sha256"] == plan["sources"][str(HERE / "spillback_dispatch.py")]
    assert data["entrypoint_sha256"] == plan["sources"][str(Path(__file__))]
    if not probe:
        assert all(data[key] == value for key, value in context.items()), seed
    check = base.review(path, data)
    if data["remaining_requests"]:
        check["guard_checks"]["unfinished_dispatch_requests"] = data["remaining_requests"]
        check["passed"] = False
    audit_path = HERE / "replay" / f"{METHOD}_{seed}_audit.json"
    write_json(audit_path, check)
    record = base.diagnostics(data, check)
    record.update(path=str(path), run_sha256=digest(path), audit_sha256=digest(audit_path),
                  forecast_counts=data["forecast_counts"], gate_counts=data["gating"], audit=check)
    return record


def main(workers, probe):
    assert episode_wait(110., 30., 2, [150., 185.], 190.) == 40.
    assert episode_wait(110., 30., 1, [160.], 190.) == 0.
    assert episode_wait(110., 120., 3, [], 390.) == 80.
    contexts, plan = references()
    for name in ("engineering", "runs", "logs", "replay"):
        (HERE / name).mkdir(exist_ok=True)
    path = HERE / "design.json"
    if path.is_file():
        assert read_json(path) == plan
    else:
        write_json(path, plan)
    base.install_hold_replay()
    print("Verified eight comparable archives, fixed gate and fixed batch recomputation.", flush=True)
    seeds = [20884001] if probe else plan["seeds"]
    results = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(run, seed, contexts.get(seed), plan, probe): seed for seed in seeds}
        for future in as_completed(jobs):
            row = future.result()
            results.append(row)
            write_json(HERE / ("engineering/progress.json" if probe else "progress.json"), results)
            print(jobs[future], row["coal_tons"], row["spoil_tons"], row["traffic_wait_truck_min"],
                  row["total_wait_truck_min"], row["returned"], row["audit_passed"], flush=True)
    if probe:
        assert results[0]["audit_passed"] and results[0]["returned"] == 45, results[0]["check_flags"]
        return
    results.sort(key=lambda r: r["seed"])
    assert [row["seed"] for row in results] == plan["seeds"]
    existing = read_json(PARENT / "results.json")
    report = {m: existing[m] for m in ("reference", "calendar_selective")}
    report[METHOD] = base.summarize_case(results, report["reference"]["rows"])
    write_json(HERE / "results.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="command", required=True)
    study = subs.add_parser("run")
    study.add_argument("--workers", type=int, default=4)
    study.add_argument("--probe", action="store_true")
    case = subs.add_parser("simulate")
    case.add_argument("seed", type=int)
    case.add_argument("path", type=Path)
    case.add_argument("--trucks", type=int, default=100)
    case.add_argument("--shift", type=int, default=1260)
    args = parser.parse_args()
    if args.command == "run":
        main(args.workers, args.probe)
    else:
        simulate(args.seed, args.path, args.trucks, args.shift)

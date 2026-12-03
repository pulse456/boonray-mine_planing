"""Collect independent public-state forks and evaluate only the learned release gate."""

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

from gate import BranchGate, PhaseDispatch, FEATURES, LOAD_REWARD, PARENT, ROLLOUT_MIN
from inference import FrozenGate

HERE = Path(__file__).resolve().parent
TRAIN = (20883001, 20883002, 20883003)
VALIDATION = (20884001,)
METHOD = "branch_d3qn"
spec = importlib.util.spec_from_file_location("phase_archive_driver", PARENT / "run_phase.py")
parent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parent)
base = parent.base
read_json, write_json, read_archive = parent.read_json, parent.write_json, parent.read_archive


def digest(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def construct(seed, *, collection=False, model=None):
    net, blocks, refuges = base.road_setup("narrow")
    capacity, error = base.SCENARIOS[base.SCENARIO]
    net.roads = [replace(road, capacity_per_direction=capacity) if road.id in base.APPROACHES else road
                 for road in net.roads]
    controller = BranchGate if collection else FrozenGate
    return controller(net, blocks, refuges, base.ARM, seed=seed, trucks=100, payload_fraction=1, case="mixed",
                      shift_min=1260, eta_error=error, collection=collection, model=model)


def rule_sample(seed, destination):
    sim = construct(seed, collection=True)
    # Rollouts require complete physical continuations but the independent
    # acceptance audit is reserved for actual full evaluated shifts.
    sim.engine.run(max_time_s=sim.T)
    record = dict(seed=seed, features=list(FEATURES), rollout_min=ROLLOUT_MIN, rows=sim.logged_branches,
                  returned=sum(v["returned"] for v in sim.v.values()),
                  candidate_hash=digest(HERE / "gate.py"), split="train" if seed in TRAIN else "validation")
    assert record["rows"], seed
    write_json(destination, record)
    print(seed, record["split"], len(record["rows"]), flush=True)


def evaluate(seed, path):
    model_path = HERE / "model.json"
    model = read_json(model_path)
    sim = construct(seed, model=model)
    data = sim.run()
    net = sim.net
    manifest = {
        "edges": list(net.edges.values()), "traffic_roads": [r.__dict__ for r in net.roads],
        "facilities": list(net.fac.values()), "blocks": sim.engine.blocks, "refuges": sim.engine.refuges,
        "arm": base.ARM, "platoon_cap": base.PLATOON_CAP, "opposite_wait_gate_s": base.OPPOSITE_LIMIT,
        "hold_max_s": base.HOLD_LIMIT, "junctions": sorted(net.junctions), "source": net.source_sha,
    }
    data.update(
        method=METHOD, road_scenario="narrow", arm=base.ARM, stage="full", manifest=manifest,
        zone_entries=sim.engine.entries, launch_schedule_s=sim.launch, run_config={"narrow_m": 300},
        stage_settings=base.SETTINGS, guard_log=sim.guard_log, guard_counts=dict(sim.guard_counts),
        canceled_loading=sim.canceled_loading, guard_assumptions=base.SAFETY,
        study_sha256=digest(HERE / "gate.py"), entrypoint_sha256=digest(__file__), model_sha256=digest(model_path),
        inference_sha256=digest(HERE / "inference.py"),
        config_sha256=digest(base.SOURCE), assignment=dict(sim.assignment_counts),
        batch_log=sim.batch_log, gating=dict(sim.gate_counts), wait_estimates=sim.wait_estimates,
        release_log=sim.releases, microbatch_hold=sim.hold_events, gate_decisions=sim.gate_decisions,
        challenge={"name": base.SCENARIO, "entry_capacity_per_direction": 3, "forecast_travel_fraction": .05},
        allocation_weights=base.WEIGHTS, forecast_counts=dict(sim.road_counts),
        remaining_requests=len(sim.pending_dispatch),
    )
    temp = path.with_suffix(".partial")
    with gzip.open(temp, "wt", encoding="utf8", compresslevel=3) as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
    temp.replace(path)
    print(seed, data["kpi"]["total_tons"], data["kpi"]["returned"], flush=True)


def setup():
    plan = read_json(PARENT / "design.json")
    archives = read_json(PARENT / "results.json")["phase_supply"]
    protocol = read_json(HERE.parent / "experiment_protocol_20261023" / "protocol.json")
    assert plan["seeds"] == protocol["validation_seeds"][1:]
    assert set((*TRAIN, *VALIDATION)).isdisjoint(plan["seeds"]) and set(TRAIN).isdisjoint(VALIDATION)
    assert plan["noise"] == protocol["joint_noise_spec"] and plan["resources"] == protocol["resources"]
    assert all(digest(path) == checksum for path, checksum in plan["sources"].items())
    assert BranchGate.flush is PhaseDispatch.flush
    assert base.FLOOR == base.PARAM["swap_arrival_soc_floor"] == base.PARAM["home_soc_floor"] == 19.
    for name in ("branches", "runs", "replay", "logs"):
        (HERE / name).mkdir(exist_ok=True)
    contexts, sources = {}, {}
    for row in archives["rows"]:
        seed = row["seed"]
        path = Path(row["path"])
        replay = PARENT / "replay" / f"phase_supply_{seed}_audit.json"
        assert digest(path) == row["run_sha256"] and digest(replay) == row["audit_sha256"]
        archived = read_archive(path)
        assert archived["method"] == "phase_supply" and archived["seed"] == seed
        assert archived["study_sha256"] == plan["sources"][str(PARENT / "phase_dispatch.py")]
        assert read_json(replay)["passed"] and archived["kpi"]["returned"] == 100
        contexts[seed] = {k: archived[k] for k in base.MATCH_FIELDS}
        sources[str(seed)] = dict(result=str(path), audit=str(replay), run_sha256=row["run_sha256"],
                                  audit_sha256=row["audit_sha256"])
    design = dict(
        training=list(TRAIN), validation=list(VALIDATION), paired=plan["seeds"], resources=plan["resources"],
        noise=plan["noise"], baseline_archives=sources, features=list(FEATURES), branch_min=ROLLOUT_MIN,
        load_reward_truck_min=LOAD_REWARD, sources={str(p): digest(p) for p in (HERE/"gate.py", HERE/"inference.py", Path(__file__))},
    )
    path = HERE / "design.json"
    if path.exists():
        assert read_json(path) == design
    else:
        write_json(path, design)
    return archives, contexts, design


def subprocess_run(stage, seed, output):
    log = HERE / "logs" / f"{stage}_{seed}.log"
    with log.open("a", encoding="utf8") as handle:
        subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__)), stage, str(seed), str(output)],
                       check=True, stderr=subprocess.STDOUT, stdout=handle)


def collect(seed, design):
    destination = HERE / "branches" / f"{seed}.json"
    if not destination.is_file():
        subprocess_run("sample", seed, destination)
    data = read_json(destination)
    assert data["seed"] == seed and data["candidate_hash"] == design["sources"][str(HERE / "gate.py")]
    return data["split"], len(data["rows"])


def learned_run(seed, contexts, design, model_sha):
    path = HERE / "runs" / f"{METHOD}_{seed}.json.gz"
    if not path.is_file():
        subprocess_run("simulate", seed, path)
    data = read_archive(path)
    assert data["seed"] == seed and data["method"] == METHOD
    assert data["model_sha256"] == model_sha
    assert data["study_sha256"] == design["sources"][str(HERE / "gate.py")]
    assert data["entrypoint_sha256"] == design["sources"][str(Path(__file__))]
    assert data["inference_sha256"] == design["sources"][str(HERE / "inference.py")]
    assert all(data[k] == v for k, v in contexts[seed].items())
    audit = base.review(path, data)
    if data["remaining_requests"]:
        audit["guard_checks"]["unfinished_dispatch_requests"] = data["remaining_requests"]
        audit["passed"] = False
    destination = HERE / "replay" / f"{METHOD}_{seed}_audit.json"
    write_json(destination, audit)
    row = base.diagnostics(data, audit)
    row.update(path=str(path), run_sha256=digest(path), audit_sha256=digest(destination),
               gate_counts=data["gating"], gate_decisions=data["gate_decisions"], audit=audit,
               merged_holds=sum(len(r["vids"]) > 1 and max(r["time_s"]-v for v in r["ready_s"]) > 1e-8
                               for r in data["release_log"]),
               held_singletons=sum(len(r["vids"]) == 1 and r["time_s"]-r["ready_s"][0] > 1e-8
                                   for r in data["release_log"]))
    return row


def main(workers, samples_only):
    archives, contexts, design = setup()
    print("Verified four strictly matching selective-release archives.", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(collect, seed, design): seed for seed in (*TRAIN, *VALIDATION)}
        for task in as_completed(pending):
            print("branches", pending[task], *task.result(), flush=True)
    if samples_only:
        return
    if not (HERE / "model.json").is_file():
        subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE / "train.py")], check=True)
    model_sha = digest(HERE / "model.json")
    base.install_hold_replay()
    rows = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(learned_run, seed, contexts, design, model_sha): seed for seed in design["paired"]}
        for task in as_completed(pending):
            row = task.result()
            rows.append(row)
            print("eval", pending[task], row["total_tons"], row["traffic_wait_truck_min"],
                  row["total_wait_truck_min"], row["returned"], row["audit_passed"], row["gate_counts"], flush=True)
            write_json(HERE / "progress.json", rows)
    rows.sort(key=lambda row: row["seed"])
    result = {"selective": archives, METHOD: base.summarize_case(rows, archives["rows"]),
              "model_sha256": model_sha}
    write_json(HERE / "results.json", result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    commands = cli.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--workers", type=int, default=4)
    run.add_argument("--samples-only", action="store_true")
    for name in ("sample", "simulate"):
        command = commands.add_parser(name)
        command.add_argument("seed", type=int)
        command.add_argument("path", type=Path)
    args = cli.parse_args()
    if args.command == "run":
        main(args.workers, args.samples_only)
    elif args.command == "sample":
        rule_sample(args.seed, args.path)
    else:
        evaluate(args.seed, args.path)

"""Freeze and run two new stages with read-only matched archives."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import product
import json
import subprocess
import sys

from cycle import HERE, FLOW, ARM, STAGES, SETTINGS, SAFETY, FLOOR, PARAM
from cycle import hash_file, station_calendar, stagger_vehicles
from flow import GUARD, SEEDS
from return_guard import OLD
from batch import audit
from review_replay import review
from tyre_replay import read_archive


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf8")


def replay(path, data):
    base = review(data, audit(path, data))
    checks = Counter(base["guard_checks"])
    disposals = {f["id"] for f in data["manifest"]["facilities"] if f["type"] in ("coal_unload", "spoil_dump")}
    admissions = {}
    for event in data["guard_log"]:
        if event["action"] == "preload_accept":
            admissions.setdefault(event["vehicle"], []).append(event)
    indexed = Counter()
    for event in data["soc_events"]:
        if not event["reason"].startswith("service:") or event["reason"][8:] not in disposals:
            continue
        vid = event["vehicle"]
        index = indexed[vid]
        indexed[vid] += 1
        before = admissions.get(vid, [])
        if index >= len(before) or event["reason"][8:] != before[index]["unload"] or event["time_s"] < before[index]["time_s"]:
            checks["preload_chronology"] += 1
        elif event["after_soc"] < before[index]["low_unload_soc"] - 1e-6:
            checks["unload_soc_below_estimated_lower_bound"] += 1
    if data["stage"] == "full":
        approved = list(data["decisions"]) + [a for group in admissions.values() for a in group]
        for a in approved:
            cert = a["exit"]
            if (cert["projected_unload_end_s"] + cert["seconds"] + cert["dynamic_pad_s"] > data["shift_min"] * 60 + 1e-6
                or cert["dynamic_pad_s"] < SETTINGS["dynamic_min_pad_s"]
                or cert["dynamic_pad_s"] > PARAM["exit_margin_min"] * 60):
                checks["dynamic_time_certificate"] += 1
    if data["launch_schedule_s"] != stagger_vehicles(data["vehicles"]):
        checks["launch_schedule"] += 1
    first = {}
    for event in data["road_events"]:
        first.setdefault(event["physical_vehicle"], event["request_s"])
    for vid, t in first.items():
        if t < data["launch_schedule_s"][vid] - 1e-6:
            checks["departure_before_release"] += 1
    if not data["engine_complete"] or not data["audit"]["passed"]:
        checks["incomplete_or_internal_audit"] += 1
    base["guard_checks"] = dict(checks)
    base["passed"] = not (base["error_counts"] or checks)
    return base


def simulate(stage, seed, path, log, extras=()):
    if not path.exists():
        with log.open("a", encoding="utf8") as handle:
            subprocess.run([sys.executable, "-X", "utf8", str(HERE/"cycle.py"),
                            stage, str(seed), str(path), *extras],
                           check=True, stdout=handle, stderr=subprocess.STDOUT)
    return read_archive(path)


def work(stage, seed, plan):
    label = f"{stage}_{seed}"
    archive = HERE/"runs"/f"{label}.json.gz"
    data = simulate(stage, seed, archive, HERE/"logs"/f"{label}.log")
    assert data["study_sha256"] == plan["implementation_sha256"]
    assert data["parameters"]["uncertainty"] == plan["execution_noise"]
    assert data["stage_settings"] == SETTINGS and data["guard_assumptions"] == SAFETY
    assert data["source_sha256"] == plan["map_sha256"] and data["manifest"]["source"] == plan["map_sha256"]
    check = replay(archive, data)
    write_json(HERE/"replay"/f"{label}.json", check)
    return dict(stage=stage, seed=seed, returned=data["kpi"]["returned"],
                coal=data["kpi"]["coal_tons"], spoil=data["kpi"]["spoil_tons"], passed=check["passed"],
                errors=check["error_counts"], checks=check["guard_checks"])


def main():
    protocol = json.loads((HERE.parent/"experiment_protocol_20261023"/"protocol.json").read_text(encoding="utf8"))
    latest = json.loads((FLOW/"run_plan.json").read_text(encoding="utf8"))
    assert list(SEEDS) == protocol["exploration_seeds"]
    assert latest["noise"] == protocol["joint_noise_spec"] and latest["resources"] == protocol["resources"]
    assert SAFETY == latest["safety"] and hash_file(FLOW/"flow.py") == latest["flow_sha256"]
    assert FLOOR == PARAM["swap_arrival_soc_floor"] == PARAM["home_soc_floor"] == 19
    assert PARAM["transport_soc_floor"] == 21.5808
    assert hash_file(GUARD/"return_guard.py") == latest["guard_sha256"]
    previously = json.loads((GUARD/"plan.json").read_text(encoding="utf8"))
    assert all(hash_file(OLD/key) == h for key,h in previously["frozen_base_sha256"].items())
    archives = {}
    map_sha = None
    for folder in (OLD, GUARD, FLOW):
        archives[folder.name] = {}
        for seed in SEEDS:
            label = f"{ARM}_{seed}"
            path = folder/"runs"/f"{label}.json.gz"
            h = hash_file(path)
            if folder != FLOW:
                assert h == latest["archives"][folder.name][label]
            d = read_archive(path)
            assert d["seed"] == seed and d["arm"] == ARM and d["trucks"] == 100 and d["shift_min"] == 1260
            assert d["parameters"]["uncertainty"] == PARAM["uncertainty"]
            if map_sha is None:
                map_sha = d["source_sha256"]
            assert map_sha == d["source_sha256"]
            archives[folder.name][label] = h
    plan = {"arm":ARM, "jobs":list(product(STAGES, SEEDS)), "noise":latest["noise"],
            "resources":latest["resources"], "execution_noise":PARAM["uncertainty"], "settings":SETTINGS,
            "map_sha256":map_sha, "archives":archives, "safety":SAFETY,
            "implementation_sha256":hash_file(HERE/"cycle.py"),
            "scope":"Dispatch interventions only; staged comparison on the same three exploration seeds."}
    plan_path = HERE/"plan.json"
    if plan_path.exists():
        assert json.loads(plan_path.read_text(encoding="utf8")) == json.loads(json.dumps(plan))
    else:
        write_json(plan_path, plan)
    for dirname in ("runs", "logs", "replay", "preflight"):
        (HERE/dirname).mkdir(exist_ok=True)
    points = station_calendar(0, 0, [0, 600], [(0, 50)], 360)
    assert points == [(0, 0), (360, 600)]
    for stage in STAGES:
        path = HERE/"preflight"/f"{stage}.json.gz"
        d = simulate(stage, 20884001, path, HERE/"logs"/f"preflight_{stage}.log", ["--trucks","24","--shift","260"])
        assert d["study_sha256"] == plan["implementation_sha256"]
        check = replay(path, d)
        write_json(HERE/"preflight"/f"{stage}_replay.json", check)
        assert check["passed"] and d["kpi"]["returned"] == 24
    progress = []
    for stage in STAGES:
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = {pool.submit(work,stage,seed,plan):seed for seed in SEEDS}
            for task in as_completed(jobs):
                try:
                    row = task.result()
                except Exception as error:
                    row = dict(stage=stage, seed=jobs[task], error=repr(error))
                progress.append(row)
                write_json(HERE/"progress.json", progress)
                print(f"{len(progress)}/6", row, flush=True)
    assert len(progress) == 6 and all("error" not in row for row in progress)


if __name__ == "__main__":
    main()

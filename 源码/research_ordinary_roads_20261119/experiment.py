"""Test the ordinary two-way road configuration with the three matched seeds."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import product
import json
import subprocess
import sys

import ortools
from scenario import HERE, MCF, CYCLE, METHODS, hash_file, road_setup
from scenario import SETTINGS, SAFETY
from cycle import PARAM, FLOOR
from study import replay, write_json
from traffic_followup import TrafficZones
from tyre_replay import read_archive


def archived(method, seed):
    return (CYCLE/"runs"/f"full_{seed}.json.gz" if method == "single" else MCF/"runs"/f"{seed}.json.gz")


def frozen_check(d, old):
    for field in ("case", "seed", "trucks", "shift_min", "parameters", "arm", "source_sha256",
                  "guard_assumptions", "stage_settings", "launch_schedule_s"):
        assert d[field] == old[field], field
    for field in ("edges", "facilities", "junctions", "source"):
        assert d["manifest"][field] == old["manifest"][field], field
    assert d["manifest"]["traffic_roads"] == [dict(r, narrow=False) for r in old["manifest"]["traffic_roads"]]
    assert not d["manifest"]["blocks"] and not d["manifest"]["refuges"] and not d["zone_entries"]


def engineering():
    n, b, r = road_setup("narrow")
    wide, empty_b, empty_r = road_setup("ordinary")
    assert len(set(b.values())) == 3 and not r and not empty_b and not empty_r
    assert n.edges == wide.edges and n.junctions == wide.junctions and len(n.roads) == len(wide.roads)
    for a, z in zip(n.roads, wide.roads):
        assert z.__dict__ == dict(a.__dict__,narrow=False)
    representative = next(r for r in wide.roads if r.id in b)
    t = TrafficZones([representative], {}, {}, {}, True, noise=0)
    for direction in ("ab","ba"):
        t.add(direction,[{"road": representative.id, "direction":direction}])
    done = t.run()
    assert done["complete"] and done["audit"]["passed"]
    assert [r["entry_s"] for r in done["traversals"]] == [0.,0.]


def route_run(method, seed, tag, directory, plan, extra=()):
    p = HERE/directory/f"{tag}.json.gz"
    if not p.exists():
        with (HERE/"logs"/f"{tag}.log").open("a",encoding="utf8") as file:
            subprocess.run([sys.executable,"-B","-X","utf8",str(HERE/"scenario.py"),method,
                            str(seed), str(p),*extra], check=True,stdout=file,stderr=subprocess.STDOUT)
    data = read_archive(p)
    assert data["study_sha256"] == plan["scenario_sha256"]
    assert data["method"] == method and data["road_scenario"] == "ordinary" and data["seed"] == seed
    assert not data["zone_entries"] and all(not r["narrow"] for r in data["manifest"]["traffic_roads"])
    return p, data


def task(method, seed, plan):
    tag = f"{method}_{seed}"
    archive = archived(method, seed)
    assert hash_file(archive) == plan["narrow_archive_sha256"][tag]
    path, d = route_run(method, seed, tag, "runs", plan)
    frozen_check(d, read_archive(archive))
    check = replay(path, d)
    if method == "mcf":
        assert len(d["batch_log"]) == d["assignment"]["multi_epochs"]
        for batch in d["batch_log"]:
            assert sorted(batch["requests"]) == sorted(x["vehicle"] for row in batch["rounds"] for x in row)
    write_json(HERE/"replay"/f"{tag}.json", check)
    return {"method": method, "seed": seed, "audit_passed": check["passed"],
            "errors": check["error_counts"], "flags": check["guard_checks"], **d["kpi"]}


def main():
    protocol = json.loads((HERE.parent/"experiment_protocol_20261023"/"protocol.json").read_text(encoding="utf8"))
    prior = json.loads((MCF/"plan.json").read_text(encoding="utf8"))
    assert prior["paired_seeds"] == protocol["exploration_seeds"]
    assert prior["noise"] == protocol["joint_noise_spec"] and prior["resources"] == protocol["resources"]
    assert ortools.__version__ == prior["solver_version"]
    assert FLOOR == PARAM["home_soc_floor"] == PARAM["swap_arrival_soc_floor"] == 19.
    common = json.loads((CYCLE/"plan.json").read_text(encoding="utf8"))
    assert common["safety"] == SAFETY and common["settings"] == SETTINGS and common["execution_noise"] == PARAM["uncertainty"]
    assert hash_file(CYCLE/"cycle.py") == prior["cycle_sha256"]
    assert hash_file(MCF/"immediate.py") == prior["implementation_sha256"]
    jobs = list(product(METHODS, prior["paired_seeds"]))
    archives = {}
    for method, seed in jobs:
        source = archived(method, seed)
        data = read_archive(source)
        assert data["seed"] == seed and data["case"] == "mixed" and data["trucks"] == 100 and data["shift_min"] == 1260
        assert data["study_sha256"] == prior["cycle_sha256" if method == "single" else "implementation_sha256"]
        assert data["parameters"] == PARAM and data["guard_assumptions"] == SAFETY and data["stage_settings"] == SETTINGS
        assert len(set(data["manifest"]["blocks"].values())) == 3 and data["zone_entries"]
        sha = hash_file(source)
        if method == "single":
            assert sha == prior["archives"][str(seed)]
        archives[f"{method}_{seed}"] = sha
    plan = {"scope":"Paired sensitivity study of road width rules on both unchanged dispatchers",
            "jobs":[list(x) for x in jobs], "narrow_archive_sha256":archives, "road_scenario":"ordinary",
            "noise":prior["noise"],"resources":prior["resources"],"scenario_sha256":hash_file(HERE/"scenario.py")}
    p = HERE/"plan.json"
    if p.exists():
        assert json.loads(p.read_text(encoding="utf8")) == plan
    else:
        write_json(p, plan)
    for x in ("runs", "logs", "replay", "preflight"):
        (HERE/x).mkdir(exist_ok=True)
    engineering()
    v = protocol["validation_seeds"][0]
    for m in METHODS:
        p, d = route_run(m, v, m, "preflight", plan, ["--trucks","24","--shift","260"])
        verdict = replay(p, d)
        write_json(HERE/"preflight"/f"{m}_replay.json",verdict)
        assert verdict["passed"] and d["kpi"]["returned"] == 24
    print("Engineering checks passed", flush=True)
    progress = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        waiting = {pool.submit(task,m,s,plan):(m,s) for m,s in jobs}
        for f in as_completed(waiting):
            try:
                row = f.result()
            except Exception as exc:
                method,seed = waiting[f]
                row = {"method":method,"seed":seed,"error":repr(exc)}
            progress.append(row)
            write_json(HERE/"progress.json",progress)
            print(row,flush=True)
    assert all("error" not in x for x in progress)


if __name__ == "__main__":
    main()

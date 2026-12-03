"""Run only the immediate-release allocator and verify the paired archives."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import subprocess
import sys

import ortools
from immediate import CYCLE, HERE, Choice, assign, hash_file, PARAM, SETTINGS, SAFETY
from flow import SEEDS
from study import replay, write_json
from tyre_replay import read_archive


MANIFEST_FIELDS = ("edges", "traffic_roads", "facilities", "blocks", "refuges", "junctions",
                   "opposite_wait_gate_s", "platoon_cap", "hold_max_s", "source")


def test_assignment():
    # The locally shortest option is shared. Assign it to the truck with the
    # larger loss if rerouted, and preserve the first truck's alternate.
    a = Choice("a", ("transport", "L1"), 10, "L1", 15, 5)
    b = Choice("a", ("transport", "L2"), 12, "L2", 15, 5)
    c = Choice("b", ("transport", "L1"), 11, "L1", 15, 5)
    d = Choice("b", ("transport", "L2"), 20, "L2", 15, 5)
    assert assign({"a":[a,b], "b":[c,d]}, 100) == {"a":b,"b":c}
    assert assign({"a":[a], "b":[c]}, 100) == {"a":a}
    assert assign({"a":[a], "b":[Choice("b", c.key, 11, "L1", 20, 5)]}, 100).keys() == {"a","b"}


def check_replay(path, data):
    check = replay(path, data)
    flags = Counter(check["guard_checks"])
    a = data["assignment"]
    if a["multi_epochs"] != len(data["batch_log"]):
        flags["multi_epoch_count"] += 1
    if a["requests"] != a["singleton_epochs"] + a["multi_requests"]:
        flags["request_count"] += 1
    if a["mcf_solves"] != sum(len(x["rounds"]) for x in data["batch_log"]):
        flags["mcf_solve_count"] += 1
    decisions = {(x["vehicle"], x["time_s"], x["loader"], x["unload"]) for x in data["decisions"]}
    for batch in data["batch_log"]:
        t = batch["time_s"]
        actions = [x for row in batch["rounds"] for x in row]
        if Counter(batch["requests"]) != Counter(x["vehicle"] for x in actions):
            flags["uncleared_immediate_request"] += 1
        for x in actions:
            kind, *targets = x["action"]
            if kind == "transport" and (x["vehicle"], t, *targets) not in decisions:
                flags["same_time_commit"] += 1
    check["guard_checks"] = dict(flags)
    check["passed"] = not (check["error_counts"] or flags)
    return check


def run(seed, name, target, extra=()):
    path = HERE/target/f"{name}.json.gz"
    if not path.exists():
        with (HERE/"logs"/f"{name}.log").open("a",encoding="utf8") as log:
            subprocess.run([sys.executable,"-B","-X","utf8",str(HERE/"immediate.py"),str(seed),str(path),*extra],
                           stdout=log,stderr=subprocess.STDOUT,check=True)
    return path, read_archive(path)


def paired(seed, plan):
    source = CYCLE/"runs"/f"full_{seed}.json.gz"
    assert hash_file(source) == plan["archives"][str(seed)]
    old = read_archive(source)
    path, data = run(seed, str(seed), "runs")
    assert data["study_sha256"] == plan["implementation_sha256"]
    for k in ("parameters", "source_sha256", "case", "run_config", "arm", "shift_min", "trucks",
              "seed", "launch_schedule_s", "stage_settings", "guard_assumptions"):
        assert data[k] == old[k], k
    assert all(data["manifest"][k] == old["manifest"][k] for k in MANIFEST_FIELDS)
    report = check_replay(path, data)
    write_json(HERE/"replay"/f"{seed}.json", report)
    return {"seed":seed, "returned":data["kpi"]["returned"], "coal":data["kpi"]["coal_tons"],
            "spoil":data["kpi"]["spoil_tons"], "passed":report["passed"], "checks":report["guard_checks"],
            "errors":report["error_counts"], "assignment":data["assignment"]}


def main():
    protocol = json.loads((HERE.parent/"experiment_protocol_20261023"/"protocol.json").read_text(encoding="utf8"))
    reference = json.loads((CYCLE/"plan.json").read_text(encoding="utf8"))
    assert list(SEEDS) == protocol["exploration_seeds"]
    assert reference["noise"] == protocol["joint_noise_spec"] and reference["resources"] == protocol["resources"]
    assert PARAM["uncertainty"] == reference["execution_noise"] and SETTINGS == reference["settings"]
    assert SAFETY == reference["safety"] and PARAM["swap_arrival_soc_floor"] == PARAM["home_soc_floor"] == 19
    assert hash_file(CYCLE/"cycle.py") == reference["implementation_sha256"]
    archives = {}
    for seed in SEEDS:
        source = CYCLE/"runs"/f"full_{seed}.json.gz"
        old = read_archive(source)
        assert old["study_sha256"] == reference["implementation_sha256"]
        assert old["seed"] == seed and old["trucks"] == 100 and old["shift_min"] == 1260 and old["case"] == "mixed"
        assert old["stage"] == "full" and old["arm"] == "platoon" and old["source_sha256"] == reference["map_sha256"]
        assert old["parameters"] == PARAM and old["stage_settings"] == SETTINGS and old["guard_assumptions"] == SAFETY
        assert json.loads((CYCLE/"replay"/f"full_{seed}.json").read_text(encoding="utf8"))["passed"]
        archives[str(seed)] = hash_file(source)
    plan = {"scope":"Immediate MCF with zero intentional hold in the full cycle scenario",
            "paired_seeds":list(SEEDS), "noise":reference["noise"], "resources":reference["resources"],
            "cycle_sha256":reference["implementation_sha256"], "archives":archives,
            "implementation_sha256":hash_file(HERE/"immediate.py"), "solver_version":ortools.__version__}
    plan_path = HERE/"plan.json"
    if plan_path.exists():
        assert json.loads(plan_path.read_text(encoding="utf8")) == plan
    else:
        write_json(plan_path, plan)
    for name in ("logs", "preflight", "runs", "replay"):
        (HERE/name).mkdir(exist_ok=True)
    test_assignment()
    p, d = run(20884001, "preflight", "preflight", ["--trucks","24","--shift","260"])
    assert d["study_sha256"] == plan["implementation_sha256"]
    check = check_replay(p,d)
    write_json(HERE/"preflight"/"replay.json", check)
    assert check["passed"] and d["kpi"]["returned"] == 24 and d["assignment"]["mcf_solves"] > 0
    print("Engineering checks passed", d["assignment"], flush=True)
    progress = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {pool.submit(paired,seed,plan):seed for seed in SEEDS}
        for f in as_completed(tasks):
            try:
                row = f.result()
            except Exception as exc:
                row = {"seed":tasks[f], "error":repr(exc)}
            progress.append(row)
            write_json(HERE/"progress.json", progress)
            print(f"{len(progress)}/3", row, flush=True)
    assert len(progress) == 3 and all("error" not in row for row in progress)


if __name__ == "__main__":
    main()

"""Gate independent challenge runs on a three-seed archived comparison."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import product
import json
from pathlib import Path
from statistics import mean
import subprocess
import sys

from balance import APPROACHES, HERE, METHOD, NARROW, SCENARIOS, WEIGHTS
from balance import hash_file
sys.path.insert(0, str(NARROW))
from compare import KEYS, ROADS, measure, road_metrics
from run_study import FIELDS, archive, install_hold_replay, read_archive, review, write_json
from microbatch import FLOOR, PARAM


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))


def reference_data(seeds, previous):
    retained_sources = read_json(NARROW / "results.json")["sources"]
    result = {name: {} for name in ("narrow_single", "narrow_aware")}
    retained = {name: [] for name in result}
    hashes = {}
    for seed in seeds:
        for name in result:
            folder, stem = (NARROW, f"narrow_aware_{seed}") if name == "narrow_aware" else archive(name, seed)
            path = folder / "runs" / f"{stem}.json.gz"
            audit = folder / "replay" / (f"{stem}_audit.json" if name == "narrow_aware" else f"{stem}.json")
            sha = hash_file(path)
            if name == "narrow_aware":
                assert sha == retained_sources[stem]["run_sha256"]
                assert hash_file(audit) == retained_sources[stem]["audit_sha256"]
            else:
                assert sha == previous["archives"][f"{name}_{seed}"]
            check = read_json(audit)
            data = read_archive(path)
            assert data["seed"] == seed and data["case"] == "mixed" and data["trucks"] == 100
            assert data["shift_min"] == 1260 and data["parameters"] == PARAM and data["zone_entries"]
            assert check["passed"] and data["kpi"]["returned"] == 100
            result[name][seed] = {key: data[key] for key in FIELDS}
            retained[name].append(summarize(data, check))
            hashes[f"{name}_{seed}"] = sha
        assert result["narrow_single"][seed] == result["narrow_aware"][seed]
    return result["narrow_aware"], retained, hashes


def summarize(data, check):
    row, _ = measure(data, check)
    row["roads"] = road_metrics(data)
    row["seed"] = data["seed"]
    row["dispatch_hold_truck_min"] = sum((h["release_s"] - h["ready_s"]) / 60
                                         for h in data.get("microbatch_hold", []))
    row["total_wait_truck_min"] = sum(row[key] for key in (
        "loading_wait_truck_min", "unloading_wait_truck_min", "swap_wait_truck_min",
        "traffic_wait_truck_min", "dispatch_hold_truck_min", "planned_launch_hold_truck_min",
    ))
    row["challenge"] = data.get("challenge", {"name": "archive"})
    row["allocation_diagnostics"] = data.get("allocation_diagnostics", {})
    row["canceled_material"] = dict(Counter(data["vehicles"][entry["vehicle"]]["material"]
                                            for entry in data.get("canceled_loading", [])))
    return row


def run(scenario, seed, plan, stage, reference=None):
    stem = f"{scenario}_{seed}"
    folder = HERE / stage
    path = folder / f"{stem}.json.gz"
    if not path.exists():
        extra = ["--trucks", "45", "--shift", "360"] if stage == "preflight" else []
        with (HERE / "logs" / f"{stage}_{stem}.log").open("a", encoding="utf8") as log:
            subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(HERE / "balance.py"), str(seed),
                 str(path), "--scenario", scenario, *extra],
                stdout=log, stderr=subprocess.STDOUT, check=True,
            )
    data = read_archive(path)
    assert data["study_sha256"] == plan["implementation"] and data["config_sha256"] == plan["guard_source"]
    assert data["parameters"] == PARAM and data["allocation_weights"] == WEIGHTS
    assert data["method"] == METHOD and data["seed"] == seed and data["road_scenario"] == "narrow"
    assert len(set(data["manifest"]["blocks"].values())) == 3 and data["zone_entries"]
    capacity, error = SCENARIOS[scenario]
    assert data["challenge"] == {"name": scenario, "entry_capacity_per_direction": capacity,
                                 "forecast_travel_fraction": error}
    approaches = [road for road in data["manifest"]["traffic_roads"] if road["id"] in APPROACHES]
    assert len(approaches) == 2 and all(road["capacity_per_direction"] == capacity for road in approaches)
    if reference is not None:
        assert all(data[k] == reference[k] for k in FIELDS), stem
    check = review(path, data)
    audit = folder / f"{stem}_audit.json"
    write_json(audit, check)
    return {**summarize(data, check), "run_sha256": hash_file(path), "audit_sha256": hash_file(audit),
            "errors": check["error_counts"], "flags": check["guard_checks"]}


def execute(jobs, plan, stage, references=None):
    rows = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = {pool.submit(run, arm, seed, plan, stage, references[seed] if references else None): (arm, seed)
                   for arm, seed in jobs}
        for job in as_completed(pending):
            row = job.result()
            rows.append(row)
            write_json(HERE / f"{stage}_progress.json", rows)
            print(stage, pending[job], *(round(row[key], 2) for key in
                   ("coal_tons", "spoil_tons", "total_wait_truck_min")), row["audit_passed"], flush=True)
    return sorted(rows, key=lambda row: (row["challenge"]["name"], row["seed"]))


def aggregate(rows):
    return {
        "rows": rows, "means": {key: mean(row[key] for row in rows) for key in KEYS},
        "road_mean_wait": {road: mean(row["roads"][road]["total"] for row in rows) for road in ROADS},
        "replay_passes": sum(row["audit_passed"] for row in rows),
    }


def paired(rows, reference):
    by_seed = {r["seed"]: r for r in reference}
    return [{"seed": row["seed"], **{key: row[key] - by_seed[row["seed"]][key] for key in KEYS}}
            for row in rows]


def main():
    protocol = read_json(HERE.parent / "experiment_protocol_20261023" / "protocol.json")
    previous = read_json(NARROW / "plan.json")
    seeds = protocol["exploration_seeds"]
    independent = protocol["validation_seeds"][1:]
    assert previous["seeds"] == seeds and not set(seeds) & set(independent)
    assert previous["noise"] == protocol["joint_noise_spec"] and previous["resources"] == protocol["resources"]
    assert previous["implementation"] == hash_file(NARROW / "narrow_study.py")
    assert FLOOR == PARAM["home_soc_floor"] == PARAM["swap_arrival_soc_floor"] == 19.0
    refs, archives, hashes = reference_data(seeds, previous)
    plan = {
        "seeds": seeds, "engineering_seed": protocol["validation_seeds"][0], "independent_seeds": independent,
        "noise": previous["noise"], "resources": previous["resources"], "archives": hashes,
        "implementation": hash_file(HERE / "balance.py"), "driver": hash_file(Path(__file__)),
        "guard_source": previous["guard_source"], "weights": WEIGHTS,
        "scenarios": {name: list(config) for name, config in SCENARIOS.items()},
        "gate": {
            "coal_tons_at_least": mean(row["coal_tons"] for row in archives["narrow_single"]),
            "spoil_tons_at_least": mean(row["spoil_tons"] for row in archives["narrow_aware"]),
            "total_wait_truck_min_strictly_below": mean(row["total_wait_truck_min"]
                                                       for row in archives["narrow_aware"]),
            "all_replay_and_return": True,
        },
    }
    path = HERE / "plan.json"
    if path.exists():
        assert read_json(path) == plan
    else:
        write_json(path, plan)
    for name in ("logs", "runs", "preflight", "independent"):
        (HERE / name).mkdir(exist_ok=True)
    install_hold_replay()
    check = run("nominal", plan["engineering_seed"], plan, "preflight")
    assert check["audit_passed"] and check["returned"] == 45, (check["errors"], check["flags"])
    rows = execute(product(("nominal",), seeds), plan, "runs", refs)
    group = aggregate(rows)
    means = group["means"]
    gate = plan["gate"]
    checks = {
        "coal": means["coal_tons"] >= gate["coal_tons_at_least"],
        "spoil": means["spoil_tons"] >= gate["spoil_tons_at_least"],
        "wait": means["total_wait_truck_min"] < gate["total_wait_truck_min_strictly_below"],
        "audit": all(r["audit_passed"] and r["returned"] == 100 for r in rows),
    }
    result = {"nominal": group, **{key: aggregate(value) for key, value in archives.items()},
              "paired_deltas": {key: paired(rows, value) for key, value in archives.items()},
              "gate": checks, "independent_executed": False}
    write_json(HERE / "results.json", result)
    print("Gate", checks, flush=True)
    if not all(checks.values()):
        return
    stressed = execute(product(SCENARIOS, independent), plan, "independent")
    arms = {arm: [r for r in stressed if r["challenge"]["name"] == arm] for arm in SCENARIOS}
    result["independent_executed"] = True
    result["independent"] = {arm: aggregate(value) for arm, value in arms.items()}
    result["independent_deltas"] = {arm: paired(value, arms["nominal"])
                                    for arm, value in arms.items() if arm != "nominal"}
    write_json(HERE / "results.json", result)


if __name__ == "__main__":
    main()

"""Run only the refined controller and preserve the conditional test gate."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import product
from pathlib import Path
import subprocess
import sys

from refinement import (APPROACHES, EPS, FOCUS, HEADWAY, HERE, METHOD, PRIOR,
                        SCENARIOS, WAIT_WEIGHT, WEIGHTS, hash_file, project_insertion)
from run_balance import (FIELDS, FLOOR, NARROW, PARAM, aggregate, install_hold_replay,
                         paired, read_archive, read_json, reference_data, review, summarize, write_json)
from flow import calendar_rows


def check_projection():
    known = [(110., "ab", 30.), (114., "ba", 30.)]
    calendar = (*calendar_rows(100., [], known), known)
    assert project_insertion(calendar, 105., "ab", 20.) == (0., {})
    wait, opposing = project_insertion(calendar, 105., "ab", 45.)
    assert wait == 0.
    assert opposing == {1: 10. + HEADWAY}
    active = (*calendar_rows(100., [("ab", 90., 120.)], []), [])
    assert project_insertion(active, 103., "ba", 30.) == (17., {})


def run(scenario, seed, plan, stage, reference=None):
    stem = f"{scenario}_{seed}"
    folder = HERE / stage
    path = folder / f"{stem}.json.gz"
    if not path.exists():
        extra = ["--trucks", "45", "--shift", "360"] if stage == "preflight" else []
        with (HERE / "logs" / f"{stage}_{stem}.log").open("a", encoding="utf8") as log:
            subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(HERE / "refinement.py"), str(seed),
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
    assert len(approaches) == len(APPROACHES) and all(road["capacity_per_direction"] == capacity for road in approaches)
    if reference is not None:
        assert all(data[key] == reference[key] for key in FIELDS), stem
    audit = review(path, data)
    audit_path = folder / f"{stem}_audit.json"
    write_json(audit_path, audit)
    return {**summarize(data, audit), "run_sha256": hash_file(path), "audit_sha256": hash_file(audit_path),
            "errors": audit["error_counts"], "flags": audit["guard_checks"]}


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


def main():
    protocol = read_json(HERE.parent / "experiment_protocol_20261023" / "protocol.json")
    prior = read_json(PRIOR / "plan.json")
    narrow = read_json(NARROW / "plan.json")
    seeds, independent = prior["seeds"], prior["independent_seeds"]
    assert set(seeds).isdisjoint(independent)
    assert seeds == protocol["exploration_seeds"] and independent == protocol["validation_seeds"][1:]
    assert narrow["noise"] == prior["noise"] == protocol["joint_noise_spec"]
    assert narrow["resources"] == prior["resources"] == protocol["resources"]
    assert hash_file(NARROW / "narrow_study.py") == narrow["implementation"]
    assert hash_file(PRIOR / "balance.py") == prior["implementation"]
    assert FLOOR == PARAM["home_soc_floor"] == PARAM["swap_arrival_soc_floor"] == 19.
    refs, archives, hashes = reference_data(seeds, narrow)
    assert hashes == prior["archives"]
    plan = {
        "seeds": seeds, "engineering_seed": prior["engineering_seed"], "independent_seeds": independent,
        "noise": prior["noise"], "resources": prior["resources"], "archives": hashes,
        "implementation": hash_file(HERE / "refinement.py"), "driver": hash_file(Path(__file__)),
        "guard_source": prior["guard_source"], "inherited_coal_implementation": prior["implementation"],
        "coal_weights": WEIGHTS, "spoil_wait_credit_weight": WAIT_WEIGHT,
        "opposing_limit_focus_s": 0., "opposing_limit_other_s": HEADWAY, "focus": sorted(FOCUS),
        "scenarios": {name: list(config) for name, config in SCENARIOS.items()}, "gate": prior["gate"],
    }
    path = HERE / "plan.json"
    if path.exists():
        assert read_json(path) == plan
    else:
        write_json(path, plan)
    for folder in ("preflight", "logs", "runs", "independent"):
        (HERE / folder).mkdir(exist_ok=True)
    check_projection()
    install_hold_replay()
    engineering = run("nominal", plan["engineering_seed"], plan, "preflight")
    assert engineering["audit_passed"] and engineering["returned"] == 45, engineering["flags"]
    print("Preflight passed", flush=True)
    rows = execute(product(("nominal",), seeds), plan, "runs", refs)
    group = aggregate(rows)
    means = group["means"]
    gate = plan["gate"]
    checks = {
        "coal": means["coal_tons"] >= gate["coal_tons_at_least"],
        "spoil": means["spoil_tons"] >= gate["spoil_tons_at_least"],
        "wait": means["total_wait_truck_min"] < gate["total_wait_truck_min_strictly_below"],
        "audit": all(r["audit_passed"] and r["returned"] == 100
                     and min(r["min_home_soc"], r["min_swap_arrival_soc"]) + EPS >= FLOOR for r in rows),
    }
    result = {"nominal": group, **{key: aggregate(value) for key, value in archives.items()},
              "paired_deltas": {key: paired(rows, value) for key, value in archives.items()},
              "gate": checks, "independent_executed": False}
    write_json(HERE / "results.json", result)
    print("Gate", checks, flush=True)
    if not all(checks.values()):
        return
    stressed = execute(product(SCENARIOS, independent), plan, "independent")
    arms = {arm: [row for row in stressed if row["challenge"]["name"] == arm] for arm in SCENARIOS}
    result["independent_executed"] = True
    result["independent"] = {arm: aggregate(value) for arm, value in arms.items()}
    result["independent_deltas"] = {arm: paired(value, arms["nominal"])
                                    for arm, value in arms.items() if arm != "nominal"}
    write_json(HERE / "results.json", result)


if __name__ == "__main__":
    main()

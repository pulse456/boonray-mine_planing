"""Run only the reserved-slot policy under the archived paired scenarios."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from math import isclose
import subprocess
import sys

from slots import APPROACH, CASES, EPS, HERE, LINKED, METHOD, PREVIOUS, TARGET_LOADERS, hash_file
from run_linked import (FIELDS, FLOOR, PARAM, diagnostics, install_hold_replay, read_archive, read_json,
                        review, summarize_case, validate_holds, write_json)


def replay_slots(data, verdict):
    validate_holds(data, verdict)
    errors = Counter(verdict["guard_checks"])
    capacities = {road["id"]: road["capacity_per_direction"] for road in data["manifest"]["traffic_roads"]}
    receivers = {(r, "ba") for r in APPROACH.values()}
    roads = {r["order"]: r for r in data["road_events"]}
    movements = defaultdict(list)
    for entry in data["road_events"]:
        pool = entry["road"], entry["direction"]
        if pool in receivers:
            movements[pool].append(entry)
    existing, logged = {}, set()
    for event in data["slot_actions"]:
        uid, action, order, stamp = (event[k] for k in ("vehicle", "action", "order", "time_s"))
        pool = tuple(event["pool"])
        entry = roads[order]
        if pool not in receivers or entry["vehicle"] != uid or not isclose(entry["reserved_s"], stamp, abs_tol=EPS):
            errors["receiving_slot_event"] += 1
            continue
        if action == "reserve":
            if uid in existing or entry["direction"] != "ab" or entry["road"].split(":")[0] == pool[0].split(":")[0]:
                errors["receiving_slot_reserve"] += 1
            existing[uid] = pool
        elif action in ("redeem", "local_entry"):
            if (entry["road"], entry["direction"]) != pool or order in logged:
                errors["receiving_slot_entry"] += 1
            logged.add(order)
            if action == "redeem":
                if existing.pop(uid, None) != pool:
                    errors["receiving_slot_redeem"] += 1
            elif uid in existing:
                errors["receiving_slot_missing_redeem"] += 1
        else:
            errors["receiving_slot_event"] += 1
        bookings = sum(value == pool for value in existing.values())
        definite = possible = 0
        for movement in movements[pool]:
            if movement["order"] > order:
                break
            exit_time = movement["exit_s"]
            if exit_time is None:
                definite += 1
                possible += 1
            else:
                definite += exit_time > stamp + EPS
                possible += exit_time >= stamp - EPS
        physical = event["physical_occupancy"]
        if not definite <= physical <= possible or bookings != event["active_claims"]:
            errors["receiving_slot_ledger"] += 1
        if physical + bookings > capacities[pool[0]]:
            errors["receiving_slot_capacity"] += 1
    if existing or sum(len(rows) for rows in movements.values()) != len(logged):
        errors["receiving_slot_incomplete"] += 1
    if not isclose(sum(r["extra_delay_s"] for r in roads.values()) / 60,
                   data["kpi"]["traffic_wait_truck_min"], rel_tol=1e-10, abs_tol=EPS):
        errors["road_wait_accounting"] += 1
    verdict.update(guard_checks=dict(errors), passed=not (errors or verdict["error_counts"]))


def run(arm, seed, reference, plan):
    stem = f"{arm}_{seed}"
    path = HERE / "runs" / f"{stem}.json.gz"
    if not path.exists():
        with (HERE / "logs" / f"{stem}.log").open("a", encoding="utf8") as log:
            subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(HERE / "slots.py"), str(seed), arm, str(path)],
                stdout=log, stderr=subprocess.STDOUT, check=True,
            )
    data = read_archive(path)
    assert data["method"] == METHOD and data["study_sha256"] == plan["implementation"]
    assert all(data[key] == value for key, value in reference.items())
    audit = review(path, data)
    replay_slots(data, audit)
    audit_path = HERE / "replay" / f"{stem}_audit.json"
    write_json(audit_path, audit)
    row = diagnostics(data, audit)
    row.update(run_sha256=hash_file(path), audit_sha256=hash_file(audit_path))
    return row


def main():
    protocol = read_json(HERE.parent / "experiment_protocol_20261023" / "protocol.json")
    source = read_json(PREVIOUS / "plan.json")
    archive_path = PREVIOUS / "results.json"
    archived = read_json(archive_path)
    linked_plan = read_json(LINKED / "plan.json")
    linked_results = read_json(LINKED / "results.json")
    seeds = source["independent_seeds"]
    assert seeds == protocol["validation_seeds"][1:] and seeds == linked_plan["seeds"]
    assert source["noise"] == protocol["joint_noise_spec"] == linked_plan["noise"]
    assert source["resources"] == protocol["resources"] == linked_plan["resources"]
    assert linked_plan["archive_summary_sha256"] == hash_file(archive_path)
    assert hash_file(LINKED / "linked_release.py") == linked_plan["implementation"]
    assert FLOOR == PARAM["home_soc_floor"] == PARAM["swap_arrival_soc_floor"] == 19.

    bases, refs, sources = {}, {}, {}
    for arm in CASES:
        assert [r["seed"] for r in archived["independent"][arm]["rows"]] == seeds
        bases[arm] = []
        for row in archived["independent"][arm]["rows"]:
            seed = row["seed"]
            stem = f"{arm}_{seed}"
            raw = PREVIOUS / "independent" / f"{stem}.json.gz"
            check = PREVIOUS / "independent" / f"{stem}_audit.json"
            assert hash_file(raw) == row["run_sha256"] and hash_file(check) == row["audit_sha256"]
            data, audit = read_archive(raw), read_json(check)
            assert audit["passed"] and data["kpi"]["returned"] == 100 and data["seed"] == seed
            assert data["study_sha256"] == source["implementation"] and data["parameters"] == PARAM
            assert data["challenge"]["name"] == arm
            refs[arm, seed] = {key: data[key] for key in (*FIELDS, "challenge", "allocation_weights", "config_sha256",
                                                         "road_scenario", "stage", "payload_fraction")}
            bases[arm].append(diagnostics(data, audit))
            sources[stem] = {key: row[key] for key in ("run_sha256", "audit_sha256")}
    plan = {
        "seeds": seeds, "scenarios": list(CASES), "resources": source["resources"], "noise": source["noise"],
        "archive_sources": sources, "archive_summary_sha256": hash_file(archive_path),
        "previous_linked_results_sha256": hash_file(LINKED / "results.json"),
        "implementation": hash_file(HERE / "slots.py"), "driver": hash_file(HERE / "run_slots.py"),
        "priority_shovels": sorted(TARGET_LOADERS), "no_storage_timeout_override": True,
        "opposing": "oldest physically eligible opposing request retains age and previous phase bounds",
    }
    path = HERE / "plan.json"
    if path.exists():
        assert read_json(path) == plan
    else:
        write_json(path, plan)
    for folder in ("runs", "replay", "logs"):
        (HERE / folder).mkdir(exist_ok=True)
    install_hold_replay()
    collected = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {pool.submit(run, arm, seed, ref, plan): (arm, seed) for (arm, seed), ref in refs.items()}
        for job in as_completed(jobs):
            row = job.result()
            collected.append(row)
            write_json(HERE / "progress.json", collected)
            print(jobs[job], *(round(row[k], 2) for k in (
                "coal_tons", "spoil_tons", "spillback_to_110_truck_min", "total_wait_truck_min", "returned")),
                row["audit_passed"], row["check_flags"], flush=True)
    output = {}
    for arm in CASES:
        rows = sorted((r for r in collected if r["challenge"]["name"] == arm), key=lambda r: r["seed"])
        output[arm] = {"reference": summarize_case(bases[arm], bases[arm]),
                       "previous_linked": linked_results[arm]["linked"], "reserved": summarize_case(rows, bases[arm])}
    write_json(HERE / "results.json", output)


if __name__ == "__main__":
    main()

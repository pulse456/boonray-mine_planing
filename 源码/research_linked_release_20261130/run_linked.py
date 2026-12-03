"""Compare the linked gate to verified archived runs under matching pressure."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import math
import subprocess
import sys

from linked_release import (APPROACH, CASES, FIRST, HERE, MAX_HOLD_S, METHOD, PREVIOUS,
                            SECOND, SUPPLY_HOLD_S, TARGET_LOADERS, hash_file)
from run_refinement import (EPS, FIELDS, FLOOR, PARAM, aggregate, install_hold_replay,
                            read_archive, read_json, review, summarize, write_json)
from statistics import mean


def diagnostics(data, verdict):
    row = summarize(data, verdict)
    direct = Counter()
    maxima = Counter()
    for record in data["road_events"]:
        transition = record["upstream_road"], record["road"]
        for a, b in ((FIRST, SECOND), (SECOND, FIRST)):
            if transition == (APPROACH[a], APPROACH[b]):
                wait = record["node_wait_before_release_s"] / 60
                direct[a, b] += wait
                maxima[a, b] = max(maxima[a, b], wait)
    row.update(
        spillback_to_110_truck_min=direct[FIRST, SECOND],
        spillback_to_071_truck_min=direct[SECOND, FIRST],
        longest_spillback_to_110_min=maxima[FIRST, SECOND],
        longest_spillback_to_071_min=maxima[SECOND, FIRST],
        road_wait_071_truck_min=row["roads"][FIRST]["total"],
        road_wait_110_truck_min=row["roads"][SECOND]["total"],
        linked_counts=data.get("linked_release_counts", {}),
        linked_active_holds=len(data.get("linked_release_events", [])),
        linked_hold_to_release_truck_min=sum(
            (e["admitted_s"] - e["hold_start_s"]) / 60 for e in data.get("linked_release_events", [])),
        guarded_loader_jobs=sum(row["allocations"][lid]["count"] for lid in TARGET_LOADERS),
        guarded_loader_idle_min=sum((1 - row["allocations"][lid]["util_pct"] / 100) * data["shift_min"]
                                    for lid in TARGET_LOADERS),
    )
    return row


def validate_holds(data, verdict):
    flags = Counter(verdict["guard_checks"])
    keyed = {(row["vehicle"], row["reserved_s"]): row for row in data["road_events"]}
    seen = set()
    for moved in data["linked_release_events"]:
        key = moved["vehicle"], moved["admitted_s"]
        entry = keyed.get(key)
        if (key in seen or not entry or entry["road"] != moved["origin_road"]
                or not math.isclose(entry["node_ready_s"], moved["ready_s"], abs_tol=EPS)
                or not moved["ready_s"] <= moved["hold_start_s"] <= moved["admitted_s"]):
            flags["linked_release_log"] += 1
        seen.add(key)
    if data["unresolved_link_claims"] or data["unresolved_link_holds"]:
        flags["unfinished_link_claim_or_hold"] += 1
    verdict.update(guard_checks=dict(flags), passed=not (flags or verdict["error_counts"]))


def run(scenario, seed, reference, plan):
    stem = f"{scenario}_{seed}"
    path = HERE / "runs" / f"{stem}.json.gz"
    if not path.exists():
        with (HERE / "logs" / f"{stem}.log").open("a", encoding="utf8") as log:
            subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(HERE / "linked_release.py"),
                 str(seed), scenario, str(path)],
                stdout=log, stderr=subprocess.STDOUT, check=True,
            )
    data = read_archive(path)
    assert data["method"] == METHOD and data["study_sha256"] == plan["implementation"]
    assert data["allocation_weights"] == reference["allocation_weights"]
    assert data["road_scenario"] == reference["road_scenario"] and data["stage"] == reference["stage"]
    assert all(data[key] == reference[key] for key in (*FIELDS, "challenge", "config_sha256", "payload_fraction"))
    verdict = review(path, data)
    validate_holds(data, verdict)
    audit_path = HERE / "replay" / f"{stem}_audit.json"
    write_json(audit_path, verdict)
    row = diagnostics(data, verdict)
    row.update(run_sha256=hash_file(path), audit_sha256=hash_file(audit_path))
    return row


MEASURES = ("coal_tons", "spoil_tons", "total_tons", "loading_wait_truck_min", "traffic_wait_truck_min",
            "total_wait_truck_min", "road_wait_071_truck_min", "road_wait_110_truck_min",
            "spillback_to_110_truck_min", "spillback_to_071_truck_min", "longest_spillback_to_110_min",
            "guarded_loader_jobs", "guarded_loader_idle_min", "returned", "min_swap_arrival_soc",
            "min_home_soc")


def summarize_case(rows, base):
    reference = {row["seed"]: row for row in base}
    summary = aggregate(rows)
    summary["means"].update({key: mean(row[key] for row in rows) for key in MEASURES})
    summary["min_swap_arrival_soc"] = min(row["min_swap_arrival_soc"] for row in rows)
    summary["min_home_soc"] = min(row["min_home_soc"] for row in rows)
    summary["paired_deltas"] = [
        {"seed": row["seed"], **{key: row[key] - reference[row["seed"]][key] for key in MEASURES}}
        for row in rows
    ]
    return summary


def main():
    protocol = read_json(HERE.parent / "experiment_protocol_20261023" / "protocol.json")
    previous = read_json(PREVIOUS / "plan.json")
    archive = read_json(PREVIOUS / "results.json")
    seeds = previous["independent_seeds"]
    assert archive["independent_executed"] and seeds == protocol["validation_seeds"][1:]
    assert previous["noise"] == protocol["joint_noise_spec"] and previous["resources"] == protocol["resources"]
    assert previous["implementation"] == hash_file(PREVIOUS / "refinement.py")
    assert FLOOR == PARAM["home_soc_floor"] == PARAM["swap_arrival_soc_floor"] == 19.
    bases, refs, sources = {}, {}, {}
    for scenario in CASES:
        bases[scenario] = []
        assert [row["seed"] for row in archive["independent"][scenario]["rows"]] == seeds
        for row in archive["independent"][scenario]["rows"]:
            seed = row["seed"]
            stem = f"{scenario}_{seed}"
            path = PREVIOUS / "independent" / f"{stem}.json.gz"
            audit_path = PREVIOUS / "independent" / f"{stem}_audit.json"
            assert hash_file(path) == row["run_sha256"] and hash_file(audit_path) == row["audit_sha256"]
            data, audit = read_archive(path), read_json(audit_path)
            assert audit["passed"] and data["kpi"]["returned"] == 100 and data["seed"] == seed
            assert data["study_sha256"] == previous["implementation"] and data["parameters"] == PARAM
            assert data["challenge"] == row["challenge"] and data["challenge"]["name"] == scenario
            refs[scenario, seed] = {key: data[key] for key in
                                    (*FIELDS, "challenge", "allocation_weights", "config_sha256",
                                     "road_scenario", "stage", "payload_fraction")}
            bases[scenario].append(diagnostics(data, audit))
            sources[stem] = {key: row[key] for key in ("run_sha256", "audit_sha256")}
    plan = {"seeds": seeds, "scenarios": CASES, "resources": previous["resources"], "noise": previous["noise"],
            "archive_sources": sources, "archive_summary_sha256": hash_file(PREVIOUS / "results.json"),
            "implementation": hash_file(HERE / "linked_release.py"), "driver": hash_file(HERE / "run_linked.py"),
            "hold_s": MAX_HOLD_S, "supply_hold_s": SUPPLY_HOLD_S, "priority_shovels": sorted(TARGET_LOADERS)}
    frozen = HERE / "plan.json"
    if frozen.exists():
        assert read_json(frozen) == {**plan, "scenarios": list(CASES)}
    else:
        write_json(frozen, plan)
    for name in ("runs", "replay", "logs"):
        (HERE / name).mkdir(exist_ok=True)
    install_hold_replay()
    all_rows = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {pool.submit(run, arm, seed, ref, plan): (arm, seed) for (arm, seed), ref in refs.items()}
        for job in as_completed(jobs):
            row = job.result()
            all_rows.append(row)
            write_json(HERE / "progress.json", all_rows)
            print(jobs[job], *(round(row[key], 2) for key in (
                "coal_tons", "spoil_tons", "spillback_to_110_truck_min", "total_wait_truck_min",
                "returned")), row["audit_passed"], flush=True)
    output = {}
    for scenario in CASES:
        rows = sorted((r for r in all_rows if r["challenge"]["name"] == scenario), key=lambda r: r["seed"])
        output[scenario] = {"reference": summarize_case(bases[scenario], bases[scenario]),
                            "linked": summarize_case(rows, bases[scenario])}
    write_json(HERE / "results.json", output)


if __name__ == "__main__":
    main()

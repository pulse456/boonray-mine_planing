"""Run only the two new incident-gated policies, with immutable paired references."""

from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
import argparse
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "research_facility_incident_20261130"
sys.path.insert(0, str(PREVIOUS))
import campaign as frozen

read, sha, write = frozen.read, frozen.sha, frozen.write
STAGES = ("station_calendar", "preventive_review")
REFERENCES = ("ss_ambc", "forward_r14")
STATION = frozen.INCIDENTS[1]


def public_gate(now, recovery_min):
    return STATION if STATION.start <= now < STATION.end + recovery_min else None


def validate_references(protocol):
    prior_path = PREVIOUS / "design.json"
    prior = read(prior_path)
    for field, expected in (
        ("seeds", protocol["paired_seeds"]), ("resources", protocol["resources"]),
        ("noise", protocol["joint_noise_spec"]), ("parent_model_sha256", frozen.ENGINE.table_hash),
        ("incidents", [asdict(incident) for incident in frozen.INCIDENTS]),
        ("implementation_sha256", sha(PREVIOUS / "campaign.py")),
    ):
        if prior[field] != expected:
            raise ValueError(f"Incompatible facility outage comparison: {field}")
    _, forward_config = frozen.selection_data()
    for method in REFERENCES:
        for seed in prior["seeds"]:
            stem = f"{method}_{seed}"
            fault_result = PREVIOUS / "runs" / f"{stem}.json"
            fault = read(fault_result)
            ref = prior["archive"][stem]
            normal = read(ref["result"])
            assert fault["paired_seed"] == seed and normal["parameters"]["seed"] == seed
            assert fault["case"] == normal["case"] == "mixed"
            assert fault["audit"]["passed"] and fault["outage_audit"]["passed"] and normal["audit"]["passed"]
            assert fault["design_sha256"] == sha(prior_path)
            assert fault["incidents"] == prior["incidents"]
            for row in (normal, fault):
                assert row.get("parent_model_sha256", row["model_sha256"]) == prior["parent_model_sha256"]
                assert row["joint_noise_spec"] == prior["noise"]
                assert all(row["parameters"][k] == v for k, v in prior["resources"].items())
                assert row["kpi"]["scenario"]["swap_arrival_safety_soc_pct"] == 19.
                assert row["kpi"]["scenario"]["return_reserve_soc_pct"] == 19.
            assert fault["parameters"]["policy_config_sha256"] == normal["parameters"]["policy_config_sha256"]
            if method == "forward_r14":
                from frozen_engine import hash_payload
                assert fault["parameters"]["policy_config_sha256"] == hash_payload(dict(frozen.ENGINE.d3qn, **forward_config))
            assert sha(fault["replay_file"]) == fault["replay_sha256"]
            assert sha(ref["replay"]) == ref["replay_sha256"] == normal["replay_sha256"]
    return prior


def execute(stage, seed, resources, probe=False):
    import frozen_engine
    from joint_fields import SPEC
    from policy import RECOVERY_MIN, policy
    from replay_io import save
    from src.independent_audit import audit_serialized_log
    import tuned_dispatch

    name = f"{stage}_{seed}"
    design_sha = None if probe else sha(HERE / "design.json")
    directory = HERE / "engineering" if probe else HERE
    result_path = directory / "runs" / f"{name}.json"
    replay = directory / "replays" / f"{name}.json.gz"
    if result_path.is_file():
        previous = read(result_path)
        assert previous["design_sha256"] == design_sha and sha(replay) == previous["replay_sha256"]
        return previous
    created = []
    fault_class = frozen.fault_simulator(frozen_engine.FACADE.SmallScaleSimulator)

    class RecoverySimulator(fault_class):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

        def observed_swap_recovery(self):
            return public_gate(self.observed_time, RECOVERY_MIN)

    chosen, _ = frozen.selection_data()
    parent = tuned_dispatch.policy(chosen["method"])
    extension = policy(parent, preventive=stage == STAGES[1])
    class CapturePolicy(extension):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    original_simulator, original_policy = frozen_engine.FACADE.SmallScaleSimulator, frozen_engine.EnhancedD3QN
    try:
        frozen_engine.FACADE.SmallScaleSimulator = RecoverySimulator
        frozen_engine.EnhancedD3QN = CapturePolicy
        result = frozen.ENGINE.run("ss_d3qn_b", seed=seed, config_override=chosen["config"],
                                   include_log=True, **resources)
    finally:
        frozen_engine.FACADE.SmallScaleSimulator = original_simulator
        frozen_engine.EnhancedD3QN = original_policy
    simulator, dispatcher = created
    log = result.pop("replay_log")
    verdict = audit_serialized_log(log, frozen.ENGINE.network, transport_reserve_soc_pct=21.5808,
                                   swap_arrival_soc_pct=19.)
    assert verdict == result["audit"]
    assert all(log["scenario"].get(k) == v for k, v in SPEC.items())
    assert log["scenario"]["return_reserve_soc_pct"] == log["scenario"]["swap_arrival_safety_soc_pct"] == 19.
    log["shared_facility_incidents"] = [asdict(o) for o in frozen.INCIDENTS]
    log["private_outage_impacts"] = simulator.outage_impacts
    log["new_policy_counters"] = dict(dispatcher.recovery_counts)
    log["preventive_candidate_reviews"] = dispatcher.recovery_changes
    assert log["new_policy_counters"].get("active_batches", 0) > 0
    assert all(STATION.start <= row["time"] < STATION.end + RECOVERY_MIN
               for row in dispatcher.recovery_changes)
    blocked = [reservation for reservation in log["reservations"] for event in frozen.INCIDENTS
               if reservation["resource_id"] == event.resource and event.start <= reservation["start"] < event.end]
    replay.parent.mkdir(parents=True, exist_ok=True)
    save(replay, log)
    result.update(method=stage, label=stage, paired_seed=seed, case="mixed",
                  incidents=log["shared_facility_incidents"], outage_audit={"passed": not blocked, "illegal_service_starts": blocked},
                  recovery_counters=log["new_policy_counters"], preventive_candidate_reviews=dispatcher.recovery_changes,
                  replay_file=str(replay), replay_sha256=sha(replay), design_sha256=design_sha,
                  information_condition="Public repair interval at onset, point forecasts and declared bounds, shared execution guards.")
    write(result_path, result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--stage", choices=STAGES, action="append")
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    frozen.initialize()
    from policy import RECOVERY_MIN, offered_slots
    from frozen_engine import hash_payload
    protocol = read(frozen.PROTOCOL / "protocol.json")
    assert offered_slots(([369., 380.], 374.), 360., 3, 371., 6.6, 60.75) == [374., 380.6, 441.35]
    assert public_gate(346.999, RECOVERY_MIN) is None
    assert public_gate(347., RECOVERY_MIN) == STATION and public_gate(494., RECOVERY_MIN) is None
    chosen, _ = frozen.selection_data()
    prior = validate_references(protocol)
    config_hash = hash_payload(dict(frozen.ENGINE.d3qn, **chosen["config"]))
    assert all(prior["archive"][f"ss_ambc_{seed}"]["parameters"]["policy_config_sha256"] == config_hash
               for seed in prior["seeds"])
    design = {key: prior[key] for key in ("seeds", "resources", "noise", "incidents", "parent_model_sha256")}
    design.update(
        stages=list(STAGES), reference_methods=list(REFERENCES), active_window=[STATION.start, STATION.end + RECOVERY_MIN],
        no_fault_counterfactual="Unchanged SS-AMBC because the added policy is inactive without an observed swap-station outage.",
        prior_design_sha256=sha(PREVIOUS / "design.json"), prior_analysis_sha256=sha(PREVIOUS / "analysis.json"),
        sources={str(p): sha(p) for p in (HERE / "policy.py", Path(__file__))},
        frozen_ss_config_sha256=config_hash,
    )
    path = HERE / "design.json"
    if path.exists():
        assert read(path) == design
    elif not args.probe:
        write(path, design)
    print("Verified 40 fault references and 40 no-fault references.", flush=True)
    if args.probe:
        r = execute(STAGES[1], protocol["validation_seeds"][0], dict(design["resources"], shift_min=520), probe=True)
        print("Engineering probe", r["audit"]["passed"], r["outage_audit"]["passed"], r["recovery_counters"], flush=True)
        return
    stages = args.stage or STAGES
    with ProcessPoolExecutor(max_workers=args.workers, initializer=frozen.initialize) as pool:
        for stage in stages:
            jobs = {pool.submit(execute, stage, seed, design["resources"]): seed for seed in design["seeds"]}
            for job in as_completed(jobs):
                result = job.result()
                print(stage, jobs[job], result["kpi"]["total_tons"], result["audit"]["passed"],
                      result["outage_audit"]["passed"], result["elapsed_seconds"], flush=True)


if __name__ == "__main__":
    main()

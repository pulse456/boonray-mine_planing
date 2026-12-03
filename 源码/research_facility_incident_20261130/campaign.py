"""Paired facility outages on the archived mixed-case operating model."""
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass
import hashlib
from itertools import product
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
THESIS = Path("D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文")
PROTOCOL = ROOT / "experiment_protocol_20261023"
JOINT = ROOT / "mine_operations_v12_joint_20261021"
FINAL = ROOT / "mine_operations_v27_memo_refine_20261023"
FORWARD = ROOT / "mine_operations_v21_production_20261022"
FINAL_ARCHIVE = THESIS / "SSAMBCB固定种子分工况优化_20261023/实验归档_精确记忆实现"
FORWARD_ARCHIVE = THESIS / "煤剥混合生产优先与任务延续改进_20261022/实验归档/r14"
METHODS = ("ss_ambc", "fixed_1min", "forward_r14")


@dataclass(frozen=True)
class Incident:
    name: str
    resource: str
    start: float
    end: float


INCIDENTS = (
    Incident("coal_receiver_outage", "FAC_021", 145., 180.),
    Incident("swap_station_outage", "FAC_027", 347., 374.),
)
WINDOW_MIN = 15
RECOVERY_FRACTION = .9
ENGINE = None


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def sha(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".partial")
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8")
    temp.replace(path)


def initialize():
    global ENGINE
    for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ[key] = "1"
    sys.path[:0] = [str(path) for path in [
        FINAL, FORWARD, ROOT / "mine_operations_v20_consistent_20261021",
        ROOT / "mine_operations_v19_intent_20261021", ROOT / "mine_operations_v18_fair_chain_20261021",
        ROOT / "mine_operations_v17_mixed_chain_20261021", ROOT / "mine_operations_v16_six_20261021",
        JOINT / "mixed", JOINT, PROTOCOL,
    ]]
    from joint_engine import OperatingEngine
    ENGINE = OperatingEngine()


def wait_for_outage(service_start, now, incident, executed=False):
    if ((executed or now >= incident.start)
            and incident.start <= service_start < incident.end):
        return incident.end
    return service_start


def fault_simulator(frozen_simulator):
    by_resource = {o.resource: o for o in INCIDENTS}

    class SharedFaultSimulator(frozen_simulator):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.outage_impacts = []

        def resource_service_start(self, resource_id, ready_at, service_duration, *, record=False, entity_id=""):
            start = super().resource_service_start(resource_id, ready_at, service_duration,
                                                   record=record, entity_id=entity_id)
            incident = by_resource.get(resource_id)
            if incident is None:
                return start
            # Physical reservations are private. The public calendar receives
            # the affected interval only after the simulator clock reaches onset.
            allowed = wait_for_outage(start, self.observed_time, incident, record)
            if record and allowed > start:
                self.outage_impacts.append({
                    "event": incident.name, "resource": resource_id, "vehicle": entity_id,
                    "old_service_start": start, "service_start": allowed,
                })
            return allowed

        def forecast_finish(self, resource_id, now):
            end = super().forecast_finish(resource_id, now)
            incident = by_resource.get(resource_id)
            return wait_for_outage(end, self.observed_time, incident) if incident else end

        def public_station_state(self, station):
            packs, end = super().public_station_state(station)
            incident = by_resource.get(station.station_id)
            if incident and incident.start <= self.observed_time < incident.end:
                end = max(end, incident.end)
            return packs, end

    return SharedFaultSimulator


def selection_data():
    chosen = read(FINAL_ARCHIVE / "mixed/selection.json")["candidate"]
    assert chosen["id"] == "L2"
    forward = read(JOINT / "results/selection.json")["mixed"]["ss_d3qn_b"]["config"]
    return chosen, forward


def references(protocol):
    from archived_comparison import baseline
    fixed = {row["seed"]: row for row in baseline("mixed", "fixed_1min")}
    fixed_rows = {row["parameters"]["seed"]: row
                  for row in read(next(iter(fixed.values()))["source"])["runs"] if row["label"] == "fixed_1min"}
    assert set(fixed_rows) == set(protocol["paired_seeds"])
    chosen, forward = selection_data()
    final_seeds = read(FINAL_ARCHIVE / "mixed/formal_freeze.json")
    assert final_seeds["selection_sha256"] == sha(FINAL_ARCHIVE / "mixed/selection.json")
    assert final_seeds["seeds"] == protocol["paired_seeds"]
    frozen = read(FINAL_ARCHIVE / "mixed/design.json")
    for filename, checksum in frozen["sources"].items():
        assert sha(filename) == checksum, filename
    forward_design = read(FORWARD_ARCHIVE / "design.json")
    assert forward_design["spec"]["version"] == "production-continuity-v4-r14"
    for filename, checksum in forward_design["new_sources"].items():
        assert sha(FORWARD / filename) == checksum, filename
    assert read(FORWARD_ARCHIVE / "comparison.json")["complete_20"]
    source = {}
    for seed in protocol["paired_seeds"]:
        row = fixed_rows[seed]
        entry = fixed[seed]
        assert row["parameters_sha256"] == entry["parameters_sha256"]
        assert row["replay_sha256"] == entry["replay_sha256"]
        native = dict(ENGINE.fixed, batch_window_min=1., max_batch_size=20)
        from frozen_engine import hash_payload
        assert row["parameters"]["policy_config_sha256"] == hash_payload(native)
        model = ENGINE.table_hash
        configs = {
            "fixed_1min": (row, entry["replay"], entry["source"]),
            "ss_ambc": (read(FINAL_ARCHIVE / f"mixed/formal/L2_{seed}.json"),
                        FINAL_ARCHIVE / f"mixed/replays/formal_L2_{seed}.json.gz",
                        FINAL_ARCHIVE / f"mixed/formal/L2_{seed}.json"),
            "forward_r14": (read(FORWARD_ARCHIVE / f"formal/{seed}.json"),
                             FORWARD_ARCHIVE / f"replays/formal_{seed}.json.gz",
                             FORWARD_ARCHIVE / f"formal/{seed}.json"),
        }
        assert configs["ss_ambc"][0]["config"] == chosen["config"]
        assert configs["ss_ambc"][0]["parameters"]["method_parameters"] == chosen["method"]
        assert configs["forward_r14"][0]["parameters"]["chain_method_spec"] == forward_design["spec"]
        assert configs["forward_r14"][0]["parameters"]["policy_config_sha256"] == hash_payload(dict(ENGINE.d3qn, **forward))
        assert configs["ss_ambc"][0]["parameters"]["policy_config_sha256"] == hash_payload(dict(ENGINE.d3qn, **chosen["config"]))
        for method, (r, replay, path) in configs.items():
            assert r["case"] == "mixed" and r["parent_model_sha256"] == model
            assert r["joint_noise_spec"] == protocol["joint_noise_spec"]
            assert r["parameters"]["seed"] == seed and r["audit"]["passed"]
            assert all(r["parameters"][k] == v for k, v in protocol["resources"].items())
            assert all(r["kpi"]["scenario"][k] == v for k, v in protocol["joint_noise_spec"].items())
            assert r["kpi"]["scenario"]["return_reserve_soc_pct"] == r["kpi"]["scenario"]["swap_arrival_safety_soc_pct"] == 19.
            assert sha(replay) == r["replay_sha256"]
            source[f"{method}_{seed}"] = {"result": str(path), "replay": str(replay),
                                         "replay_sha256": r["replay_sha256"], "parameters": r["parameters"]}
    return source


def execute(method, seed, resources):
    from frozen_engine import FACADE
    import frozen_engine
    from joint_fields import SPEC
    from replay_io import save
    from src.independent_audit import audit_serialized_log
    import tuned_dispatch
    from revision14_dispatch import ProductionContinuityMCF

    path = HERE / f"runs/{method}_{seed}.json"
    replay = HERE / f"replays/{method}_{seed}.json.gz"
    if path.exists():
        previous = read(path)
        assert previous["design_sha256"] == sha(HERE / "design.json")
        assert sha(replay) == previous["replay_sha256"]
        return previous
    chosen, forward = selection_data()
    sim_class = FACADE.SmallScaleSimulator
    old_policy = frozen_engine.EnhancedD3QN
    FACADE.SmallScaleSimulator = fault_simulator(sim_class)
    created = []
    simulator = FACADE.SmallScaleSimulator
    original_init = simulator.__init__

    def capture(sim, *args, **kwargs):
        original_init(sim, *args, **kwargs)
        created.append(sim)

    simulator.__init__ = capture
    try:
        if method == "fixed_1min":
            native, config = "fixed_0p050", {"batch_window_min": 1., "max_batch_size": 20}
        else:
            native = "ss_d3qn_b"
            if method == "ss_ambc":
                config = chosen["config"]
                frozen_engine.EnhancedD3QN = tuned_dispatch.policy(chosen["method"])
            else:
                config = forward
                frozen_engine.EnhancedD3QN = ProductionContinuityMCF
        result = ENGINE.run(native, seed=seed, config_override=config, include_log=True, **resources)
    finally:
        FACADE.SmallScaleSimulator = sim_class
        frozen_engine.EnhancedD3QN = old_policy
    simulator, = created
    log = result.pop("replay_log")
    verdict = audit_serialized_log(log, ENGINE.network, transport_reserve_soc_pct=21.5808, swap_arrival_soc_pct=19.)
    assert result["audit"] == verdict
    assert all(log["scenario"].get(k) == v for k, v in SPEC.items())
    assert log["scenario"]["return_reserve_soc_pct"] == log["scenario"]["swap_arrival_safety_soc_pct"] == 19.
    blocked_starts = []
    for reservation in log["reservations"]:
        for event in INCIDENTS:
            if reservation["resource_id"] == event.resource and event.start <= reservation["start"] < event.end:
                blocked_starts.append(reservation)
    result["outage_audit"] = {"passed": not blocked_starts, "illegal_service_starts": blocked_starts}
    log["shared_facility_incidents"] = [asdict(o) for o in INCIDENTS]
    log["private_outage_impacts"] = simulator.outage_impacts
    replay.parent.mkdir(exist_ok=True)
    save(replay, log)
    result.update(method=method, paired_seed=seed, label=method, case="mixed", incidents=log["shared_facility_incidents"],
                  information_condition="Outages are visible from onset with known repair completion. Future routine draws stay private.",
                  replay_file=str(replay), replay_sha256=sha(replay), design_sha256=sha(HERE / "design.json"))
    write(path, result)
    return result


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=10)
    args = parser.parse_args()
    initialize()
    protocol = read(PROTOCOL / "protocol.json")
    assert INCIDENTS[0].start != INCIDENTS[1].start
    assert wait_for_outage(150., 144., INCIDENTS[0]) == 150.
    assert wait_for_outage(150., 144., INCIDENTS[0], True) == 180.
    assert wait_for_outage(150., 145., INCIDENTS[0]) == 180.
    assert wait_for_outage(144.9, 145., INCIDENTS[0], True) == 144.9
    archive = references(protocol)
    assert set(ENGINE.network.facilities) >= {o.resource for o in INCIDENTS}
    design = {
        "seeds": protocol["paired_seeds"], "resources": protocol["resources"], "noise": protocol["joint_noise_spec"],
        "incidents": [asdict(o) for o in INCIDENTS], "recovery_window_min": WINDOW_MIN,
        "recovery_rate_fraction": RECOVERY_FRACTION, "recovery_consecutive_windows": 2,
        "parent_model_sha256": ENGINE.table_hash, "implementation_sha256": sha(Path(__file__)),
        "archive": archive, "normal_jobs_reused": len(archive),
    }
    if (HERE / "design.json").exists():
        assert design == read(HERE / "design.json")
    else:
        write(HERE / "design.json", design)
    tasks = list(product(design["seeds"], METHODS))
    print("Verified archived no-fault runs", len(archive), "new facility outage runs", len(tasks), flush=True)
    completed = []
    with ProcessPoolExecutor(max_workers=args.workers, initializer=initialize) as pool:
        pending = {pool.submit(execute, method, seed, design["resources"]): (method, seed) for seed, method in tasks}
        for job in as_completed(pending):
            r = job.result()
            method, seed = pending[job]
            item = dict(method=method, seed=seed, tons=r["kpi"]["total_tons"],
                        audit=r["audit"]["passed"], outage_audit=r["outage_audit"]["passed"],
                        seconds=r["elapsed_seconds"])
            completed.append(item)
            write(HERE / "progress.json", completed)
            print(item, flush=True)
    assert len(completed) == len(tasks)


if __name__ == "__main__":
    main()

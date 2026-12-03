"""Verify archived pairs and run only the two ordinary-road ETA variants."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from statistics import mean
from time import perf_counter
import argparse
import gzip
import importlib.util
import json
import subprocess
import sys

import ortools

import dispatch
from dispatch import ArrivalDispatch, BASE, HERE
from selective import road_setup, ARM, SOURCE, SETTINGS, SAFETY, PARAM
from selective import PLATOON_CAP, OPPOSITE_LIMIT, HOLD_LIMIT, hash_file
archived_driver = importlib.util.spec_from_file_location("ordinary_selective_driver",BASE/"run_study.py")
driver = importlib.util.module_from_spec(archived_driver)
archived_driver.loader.exec_module(driver)
CHECK_FIELDS = driver.CHECK_FIELDS
install_hold_replay,review,read_archive,write_json = (
    driver.install_hold_replay,driver.review,driver.read_archive,driver.write_json)
from microbatch import CYCLE
sys.path.insert(0, str(CYCLE))
from analyze import measure, distribution

METHODS = ("eta_mcf", "eta_cpsat")
KPI = ("coal_tons", "spoil_tons", "total_tons", "loading_wait_truck_min", "unloading_wait_truck_min",
       "swap_wait_truck_min", "traffic_wait_truck_min", "dispatch_hold_truck_min", "total_wait_truck_min",
       "empty_km", "returned", "min_home_soc", "min_swap_arrival_soc", "return_margin_min",
       "completed_trips", "swaps", "early_return_before_last_hour", "preload_canceled")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def paths():
    for name in ("runs", "logs", "replay"):
        (HERE/name).mkdir(exist_ok=True)


def verify():
    paths()
    protocol = read(HERE.parent/"experiment_protocol_20261023"/"protocol.json")
    archive = read(BASE/"results.json")
    baseline = archive["selective"]
    original = read(BASE/"plan.json")
    assert original["seeds"] == protocol["exploration_seeds"]
    assert original["noise"] == protocol["joint_noise_spec"] and original["resources"] == protocol["resources"]
    assert original["road_scenario"] == "ordinary" and not original["noise"]["risk_events"]
    assert original["implementation"] == hash_file(BASE/"selective.py") and original["guard_source"] == hash_file(SOURCE)
    pointers, refs = {}, {}
    for seed in original["seeds"]:
        stem = f"selective_{seed}"
        path, replay = BASE/"runs"/f"{stem}.json.gz", BASE/"replay"/f"{stem}.json"
        source = archive["sources"][stem]
        assert hash_file(path) == source["run_sha256"] and hash_file(replay) == source["audit_sha256"]
        data = read_archive(path)
        assert read(replay)["passed"] and data["kpi"]["returned"] == data["trucks"] == 100
        assert data["parameters"] == PARAM and PARAM["home_soc_floor"] == PARAM["swap_arrival_soc_floor"] == 19.
        assert data["shift_min"] == 1260 and data["case"] == "mixed" and data["seed"] == seed
        assert data["method"] == "selective" and data["road_scenario"] == "ordinary"
        assert not data["zone_entries"] and not data["manifest"]["blocks"]
        assert all(not z["narrow"] for z in data["manifest"]["traffic_roads"])
        assert data["parameters"]["uncertainty"]["risk_events"] == []
        refs[seed] = {k:data[k] for k in (*CHECK_FIELDS, "payload_fraction", "config_sha256",
                                         "case_definition", "traffic_mode", "run_config", "road_scenario")}
        pointers[str(seed)] = dict(run=str(path), replay=str(replay), **source)
    plan = dict(seeds=original["seeds"], resources=original["resources"], noise=original["noise"],
                archives=pointers, ortools=ortools.__version__,
                parameters={k:getattr(dispatch,k) for k in (
                    "WINDOW_S","EXTERNAL_WEIGHT","EXTERNAL_CAP_S","MIN_WAIT_SAVING_S",
                    "ETA_SHIFT_FRACTION","CP_TIME_S","CP_DETERMINISTIC")},
                scripts={p.name:hash_file(p) for p in (HERE/"dispatch.py",Path(__file__))})
    path = HERE/"plan.json"
    if path.is_file():
        assert read(path) == plan
    else:
        write_json(path,plan)
    return baseline, refs, plan


def simulate(method,seed,path):
    if path.exists():
        raise FileExistsError(path)
    net, blocks, refuges = road_setup("ordinary")
    sim = ArrivalDispatch(net,blocks,refuges,ARM,seed=seed,trucks=100,payload_fraction=1,
                          case="mixed",shift_min=1260,solver=method)
    clock = perf_counter()
    data = sim.run()
    elapsed = perf_counter()-clock
    manifest = {"edges":list(net.edges.values()), "traffic_roads":[r.__dict__ for r in net.roads],
                "facilities":list(net.fac.values()), "blocks":blocks, "refuges":refuges, "arm":ARM,
                "platoon_cap":PLATOON_CAP, "opposite_wait_gate_s":OPPOSITE_LIMIT, "hold_max_s":HOLD_LIMIT,
                "junctions":sorted(net.junctions), "source":net.source_sha}
    data.update(method=method,road_scenario="ordinary",arm=ARM,stage="full",manifest=manifest,
                zone_entries=sim.engine.entries,launch_schedule_s=sim.launch,run_config={"narrow_m":300},
                stage_settings=SETTINGS,guard_log=sim.guard_log,guard_counts=dict(sim.guard_counts),
                canceled_loading=sim.canceled_loading,guard_assumptions=SAFETY,config_sha256=hash_file(SOURCE),
                study_sha256=hash_file(HERE/"dispatch.py"),entrypoint_sha256=hash_file(Path(__file__)),
                assignment=dict(sim.assignment_counts),batch_log=sim.batch_log,gating=dict(sim.gate_counts),
                wait_estimates=sim.wait_estimates,release_log=sim.releases,microbatch_hold=sim.hold_events,
                remaining_dispatch=len(sim.pending_dispatch),allocation_solve_log=sim.solve_log,
                dispatch_release_times=sim.release_times,diversions=sim.diversion_log,whole_runtime_s=elapsed)
    tmp = path.with_suffix(".partial")
    with gzip.open(tmp,"wt",encoding="utf8",compresslevel=3) as f:
        json.dump(data,f,ensure_ascii=False,separators=(",",":"))
    tmp.replace(path)
    print(method,seed,data["kpi"]["total_tons"],data["kpi"]["returned"],flush=True)


def summarize(data, verdict):
    out,waits = measure(data,verdict)
    dispatch_hold = sum((x["release_s"]-x["ready_s"])/60 for x in data["microbatch_hold"])
    out.update(seed=data["seed"],dispatch_hold_truck_min=dispatch_hold,
               total_wait_truck_min=dispatch_hold+sum(out[k] for k in (
                   "loading_wait_truck_min","unloading_wait_truck_min","swap_wait_truck_min",
                   "traffic_wait_truck_min","planned_launch_hold_truck_min")),
               assignment=data["assignment"],gating=data["gating"],whole_runtime_s=data["whole_runtime_s"])
    out["wait_distributions"] = {k:distribution(x) for k,x in waits.items()}
    by_loader = defaultdict(list)
    for x in data["services"]:
        if x["kind"] == "loading":
            by_loader[x["resource"]].append((x["start_s"]-x["queue_enter_s"])/60)
    out["per_loader"] = {k:dict(count=len(v),total=sum(v),**distribution(v)) for k,v in sorted(by_loader.items())}
    diversion = data["diversions"]
    out["diversion_count"] = len(diversion)
    out["diversions"] = [
        dict(material=m,src=s,dst=d,count=n)
        for (m,s,d),n in Counter((x["material"],x["origin"],x["alternative"]) for x in diversion).most_common()]
    calls = data["allocation_solve_log"]
    releases = data["dispatch_release_times"]
    out["solve"] = dict(call_count=len(calls), statuses=dict(Counter(x["status"] for x in calls)),
                         sum_ms=sum(x["milliseconds"] for x in calls),
                         native_sum_ms=sum(x["native_ms"] for x in calls),
                         batch_size=mean(x["batch_n"] for x in calls) if calls else 0,
                         per_call=distribution([x["milliseconds"] for x in calls]),
                         release_count=len(releases),release_sum_ms=sum(x["milliseconds"] for x in releases),
                         per_release=distribution([x["milliseconds"] for x in releases]))
    return out


def inspect_new(method,seed,refs,plan):
    stem = f"{method}_{seed}"
    path = HERE/"runs"/f"{stem}.json.gz"
    if not path.is_file():
        with (HERE/"logs"/f"{stem}.log").open("a",encoding="utf8") as log:
            subprocess.run([sys.executable,"-B","-X","utf8",str(Path(__file__)),"simulate",method,str(seed),str(path)],
                           stdout=log,stderr=subprocess.STDOUT,check=True)
    data = read_archive(path)
    assert data["seed"] == seed and data["method"] == method
    assert data["study_sha256"] == plan["scripts"]["dispatch.py"]
    assert data["entrypoint_sha256"] == plan["scripts"][Path(__file__).name]
    assert all(data[k] == value for k,value in refs[seed].items())
    assert not data["zone_entries"] and not data["manifest"]["blocks"]
    verdict = review(path,data)
    if data["remaining_dispatch"]:
        verdict["guard_checks"]["pending_dispatch"] = data["remaining_dispatch"]
        verdict["passed"] = False
    audit = HERE/"replay"/f"{stem}.json"
    write_json(audit,verdict)
    out = summarize(data,verdict)
    out.update(run_path=str(path),run_sha256=hash_file(path),audit_path=str(audit),audit_sha256=hash_file(audit))
    print(method,seed,out["total_tons"],out["returned"],out["audit_passed"],out["solve"],flush=True)
    return out


def output_case(rows,baseline):
    control = {r["seed"]:r for r in baseline["rows"]}
    summary = dict(rows=rows,means={k:mean(r[k] for r in rows) for k in KPI},
                   audit_passes=sum(r["audit_passed"] for r in rows),
                   min_home_soc=min(r["min_home_soc"] for r in rows),
                   min_swap_arrival_soc=min(r["min_swap_arrival_soc"] for r in rows))
    summary["versus_archive"] = [
        dict(seed=r["seed"], **{k:r[k]-control[r["seed"]][k] for k in KPI}) for r in rows]
    return summary


def run_campaign(stage,workers):
    baseline,refs,plan = verify()
    install_hold_replay()
    print("Verified all three paired ordinary-road archives.",flush=True)
    result = {"selective":baseline}
    for method in METHODS:
        if stage == "mcf" and method == "eta_cpsat":
            break
        with ThreadPoolExecutor(max_workers=workers) as executor:
            tasks = [executor.submit(inspect_new,method,s,refs,plan) for s in plan["seeds"]]
            rows = sorted((f.result() for f in as_completed(tasks)),key=lambda r:r["seed"])
        result[method] = output_case(rows,baseline)
        if method == "eta_cpsat":
            result[method]["versus_eta_mcf"] = output_case(rows,result["eta_mcf"])["versus_archive"]
        write_json(HERE/"results.json",result)


def unit_checks():
    from immediate import Choice

    empty = dict(etas=[],finishes=[],initial_cursor=0.)
    assert dispatch.insertion_delay(empty,5.,3.,60.) == 0.
    c = dict(etas=[10.,12.,40.],finishes=[15.,20.,45.],initial_cursor=0.)
    assert dispatch.insertion_delay(c,8.,5.,60.) == 6.
    incumbent = (100.,600.,0.,0.,60.)
    candidate = (50.,595.,0.,0.,20.)
    assert dispatch.candidate_improves(incumbent,candidate,incumbent,candidate,False)
    assert not dispatch.candidate_improves(incumbent,(50.,605.,0.,0.,20.),incumbent,candidate,False)
    a = Choice("a",("transport","L1","D1"),1.,"L1",10.,5.)
    b = Choice("b",("transport","L2","D1"),1.,"L2",10.,5.)
    alternate = Choice("b",("transport","L2","D2"),2.,"L2",10.,5.)
    groups = dict(a=[a],b=[b,alternate])
    schedules = {(c.vid,c.key):((c.resource,10.,5.),(c.key[2],25.,5.)) for g in groups.values() for c in g}
    sol,status,_ = dispatch.optimize_cp(groups,schedules,0.,3600.)
    assert status == "OPTIMAL" and sol == {"a":a,"b":alternate}, (sol,status)
    print("FIFO, material protection and overlapping-dump fixture passed.",flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command",required=True)
    commands.add_parser("check")
    a = commands.add_parser("run")
    a.add_argument("--stage",choices=("mcf","all"),default="all")
    a.add_argument("--workers",type=int,default=3)
    a = commands.add_parser("simulate")
    a.add_argument("method",choices=METHODS)
    a.add_argument("seed",type=int)
    a.add_argument("path",type=Path)
    args = parser.parse_args()
    if args.command == "check":
        unit_checks()
    elif args.command == "run":
        unit_checks()
        run_campaign(args.stage,args.workers)
    else:
        simulate(args.method,args.seed,args.path)

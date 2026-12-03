"""Run the one new ordinary-road dispatcher and verify paired archives."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from time import perf_counter
import argparse
import gzip
import json
import subprocess
import sys

import slots
from slots import SlotDispatch, HERE, GUARD, OPENING_S
import run_guard

prior = run_guard.prior
METHOD = "shovel_slot_mcf"
PIPE = ("seeds","resources","noise","original_archive","eta_mcf_archive")


def verify_references():
    base,eta,refs,parent = run_guard.verify()
    guard = prior.read(GUARD/"results.json")["shovel_guard_mcf"]
    assert [x["seed"] for x in guard["rows"]]==parent["seeds"]
    guard_pointers={}
    opening={}
    for row in guard["rows"]:
        seed=row["seed"]
        p=Path(row["run_path"])
        audit=Path(row["audit_path"])
        assert prior.hash_file(p)==row["run_sha256"] and prior.hash_file(audit)==row["audit_sha256"]
        data=prior.read_archive(p)
        assert all(data[k]==v for k,v in refs[seed].items())
        assert prior.read(audit)["passed"] and data["kpi"]["returned"]==100
        guard_pointers[str(seed)]={k:row[k] for k in ("run_path","run_sha256","audit_path","audit_sha256")}
        old=prior.read_archive(Path(parent["original_archive"][str(seed)]["run"]))
        opening[seed]=[e for e in old["decisions"] if e["time_s"]<OPENING_S]
    plan={**{k:parent[k] for k in PIPE},"guard_archive":guard_pointers,
          "parent_plan_sha256":prior.hash_file(GUARD/"plan.json"),
          "settings":{k:getattr(slots,k) for k in ("OPENING_S","TARGET","SOURCE_MIN_WAIT","MIN_CHAIN_GAIN_S",
                       "MAX_SLOT_WAIT_S","SERVICE_MARGIN","QUEUE_COST_WEIGHT","ETA_SHIFT_FRACTION")},
          "sources":{x.name:prior.hash_file(x) for x in (HERE/"slots.py",Path(__file__))}}
    for name in ("runs","replay","logs"):
        (HERE/name).mkdir(exist_ok=True)
    frozen=HERE/"plan.json"
    if frozen.exists():
        assert prior.read(frozen)==plan
    else:
        prior.write_json(frozen,plan)
    return base,eta,guard,refs,opening,plan


def simulate(seed,path):
    if path.exists():
        raise FileExistsError(path)
    net,blocks,refuges=prior.road_setup("ordinary")
    sim=SlotDispatch(net,blocks,refuges,prior.ARM,seed=seed,trucks=100,
                     payload_fraction=1,case="mixed",shift_min=1260)
    t=perf_counter()
    data=sim.run()
    runtime=perf_counter()-t
    manifest=dict(edges=list(net.edges.values()),traffic_roads=[r.__dict__ for r in net.roads],
                  facilities=list(net.fac.values()),blocks=blocks,refuges=refuges,arm=prior.ARM,
                  platoon_cap=prior.PLATOON_CAP,opposite_wait_gate_s=prior.OPPOSITE_LIMIT,
                  hold_max_s=prior.HOLD_LIMIT,junctions=sorted(net.junctions),source=net.source_sha)
    data.update(method=METHOD,road_scenario="ordinary",arm=prior.ARM,stage="full",manifest=manifest,
                zone_entries=sim.engine.entries,launch_schedule_s=sim.launch,run_config={"narrow_m":300},
                stage_settings=prior.SETTINGS,guard_log=sim.guard_log,guard_counts=dict(sim.guard_counts),
                canceled_loading=sim.canceled_loading,guard_assumptions=prior.SAFETY,config_sha256=prior.hash_file(prior.SOURCE),
                study_sha256=prior.hash_file(HERE/"slots.py"),entrypoint_sha256=prior.hash_file(Path(__file__)),
                assignment=dict(sim.assignment_counts),batch_log=sim.batch_log,gating=dict(sim.gate_counts),
                wait_estimates=sim.wait_estimates,release_log=sim.releases,microbatch_hold=sim.hold_events,
                remaining_dispatch=len(sim.pending_dispatch),allocation_solve_log=sim.solve_log,
                dispatch_release_times=sim.release_times,diversions=sim.diversion_log,whole_runtime_s=runtime,
                slot_counts=dict(sim.slot_counts),slot_events=sim.slot_events,swap_checks=dict(sim.swap_checks))
    temp=path.with_suffix(".partial")
    with gzip.open(temp,"wt",encoding="utf-8",compresslevel=3) as f:
        json.dump(data,f,ensure_ascii=False,separators=(",",":"))
    temp.replace(path)
    print(seed,data["kpi"]["total_tons"],data["kpi"]["returned"],data["slot_counts"],flush=True)


def analyze(seed,refs,opening,plan):
    stem=f"{METHOD}_{seed}"
    path=HERE/"runs"/f"{stem}.json.gz"
    if not path.exists():
        with (HERE/"logs"/f"{stem}.log").open("a",encoding="utf-8") as log:
            subprocess.run([sys.executable,"-B","-X","utf8",str(Path(__file__)),"simulate",str(seed),str(path)],
                           check=True,stdout=log,stderr=subprocess.STDOUT)
    d=prior.read_archive(path)
    assert d["method"]==METHOD and d["seed"]==seed
    assert plan["sources"]=={"slots.py":d["study_sha256"],Path(__file__).name:d["entrypoint_sha256"]}
    assert all(d[k]==v for k,v in refs[seed].items())
    assert not d["zone_entries"] and not d["assignment"].get("cpsat_solves")
    actual_open=[e for e in d["decisions"] if e["time_s"]<OPENING_S]
    assert actual_open==opening[seed]
    decisions={(e["vehicle"],e["time_s"],e["loader"],e["unload"]) for e in d["decisions"]}
    for e in d["slot_events"]:
        assert (e["vehicle"],e["time_s"],e["target"],e["outlet"]) in decisions
        assert e["target"]==slots.TARGET and e["time_s"]>=OPENING_S and e["loading_saving_s"]>0
        assert e["completion_gain_s"]>=slots.MIN_CHAIN_GAIN_S and e["chain_wait_saving_s"]>0
        assert e["origin"] in slots.SOURCE_MIN_WAIT
    verdict=prior.review(path,d)
    if d["remaining_dispatch"]:
        verdict["guard_checks"]["pending_dispatch"]=d["remaining_dispatch"]
        verdict["passed"]=False
    audit=HERE/"replay"/f"{stem}.json"
    prior.write_json(audit,verdict)
    row=prior.summarize(d,verdict)
    row.update(run_path=str(path),run_sha256=prior.hash_file(path),audit_path=str(audit),audit_sha256=prior.hash_file(audit),
               opening_identical=True,opening_counts=dict(Counter(e["loader"] for e in actual_open)),
               slot_counts=d["slot_counts"],slot_events=d["slot_events"],swap_checks=d["swap_checks"])
    print(seed,*(round(row[k],2) for k in ("coal_tons","spoil_tons","loading_wait_truck_min","total_wait_truck_min")),
          row["returned"],row["audit_passed"],row["slot_counts"],row["swap_checks"],flush=True)
    return row


def check_gap():
    c=dict(etas=[140.,300.],finishes=[160.,330.],initial_cursor=10.)
    assert slots.fits_gaps(c,(100.,108.),30.)
    assert not slots.fits_gaps(c,(100.,111.),30.)
    assert not slots.fits_gaps(c,(129.,170.),25.)
    assert slots.fits_gaps(c,(165.,190.),30.)


def main():
    check_gap()
    base,eta,guard,refs,opening,plan=verify_references()
    prior.install_hold_replay()
    print("Verified all compatible archives. Running only the three new shifts.",flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs=[pool.submit(analyze,s,refs,opening,plan) for s in plan["seeds"]]
        rows=sorted((f.result() for f in as_completed(jobs)),key=lambda r:r["seed"])
    outcome=prior.output_case(rows,base)
    outcome["versus_eta_mcf"]=prior.output_case(rows,eta)["versus_archive"]
    outcome["versus_guard"]=prior.output_case(rows,guard)["versus_archive"]
    prior.write_json(HERE/"results.json",{"selective":base,"eta_mcf":eta,"shovel_guard_mcf":guard,METHOD:outcome})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    commands=parser.add_subparsers(dest="command",required=True)
    commands.add_parser("run")
    run=commands.add_parser("simulate")
    run.add_argument("seed",type=int)
    run.add_argument("path",type=Path)
    a=parser.parse_args()
    if a.command=="simulate":
        simulate(a.seed,a.path)
    else:
        main()

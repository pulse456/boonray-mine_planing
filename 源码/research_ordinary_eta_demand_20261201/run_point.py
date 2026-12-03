"""Run the new ETA and demand overlay against verified ordinary-road archives."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from time import perf_counter
import argparse
import gzip
import json
import subprocess
import sys

import point_slots as algorithm
from point_slots import PointSlotDispatch, HERE, PREVIOUS
import run_slots as preceding

prior=preceding.prior
METHOD="point_demand_mcf"
OLD="shovel_slot_mcf"


def references():
    base,_,guard,refs,opening,parent=preceding.verify_references()
    old=prior.read(PREVIOUS/"results.json")[OLD]
    pointers={}
    for r in old["rows"]:
        s=r["seed"]
        assert prior.hash_file(Path(r["run_path"]))==r["run_sha256"]
        assert prior.hash_file(Path(r["audit_path"]))==r["audit_sha256"]
        raw=prior.read_archive(Path(r["run_path"]))
        assert all(raw[k]==v for k,v in refs[s].items())
        assert prior.read(Path(r["audit_path"]))["passed"] and raw["kpi"]["returned"]==100
        assert raw["study_sha256"]==parent["sources"]["slots.py"]
        pointers[str(s)]={k:r[k] for k in ("run_path","run_sha256","audit_path","audit_sha256")}
    plan={k:parent[k] for k in ("seeds","resources","noise","original_archive","guard_archive")}
    plan.update(previous_slots=pointers,prior_plan_sha256=prior.hash_file(PREVIOUS/"plan.json"),
                settings={k:getattr(algorithm,k) for k in ("OPENING_S","FOCAL","LONG","TARGET","SOURCE_MIN_WAIT",
                           "MIN_CHAIN_GAIN_S","ETA_SHIFT_FRACTION","SERVICE_MARGIN","QUEUE_COST_WEIGHT",
                           "PRIOR_TO_FOCAL","PRIOR_OTHER","PRIORITY_S")},
                sources={p.name:prior.hash_file(p) for p in (HERE/"point_slots.py",Path(__file__))})
    assert set(pointers)=={str(s) for s in plan["seeds"]}
    for name in ("runs","replay","logs"):
        (HERE/name).mkdir(exist_ok=True)
    manifest=HERE/"plan.json"
    if manifest.exists():
        assert prior.read(manifest)==plan
    else:
        prior.write_json(manifest,plan)
    return base,guard,old,refs,opening,plan


def simulate(seed,path):
    if path.exists():
        raise FileExistsError(path)
    net,blocks,refuges=prior.road_setup("ordinary")
    sim=PointSlotDispatch(net,blocks,refuges,prior.ARM,seed=seed,trucks=100,
                          payload_fraction=1,case="mixed",shift_min=1260)
    clock=perf_counter()
    data=sim.run()
    elapsed=perf_counter()-clock
    manifest=dict(edges=list(net.edges.values()),traffic_roads=[r.__dict__ for r in net.roads],
                  facilities=list(net.fac.values()),blocks=blocks,refuges=refuges,arm=prior.ARM,
                  platoon_cap=prior.PLATOON_CAP,opposite_wait_gate_s=prior.OPPOSITE_LIMIT,
                  hold_max_s=prior.HOLD_LIMIT,junctions=sorted(net.junctions),source=net.source_sha)
    data.update(method=METHOD,road_scenario="ordinary",arm=prior.ARM,stage="full",manifest=manifest,
                zone_entries=sim.engine.entries,launch_schedule_s=sim.launch,run_config={"narrow_m":300},
                stage_settings=prior.SETTINGS,guard_log=sim.guard_log,guard_counts=dict(sim.guard_counts),
                canceled_loading=sim.canceled_loading,guard_assumptions=prior.SAFETY,config_sha256=prior.hash_file(prior.SOURCE),
                study_sha256=prior.hash_file(HERE/"point_slots.py"),entrypoint_sha256=prior.hash_file(Path(__file__)),
                assignment=dict(sim.assignment_counts),batch_log=sim.batch_log,gating=dict(sim.gate_counts),
                wait_estimates=sim.wait_estimates,release_log=sim.releases,microbatch_hold=sim.hold_events,
                remaining_dispatch=len(sim.pending_dispatch),allocation_solve_log=sim.solve_log,
                dispatch_release_times=sim.release_times,diversions=sim.diversion_log,whole_runtime_s=elapsed,
                slot_counts=dict(sim.slot_counts),slot_events=sim.slot_events,swap_checks=dict(sim.swap_checks),
                eta_updates=dict(sim.eta_updates),point_checks=dict(sim.point_checks))
    tmp=path.with_suffix(".partial")
    with gzip.open(tmp,"wt",encoding="utf-8",compresslevel=3) as f:
        json.dump(data,f,ensure_ascii=False,separators=(",",":"))
    tmp.replace(path)
    print(seed,data["kpi"]["total_tons"],data["slot_counts"],flush=True)


def analyze(seed,refs,opening,plan):
    stem=f"{METHOD}_{seed}"
    path=HERE/"runs"/f"{stem}.json.gz"
    if not path.exists():
        with (HERE/"logs"/f"{stem}.log").open("a",encoding="utf8") as log:
            subprocess.run([sys.executable,"-B","-X","utf8",str(Path(__file__)),"simulate",str(seed),str(path)],
                           check=True,stdout=log,stderr=subprocess.STDOUT)
    data=prior.read_archive(path)
    assert data["method"]==METHOD and data["seed"]==seed
    assert data["study_sha256"]==plan["sources"]["point_slots.py"]
    assert data["entrypoint_sha256"]==plan["sources"][Path(__file__).name]
    assert all(data[k]==v for k,v in refs[seed].items())
    actual_open=[e for e in data["decisions"] if e["time_s"]<algorithm.OPENING_S]
    assert actual_open==opening[seed] and not data["zone_entries"]
    decisions={(e["vehicle"],e["time_s"],e["loader"],e["unload"]) for e in data["decisions"]}
    for e in data["slot_events"]:
        assert (e["vehicle"],e["time_s"],e["target"],e["outlet"]) in decisions
        assert e["target"]==algorithm.TARGET and e["time_s"]>=algorithm.OPENING_S
        assert e["loading_saving_s"]>0 and e["chain_wait_saving_s"]>0 and e["completion_gain_s"]>=algorithm.MIN_CHAIN_GAIN_S
        assert e["origin"] in (algorithm.FOCAL,algorithm.LONG)
    verdict=prior.review(path,data)
    if data["remaining_dispatch"]:
        verdict["guard_checks"]["pending_dispatch"]=data["remaining_dispatch"]
        verdict["passed"]=False
    audit=HERE/"replay"/f"{stem}.json"
    prior.write_json(audit,verdict)
    row=prior.summarize(data,verdict)
    row.update(run_path=str(path),run_sha256=prior.hash_file(path),audit_path=str(audit),audit_sha256=prior.hash_file(audit),
               opening_identical=True,opening_counts=dict(Counter(e["loader"] for e in actual_open)),
               **{k:data[k] for k in ("slot_counts","slot_events","swap_checks","point_checks","eta_updates")})
    print(seed,row["audit_passed"],row["returned"],*(round(row[k],2) for k in
          ("coal_tons","spoil_tons","loading_wait_truck_min","total_wait_truck_min")),row["slot_counts"],flush=True)
    return row


def check():
    assert algorithm.book(10.,[(5.,"a",6.),(20.,"b",2.)])=={
           "initial_cursor":10.,"etas":[5.,20.],"finishes":[16.,22.]}
    assert algorithm.prospect_share(0,0)==1/6
    assert algorithm.prospect_share(2,6)==.25
    assert algorithm.service_due({"start_s":10.,"base_s":6.,"end_s":40.},18.)==18.
    preceding.check_gap()


def main():
    check()
    base,guard,old,refs,opening,plan=references()
    prior.install_hold_replay()
    print("Verified three seeds and all compatible control archives.",flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs=[pool.submit(analyze,s,refs,opening,plan) for s in plan["seeds"]]
        rows=sorted((f.result() for f in as_completed(jobs)),key=lambda r:r["seed"])
    outcome=prior.output_case(rows,base)
    outcome["versus_slots"]=prior.output_case(rows,old)["versus_archive"]
    outcome["versus_guard"]=prior.output_case(rows,guard)["versus_archive"]
    prior.write_json(HERE/"results.json",{"selective":base,"shovel_guard_mcf":guard,OLD:old,METHOD:outcome})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("run")
    sub.add_parser("check")
    s=sub.add_parser("simulate")
    s.add_argument("seed",type=int)
    s.add_argument("path",type=Path)
    a=parser.parse_args()
    if a.command=="simulate":
        simulate(a.seed,a.path)
    elif a.command=="check":
        check()
        print("Point-calendar and gap checks passed.")
    else:
        main()

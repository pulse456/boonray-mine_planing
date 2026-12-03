"""Run only the protected MCF variant and reuse both ordinary-road baselines."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from time import perf_counter
import argparse
import gzip
import json
import subprocess
import sys

from shovel_guard import ShovelGuardDispatch, HERE, PREVIOUS, TOLERANCE_S
from shovel_guard import differences, waiting_components
import campaign as prior

METHOD = "shovel_guard_mcf"


def verify():
    baseline,refs,previous_plan = prior.verify()
    previous = prior.read(PREVIOUS/"results.json")["eta_mcf"]
    assert [r["seed"] for r in previous["rows"]] == previous_plan["seeds"]
    references = {}
    for row in previous["rows"]:
        seed=row["seed"]
        path=Path(row["run_path"])
        replay=Path(row["audit_path"])
        assert prior.hash_file(path)==row["run_sha256"] and prior.hash_file(replay)==row["audit_sha256"]
        raw=prior.read_archive(path)
        assert all(raw[k]==v for k,v in refs[seed].items())
        assert raw["method"]=="eta_mcf" and raw["study_sha256"]==previous_plan["scripts"]["dispatch.py"]
        assert prior.read(replay)["passed"] and raw["kpi"]["returned"]==100
        references[str(seed)]={k:row[k] for k in ("run_path","run_sha256","audit_path","audit_sha256")}
    plan=dict(seeds=previous_plan["seeds"],resources=previous_plan["resources"],noise=previous_plan["noise"],
              original_archive=previous_plan["archives"],eta_mcf_archive=references,
              prior_plan_sha256=prior.hash_file(PREVIOUS/"plan.json"), 
              scripts={p.name:prior.hash_file(p) for p in (HERE/"shovel_guard.py",Path(__file__))},
              guard=dict(shovel_wait_tolerance_s=TOLERANCE_S,eta_delay_fraction=previous_plan["parameters"]["ETA_SHIFT_FRACTION"],
                         committed_window="all publicly announced within the live calendar",
                         fallback="original assignment; safety checks have priority"))
    for name in ("runs","replay","logs"):
        (HERE/name).mkdir(exist_ok=True)
    path=HERE/"plan.json"
    if path.is_file():
        assert prior.read(path)==plan
    else:
        prior.write_json(path,plan)
    return baseline,previous,refs,plan


def simulate(seed,path):
    if path.exists():
        raise FileExistsError(path)
    net,blocks,refuges=prior.road_setup("ordinary")
    sim=ShovelGuardDispatch(net,blocks,refuges,prior.ARM,seed=seed,trucks=100,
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
                study_sha256=prior.hash_file(HERE/"shovel_guard.py"),entrypoint_sha256=prior.hash_file(Path(__file__)),
                assignment=dict(sim.assignment_counts),batch_log=sim.batch_log,gating=dict(sim.gate_counts),
                wait_estimates=sim.wait_estimates,release_log=sim.releases,microbatch_hold=sim.hold_events,
                remaining_dispatch=len(sim.pending_dispatch),allocation_solve_log=sim.solve_log,
                dispatch_release_times=sim.release_times,diversions=sim.diversion_log,whole_runtime_s=elapsed,
                shovel_checks=dict(sim.shovel_checks),
                shovel_pair_counts=[dict(origin=a,target=b,count=c) for (a,b),c in sorted(sim.shovel_pair_counts.items())],
                shovel_commit_evidence=sim.shovel_commit_evidence)
    tmp=path.with_suffix(".partial")
    with gzip.open(tmp,"wt",encoding="utf-8",compresslevel=3) as stream:
        json.dump(data,stream,ensure_ascii=False,separators=(",",":"))
    tmp.replace(path)
    print(seed,data["kpi"]["total_tons"],data["kpi"]["returned"],flush=True)


def check_commit_evidence(data):
    decisions={(x["time_s"],x["vehicle"],x["loader"],x["unload"]) for x in data["decisions"]}
    diversions=Counter((x["time_s"],x["vehicle"],x["origin"],x["alternative"],x["outlet"])
                       for x in data["diversions"])
    trial=Counter()
    for item in data["shovel_commit_evidence"]:
        t,v,a,b,d=(item[k] for k in ("time_s","vehicle","origin","target","unload"))
        trial[t,v,a,b,d]+=1
        assert (t,v,b,d) in decisions and a!=b
        nominal,late=differences(item["original"],item["alternate"])
        assert abs(nominal-item["delta_nominal_s"]) <= TOLERANCE_S
        assert abs(late-item["delta_delayed_s"]) <= TOLERANCE_S
        assert max(nominal,late)<=TOLERANCE_S
    assert trial==diversions
    assert not data["assignment"].get("cpsat_solves")


def analyze_seed(seed,refs,plan):
    stem=f"{METHOD}_{seed}"
    path=HERE/"runs"/f"{stem}.json.gz"
    if not path.is_file():
        with (HERE/"logs"/f"{stem}.log").open("a",encoding="utf-8") as log:
            subprocess.run([sys.executable,"-B","-X","utf8",str(Path(__file__)),"simulate",str(seed),str(path)],
                           check=True,stdout=log,stderr=subprocess.STDOUT)
    data=prior.read_archive(path)
    assert data["method"]==METHOD and data["seed"]==seed
    assert data["study_sha256"]==plan["scripts"]["shovel_guard.py"]
    assert data["entrypoint_sha256"]==plan["scripts"][Path(__file__).name]
    assert all(data[k]==v for k,v in refs[seed].items()) and not data["zone_entries"]
    check_commit_evidence(data)
    verdict=prior.review(path,data)
    if data["remaining_dispatch"]:
        verdict["guard_checks"]["pending_dispatch"]=data["remaining_dispatch"]
        verdict["passed"]=False
    audit=HERE/"replay"/f"{stem}.json"
    prior.write_json(audit,verdict)
    row=prior.summarize(data,verdict)
    items=data["shovel_commit_evidence"]
    row.update(run_path=str(path),run_sha256=prior.hash_file(path),audit_path=str(audit),
               audit_sha256=prior.hash_file(audit),shovel_checks=data["shovel_checks"],
               shovel_pair_counts=data["shovel_pair_counts"],shovel_commit_count=len(items),
               shovel_predicted_reduction_truck_min=-sum(i["delta_nominal_s"] for i in items)/60,
               shovel_delayed_reduction_truck_min=-sum(i["delta_delayed_s"] for i in items)/60)
    print(seed,*(round(row[k],2) for k in ("coal_tons","spoil_tons","loading_wait_truck_min","total_wait_truck_min")),
          row["returned"],row["audit_passed"],row["shovel_checks"],flush=True)
    return row


def unit_checks():
    empty=dict(etas=[],finishes=[],initial_cursor=0.)
    busy=dict(etas=[10.,12.,40.],finishes=[15.,20.,45.],initial_cursor=0.)
    assert waiting_components(empty,1.,5.)==(0.,0.)
    assert waiting_components(busy,8.,5.)==(0.,6.)
    assert waiting_components(busy,11.,5.)==(4.,5.)
    assert differences(((4.,0.),(4.,1.)), ((0.,6.),(0.,2.)))==(2.,-3.)
    print("Checked self-wait reduction with an adverse committed-queue increase.",flush=True)


def main():
    unit_checks()
    baseline,previous,refs,plan=verify()
    prior.install_hold_replay()
    print("Verified six ordinary-road archives and original safety inputs.",flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs=[pool.submit(analyze_seed,s,refs,plan) for s in plan["seeds"]]
        rows=sorted((f.result() for f in as_completed(jobs)),key=lambda r:r["seed"])
    out=prior.output_case(rows,baseline)
    out["versus_eta_mcf"]=prior.output_case(rows,previous)["versus_archive"]
    prior.write_json(HERE/"results.json",{"selective":baseline,"eta_mcf":previous,METHOD:out})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    commands=parser.add_subparsers(dest="command",required=True)
    commands.add_parser("run")
    run=commands.add_parser("simulate")
    run.add_argument("seed",type=int)
    run.add_argument("path",type=Path)
    args=parser.parse_args()
    if args.command=="simulate":
        simulate(args.seed,args.path)
    else:
        main()

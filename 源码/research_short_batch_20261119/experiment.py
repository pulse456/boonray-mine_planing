"""Run only the two new release policies and independently review their replays."""
import ast
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import product
import json
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import ortools
from microbatch import HERE, ORDINARY, MCF, CYCLE, SOURCE, METHODS, WINDOW, STEP, BATCH_CAP
from microbatch import FLOOR, PARAM, SETTINGS, SAFETY, FrozenGate, hash_file
from study import replay, write_json
from tyre_replay import read_archive
import guard_replay


def verify_network():
    source = HERE.parent/"mine_operations_v12_joint_20261021/mixed/runtime/src/hrl_sota_dispatcher.py"
    parsed = ast.parse(source.read_text(encoding="utf8"))
    fn, = [x for x in ast.walk(parsed) if isinstance(x,ast.FunctionDef) and x.name=="q_values"]
    scope = {"np":np}
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(source),"exec"),scope)
    params = json.loads(SOURCE.read_text(encoding="utf-8-sig"))["candidate"]["config"]
    model = SimpleNamespace(config=SimpleNamespace(network_ready=True,**params))
    gate = FrozenGate()
    for state in (np.zeros(18),np.linspace(0,1,18),np.ones(18)):
        assert np.allclose(scope["q_values"](model,state),gate.scores(state),rtol=1e-6,atol=1e-6)


def install_hold_replay():
    path = HERE.parent/"research_return_guard_20261118/guard_replay.py"
    source = path.read_text(encoding="utf8")
    marker = " soc={vid:100. for vid in d['vehicles']};energy=0"
    assert source.count(marker)==1
    extra = """ for h in d.get('microbatch_hold',[]):
  vid=h['vehicle'];a=h['ready_s'];b=h['release_s'];key=(vid,b,'microbatch_hold')
  expected[key].append(p['aux_kw']*(b-a)/3600)
"""
    scope = {"__file__":str(path)}
    exec(compile(source.replace(marker,extra+marker),str(path),"exec"),scope)
    guard_replay.audit = scope["audit"]


def review(path,d):
    check = replay(path,d)
    flags = Counter(check["guard_checks"])
    pending, observed = [], Counter()
    for batch in d["release_log"]:
        assert len(batch["vids"]) == len(batch["ready_s"])
        assert 0 < len(batch["vids"]) <= BATCH_CAP
        for vid,t in zip(batch["vids"],batch["ready_s"]):
            end = batch["time_s"]
            if not -1e-8 <= end-t <= WINDOW+1.e-8:
                flags["hold_limit"] += 1
            if end-t > 1.e-8:
                observed[vid,t,end] += 1
        if len(batch["vids"])>1:
            pending.append((batch["time_s"],batch["vids"]))
    if observed != Counter((h["vehicle"],h["ready_s"],h["release_s"]) for h in d["microbatch_hold"]):
        flags["hold_log"] += 1
    if sum(len(x["vids"]) for x in d["release_log"]) != d["assignment"]["requests"]:
        flags["request_count"] += 1
    if pending != [(b["time_s"],b["requests"]) for b in d["batch_log"]]:
        flags["batch_commit"] += 1
    if any(Counter(b["requests"])!=Counter(x["vehicle"] for z in b["rounds"] for x in z) for b in d["batch_log"]):
        flags["batch_assignment"] += 1
    # Confirm stopped-location and non-overlap independently of hold accounting.
    roads = defaultdict(list)
    services = defaultdict(list)
    edges = {(z["road"],z["direction"]):z["to"] for z in d["manifest"]["edges"]}
    for z in d["road_events"]:
        roads[z["physical_vehicle"]].append(z)
    for z in d["services"]:
        services[z["vehicle"]].append(z)
    for rows in roads.values():
        rows.sort(key=lambda z:z["exit_s"])
    exits = {v:[z["exit_s"] for z in rows] for v,rows in roads.items()}
    for h in d["microbatch_hold"]:
        v,a,b = h["vehicle"],h["ready_s"],h["release_s"]
        rows = roads[v]
        i = bisect_right(exits.get(v,[]),a+1e-8)
        node = edges[rows[i-1]["road"],rows[i-1]["direction"]] if i else d["vehicles"][v]["home"]
        if node!=h["node"] or (i<len(rows) and rows[i]["request_s"]<b-1e-8):
            flags["dispatch_hold_location"] += 1
        if any(s["queue_enter_s"]<b-1e-8 and s["end_s"]>a+1e-8 for s in services[v]):
            flags["dispatch_hold_service_overlap"] += 1
    check["guard_checks"] = dict(flags)
    check["passed"] = not (flags or check["error_counts"])
    return check


def run(method,seed,folder,stem,plan,args=()):
    path = HERE/folder/f"{stem}.json.gz"
    if not path.exists():
        with (HERE/"logs"/f"{stem}.log").open("a",encoding="utf8") as output:
            subprocess.run([sys.executable,"-B","-X","utf8",str(HERE/"microbatch.py"),
                            method,str(seed),str(path),*args],stdout=output,stderr=subprocess.STDOUT,check=True)
    d = read_archive(path)
    assert d["road_scenario"]=="ordinary" and d["study_sha256"]==plan["implementation"]
    assert d["network_sha256"]==plan["source_weights"]
    assert not d["zone_entries"] and not d["manifest"]["blocks"] and all(not x["narrow"] for x in d["manifest"]["traffic_roads"])
    return path,d


def job(method,seed,reference,plan):
    stem = f"{method}_{seed}"
    path,d = run(method,seed,"runs",stem,plan)
    for k in ("parameters","source_sha256","manifest","launch_schedule_s","guard_assumptions","stage_settings","trucks","shift_min","case","seed"):
        assert d[k]==reference[k], k
    check = review(path,d)
    write_json(HERE/"replay"/f"{stem}.json",check)
    return dict(method=method,seed=seed,returned=d["kpi"]["returned"],passed=check["passed"],
                coal=d["kpi"]["coal_tons"],spoil=d["kpi"]["spoil_tons"],checks=check["guard_checks"],
                errors=check["error_counts"],gating=d["gating"],assignment=d["assignment"])


def main():
    frozen = json.loads((HERE.parent/"experiment_protocol_20261023/protocol.json").read_text(encoding="utf8"))
    previous = json.loads((ORDINARY/"plan.json").read_text(encoding="utf8"))
    mcf_plan = json.loads((MCF/"plan.json").read_text(encoding="utf8"))
    seeds = frozen["exploration_seeds"]
    assert previous["jobs"]==[list(x) for x in product(("single","mcf"),seeds)]
    assert previous["noise"]==frozen["joint_noise_spec"] and previous["resources"]==frozen["resources"]
    assert hash_file(ORDINARY/"scenario.py")==previous["scenario_sha256"]
    assert hash_file(MCF/"immediate.py")==mcf_plan["implementation_sha256"]
    assert hash_file(CYCLE/"cycle.py")==mcf_plan["cycle_sha256"] and ortools.__version__==mcf_plan["solver_version"]
    assert FLOOR==PARAM["swap_arrival_soc_floor"]==PARAM["home_soc_floor"]==19.
    refs, hashes = {},{}
    for method,seed in previous["jobs"]:
        stem=f"{method}_{seed}"
        path=ORDINARY/"runs"/f"{stem}.json.gz"
        d=read_archive(path)
        assert d["seed"]==seed and d["road_scenario"]=="ordinary" and d["method"]==method and d["case"]=="mixed"
        assert d["study_sha256"]==previous["scenario_sha256"] and d["parameters"]==PARAM
        assert d["stage_settings"]==SETTINGS and d["guard_assumptions"]==SAFETY
        assert d["trucks"]==100 and d["shift_min"]==1260 and not d["zone_entries"]
        assert json.loads((ORDINARY/"replay"/f"{stem}.json").read_text(encoding="utf8"))["passed"]
        hashes[stem]=hash_file(path)
        if method=="mcf":
            refs[seed]={k:d[k] for k in ("parameters","source_sha256","manifest","launch_schedule_s","guard_assumptions",
                                         "stage_settings","trucks","shift_min","case","seed")}
    plan=dict(seeds=seeds,archives=hashes,noise=previous["noise"],resources=previous["resources"],
              implementation=hash_file(HERE/"microbatch.py"),source_weights=hash_file(SOURCE),
              window_seconds=WINDOW,step_seconds=STEP,batch_limit=BATCH_CAP,ordinary=True,
              note="Frozen mixed L2 weights with compatible state adaptation, short maximum wait and shared safety override.")
    p=HERE/"plan.json"
    if p.exists():
        assert json.loads(p.read_text(encoding="utf8"))==plan
    else:
        write_json(p,plan)
    for name in ("logs","runs","replay","preflight"):
        (HERE/name).mkdir(exist_ok=True)
    verify_network()
    install_hold_replay()
    validation=frozen["validation_seeds"][0]
    for m in METHODS:
        path,d=run(m,validation,"preflight",m,plan,["--trucks","24","--shift","260"])
        check=review(path,d)
        write_json(HERE/"preflight"/f"{m}_replay.json",check)
        assert check["passed"] and d["kpi"]["returned"]==24
        if m=="d3qn":
            assert d["gating"]["scored"]>0
    print("Engineering preflight and frozen network parity passed",flush=True)
    progress=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        tasks={pool.submit(job,m,s,refs[s],plan):(m,s) for m,s in product(METHODS,seeds)}
        for f in as_completed(tasks):
            try:
                result=f.result()
            except Exception as exc:
                m,s=tasks[f]
                result=dict(method=m,seed=s,error=repr(exc))
            progress.append(result)
            write_json(HERE/"progress.json",progress)
            print(result,flush=True)
    assert len(progress)==6 and all("error" not in x for x in progress)


if __name__=="__main__":
    main()

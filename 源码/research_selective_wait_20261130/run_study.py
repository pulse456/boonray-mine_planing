"""Freeze the comparison, execute new runs only and audit archived outcomes."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import subprocess
import sys

from selective import HERE, SHORT, SOURCE, WINDOW, STEP, BATCH_CAP, LOOKAHEAD
from selective import expected_benefit, predicted_completion, hash_file
from microbatch import ORDINARY, PARAM, FLOOR
sys.path.insert(0,str(SHORT))
from experiment import install_hold_replay, review, write_json, read_archive

BASELINES = ("single","mcf","fixed","d3qn")
CHECK_FIELDS = ("parameters","source_sha256","manifest","launch_schedule_s","guard_assumptions",
                "stage_settings","trucks","shift_min","case","seed")


def old_folder(method):
    return ORDINARY if method in ("single","mcf") else SHORT


def run(seed,folder,stem,plan,extra=()):
    path = HERE/folder/f"{stem}.json.gz"
    if not path.exists():
        with (HERE/"logs"/f"{stem}.log").open("a",encoding="utf8") as log:
            subprocess.run([sys.executable,"-B","-X","utf8",str(HERE/"selective.py"),str(seed),str(path),*extra],
                           stdout=log,stderr=subprocess.STDOUT,check=True)
    d = read_archive(path)
    assert d["seed"]==seed and d["study_sha256"]==plan["implementation"] and d["config_sha256"]==plan["guard_source"]
    assert d["method"]=="selective" and d["road_scenario"]=="ordinary"
    assert not d["zone_entries"] and not d["manifest"]["blocks"] and all(not z["narrow"] for z in d["manifest"]["traffic_roads"])
    return path,d


def one(seed,reference,plan):
    stem=f"selective_{seed}"
    path,d=run(seed,"runs",stem,plan)
    assert all(d[k]==reference[k] for k in CHECK_FIELDS)
    verdict=review(path,d)
    write_json(HERE/"replay"/f"{stem}.json",verdict)
    return dict(seed=seed,returned=d["kpi"]["returned"],passed=verdict["passed"],
                kpi=d["kpi"],gating=d["gating"],flags=verdict["guard_checks"],errors=verdict["error_counts"])


def main():
    protocol=json.loads((HERE.parent/"experiment_protocol_20261023/protocol.json").read_text(encoding="utf8"))
    prior=json.loads((SHORT/"plan.json").read_text(encoding="utf8"))
    assert prior["seeds"]==protocol["exploration_seeds"]
    assert prior["noise"]==protocol["joint_noise_spec"] and prior["resources"]==protocol["resources"]
    assert hash_file(SHORT/"microbatch.py")==prior["implementation"] and hash_file(SOURCE)==prior["source_weights"]
    assert WINDOW==prior["window_seconds"] and STEP==prior["step_seconds"] and BATCH_CAP==prior["batch_limit"]
    assert FLOOR==PARAM["swap_arrival_soc_floor"]==PARAM["home_soc_floor"]==19.
    references,archives={},{}
    for seed in prior["seeds"]:
        for method in BASELINES:
            folder=old_folder(method)
            stem=f"{method}_{seed}"
            path=folder/"runs"/f"{stem}.json.gz"
            archives[stem]=hash_file(path)
            if method in ("single","mcf"):
                assert archives[stem]==prior["archives"][stem]
            d=read_archive(path)
            assert d["seed"]==seed and d["method"]==method and d["case"]=="mixed" and d["road_scenario"]=="ordinary"
            assert d["parameters"]==PARAM and d["trucks"]==100 and d["shift_min"]==1260 and not d["zone_entries"]
            assert json.loads((folder/"replay"/f"{stem}.json").read_text(encoding="utf8"))["passed"]
            if method=="single":
                references[seed]={k:d[k] for k in CHECK_FIELDS}
            else:
                assert all(d[k]==references[seed][k] for k in CHECK_FIELDS)
    plan=dict(seeds=prior["seeds"],noise=prior["noise"],resources=prior["resources"],archives=archives,
              window_seconds=WINDOW,review_seconds=STEP,forecast_seconds=LOOKAHEAD,road_scenario="ordinary",
              implementation=hash_file(HERE/"selective.py"),guard_source=hash_file(SOURCE),
              scope="New selective release only. Paired archived comparisons, no fitting.")
    p=HERE/"plan.json"
    if p.exists():
        assert json.loads(p.read_text(encoding="utf8"))==plan
    else:
        write_json(p,plan)
    for folder in ("runs","preflight","logs","replay"):
        (HERE/folder).mkdir(exist_ok=True)
    active={"base_s":100.,"start_s":0.}
    p,due=predicted_completion(active,99.,108.)
    assert 0. < p < 1. and 99. < due <108.
    assert predicted_completion(active|{"drawn_duration_s":100.},99.,108.)==(p,due)
    assert predicted_completion(active|{"drawn_duration_s":109.},99.,108.)==(p,due)
    assert expected_benefit(.5,130,100,6,3)>0 and expected_benefit(.5,102,100,6,3)<0
    install_hold_replay()
    path,d=run(protocol["validation_seeds"][0],"preflight","short",plan,["--trucks","45","--shift","360"])
    check=review(path,d)
    write_json(HERE/"preflight"/"replay.json",check)
    assert check["passed"] and d["kpi"]["returned"]==45
    print("Engineering replay passed",d["gating"],flush=True)
    progress=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks={pool.submit(one,s,references[s],plan):s for s in prior["seeds"]}
        for f in as_completed(tasks):
            try:
                row=f.result()
            except Exception as exc:
                row=dict(seed=tasks[f],error=repr(exc))
            progress.append(row)
            write_json(HERE/"progress.json",progress)
            print(row,flush=True)
    assert len(progress)==len(prior["seeds"]) and all("error" not in r for r in progress)


if __name__=="__main__":
    main()

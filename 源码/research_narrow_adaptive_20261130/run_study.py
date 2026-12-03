"""Run only new controllers and reuse audited matching archives."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import json
import subprocess
import sys

from narrow_study import HERE, SELECTIVE, SOURCE, METHODS, EXTERNAL_WEIGHT, hash_file
from narrow_study import incremental_conflict, calendar_rows
from selective import SHORT
from microbatch import PARAM, FLOOR, ORDINARY, MCF, CYCLE
sys.path.insert(0,str(SHORT))
from experiment import install_hold_replay, review, write_json, read_archive

SEED_TAGS = {
    "ordinary_selective": (SELECTIVE,"selective_"),
    "narrow_immediate": (MCF,""),
    "narrow_single": (CYCLE,"full_"),
}
FIELDS = ("parameters","source_sha256","manifest","launch_schedule_s","guard_assumptions",
          "stage_settings","trucks","shift_min","case","seed")


def archive(method,seed):
    root,prefix=SEED_TAGS[method]
    return root,f"{prefix}{seed}"


def run(method,seed,folder,stem,plan,extra=()):
    path=HERE/folder/f"{stem}.json.gz"
    if not path.exists():
        with (HERE/"logs"/f"{stem}.log").open("a",encoding="utf8") as log:
            subprocess.run([sys.executable,"-B","-X","utf8",str(HERE/"narrow_study.py"),
                            method,str(seed),str(path),*extra],stdout=log,stderr=subprocess.STDOUT,check=True)
    d=read_archive(path)
    assert d["study_sha256"]==plan["implementation"] and d["config_sha256"]==plan["guard_source"]
    assert d["method"]==method and d["seed"]==seed and d["road_scenario"]=="narrow" and d["zone_entries"]
    assert len(set(d["manifest"]["blocks"].values()))==3
    audit=review(path,d)
    write_json(HERE/("preflight" if folder=="preflight" else "replay")/f"{stem}_audit.json",audit)
    return d,audit


def task(method,seed,plan,expected):
    stem=f"{method}_{seed}"
    d,audit=run(method,seed,"runs",stem,plan)
    assert all(d[k]==expected[seed][k] for k in FIELDS)
    return dict(method=method,seed=seed,kpi=d["kpi"],audit_passed=audit["passed"],
                errors=audit["error_counts"],flags=audit["guard_checks"],gating=d["gating"])


def main():
    protocol=json.loads((HERE.parent/"experiment_protocol_20261023/protocol.json").read_text(encoding="utf8"))
    old=json.loads((SELECTIVE/"plan.json").read_text(encoding="utf8"))
    old_results=json.loads((SELECTIVE/"results.json").read_text(encoding="utf8"))
    prior=json.loads((ORDINARY/"plan.json").read_text(encoding="utf8"))
    seeds=old["seeds"]
    assert seeds==protocol["exploration_seeds"]
    assert old["noise"]==protocol["joint_noise_spec"] and old["resources"]==protocol["resources"]
    assert FLOOR==PARAM["home_soc_floor"]==PARAM["swap_arrival_soc_floor"]==19.
    assert hash_file(SELECTIVE/"selective.py")==old["implementation"] and hash_file(SOURCE)==old["guard_source"]
    expected,hashes={},{}
    for seed in seeds:
        for method in SEED_TAGS:
            folder,stem=archive(method,seed)
            path=folder/"runs"/f"{stem}.json.gz"
            digest=hash_file(path)
            d=read_archive(path)
            assert d["parameters"]==PARAM and d["seed"]==seed and d["trucks"]==100 and d["shift_min"]==1260
            assert d["case"]=="mixed" and d["stage"]=="full"
            if method=="ordinary_selective":
                assert digest==old_results["sources"][stem]["run_sha256"] and not d["zone_entries"]
            else:
                name="mcf" if method=="narrow_immediate" else "single"
                assert digest==prior["narrow_archive_sha256"][f"{name}_{seed}"] and d["zone_entries"]
                if method=="narrow_immediate":
                    expected[seed]={k:d[k] for k in FIELDS}
                else:
                    assert all(d[k]==expected[seed][k] for k in FIELDS)
            assert json.loads((folder/"replay"/f"{stem}.json").read_text(encoding="utf8"))["passed"]
            hashes[f"{method}_{seed}"]=digest
    plan=dict(seeds=seeds,noise=old["noise"],resources=old["resources"],archives=hashes,
              road="three archived single-lane blocks",weight=EXTERNAL_WEIGHT,guard_source=old["guard_source"],
              implementation=hash_file(HERE/"narrow_study.py"))
    p=HERE/"plan.json"
    if p.exists():
        assert json.loads(p.read_text(encoding="utf8"))==plan
    else:
        write_json(p,plan)
    for name in ("runs","replay","preflight","logs"):
        (HERE/name).mkdir(exist_ok=True)
    known=[(100., "ba",40.)]
    state=calendar_rows(85., [("ab",75.,105.)],known)
    assert incremental_conflict(90.,"ab",30.,*state,known)==(0.,15.)
    assert incremental_conflict(90.,"ba",30.,*state,known)[0]==15.
    install_hold_replay()
    for m in METHODS:
        d,check=run(m,protocol["validation_seeds"][0],"preflight",m,plan,["--trucks","45","--shift","360"])
        assert check["passed"] and d["kpi"]["returned"]==45,check["guard_checks"]
    print("Preflight passed",flush=True)
    progress=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs={pool.submit(task,m,s,plan,expected):(m,s) for m in METHODS for s in seeds}
        for f in as_completed(jobs):
            try:
                row=f.result()
            except Exception as exc:
                m,s=jobs[f]
                row=dict(method=m,seed=s,error=repr(exc))
            progress.append(row)
            write_json(HERE/"progress.json",progress)
            print(row,flush=True)
    assert len(progress)==6 and all("error" not in r for r in progress)


if __name__=="__main__":
    main()

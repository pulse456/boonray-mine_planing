from concurrent.futures import ThreadPoolExecutor,as_completed
from itertools import product
from pathlib import Path
import json
import subprocess
import sys

from flow import HERE,GUARD,ARMS,SEEDS,SETTINGS,SAFETY,hash_file,calendar_rows
from return_guard import OLD
from batch import audit
from tyre_replay import read_archive


def job(arm,seed,plan):
    label=f"{arm}_{seed}"
    archive=HERE/"runs"/(label+".json.gz")
    if not archive.exists():
        with (HERE/"logs"/(label+".log")).open("a",encoding="utf8") as log:
            subprocess.run([sys.executable,"-X","utf8",str(HERE/"flow.py"),arm,str(seed),str(archive)],
                           check=True,stdout=log,stderr=subprocess.STDOUT)
    data=read_archive(archive)
    assert data["flow_sha256"]==plan["flow_sha256"]
    check=audit(archive,data)
    (HERE/"replay"/(label+".json")).write_text(json.dumps(check,indent=2),encoding="utf8")
    return {"arm":arm,"seed":seed,"audit_passed":check["passed"],"returned":data["kpi"]["returned"],
            "tons":data["kpi"]["total_tons"],"guard_counts":data["guard_counts"]}


def main():
    base=json.loads((GUARD/"plan.json").read_text(encoding="utf8"))
    assert all(hash_file(OLD/k)==v for k,v in base["frozen_base_sha256"].items())
    assert hash_file(GUARD/"return_guard.py")==base["new_guard_sha256"]
    assert SAFETY==base["guard_assumptions"]
    pre=HERE/"preflight.json.gz"
    assert audit(pre,read_archive(pre))["passed"]
    _,states,_=calendar_rows(100,[("ab",95,150)],[(120,"ba",40),(123,"ab",40)])
    assert states[0]==("ba",150,190) and states[1]==("ab",190,230)
    keys=list(product(ARMS,SEEDS))
    archives={root.name:{f"{a}_{s}":hash_file(root/"runs"/f"{a}_{s}.json.gz") for a,s in keys}
              for root in (OLD,GUARD)}
    plan={"jobs":keys,"archives":archives,"resources":base["resources"],"noise":base["noise"],
          "safety":SAFETY,"flow_settings":SETTINGS,"flow_sha256":hash_file(HERE/"flow.py"),
          "guard_sha256":base["new_guard_sha256"],"preflight":{"road_calendar":True,"short_shift_replay":True},
          "scope":"Paired follow-up on three reused exploratory seeds. Run current variant only."}
    out=HERE/"run_plan.json"
    rendered=json.dumps(plan,indent=2)
    if out.exists():
        assert out.read_text(encoding="utf8")==rendered
    else:
        out.write_text(rendered,encoding="utf8")
    for name in ("runs","logs","replay"):
        (HERE/name).mkdir(exist_ok=True)
    done=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures={pool.submit(job,a,s,plan):(a,s) for a,s in keys}
        for f in as_completed(futures):
            a,s=futures[f]
            try:
                row=f.result()
            except Exception as exc:
                row={"arm":a,"seed":s,"error":repr(exc)}
            done.append(row)
            (HERE/"progress.json").write_text(json.dumps(done,indent=2),encoding="utf8")
            print(len(done),"/",len(keys),row,flush=True)


if __name__=="__main__":
    main()

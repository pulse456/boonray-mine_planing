from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import product
from pathlib import Path
import json
import subprocess
import sys

from traffic_followup import ARMS, digest
from validate_followup import full_audit
from tyre_replay import read_archive

P = Path(__file__).resolve().parent
ROOT = P.parent
frozen = json.loads((ROOT/"experiment_protocol_20261023/protocol.json").read_text(encoding="utf8"))
seeds = frozen["exploration_seeds"]
jobs = list(product(seeds, ARMS))
files = ("frozen_network.py","traffic_event_base.py","traffic_followup.py","original_traffic.py")
hashes = {name:digest(P/name) for name in files}
assert len(json.loads((P/"preflight.json").read_text(encoding="utf8")))==7
assert (P/"tyre_assumptions.json").exists()
plan = {"jobs":jobs, "resources":frozen["resources"], "noise":frozen["joint_noise_spec"],
        "scenario":"isolated mixed, four coal shovels and six spoil shovels; 49.5 and 87 t per loaded trip",
        "geometry":"three 300 m scenario zones, same segmentation across arms, middle 30 m refuge in bay arm",
        "controller":"fixed cycle-time and facility calendar heuristic",
        "scope":"physical mechanism paired exploration, no historical strategy comparison",
        "implementation_sha256":hashes, "run_count":len(jobs)}
plan_path = P/"paired_plan.json"
serialized=json.dumps(plan,ensure_ascii=False,indent=2)
if plan_path.exists():
    assert plan_path.read_text(encoding="utf8")==serialized
else:
    plan_path.write_text(serialized,encoding="utf8")
for folder in ("runs","logs","replay"):
    (P/folder).mkdir(exist_ok=True)


def work(job):
    seed, arm = job
    prefix = f"{arm}_{seed}"
    result = P/"runs"/(prefix+".json.gz")
    log = P/"logs"/(prefix+".log")
    if not result.exists():
        args = [sys.executable,"-X","utf8",str(P/"traffic_followup.py"),arm,str(seed),str(result)]
        with log.open("x",encoding="utf8") as stream:
            completed = subprocess.run(args,stdout=stream,stderr=subprocess.STDOUT)
        if completed.returncode:
            return {"arm":arm,"seed":seed,"run_error":completed.returncode,"log":str(log)}
    data = read_archive(result)
    assert hashes==data["implementation_sha256"]
    report = full_audit(result,data)
    (P/"replay"/(prefix+".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    return {"arm":arm,"seed":seed,"audit_passed":report["passed"],"total_tons":data["kpi"]["total_tons"],
            "returned":data["kpi"]["returned"],"file":str(result)}


if __name__=="__main__":
    with ThreadPoolExecutor(max_workers=4) as pool:
        wait = {pool.submit(work,job):job for job in jobs}
        done = []
        for future in as_completed(wait):
            try:
                row = future.result()
            except Exception as error:
                seed,arm = wait[future]
                row = {"arm":arm,"seed":seed,"audit_error":repr(error)}
            done.append(row)
            (P/"progress.json").write_text(json.dumps(done,ensure_ascii=False,indent=2),encoding="utf8")
            print(len(done),"/",len(jobs),row,flush=True)

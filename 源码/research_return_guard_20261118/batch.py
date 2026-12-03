"""Run only the guarded variants and read the matched traffic archives."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import product
from pathlib import Path
import json
import subprocess
import sys
import tempfile

from return_guard import P, OLD, ARMS, SEEDS, SAFETY, digest
from tyre_replay import read_archive
from validate_followup import zone_audit


def build_replay():
    file=P/"guard_replay.py"
    s=(OLD/"physical_replay.py").read_text(encoding="utf8")
    marker=" soc={vid:100. for vid in d['vehicles']};energy=0"
    assert s.count(marker)==1
    out=s.replace(marker, """ for q in d.get('canceled_loading',[]):
  k=(q['vehicle'],q['end_s'],'canceled_queue:'+q['resource'])
  expected[k].append(p['aux_kw']*(q['end_s']-q['enter_s'])/3600)
  if q['end_s']<q['enter_s']:err('canceled_queue_order',vehicle=q['vehicle'])
  history=[z for z in pervehicle[q['vehicle']] if z['exit_s']<=q['enter_s']+1e-7]
  position=edges[(history[-1]['road'],history[-1]['direction'])]['to'] if history else d['vehicles'][q['vehicle']]['home']
  if position!=fac[q['resource']]['node_id']:err('canceled_queue_location',vehicle=q['vehicle'])
"""+marker)
    if file.exists():
        assert file.read_text(encoding="utf8")==out
    else:
        file.write_text(out,encoding="utf8")


def audit(file,data):
    from guard_replay import audit as replay
    with tempfile.TemporaryDirectory(prefix="return_guard_replay_") as td:
        m=Path(td)/"manifest.json"
        m.write_text(json.dumps(data["manifest"]),encoding="utf8")
        result=replay(file,m)
    checks=zone_audit(data)
    for d in data["decisions"]:
        if d["lower_unload_soc"]<21.5808-1e-6 or d["lower_unload_soc"]+1e-6<d["exit"]["minimum_soc"]:
            checks["admission_certificate"]+=1
    for g in data["guard_log"]:
        if g["action"]=="preload_accept" and (g["low_unload_soc"]<21.5808-1e-6 or
                g["low_unload_soc"]+1e-6<g["exit"]["minimum_soc"]):
            checks["preload_certificate"]+=1
    if data["pending_traffic"]:
        checks["pending_traffic"]=data["pending_traffic"]
    if data["guard_counts"].get("preload_checks",0)!=sum(s["kind"]=="loading" for s in data["services"])+len(data["canceled_loading"]):
        checks["preload_event_count"]+=1
    result["guard_checks"]=dict(checks)
    result["passed"]=result["passed"] and not checks
    return result


def work(job, plan):
    arm,seed=job
    name=f"{arm}_{seed}"
    f=P/"runs"/(name+".json.gz")
    if not f.exists():
        log=P/"logs"/(name+".log")
        with log.open("a",encoding="utf8") as out:
            subprocess.run([sys.executable,"-X","utf8",str(P/"return_guard.py"),arm,str(seed),str(f)],
                           stdout=out,stderr=subprocess.STDOUT,check=True)
    d=read_archive(f)
    assert d["guard_sha256"]==plan["new_guard_sha256"]
    check=audit(f,d)
    (P/"replay"/(name+".json")).write_text(json.dumps(check,indent=2,ensure_ascii=False),encoding="utf8")
    k=d["kpi"]
    return {"arm":arm,"seed":seed,"audit_passed":check["passed"],"tons":k["total_tons"],"coal":k["coal_tons"],
            "spoil":k["spoil_tons"],"returned":k["returned"],"guard_counts":d["guard_counts"]}


def main():
    build_replay()
    pre=P/"preflight_calendar.json.gz"
    d=read_archive(pre)
    assert audit(pre,d)["passed"] and d["guard_sha256"]==digest(P/"return_guard.py")
    old_plan=json.loads((OLD/"paired_plan.json").read_text(encoding="utf8"))
    assert all(digest(OLD/k)==h for k,h in old_plan["implementation_sha256"].items())
    jobs=list(product(ARMS,SEEDS))
    for x in ("runs","logs","replay"):
        (P/x).mkdir(exist_ok=True)
    archived={f"{a}_{b}":digest(OLD/"runs"/f"{a}_{b}.json.gz") for a,b in jobs}
    plan={"jobs":jobs,"noise":old_plan["noise"],"resources":old_plan["resources"],"archive_sha256":archived,
          "frozen_base_sha256":old_plan["implementation_sha256"],"guard_assumptions":SAFETY,
          "new_guard_sha256":digest(P/"return_guard.py"),
          "scope":"Same traffic scenario and seed per arm. The only changes are safety bounding, candidate gating and load review."}
    output=json.dumps(plan,ensure_ascii=False,indent=2)
    f=P/"plan.json"
    if f.exists():
        assert f.read_text(encoding="utf8")==output
    else:
        f.write_text(output,encoding="utf8")
    progress=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        tasks={pool.submit(work,j,plan):j for j in jobs}
        for task in as_completed(tasks):
            arm,seed=tasks[task]
            try:
                row=task.result()
            except Exception as ex:
                row={"arm":arm,"seed":seed,"runtime_error":repr(ex)}
            progress.append(row)
            print(len(progress),"/",len(jobs),row,flush=True)
            (P/"progress.json").write_text(json.dumps(progress,ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    main()

"""Read the frozen comparisons and write the outcomes for software handoff."""
import json
from statistics import mean
from collections import Counter, defaultdict
import sys

from run_study import HERE, SHORT, BASELINES, old_folder, hash_file, read_archive
from microbatch import CYCLE
sys.path.insert(0,str(CYCLE))
from analyze import measure, distribution

FIELDS=("coal_tons","spoil_tons","total_tons","loading_wait_truck_min","unloading_wait_truck_min",
        "swap_wait_truck_min","traffic_wait_truck_min","dispatch_hold_truck_min","total_wait_truck_min",
        "returned","min_home_soc","min_swap_arrival_soc","return_margin_min","completed_trips","swaps")


def main():
    plan=json.loads((HERE/"plan.json").read_text(encoding="utf8"))
    baselines=json.loads((SHORT/"results.json").read_text(encoding="utf8"))
    out={m:baselines[m] for m in BASELINES}
    rows=[]
    pool=defaultdict(list)
    gates=Counter()
    sources={}
    for seed in plan["seeds"]:
        for method in BASELINES:
            stem=f"{method}_{seed}"
            assert hash_file(old_folder(method)/"runs"/f"{stem}.json.gz")==plan["archives"][stem]
        stem=f"selective_{seed}"
        archive=HERE/"runs"/f"{stem}.json.gz"
        replay=HERE/"replay"/f"{stem}.json"
        sources[stem]={k:hash_file(p) for k,p in (("run_sha256",archive),("audit_sha256",replay))}
        d=read_archive(archive)
        audit=json.loads(replay.read_text(encoding="utf8"))
        m,waits=measure(d,audit)
        m["seed"]=seed
        m["dispatch_hold_truck_min"]=sum((e["release_s"]-e["ready_s"])/60 for e in d["microbatch_hold"])
        m["total_wait_truck_min"]=sum(m[k] for k in (
            "loading_wait_truck_min","unloading_wait_truck_min","swap_wait_truck_min","traffic_wait_truck_min",
            "dispatch_hold_truck_min","planned_launch_hold_truck_min"))
        m["assignment"]=d["assignment"]
        m["later_multi_epochs"]=sum(e["time_s"]>=600 for e in d["batch_log"])
        m["later_multi_requests"]=sum(len(e["requests"]) for e in d["batch_log"] if e["time_s"]>=600)
        m["gating"]=d["gating"]
        waiting=[b for b in d["release_log"] if b["time_s"]>min(b["ready_s"])+1e-8]
        m["held_batches"]=len(waiting)
        m["held_multi_batches"]=sum(len(b["vids"])>1 for b in waiting)
        m["hold_seconds"]=distribution([e["release_s"]-e["ready_s"] for e in d["microbatch_hold"]])
        gates.update(m["gating"])
        for key,values in waits.items():
            pool[key].extend(values)
        rows.append(m)
    out["selective"]={"means":{k:mean(r[k] for r in rows) for k in FIELDS},
                      "waits":{k:distribution(x) for k,x in pool.items()}, "rows":rows,"gating":dict(gates),
                      "replay_passes":sum(r["audit_passed"] for r in rows)}
    comparisons={}
    for method in BASELINES:
        archive=out[method]
        by_seed={r["seed"]:r for r in archive["rows"]}
        comparisons[method]=[dict(seed=row["seed"],**{k:row[k]-by_seed[row["seed"]][k] for k in FIELDS}) for row in rows]
    result=dict(out,paired_selective_deltas=comparisons,sources=sources)
    (HERE/"results.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    for method,g in out.items():
        print(method,{k:round(v,4) for k,v in g["means"].items()},g["replay_passes"],g["gating"])
    print("waits",out["selective"]["waits"])
    print("batches",[(r["seed"],r["held_batches"],r["held_multi_batches"],r["later_multi_epochs"]) for r in rows])


if __name__=="__main__":
    main()

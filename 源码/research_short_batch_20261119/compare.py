"""Aggregate four ordinary-road policies on the same three seed pairs."""
from collections import Counter, defaultdict
from statistics import mean
import json
import sys

from microbatch import HERE, ORDINARY, CYCLE, METHODS, hash_file
sys.path.insert(0, str(CYCLE))
from analyze import measure, distribution
from tyre_replay import read_archive

MEANS = ("coal_tons","spoil_tons","total_tons","loading_wait_truck_min","unloading_wait_truck_min",
         "swap_wait_truck_min","traffic_wait_truck_min","dispatch_hold_truck_min","total_wait_truck_min",
         "returned","min_home_soc","min_swap_arrival_soc","return_margin_min","completed_trips","swaps")


def main():
    plan=json.loads((HERE/"plan.json").read_text(encoding="utf8"))
    seeds=plan["seeds"]
    output={}
    for m in ("single","mcf",*METHODS):
        folder=HERE if m in METHODS else ORDINARY
        rows, pool = [],defaultdict(list)
        gate_counts=Counter()
        for seed in seeds:
            stem=f"{m}_{seed}"
            path=folder/"runs"/f"{stem}.json.gz"
            if m not in METHODS:
                assert hash_file(path)==plan["archives"][stem]
            data=read_archive(path)
            audit=json.loads((folder/"replay"/f"{stem}.json").read_text(encoding="utf8"))
            row, waits=measure(data,audit)
            row["seed"]=seed
            row["dispatch_hold_truck_min"]=sum((e["release_s"]-e["ready_s"])/60 for e in data.get("microbatch_hold",[]))
            row["total_wait_truck_min"]=sum(row[k] for k in (
                "loading_wait_truck_min","unloading_wait_truck_min","swap_wait_truck_min","traffic_wait_truck_min",
                "dispatch_hold_truck_min","planned_launch_hold_truck_min"))
            row["assignment"]=data.get("assignment",{})
            row["later_multi_epochs"]=sum(e["time_s"]>=600 for e in data.get("batch_log",[]))
            row["later_multi_requests"]=sum(len(e["requests"]) for e in data.get("batch_log",[]) if e["time_s"]>=600)
            row["gating"]=data.get("gating",{})
            gate_counts.update(row["gating"])
            rows.append(row)
            for k,x in waits.items():
                pool[k].extend(x)
        output[m]={"means":{k:mean(r[k] for r in rows) for k in MEANS},
                   "waits":{k:distribution(x) for k,x in pool.items()},"rows":rows,"gating":dict(gate_counts),
                   "replay_passes":sum(r["audit_passed"] for r in rows)}
    pairs={f"{m}_vs_{b}":[dict(seed=x["seed"],**{k:x[k]-y[k] for k in MEANS})
                          for x,y in zip(output[m]["rows"],output[b]["rows"])]
           for m,b in (("fixed","mcf"),("d3qn","mcf"),("d3qn","fixed"),("fixed","single"),("d3qn","single"))}
    (HERE/"results.json").write_text(json.dumps(dict(output,paired_deltas=pairs),ensure_ascii=False,indent=2),encoding="utf8")
    for m,z in output.items():
        print(m,z["replay_passes"],{k:round(v,3) for k,v in z["means"].items()},z["gating"],flush=True)
        print("loading",z["waits"]["loading"],"later multi",[r["later_multi_epochs"] for r in z["rows"]],flush=True)


if __name__=="__main__":
    main()

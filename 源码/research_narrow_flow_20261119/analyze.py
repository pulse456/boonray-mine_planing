"""Pair current results with read-only traffic and guarded archives."""
from collections import Counter
from pathlib import Path
import csv
import json
import math
import statistics

from flow import HERE,GUARD,CORRIDOR,hash_file
from return_guard import OLD
from tyre_replay import read_archive

METRICS=("coal_tons","spoil_tons","total_tons","returned","min_swap_arrival_soc","min_home_soc",
         "swaps","empty_km","traffic_wait_truck_min","swap_wait_truck_min","loading_wait_truck_min",
         "corridor_wait","entry_wait","entry_wait_p95_s","five_min_peak_requests","five_min_two_way_peak",
         "corridor_admissions","preload_checks","preload_cancellations","swap_before_slow_reassignment",
         "different_from_original_ranking")


def extract(data, audit, version, arm, seed):
    indexed={}
    delay=0.
    for z in data["road_events"]:
        if data["manifest"]["blocks"].get(z["road"],"").startswith(CORRIDOR+":"):
            indexed[z["vehicle"],z["reserved_s"]]=z
            delay+=z["node_wait_before_release_s"]/60
    counts=Counter()
    directional=Counter()
    waits=[]
    n_cross=0
    for z in data["zone_entries"]:
        if not z["block"].startswith(CORRIDOR+":"):
            continue
        n_cross+=1
        road=indexed[z["vehicle"],z["time_s"]]
        waits.append(road["node_wait_before_release_s"])
        b=int(road["node_ready_s"]//300)
        counts[b]+=1
        directional[b,z["direction"]]+=1
    waits.sort()
    bound_violations=0
    if version=="flow":
        checks={}
        for z in data["guard_log"]:
            if z["action"]=="preload_accept":
                checks.setdefault(z["vehicle"],[]).append(z)
        unloads={f"service:{z['id']}" for z in data["manifest"]["facilities"] if z["type"] in ("spoil_dump","coal_unload")}
        matched=Counter()
        for z in data["soc_events"]:
            if z["reason"] not in unloads:
                continue
            vid=z["vehicle"]
            c=checks[vid][matched[vid]]
            assert z["reason"]=="service:"+c["unload"] and z["time_s"]>=c["time_s"]
            bound_violations+=z["after_soc"]<c["low_unload_soc"]-1e-6
            matched[vid]+=1
    return {"version":version,"arm":arm,"seed":seed,"audit_passed":audit["passed"],
            **{k:v for k,v in data["kpi"].items() if k in METRICS},
            "min_home_soc":min((v["soc"] for v in data["vehicles"].values() if v["returned"]),default=None),
            "corridor_wait":delay,"entry_wait":sum(waits)/60,
            "entry_wait_p95_s":waits[math.ceil(.95*len(waits))-1] if waits else 0,
            "five_min_peak_requests":max(counts.values(),default=0),
            "five_min_two_way_peak":max((min(directional[b,"ab"],directional[b,"ba"]) for b in counts),default=0),
            "corridor_admissions":n_cross,
            **{k:(data.get("guard_counts",{}).get(k,0) if version!="before_guard" else None)
               for k in ("preload_checks","preload_cancellations","swap_before_slow_reassignment","different_from_original_ranking")},
            "unload_below_bound":bound_violations if version=="flow" else None,
            "audit_errors":{**audit["error_counts"],**audit.get("guard_checks",{})},
            }


def means(rows):
    return {k:statistics.mean([r[k] for r in rows if r[k] is not None]) if any(r[k] is not None for r in rows) else None for k in METRICS}


def main():
    plan=json.loads((HERE/"run_plan.json").read_text(encoding="utf8"))
    groups={}
    rows=[]
    traces=[]
    for arm,seed in plan["jobs"]:
        label=f"{arm}_{seed}"
        for version,root in [("before_guard",OLD),("guard",GUARD),("flow",HERE)]:
            a=root/"runs"/(label+".json.gz")
            if root!=HERE:
                assert hash_file(a)==plan["archives"][root.name][label]
            data=read_archive(a)
            audit=json.loads((root/"replay"/(label+".json")).read_text(encoding="utf8"))
            rows.append(extract(data,audit,version,arm,seed))
            if seed==20883002 and version=="flow":
                vid="V016" if arm=="calendar" else "V000"
                v=data["vehicles"][vid]
                traces.append({"arm":arm,"vehicle":vid,"trips":v["jobs"],"swaps":v["swap"],
                               "returned":v["returned"],"arrival_soc":v["soc"],"time_min":v["return_time"]/60 if v["return_time"] is not None else None})
    with (HERE/"metrics.csv").open("w",newline="",encoding="utf-8-sig") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for arm in sorted({r["arm"] for r in rows}):
        versions={}
        for v in ("before_guard","guard","flow"):
            set_rows=[r for r in rows if r["arm"]==arm and r["version"]==v]
            versions[v]={"mean":means(set_rows),"audit":sum(r["audit_passed"] for r in set_rows)}
        current={r["seed"]:r for r in rows if r["arm"]==arm and r["version"]=="flow"}
        for archived in ("before_guard","guard"):
            pairs=[]
            for r in rows:
                if r["arm"]==arm and r["version"]==archived:
                    n=current[r["seed"]]
                    pairs.append({"seed":r["seed"],**{k:n[k]-r[k] if n[k] is not None and r[k] is not None else None for k in METRICS}})
            versions["vs_"+archived]={"paired":pairs,"mean":means(pairs)}
        groups[arm]=versions
    result={"groups":groups,"rows":rows,"trace_seed02":traces}
    (HERE/"summary.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    fields=("coal_tons","spoil_tons","total_tons","returned","corridor_wait","entry_wait_p95_s","swaps","empty_km")
    for arm,g in groups.items():
        for k in ("flow","vs_guard","vs_before_guard"):
            print(arm,k,{z:round(g[k]["mean"][z],4) for z in fields})
        print("audits",g["flow"]["audit"])


if __name__=="__main__":
    main()

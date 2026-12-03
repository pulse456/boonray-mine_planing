from collections import Counter, defaultdict
from pathlib import Path
import csv
import json
import statistics

from return_guard import P, OLD, ARMS, SEEDS, digest
from tyre_replay import read_archive

KEYS=("total_tons","coal_tons","spoil_tons","completed_trips","swaps","min_swap_arrival_soc",
      "min_all_soc","returned","empty_km","loading_wait_truck_min","swap_wait_truck_min",
      "traffic_wait_truck_min","early_return_before_last_hour","battery_equivalent_kwh",
      "spoil_road_wait_min","coal_road_wait_min","s00077_entry_wait_min")
GUARDS=("higher_ranked_candidates_filtered","production_rerouted","preload_checks","preload_outlet_changes",
        "preload_cancellations","swap_to_continue")


def average(rows, keys):
    return {k:statistics.mean(r[k] for r in rows if r[k] is not None) if any(r[k] is not None for r in rows) else None for k in keys}


def outcomes(d,vid):
    v=d["vehicles"][vid]
    return {"returned":v["returned"],"jobs":v["jobs"],"swap":v["swap"],"soc":v["soc"],
            "return_min":v["return_time"]/60 if v["return_time"] is not None else None,
            "swap_done_min":[z["end_s"]/60 for z in d["services"] if z["vehicle"]==vid and z["kind"]=="swapping" and z["end_s"] is not None]}


def result_rows():
    plan=json.loads((P/"plan.json").read_text(encoding="utf8"))
    rows=[]
    traced=[]
    for arm,seed in plan["jobs"]:
        label=f"{arm}_{seed}"
        previous=OLD/"runs"/(label+".json.gz")
        assert digest(previous)==plan["archive_sha256"][label]
        ds=[read_archive(previous),read_archive(P/"runs"/(label+".json.gz"))]
        checks=[json.loads((root/"replay"/(label+".json")).read_text(encoding="utf8")) for root in (OLD,P)]
        for new,(d,check) in enumerate(zip(ds,checks)):
            guard=d.get("guard_counts",{})
            events=d.get("guard_log",[])
            # Check the load review's projected completion SOC against the
            # measured SOC after unloading, matched by vehicle event order.
            ready=defaultdict(list)
            final=defaultdict(list)
            if new:
                for z in events:
                    if z["action"]=="preload_accept":
                        ready[z["vehicle"]].append(z)
                for z in d["soc_events"]:
                    if z["reason"].startswith("service:") and any(
                        z["reason"]=="service:"+f["id"] for f in d["manifest"]["facilities"]
                        if f["type"] in ("coal_unload","spoil_dump")
                    ):
                        final[z["vehicle"]].append(z)
            observed=[]
            robust=[]
            for vid,records in final.items():
                matched=ready[vid]
                assert len(matched)>=len(records)
                for x,y in zip(matched,records):
                    assert x["time_s"]<=y["time_s"] and y["reason"]=="service:"+x["unload"]
                    observed.append(y["after_soc"]-x["low_unload_soc"])
                    robust.append(x["exit"]["soc_margin"])
            kpi=d["kpi"].copy()
            delay=Counter()
            blocks=d["manifest"]["blocks"]
            for z in d["road_events"]:
                delay[d["vehicles"][z["physical_vehicle"]]["material"]]+=z["extra_delay_s"]/60
                if blocks.get(z["road"],"").startswith("S00077@102:"):
                    delay["s00077"]+=z["node_wait_before_release_s"]/60
            kpi.update(spoil_road_wait_min=delay["spoil"],coal_road_wait_min=delay["coal"],
                       s00077_entry_wait_min=delay["s00077"])
            row={"arm":arm,"seed":seed,"version":"new" if new else "archive","audit_passed":check["passed"],
                 **{k:kpi[k] for k in KEYS},**{k:guard.get(k,0) if new else None for k in GUARDS},
                 "realized_unload_below_bound":sum(z < -1e-6 for z in observed) if new else None,
                 "minimum_unload_slack_vs_bound":min(observed,default=None),
                 "minimum_preload_exit_margin":min(robust,default=None),
                 "audit_errors":json.dumps({**check["error_counts"],**check.get("guard_checks",{})},ensure_ascii=False)}
            rows.append(row)
        if seed==20883002:
            vid="V016" if arm=="calendar" else "V000"
            traced.append({"arm":arm,"vehicle":vid,"old":outcomes(ds[0],vid),"new":outcomes(ds[1],vid)})
    return rows,traced


if __name__=="__main__":
    rows,traced=result_rows()
    with (P/"paired_metrics.csv").open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    groups={}
    for arm in ARMS:
        old=[r for r in rows if r["arm"]==arm and r["version"]=="archive"]
        new=[r for r in rows if r["arm"]==arm and r["version"]=="new"]
        diff=[{"seed":a["seed"],**{k:b[k]-a[k] if a[k] is not None and b[k] is not None else None for k in KEYS}}
              for a,b in zip(old,new)]
        groups[arm]={"archive":average(old,KEYS),"new":average(new,KEYS+GUARDS),
                     "audit_old":sum(r["audit_passed"] for r in old),"audit_new":sum(r["audit_passed"] for r in new),
                     "mean_delta":average(diff,KEYS),"paired_deltas":diff}
    summary={"groups":groups,"rows":rows,"case_trace":traced,
             "scope":"Three previously used exploration seeds. Archived original results retained including unreturned vehicles. Only new guarded variants ran."}
    (P/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps({"groups":{a:{"audit":v["audit_new"],"delta":v["mean_delta"]} for a,v in groups.items()},
                      "traced":traced},ensure_ascii=False,indent=2))

"""Summarize the road configuration contrast by seed and dispatcher."""
import json
from collections import defaultdict
from statistics import mean
import sys

from scenario import HERE, MCF, CYCLE, METHODS, hash_file
sys.path.insert(0, str(CYCLE))
from analyze import measure, distribution
from tyre_replay import read_archive

FOCUS = ("S00110@99","S00111@140","S00071@96","S00077@102")
PRIMARY = ("coal_tons","spoil_tons","total_tons","traffic_wait_truck_min","loading_wait_truck_min",
           "unloading_wait_truck_min","swap_wait_truck_min","combined_wait_truck_min",
           "returned","min_home_soc","min_swap_arrival_soc","return_margin_min")


def metrics(d, audit):
    row, waits = measure(d, audit)
    roads = {rid:defaultdict(float) for rid in FOCUS}
    for event in d["road_events"]:
        parent = event["road"].split(":T",1)[0]
        if parent in roads:
            roads[parent][event["vehicle"]] += event["extra_delay_s"]/60
    row["roads"] = {rid:dict(distribution(list(obs.values())),count=len(obs),total=sum(obs.values()))
                    for rid, obs in roads.items()}
    row["combined_wait_truck_min"] = sum(row[k] for k in (
        "loading_wait_truck_min","unloading_wait_truck_min","swap_wait_truck_min",
        "traffic_wait_truck_min","planned_launch_hold_truck_min"))
    row["assignment"] = d.get("assignment", {})
    row["accepted_dynamic_pads"] = distribution([
        event["exit"]["dynamic_pad_s"]/60 for event in d["decisions"]])
    return row, waits


def compare():
    folders = {"single":CYCLE, "mcf":MCF}
    plan = json.loads((HERE/"plan.json").read_text(encoding="utf8"))
    result = {}
    for method in METHODS:
        seeds = [seed for m,seed in plan["jobs"] if m == method]
        result[method] = {}
        for scenario in ("narrow","ordinary"):
            results = []
            pooled = defaultdict(list)
            folder = folders[method] if scenario == "narrow" else HERE
            for seed in seeds:
                label = (f"full_{seed}" if method=="single" else str(seed)) if scenario=="narrow" else f"{method}_{seed}"
                path = folder/"runs"/f"{label}.json.gz"
                if scenario == "narrow":
                    assert hash_file(path) == plan["narrow_archive_sha256"][f"{method}_{seed}"]
                data = read_archive(path)
                audit = json.loads((folder/"replay"/f"{label}.json").read_text(encoding="utf8"))
                row, waits = metrics(data,audit)
                results.append(dict(seed=seed,**row))
                for k,v in waits.items():
                    pooled[k].extend(v)
            result[method][scenario] = {"rows":results, "audit_passes":sum(r["audit_passed"] for r in results),
                                        "means":{k:mean(r[k] for r in results) for k in PRIMARY},
                                        "waits":{k:distribution(v) for k,v in pooled.items()},
                                        "focus_road_truck_min":{rid:mean(r["roads"][rid]["total"] for r in results) for rid in FOCUS}}
    deltas = {
        method:[dict(seed=n["seed"],**{k:n[k]-o[k] for k in PRIMARY})
                for o,n in zip(result[method]["narrow"]["rows"],result[method]["ordinary"]["rows"])]
        for method in METHODS}
    (HERE/"results.json").write_text(json.dumps(dict(result,deltas=deltas),indent=2,ensure_ascii=False),encoding="utf8")
    for m in METHODS:
        for mode, ds in result[m].items():
            print(m,mode,ds["audit_passes"],{k:round(v,2) for k,v in ds["means"].items()},ds["focus_road_truck_min"])


if __name__ == "__main__":
    compare()

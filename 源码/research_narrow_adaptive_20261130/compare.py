"""Paired congestion and production diagnostics from recorded events only."""
from collections import Counter, defaultdict
from statistics import mean
import json
import sys

from run_study import HERE, SEED_TAGS, METHODS, archive, hash_file, read_archive
from microbatch import CYCLE
sys.path.insert(0,str(CYCLE))
from analyze import measure, distribution

ROADS = ("S00110@99","S00111@140","S00071@96","S00077@102")
KEYS = ("coal_tons","spoil_tons","total_tons","loading_wait_truck_min","unloading_wait_truck_min",
        "swap_wait_truck_min","traffic_wait_truck_min","dispatch_hold_truck_min","total_wait_truck_min",
        "returned","min_home_soc","min_swap_arrival_soc","return_margin_min")


def parent(road):
    return road.split(":T",1)[0]


def road_metrics(data):
    recorder={k:defaultdict(float) for k in ROADS}
    entry=Counter()
    conflict=Counter()
    spill=Counter()
    for r in data["road_events"]:
        name=parent(r["road"])
        if name in recorder:
            recorder[name][r["vehicle"]]+=r["extra_delay_s"]/60
        upstream=r.get("upstream_road")
        if upstream and parent(upstream)!=name and parent(upstream) in ROADS:
            spill[parent(upstream),name]+=r.get("node_wait_before_release_s",0)/60
    for e in data["zone_entries"]:
        name=e["block"].split(":",1)[0]
        entry[name]+=1
        conflict[name]+=e["oldest_opposite_s"] is not None
    return {name:dict(distribution(list(delays.values())),trips=len(delays),total=sum(delays.values()),
                      over_5min=sum(x>5 for x in delays.values()),entry=entry[name],opposed=conflict[name],
                      next_road={to:minutes for (prior,to),minutes in spill.items() if prior==name and minutes>0.001})
            for name,delays in recorder.items()}


def main():
    plan=json.loads((HERE/"plan.json").read_text(encoding="utf8"))
    output={}
    sources={}
    for method in (*SEED_TAGS,*METHODS):
        rows=[]
        queue=defaultdict(list)
        for seed in plan["seeds"]:
            folder,stem=archive(method,seed) if method in SEED_TAGS else (HERE,f"{method}_{seed}")
            path=folder/"runs"/f"{stem}.json.gz"
            audit_path=folder/"replay"/(f"{stem}.json" if method in SEED_TAGS else f"{stem}_audit.json")
            if method in SEED_TAGS:
                assert hash_file(path)==plan["archives"][f"{method}_{seed}"]
            else:
                sources[stem]={"run_sha256":hash_file(path),"audit_sha256":hash_file(audit_path)}
            data=read_archive(path)
            verdict=json.loads(audit_path.read_text(encoding="utf8"))
            row,waits=measure(data,verdict)
            for k,vals in waits.items():
                queue[k].extend(vals)
            row["roads"]=road_metrics(data)
            row["seed"]=seed
            row["dispatch_hold_truck_min"]=sum((h["release_s"]-h["ready_s"])/60 for h in data.get("microbatch_hold",[]))
            row["total_wait_truck_min"]=sum(row[k] for k in (
                "loading_wait_truck_min","unloading_wait_truck_min","swap_wait_truck_min",
                "traffic_wait_truck_min","dispatch_hold_truck_min","planned_launch_hold_truck_min"))
            row["assignment"]=data.get("assignment",{})
            row["gating"]=data.get("gating",{})
            pads=[z["exit"]["dynamic_pad_s"] for z in data["decisions"]]
            row["padded_transport_count"]=sum(x>900.00001 for x in pads)
            row["max_pad_min"]=max(pads)/60
            rows.append(row)
        output[method]={"rows":rows,
                        "means":{k:mean(r[k] for r in rows) for k in KEYS},
                        "waits":{k:distribution(v) for k,v in queue.items()},
                        "replay_passes":sum(r["audit_passed"] for r in rows),
                        "road_means":{r:{k:mean(row["roads"][r][k] for row in rows) for k in
                                         ("trips","total","over_5min","entry","opposed")} for r in ROADS}}
    pairs={}
    for a,b in (("narrow_selective","ordinary_selective"),("narrow_selective","narrow_immediate"),
                ("narrow_aware","narrow_selective"),("narrow_aware","narrow_single"),("narrow_aware","narrow_immediate")):
        pairs[f"{a}_vs_{b}"]=[dict(seed=x["seed"],**{k:x[k]-y[k] for k in KEYS})
                               for x,y in zip(output[a]["rows"],output[b]["rows"])]
    (HERE/"results.json").write_text(json.dumps(dict(output,paired_deltas=pairs,sources=sources),indent=2,
                                              ensure_ascii=False),encoding="utf8")
    for m,z in output.items():
        print(m,z["replay_passes"],{k:round(v,2) for k,v in z["means"].items()})
        print("roads", {k:round(v["total"],2) for k,v in z["road_means"].items()})


if __name__=="__main__":
    main()

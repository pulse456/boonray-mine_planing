"""Compare immediate MCF with the matched, archived single-truck dispatcher."""
from collections import Counter, defaultdict
import json
from statistics import mean
import sys

from immediate import HERE, CYCLE, hash_file
sys.path.insert(0, str(CYCLE))
from analyze import measure, distribution, WAIT_KINDS
from tyre_replay import read_archive


def source_metrics(directory, label):
    path = directory/"runs"/f"{label}.json.gz"
    data = read_archive(path)
    audit = json.loads((directory/"replay"/f"{label}.json").read_text(encoding="utf8"))
    row, waits = measure(data,audit)
    corridors = Counter()
    for r in data["road_events"]:
        corridors[r["road"].split(":T",1)[0]] += r["extra_delay_s"]/60
    row["corridors"] = dict(corridors)
    row["assignment"] = data.get("assignment", {})
    row["start_multi_epochs"] = sum(b["time_s"] < 600 for b in data.get("batch_log", []))
    row["start_multi_requests"] = sum(len(b["requests"]) for b in data.get("batch_log", []) if b["time_s"] < 600)
    row["combined_wait_truck_min"] = sum(row[k] for k in ("loading_wait_truck_min", "unloading_wait_truck_min",
                                       "swap_wait_truck_min", "traffic_wait_truck_min", "planned_launch_hold_truck_min"))
    return row,waits


def main():
    plan = json.loads((HERE/"plan.json").read_text(encoding="utf8"))
    result = {}
    for method, directory in [("single",CYCLE),("mcf",HERE)]:
        rows, events = [], defaultdict(list)
        road_sum = Counter()
        for seed in plan["paired_seeds"]:
            label = f"full_{seed}" if method == "single" else str(seed)
            if method == "single":
                assert hash_file(directory/"runs"/f"{label}.json.gz") == plan["archives"][str(seed)]
            row, waits = source_metrics(directory,label)
            row["seed"] = seed
            rows.append(row)
            road_sum.update(row["corridors"])
            for k,x in waits.items():
                events[k].extend(x)
        result[method] = {
            "rows":rows, "audit":sum(r["audit_passed"] for r in rows),
            "means":{k:mean(r[k] for r in rows) for k,v in rows[0].items() if k != "seed" and type(v) in (float,int)},
            "waits":{k:dict(distribution(events[k]), count=len(events[k])) for k in WAIT_KINDS},
            "roads":{k:v/len(rows) for k,v in road_sum.items()}}
    result["road_deltas"] = dict(sorted(
        ((k,v-result["single"]["roads"].get(k,0)) for k,v in result["mcf"]["roads"].items()),
        key=lambda item:abs(item[1]),reverse=True))
    (HERE/"results.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    for m in ("single","mcf"):
        s = result[m]
        print(m,s["audit"],{k:round(s["means"][k],3) for k in (
            "coal_tons","spoil_tons","total_tons","returned","traffic_wait_truck_min","corridor_truck_min",
            "loading_wait_truck_min","unloading_wait_truck_min","swap_wait_truck_min","combined_wait_truck_min")})
        print("assignment", [row["assignment"] for row in s["rows"]])


if __name__ == "__main__":
    main()

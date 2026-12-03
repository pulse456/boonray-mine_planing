"""Summarize paired runs retaining all outcomes and conserving wait time."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import statistics

from tyre_replay import read_archive, reprice, write_rows

P = Path(__file__).resolve().parent
ARM_NAME = {"reference":"现有放行", "calendar":"路口日历", "platoon":"日历＋有限同向放行", "bay":"日历＋有限同向放行＋会车点"}
CORE = ("total_tons","coal_tons","spoil_tons","min_swap_arrival_soc","road_total_min",
        "junction_wait_min","narrow_wait_min","origin_hold_min","loading_wait_truck_min",
        "unloading_wait_truck_min","swap_wait_truck_min","bay_wait_min","narrow_p95_s",
        "narrow_max_s","battery_equivalent_kwh","swaps","tyre_unit_cny","conditional_axle_cny_per_t",
        "window_error_abs_p95_s","direction_changes","other_road_min","empty_km","returned",
        "narrow_ab_p95_s", "narrow_ba_p95_s","narrow_ab_max_s","narrow_ba_max_s")


def pct(values, p=.95):
    return sorted(values)[max(0, int(p*len(values)+.999999)-1)] if values else 0.


def metric(arm, seed, data, audit):
    manifest = data["manifest"]
    boundary = manifest["blocks"]
    bay = manifest["refuges"]
    add = Counter()
    paths = defaultdict(list)
    narrow = defaultdict(float)
    errors = []
    for z in data["road_events"]:
        active = z["road"]
        paths[z["vehicle"]].append(z)
        wait = z["node_wait_before_release_s"]
        station = "junction_wait" if z["conflict_group"] else (
            "bay_wait" if active in bay else "narrow_wait" if active in boundary else "other_wait"
        )
        add[station] += wait
        if active in boundary or active in bay:
            physical = boundary.get(active,bay.get(active)).split(":")[0]
            narrow[z["vehicle"], physical, z["direction"]] += wait
        add["origin_hold"] += z["origin_hold_s"]
        add["moving_headway"] += z["ready_exit_s"] - z["free_exit_s"]
        add["crossing"] += z["entry_s"] - z["reserved_s"]
        if z.get("public_slot_s") is not None:
            errors.append(abs(z["reserved_s"]-z["public_slot_s"]))
    for road_log in paths.values():
        last = road_log[-1]
        if last["exit_s"] is not None:
            add["terminal_queue"] += last["exit_s"] - last["ready_exit_s"]
    assigned_total = sum(add.values()) / 60
    kpi = data["kpi"]
    if data["pending_traffic"]==0:
        assert abs(assigned_total - kpi["traffic_wait_truck_min"]) < 1e-5, (assigned_total,kpi["traffic_wait_truck_min"])
    costs, heat, _ = reprice(data, manifest)
    central = next(r for r in costs if r["share"]=="central" and r["mass_exponent"]==2 and r["grade_coefficient"]==.25)
    direction_counts = Counter()
    last_direction = {}
    for z in data["zone_entries"]:
        block = z["block"]
        if last_direction.get(block,z["direction"]) != z["direction"]:
            direction_counts[block]+=1
        last_direction[block]=z["direction"]
    ab = [v for (_,_,d),v in narrow.items() if d=="ab"]
    ba = [v for (_,_,d),v in narrow.items() if d=="ba"]
    return {"arm":arm,"seed":seed,"audited":audit["passed"],**kpi,
        "road_total_min":kpi["traffic_wait_truck_min"],
        "junction_wait_min":add["junction_wait"]/60,"crossing_clearance_min":add["crossing"]/60,
        "narrow_wait_min":add["narrow_wait"]/60,"bay_wait_min":add["bay_wait"]/60,
        "origin_hold_min":add["origin_hold"]/60,"other_road_min":sum(add[k] for k in ("other_wait","moving_headway","terminal_queue"))/60,
        "narrow_p95_s":pct(ab+ba),"narrow_max_s":max(ab+ba,default=0),
        "narrow_ab_p95_s":pct(ab),"narrow_ba_p95_s":pct(ba),"narrow_ab_max_s":max(ab,default=0),
        "narrow_ba_max_s":max(ba,default=0),"direction_changes":sum(direction_counts.values()),
        "window_error_abs_p95_s":pct(errors) if errors else None,
        "slot_observations":len(errors),
        "tyre_unit_cny":(central["front_wear_cny"]+central["rear_wear_cny"])/kpi["total_tons"],
        "conditional_axle_cny_per_t":central["conditional_cny_per_t"],
        "audit_details":json.dumps({**audit["error_counts"], **audit["followup_checks"]},ensure_ascii=False)}


def averages(rows, keys):
    return {k:statistics.mean(v) if (v:=[x[k] for x in rows if x[k] is not None]) else None for k in keys}


def main():
    plan = json.loads((P/"paired_plan.json").read_text(encoding="utf8"))
    rows = []
    for seed, arm in plan["jobs"]:
        name = f"{arm}_{seed}"
        file = P/"runs"/(name+".json.gz")
        report = json.loads((P/"replay"/(name+".json")).read_text(encoding="utf8"))
        rows.append(metric(arm,seed,read_archive(file),report))
    write_rows(P/"paired_metrics.csv",rows)
    grouped = {arm:averages([r for r in rows if r["arm"]==arm],CORE) for arm in ARM_NAME}
    contrast = {}
    seed_map = {(r["arm"],r["seed"]):r for r in rows}
    for left,right in (("calendar","reference"),("platoon","calendar"),("bay","platoon"),("bay","reference")):
        deltas = []
        for seed in sorted({s for s,_ in plan["jobs"]}):
            a,b = seed_map[left,seed],seed_map[right,seed]
            deltas.append({k:a[k]-b[k] if a[k] is not None and b[k] is not None else None for k in CORE})
        contrast[f"{left}_vs_{right}"]={"mean":averages(deltas,CORE),
            "min":{k:min(v) if (v:=[r[k] for r in deltas if r[k] is not None]) else None for k in CORE},
            "max":{k:max(v) if (v:=[r[k] for r in deltas if r[k] is not None]) else None for k in CORE},
            "seed_differences":deltas}
    with (P/"tyre_costs.csv").open(encoding="utf-8-sig") as stream:
        old = list(csv.DictReader(stream))
    full_tyre = {}
    for fraction in sorted({float(z["fraction"]) for z in old}):
        records = [z for z in old if z["mode"]=="ordinary" and float(z["fraction"])==fraction]
        central = [z for z in records if z["share"]=="central" and z["mass_exponent"]=="2" and z["grade_coefficient"]=="0.25"]
        all_costs = []
        for grid in {(z["share"],z["mass_exponent"],z["grade_coefficient"]) for z in records}:
            all_costs.append(statistics.mean(float(z["conditional_cny_per_t"]) for z in records if tuple(z[k] for k in ("share","mass_exponent","grade_coefficient"))==grid))
        full_tyre[str(fraction)]={**{k:statistics.mean(float(z[k]) for z in central) for k in ("front_wear_cny","rear_wear_cny","conditional_cny_per_t")},
                                 "conditional_cost_min":min(all_costs),"conditional_cost_max":max(all_costs)}
    with (P/"tyre_cycle_heat.csv").open(encoding="utf-8-sig") as stream:
        heat = [z for z in csv.DictReader(stream) if z["mode"]=="ordinary" and float(z["fraction"])==1.
                and z["share"]=="central" and z["scenario_reference_t_km_h"]=="300"]
    heat_detail = {}
    for axle in ("front","rear"):
        use = [z for z in heat if z["axle"]==axle]
        heat_detail[axle] = {k:statistics.mean(float(z[k]) for z in use) for k in
                             ("median_cycle_proxy","p95_cycle_proxy","median_moving_proxy","over_reference_fraction")}
    output={"paired_runs":len(rows),"audit_passed":sum(r["audited"] for r in rows),
            "audit_failures":[r for r in rows if not r["audited"]],
            "groups":grouped,"contrasts":contrast,"old_tyre_ordinary":full_tyre,"old_heat_full_ordinary":heat_detail}
    (P/"summary.json").write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps({"runs":len(rows),"audit_passed":output["audit_passed"],
                      "tons":{a:v["total_tons"] for a,v in grouped.items()}},indent=2))


if __name__=="__main__":
    main()

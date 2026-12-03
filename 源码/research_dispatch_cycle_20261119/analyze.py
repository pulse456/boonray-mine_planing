"""Measure paired production, queue distributions and safety from archived events."""
from bisect import bisect_left
from collections import Counter, defaultdict
import math
import statistics as stat
import json

from cycle import HERE, FLOW, ARM, STAGES, hash_file
from flow import CORRIDOR, SEEDS, GUARD
from return_guard import OLD
from tyre_replay import read_archive

VERSIONS = ("before", "guard", "flow", *STAGES)
WAIT_KINDS = ("loading", "unloading", "swapping", "corridor")


def percent(values, p):
    return sorted(values)[math.ceil(p * len(values)) - 1] if values else None


def distribution(values):
    if not values:
        return {key: None for key in ("mean", "p50", "p95", "max")}
    return dict(mean=stat.mean(values), p50=stat.median(values), p95=percent(values, .95),
                max=max(values))


def integral_overlap(intervals, t0, t1):
    return sum(max(0, min(t1, b) - max(t0, a)) for a, b in intervals)


def empty_pack_intervals(data):
    inventory = defaultdict(lambda: data["parameters"]["packs_per_station"])
    exhausted_since = {}
    intervals = defaultdict(list)
    for ev in data["pack_events"]:
        fid, t = ev["station"], ev["time_s"]
        inventory[fid] += ev["delta"]
        if inventory[fid] == 0:
            exhausted_since[fid] = t
        elif fid in exhausted_since:
            intervals[fid].append((exhausted_since.pop(fid), t))
    for fid, t in exhausted_since.items():
        intervals[fid].append((t, data["shift_min"] * 60))
    return intervals


def measure(data, audit):
    raw = data["kpi"]
    m = data["manifest"]
    t_end = data["shift_min"] * 60
    waits = defaultdict(list)
    queue_events = defaultdict(list)
    loading_seconds = Counter()
    use = Counter()
    empty_packs = empty_pack_intervals(data)
    with_no_pack = 0.
    longest_swap = {}
    services_by_vehicle = defaultdict(list)
    for x in data["services"]:
        vid, fid = x["vehicle"], x["resource"]
        kind = x["kind"]
        waits[kind].append((x["start_s"] - x["queue_enter_s"]) / 60)
        if kind == "loading":
            use[fid] += 1
            loading_seconds[fid] += x["end_s"] - x["start_s"]
            if x["queue_enter_s"] < x["start_s"]:
                queue_events[fid].extend(((x["queue_enter_s"], 1), (x["start_s"], -1)))
        if kind == "swapping":
            services_by_vehicle[vid].append(x["end_s"])
            empty_time = integral_overlap(empty_packs[fid], x["queue_enter_s"], x["start_s"]) / 60
            with_no_pack += empty_time
            if waits[kind][-1] > longest_swap.get("wait", -1):
                longest_swap = {"vehicle":vid, "station":fid, "wait":waits[kind][-1],
                                "empty_pack_wait":empty_time, "arrival_min":x["queue_enter_s"]/60}
    for entry in data.get("canceled_loading", []):
        if entry["enter_s"] < entry["end_s"]:
            queue_events[entry["resource"]].extend(((entry["enter_s"], 1), (entry["end_s"], -1)))
    start_bursts = Counter()
    started = set()
    focal = defaultdict(float)
    park_start_extra = 0.
    for x in data["road_events"]:
        vid = x["physical_vehicle"]
        if vid not in started:
            started.add(vid)
            fid = data["vehicles"][vid]["home"]
            start_bursts[fid, x["request_s"]] += 1
            park_start_extra += x["extra_delay_s"] / 60 if x["road"] in ("S00200@241:T0", "S00201@242:T0") else 0
        if x["road"].startswith(CORRIDOR + ":"):
            focal[x["vehicle"]] += x["extra_delay_s"] / 60
    waits["corridor"] = list(focal.values())
    returns = [(t_end - x["return_time"]) / 60 for x in data["vehicles"].values() if x["returned"]]
    home_soc = [x["soc"] for x in data["vehicles"].values() if x["returned"]]
    late = Counter(x["material"] for x in data["completed"] if t_end - 3600 <= x["time_s"] <= t_end)
    completed = defaultdict(list)
    for x in data["completed"]:
        completed[x["vehicle"]].append(x["time_s"])
    swap_no_follow = sum(bisect_left(sorted(completed[v]), t) == len(completed[v])
                         for v, swaps in services_by_vehicle.items() for t in swaps)
    focus = [x for x in m["facilities"] if x["type"] in ("coal_shovel", "overburden_shovel")]
    q_max = Counter()
    for fid, events in queue_events.items():
        active = 0
        for _, delta in sorted(events):
            active += delta
            q_max[fid] = max(q_max[fid], active)
    preload = [ev for ev in data.get("guard_log", []) if ev["action"] == "preload_accept"]
    pad = [ev["exit"]["dynamic_pad_s"] / 60 for ev in preload if "dynamic_pad_s" in ev["exit"]]
    checks = data.get("guard_counts", {})
    row = {**{k: raw[k] for k in ("coal_tons", "spoil_tons", "total_tons", "completed_trips",
                                   "returned", "early_return_before_last_hour", "swaps",
                                   "traffic_wait_truck_min", "loading_wait_truck_min",
                                   "unloading_wait_truck_min", "swap_wait_truck_min",
                                   "min_swap_arrival_soc", "empty_km")},
           "audit_passed": audit["passed"], "errors": audit["error_counts"],
           "check_flags":audit.get("guard_checks", {}),
           "min_home_soc":min(home_soc), "return_margin_min":min(returns),
           "return_margin_median":stat.median(returns), "late_coal":late["coal"],
           "late_spoil":late["spoil"], "swap_no_follow":swap_no_follow,
           "longest_swap":longest_swap, "no_pack_truck_min":with_no_pack,
           "planned_launch_hold_truck_min":sum(data.get("launch_schedule_s", {}).values()) / 60,
           "park_traffic_truck_min":park_start_extra,
           "peak_park_start":max(start_bursts.values(),default=0),
           "load_wait_above_30_pct":100 * sum(x > 30 for x in waits["loading"]) / len(waits["loading"]),
           "corridor_truck_min":sum(waits["corridor"]),
           "allocations":{f["id"]:{"count":use[f["id"]],"util_pct":loading_seconds[f["id"]] / t_end * 100,
                                   "max_queue":q_max[f["id"]]} for f in focus},
           "preload_canceled":checks.get("preload_cancellations", 0),
           "preload_count":checks.get("preload_checks", 0), "dynamic_pad":distribution(pad),
           "swap_predictions":sum(ev["action"] == "swap_comparison" for ev in data.get("guard_log", []))}
    return row, waits


def main():
    plan = json.loads((HERE/"plan.json").read_text(encoding="utf8"))
    summaries = {}
    comparative_axes = ("edges", "traffic_roads", "facilities", "blocks", "refuges", "junctions")
    for version in VERSIONS:
        rows, samples = [], defaultdict(list)
        for seed in SEEDS:
            directory = {"before":OLD,"guard":GUARD,"flow":FLOW}.get(version, HERE)
            label = f"{ARM if version not in STAGES else version}_{seed}"
            path = directory/"runs"/f"{label}.json.gz"
            if directory != HERE:
                assert hash_file(path) == plan["archives"][directory.name][label]
            d = read_archive(path)
            if version == "before" and seed == SEEDS[0]:
                reference = {k: d["manifest"][k] for k in comparative_axes}
                physical = d["parameters"]
            assert all(d["manifest"][k] == v for k, v in reference.items())
            assert d["parameters"] == physical and d["source_sha256"] == plan["map_sha256"]
            audit = json.loads((directory/"replay"/f"{label}.json").read_text(encoding="utf8"))
            row, waits = measure(d, audit)
            rows.append(dict(seed=seed, **row))
            for k, vals in waits.items():
                samples[k].extend(vals)
        means = {k:stat.mean(r[k] for r in rows) for k,v in rows[0].items()
                 if type(v) in (int, float) and k != "seed"}
        summaries[version] = {"rows":rows,"mean":means,"audit_passed":sum(r["audit_passed"] for r in rows),
            "waits":{k:dict(distribution(samples[k]), count=len(samples[k])) for k in WAIT_KINDS}}
    (HERE/"results.json").write_text(json.dumps(summaries, indent=2, ensure_ascii=False), encoding="utf8")
    for label, s in summaries.items():
        print(label, s["audit_passed"], {k: round(s["mean"][k],2) for k in (
            "returned", "coal_tons", "spoil_tons", "loading_wait_truck_min", "swap_wait_truck_min",
            "traffic_wait_truck_min", "park_traffic_truck_min", "corridor_truck_min", "return_margin_min")})


if __name__ == "__main__":
    main()

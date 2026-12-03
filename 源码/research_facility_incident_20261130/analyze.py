"""Measure completed production, waiting, recovery and returns from paired replay."""

from bisect import bisect_left
from collections import defaultdict
from math import sqrt
from statistics import mean, median, stdev
import sys

from campaign import HERE, JOINT, METHODS, INCIDENTS, RECOVERY_FRACTION, WINDOW_MIN, read, sha, write

sys.path.insert(0, str(JOINT / "mixed"))
from replay_io import load

FOLLOWUP_MIN = 120
MATERIALS = ("coal", "spoil", "all")
WAIT_STATES = ("queue_load", "queue_dump", "queue_swap", "dispatch_hold")
MAIN = (
    "coal_tons", "spoil_tons", "total_tons", "total_wait_truck_min", "returned",
    "min_arrival_soc", "min_return_soc", "last_return_min", *WAIT_STATES,
)


def metric(replay, result, outage):
    shift = replay["shift_min"]
    tons = defaultdict(float)
    pool = defaultdict(list)
    cumulative = {}
    for row in sorted(replay["production_events"], key=lambda r: r["time"]):
        mat = row["material"]
        assert mat in MATERIALS[:2] and row["time"] <= shift + .001
        tons[mat] += row["payload_t"]
        for key in (mat, "all"):
            pool[key].append((row["time"], row["payload_t"]))
    for key in MATERIALS:
        times, totals = [], [0.]
        for stamp, weight in pool[key]:
            times.append(stamp)
            totals.append(totals[-1] + weight)
        cumulative[key] = times, totals
    waiting = {key: 0. for key in WAIT_STATES}
    for row in replay["trace_segments"]:
        if row["state"] in waiting:
            waiting[row["state"]] += max(0., min(shift, row["end"]) - max(0., row["start"]))
    road_delay = sum(row["road_delay_min"] for row in replay["road_travel_reservations"])
    assert road_delay == 0 and not replay["scenario"]["road_congestion_enabled"]
    assert tons["coal"] == result["kpi"]["coal_tons"] and tons["spoil"] == result["kpi"]["spoil_tons"]
    returned = {row["truck_id"]: row for row in replay["return_events"] if row["time"] <= shift + .001}
    arrive = [row["soc_pct"] for row in replay["swap_arrival_events"]]
    if outage:
        assert result["incidents"] == replay["shared_facility_incidents"]
    return {
        "coal_tons": tons["coal"], "spoil_tons": tons["spoil"], "total_tons": tons["coal"] + tons["spoil"],
        "total_wait_truck_min": sum(waiting.values()), **waiting, "returned": len(returned),
        "min_return_soc": min((r["soc_pct"] for r in returned.values()), default=None),
        "last_return_min": max((r["time"] for r in returned.values()), default=None),
        "min_arrival_soc": min(arrive, default=None), "audit": result["audit"]["passed"],
        "outage_audit": result["outage_audit"]["passed"] if outage else True,
        "return_violations": result["audit"]["violations"],
    }, cumulative


def interval(series, a, b):
    times, cumulative = series
    return cumulative[bisect_left(times, b)] - cumulative[bisect_left(times, a)]


def sustained_recovery(before, after, end):
    qualifying = 0
    for offset in range(0, FOLLOWUP_MIN, WINDOW_MIN):
        lo, hi = end + offset, end + offset + WINDOW_MIN
        base = interval(before, lo, hi)
        value = interval(after, lo, hi)
        qualifying = qualifying + 1 if base > 0 and value >= RECOVERY_FRACTION * base else 0
        if qualifying >= 2:
            return offset + WINDOW_MIN
    return None


def site_stats(event, before_replay, after_replay, before, after):
    arrivals = {}
    for key, log in (("normal", before_replay), ("fault", after_replay)):
        site = sorted(r["start"] for r in log["reservations"] if r["resource_id"] == event.resource)
        resume = min((t - event.end for t in site if t >= event.end), default=None)
        arrivals[key] = dict(during=sum(event.start <= t < event.end for t in site), first_service_min=resume)
    impacts = [r for r in after_replay["private_outage_impacts"] if r["event"] == event.name]
    return {
        "normal": arrivals["normal"], "fault": arrivals["fault"], "direct_delayed_service_count": len(impacts),
        "direct_delayed_service_min": sum(r["service_start"] - r["old_service_start"] for r in impacts),
        "loss_during_tons": {k: interval(before[k], event.start, event.end)
                             - interval(after[k], event.start, event.end) for k in MATERIALS},
        "loss_through_120_min_after_tons": {
            k: interval(before[k], event.start, event.end + FOLLOWUP_MIN)
            - interval(after[k], event.start, event.end + FOLLOWUP_MIN) for k in MATERIALS},
        "sustained_recovery_min": {k: sustained_recovery(before[k], after[k], event.end) for k in MATERIALS},
    }


def inference(values):
    data = [v for v in values if v is not None]
    n = len(data)
    if not n:
        return {"n": 0, "mean": None, "ci95": None, "positive": 0, "negative": 0, "p": None}
    center = mean(data)
    p_value = None
    ci = None
    if n > 1:
        error = stdev(data) / sqrt(n)
        from scipy.stats import t
        critical = float(t.ppf(.975, n - 1))
        ci = [center - critical * error, center + critical * error]
        p_value = float(2 * t.sf(abs(center / error), n - 1)) if error else (0. if center else 1.)
    return {"n": n, "mean": center, "ci95": ci, "positive": sum(x > 0 for x in data),
            "negative": sum(x < 0 for x in data), "p": p_value}


def means(rows):
    return {key: mean(values) if (values := [r[key] for r in rows if r[key] is not None]) else None for key in MAIN}


def report(method_rows):
    out = {}
    for method, records in method_rows.items():
        normal = [r["normal"] for r in records]
        fault = [r["fault"] for r in records]
        data = {
            "normal": means(normal), "fault": means(fault),
            "fault_minus_normal": {key: inference([r["change"][key] for r in records]) for key in MAIN},
            "audits": [sum(r["audit"] and r["outage_audit"] for r in group) for group in (normal, fault)],
            "min_fault_arrival_soc": min((r["min_arrival_soc"] for r in fault if r["min_arrival_soc"] is not None), default=None),
            "min_fault_return_soc": min((r["min_return_soc"] for r in fault if r["min_return_soc"] is not None), default=None),
            "fully_returned": [sum(r["returned"] == 100 for r in group) for group in (normal, fault)],
            "early_trajectory_match": sum(r["pre_onset_outputs_match"] for r in records),
        }
        for event in INCIDENTS:
            local = [r["events"][event.name] for r in records]
            recovery = {}
            for mat in MATERIALS:
                times = [r["sustained_recovery_min"][mat] for r in local]
                observed = [t for t in times if t is not None]
                recovery[mat] = dict(recovered=len(observed), median_recovered=median(observed) if observed else None,
                                     mean_restricted_min=mean(t if t is not None else FOLLOWUP_MIN for t in times))
            resumed = [r["fault"]["first_service_min"] for r in local if r["fault"]["first_service_min"] is not None]
            controls = [r["normal"]["first_service_min"] for r in local if r["normal"]["first_service_min"] is not None]
            data[event.name] = {
                "normal_service_starts_during_mean": mean(r["normal"]["during"] for r in local),
                "fault_service_starts_during": sum(r["fault"]["during"] for r in local),
                "direct_delayed_services_mean": mean(r["direct_delayed_service_count"] for r in local),
                "time_to_first_service_n": len(resumed), "time_to_first_service_median": median(resumed) if resumed else None,
                "normal_time_to_first_service_median": median(controls) if controls else None,
                "loss_during": {k: inference([r["loss_during_tons"][k] for r in local]) for k in MATERIALS},
                "loss_through_120_min_after": {k: inference([r["loss_through_120_min_after_tons"][k] for r in local])
                                              for k in MATERIALS},
                "recovery": recovery,
            }
        out[method] = data
    return out


def pair_effect(rows, a, b, group, metric_name):
    other = {r["seed"]: r[group][metric_name] for r in rows[b]}
    return inference([r[group][metric_name] - other[r["seed"]] for r in rows[a]])


def holm(family):
    adjusted = 0.
    items = sorted(((k, v) for k, v in family.items() if v["p"] is not None), key=lambda x: x[1]["p"])
    for i, (_, item) in enumerate(items):
        adjusted = max(adjusted, min(1., (len(items) - i) * item["p"]))
        item["p_holm"] = adjusted


def compare(rows):
    pairs = (("ss_ambc", "fixed_1min"), ("ss_ambc", "forward_r14"), ("forward_r14", "fixed_1min"))
    out = {f"{a}_vs_{b}": {group: {key: pair_effect(rows, a, b, group, key)
                                   for key in ("coal_tons", "spoil_tons", "total_tons", "total_wait_truck_min")}
                            for group in ("normal", "fault", "change")} for a, b in pairs}
    for group in ("fault", "change"):
        holm({f"{p}.{key}": out[p][group][key] for p in out for key in ("total_tons", "total_wait_truck_min")})
    return out


def compare_recovery(rows):
    result = {}
    for event in INCIDENTS:
        field = {}
        for other in ("fixed_1min", "forward_r14"):
            base = {r["seed"]: r["events"][event.name]["sustained_recovery_min"]["all"] for r in rows[other]}
            diffs = []
            for r in rows["ss_ambc"]:
                own = r["events"][event.name]["sustained_recovery_min"]["all"]
                control = base[r["seed"]]
                diffs.append((own if own is not None else FOLLOWUP_MIN)
                             - (control if control is not None else FOLLOWUP_MIN))
            field[other] = inference(diffs)
        result[event.name] = field
    holm({f"{event}.{method}": value for event, fields in result.items() for method, value in fields.items()})
    return result


def main():
    design = read(HERE / "design.json")
    index_path = design["archive"][f"fixed_1min_{design['seeds'][0]}"]["result"]
    fixed_index = {r["parameters"]["seed"]: r for r in read(index_path)["runs"] if r["label"] == "fixed_1min"}
    rows = {method: [] for method in METHODS}
    for method in METHODS:
        for seed in design["seeds"]:
            stem = f"{method}_{seed}"
            new = read(HERE / "runs" / (stem + ".json"))
            assert new["design_sha256"] == sha(HERE / "design.json")
            old = design["archive"][stem]
            assert sha(old["replay"]) == old["replay_sha256"] and sha(new["replay_file"]) == new["replay_sha256"]
            normal_loaded, fault_loaded = load(old["replay"]), load(new["replay_file"])
            old_result = fixed_index[seed] if method == "fixed_1min" else read(old["result"])
            normal, before = metric(normal_loaded, old_result, False)
            fault, after = metric(fault_loaded, new, True)
            for key in ("policy_config_sha256", "seed"):
                assert old_result["parameters"][key] == new["parameters"][key]
            def pre(log):
                return sorted((r["truck_id"], r["time"], r["material"]) for r in log["production_events"]
                              if r["time"] < INCIDENTS[0].start)
            entry = {
                "seed": seed, "normal": normal, "fault": fault, "pre_onset_outputs_match": pre(normal_loaded) == pre(fault_loaded),
                "change": {key: fault[key] - normal[key] if fault[key] is not None and normal[key] is not None
                           else None for key in MAIN},
                "events": {e.name: site_stats(e, normal_loaded, fault_loaded, before, after) for e in INCIDENTS},
                "fault_replay": new["replay_file"],
            }
            rows[method].append(entry)
    write(HERE / "analysis.json", {"methods": report(rows), "comparisons": compare(rows), "rows": rows,
                                   "recovery_comparison": compare_recovery(rows), "followup_min": FOLLOWUP_MIN})
    for method, records in rows.items():
        print(method, len(records), [sum(r[arm]["audit"] for r in records) for arm in ("normal", "fault")],
              [round(mean(r[arm]["total_tons"] for r in records), 2) for arm in ("normal", "fault")], flush=True)


if __name__ == "__main__":
    main()

"""Compare new policies with the matched facility-outage and no-outage archives."""

from collections import Counter, defaultdict
from statistics import mean

from run_campaign import HERE, PREVIOUS, REFERENCES, STAGES, STATION, read, sha, write
import analyze as previous
from replay_io import load


METHODS = (*REFERENCES, *STAGES)
KEYS = ("coal_tons", "spoil_tons", "total_tons", "total_wait_truck_min", "queue_swap")
WINDOWS = {"outage": (347., 374.), "first_30": (374., 404.), "through_120": (347., 494.)}
PAIRS = (
    ("station_calendar", "ss_ambc"),
    ("preventive_review", "station_calendar"),
    ("preventive_review", "ss_ambc"),
    ("preventive_review", "forward_r14"),
)


def signature(log, stop=STATION.start):
    """Exactly compare committed production, trips and services in a time range."""
    fields = (("production_events", "time"), ("reservations", "start"),
              ("road_travel_reservations", "start"), ("swap_arrival_events", "time"),
              ("return_events", "time"))
    return [[row for row in log[name] if row[time] < stop] for name, time in fields]


def swap_counts(kpi):
    return {k: kpi[k] for k in ("swap_count", "preventive_swap_count", "forced_swap_count")}


def station_metrics(log):
    data = {}
    for window, (lo, hi) in WINDOWS.items():
        stations = defaultdict(Counter)
        for trace in log["trace_segments"]:
            if trace["state"] == "queue_swap":
                stations[trace["target_id"]]["waiting"] += max(0, min(hi, trace["end"]) - max(lo, trace["start"]))
            elif trace["state"] == "to_swap" and lo <= trace["start"] < hi:
                stations[trace["target_id"]]["departures"] += 1
        for event in log["charging_events"]:
            sid = event["station_id"]
            if lo <= event["arrival_time"] < hi:
                stations[sid]["arrivals"] += 1
            if lo <= event["service_start"] < hi:
                stations[sid]["starts"] += 1
        data[window] = dict(stations)
    return data


def aggregate_station(rows):
    keys = ("waiting", "departures", "arrivals", "starts")
    out = {}
    for arm in ("normal", "fault"):
        out[arm] = {}
        for window in WINDOWS:
            values = [r["stations"][arm][window] for r in rows]
            sites = sorted({station for record in values for station in record})
            out[arm][window] = {station: {key: mean(r.get(station, {}).get(key, 0) for r in values)
                                         for key in keys} for station in sites}
    return out


def collect():
    design_path = HERE / "design.json"
    design = read(design_path)
    prior_design = PREVIOUS / "design.json"
    assert sha(prior_design) == design["prior_design_sha256"]
    assert sha(PREVIOUS / "analysis.json") == design["prior_analysis_sha256"]
    for filename, checksum in design["sources"].items():
        assert sha(filename) == checksum
    archive = read(prior_design)["archive"]
    rows = {method: [] for method in METHODS}
    for seed in design["seeds"]:
        baseline_signature = None
        station_calendar_signature = None
        normal_cache = {}
        for method in METHODS:
            original = method if method in REFERENCES else "ss_ambc"
            source = archive[f"{original}_{seed}"]
            if original not in normal_cache:
                normal_result = read(source["result"])
                assert sha(source["replay"]) == source["replay_sha256"]
                normal_log = load(source["replay"])
                normal, before = previous.metric(normal_log, normal_result, False)
                normal.update(swap_counts(normal_result["kpi"]))
                normal_cache[original] = (normal_result, normal_log, normal, before, station_metrics(normal_log))
            normal_result, normal_log, normal, before, normal_stations = normal_cache[original]
            fault_path = (PREVIOUS if method in REFERENCES else HERE) / "runs" / f"{method}_{seed}.json"
            result = read(fault_path)
            assert result["design_sha256"] == sha(prior_design if method in REFERENCES else design_path)
            assert result["model_sha256"] == design["parent_model_sha256"]
            assert result["joint_noise_spec"] == design["noise"]
            assert result["incidents"] == design["incidents"] and result["paired_seed"] == seed
            assert sha(result["replay_file"]) == result["replay_sha256"]
            assert result["parameters"]["policy_config_sha256"] == normal_result["parameters"]["policy_config_sha256"]
            fault_log = load(result["replay_file"])
            fault, after = previous.metric(fault_log, result, True)
            fault.update(swap_counts(result["kpi"]))
            if method == "ss_ambc":
                baseline_signature = signature(fault_log)
            pre = signature(fault_log) == baseline_signature if method != "forward_r14" else None
            if method in STAGES:
                assert pre, (method, seed, "policy changed pre-incident decisions")
            same_as_stage_one = None
            if method == STAGES[0]:
                station_calendar_signature = signature(fault_log, float("inf"))
            elif method == STAGES[1]:
                same_as_stage_one = signature(fault_log, float("inf")) == station_calendar_signature
            rows[method].append(dict(
                seed=seed, normal=normal, fault=fault, pre_onset_outputs_match=pre,
                change={key: fault[key] - normal[key] if normal[key] is not None and fault[key] is not None else None
                        for key in normal if isinstance(normal[key], (int, float))},
                events={event.name: previous.site_stats(event, normal_log, fault_log, before, after)
                        for event in previous.INCIDENTS},
                stations={"normal": normal_stations, "fault": station_metrics(fault_log)},
                same_execution_as_stage_one=same_as_stage_one,
                counters=result.get("recovery_counters", {}),
                result=str(fault_path), replay=result["replay_file"], normal_replay=source["replay"],
            ))
    return rows


def comparisons(rows):
    result = {}
    for method, control in PAIRS:
        by_seed = {r["seed"]: r for r in rows[control]}
        result[f"{method}_vs_{control}"] = {
            arm: {key: previous.inference([r[arm][key] - by_seed[r["seed"]][arm][key] for r in rows[method]])
                  for key in KEYS} for arm in ("fault", "change")}
    previous.holm({f"{pair}.{arm}.{key}": by_arm[arm][key]
                   for pair, by_arm in result.items() for arm in ("fault", "change")
                   for key in ("total_tons", "total_wait_truck_min")})
    return result


def main():
    rows = collect()
    summaries = previous.report({
        method: [dict(r, pre_onset_outputs_match=bool(r["pre_onset_outputs_match"])) for r in group]
        for method, group in rows.items()
    })
    for method, group in rows.items():
        summaries[method]["swap_counts"] = {
            arm: {k: mean(r[arm][k] for r in group)
                  for k in ("swap_count", "preventive_swap_count", "forced_swap_count")}
            for arm in ("normal", "fault")}
        summaries[method]["stations"] = aggregate_station(group)
        counts = Counter()
        for run in group:
            counts.update(run["counters"])
        summaries[method]["activity"] = dict(counts)
        summaries[method]["activity_run_counts"] = {
            key: sum(r["counters"].get(key, 0) > 0 for r in group) for key in counts}
    result = {"methods": summaries, "comparisons": comparisons(rows), "rows": rows}
    write(HERE / "analysis.json", result)
    for method, values in summaries.items():
        print(method, values["fault"]["total_tons"], values["fault"]["total_wait_truck_min"],
              values["fully_returned"], values["audits"], values["activity"], flush=True)


if __name__ == "__main__":
    main()

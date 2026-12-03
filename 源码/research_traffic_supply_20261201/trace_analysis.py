"""Reconstruct the registered congestion window from the three 20884005 traces."""

from collections import defaultdict
from hashlib import file_digest
from itertools import groupby
from pathlib import Path
from statistics import median
import gzip
import json

HERE = Path(__file__).resolve().parent
SEED = 20884005
WINDOW = (660 * 60, 1020 * 60)
UPSTREAM = "S00071@96:T4"
RECEIVING = "S00110@99:T4"
LOADERS = ("FAC_006", "FAC_009", "FAC_010")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def load_trace(path, expected):
    with Path(path).open("rb") as file:
        assert file_digest(file, "sha256").hexdigest() == expected
    with gzip.open(path, "rt", encoding="utf8") as file:
        return json.load(file)


def full_spans(rows, capacity):
    events = [(stamp, step) for row in rows for stamp, step in
              ((row["reserved_s"], 1), (row["exit_s"], -1))]
    occupancy, start, spans = 0, None, []
    for stamp, changes in groupby(sorted(events), key=lambda x: x[0]):
        occupancy += sum(step for _, step in changes)
        assert 0 <= occupancy <= capacity
        if occupancy == capacity and start is None:
            start = stamp
        elif occupancy < capacity and start is not None:
            spans.append((start, stamp))
            start = None
    assert occupancy == 0 and start is None
    return spans


def clipped(row, interval=WINDOW):
    start, end = row
    lo, hi = interval
    return max(0., min(end, hi) - max(start, lo))


def window_flow(log):
    movements = log["road_events"]
    receiving = [row for row in movements if row["road"] == RECEIVING and row["direction"] == "ba"]
    direct = [row for row in receiving if row["upstream_road"] == UPSTREAM]
    assert all(row["payload_t"] == 0 and log["vehicles"][row["physical_vehicle"]]["material"] == "spoil"
               for row in direct)
    waits = [(row["node_ready_s"], row["reserved_s"]) for row in direct]
    cap = log["challenge"]["entry_capacity_per_direction"]
    full = full_spans(receiving, cap)
    delay = sum(row["node_wait_before_release_s"] for row in direct) / 60
    upper = 60 * log["shift_min"]
    hours = range(0, int(upper), 3600)
    hourly = [
        dict(start_min=t / 60,
             wait=sum(clipped(pair, (t, t + 3600)) for pair in waits) / 60,
             full=sum(clipped(pair, (t, t + 3600)) for pair in full) / 60,
             ready=sum(t <= row["node_ready_s"] < t + 3600 for row in direct),
             admit=sum(t <= row["reserved_s"] < t + 3600 for row in direct)) for t in hours
    ]
    assert abs(sum(r["wait"] for r in hourly) - delay) < 1e-6
    last = {}
    for row in movements:
        last[row["vehicle"]] = row
    service = defaultdict(list)
    for row in log["services"]:
        if row["kind"] == "loading":
            service[row["resource"]].append(row)
    arrival_site = {(r["vehicle"], r["queue_enter_s"]): site
                    for site, group in service.items() for r in group}
    tasks = defaultdict(int)
    for row in direct:
        site = arrival_site.get((row["physical_vehicle"], last[row["vehicle"]]["exit_s"]), "other")
        tasks[site] += 1
    lo, hi = WINDOW
    loaders = {site: {
        "loading_starts": sum(lo <= r["start_s"] < hi for r in service[site]),
        "open_idle_min": (hi - lo - sum(clipped((r["start_s"], r["end_s"])) for r in service[site])) / 60,
        "full_shift_completed": sum(row["loader"] == site for row in log["completed"]),
    } for site in LOADERS}
    exits = sorted(r["exit_s"] for r in receiving if lo <= r["exit_s"] < hi)
    return {
        "window_min": [lo / 60, hi / 60], "link_count": len(direct), "link_wait_truck_min": delay,
        "window_link_wait_truck_min": sum(map(clipped, waits)) / 60,
        "window_receiving_full_min": sum(map(clipped, full)) / 60,
        "over_five_min": sum(r["node_wait_before_release_s"] > 300 for r in direct),
        "first_over_five_min_at": min((r["node_ready_s"] / 60 for r in direct
                                      if r["node_wait_before_release_s"] > 300), default=None),
        "peak_waiting_at_link": max((sum(a <= t < b for a, b in waits) for t, _ in waits), default=0),
        "window_receiving_exit_count": len(exits),
        "window_median_exit_gap_s": median(gap for a, b in zip(exits, exits[1:]) if (gap := b - a) > 0)
        if len(exits) >= 2 else None,
        "window_spoil_tons": sum(row["tons"] for row in log["completed"]
                                 if row["material"] == "spoil" and lo <= row["time_s"] < hi),
        "observed_link_destinations": dict(tasks), "loaders": loaders, "hourly": hourly,
    }


def main():
    design, result = read(HERE / "design.json"), read(HERE / "results.json")
    baseline = design["archives"]
    new, = (row for row in result["spillback_supply"]["rows"] if row["seed"] == SEED)
    paths = {method: (baseline[f"{method}/{SEED}"]["run"], baseline[f"{method}/{SEED}"]["sha256"])
             for method in ("reference", "calendar_selective")}
    paths["spillback_supply"] = (new["path"], new["run_sha256"])
    evidence = {}
    for method, (path, checksum) in paths.items():
        evidence[method] = window_flow(load_trace(path, checksum))
        archived, = (r for r in result[method]["rows"] if r["seed"] == SEED)
        assert abs(evidence[method]["link_wait_truck_min"] - archived["spillback_to_110_truck_min"]) < 1e-6
    (HERE / "trace_summary.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf8")
    for method, metrics in evidence.items():
        print(method, {k: round(v, 2) for k, v in metrics.items() if isinstance(v, (int, float))}, flush=True)


if __name__ == "__main__":
    main()

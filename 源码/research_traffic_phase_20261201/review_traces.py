"""Read completed simulations to separate narrow-road entry wait and spillback."""

from itertools import groupby
from pathlib import Path
from hashlib import file_digest
import gzip
import json

HERE = Path(__file__).resolve().parent
METHODS = ("calendar_selective", "spillback_supply", "phase_supply")
FOCUS_SEEDS = (20884003, 20884005)
S71, S110 = "S00071@96", "S00110@99"
ENTRY = {("ab", S71 + ":T0", S71 + ":T1"), ("ba", S71 + ":T4", S71 + ":T3")}
LOADERS = ("FAC_006", "FAC_009", "FAC_010")
WINDOWS = {20884003: (240., 480.), 20884005: (660., 1020.)}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def trace(path, expected):
    with Path(path).open("rb") as stream:
        assert file_digest(stream, "sha256").hexdigest() == expected
    with gzip.open(path, "rt", encoding="utf8") as data:
        return json.load(data)


def full_periods(rows, capacity, end):
    marks = [(t, delta) for row in rows
             for t, delta in ((row["reserved_s"], 1), (row["exit_s"] if row["exit_s"] is not None else end, -1))
             if row["reserved_s"] < end]
    count, first = 0, None
    periods = []
    for instant, changes in groupby(sorted(marks), key=lambda item: item[0]):
        count += sum(delta for _, delta in changes)
        if first is None and count >= capacity:
            first = instant
        if first is not None and count < capacity:
            periods.append((first, instant))
            first = None
    assert count == 0 and first is None
    return periods


def overlap(a, b, lo, hi):
    return max(0., min(b, hi) - max(a, lo))


def details(log, seed):
    road = log["road_events"]
    receivers = [row for row in road if row["road"] == S110 + ":T4" and row["direction"] == "ba"]
    transitions = [r for r in receivers if r["upstream_road"] == S71 + ":T4"]
    core_waits = [r for r in road if (r["direction"], r["upstream_road"], r["road"]) in ENTRY]
    assert all(r["payload_t"] == 0 and log["vehicles"][r["physical_vehicle"]]["material"] == "spoil"
               for r in transitions)
    end = 60 * log["shift_min"]
    full = full_periods(receivers, log["challenge"]["entry_capacity_per_direction"], end)
    from_min, to_min = WINDOWS[seed]
    lo, hi = 60 * from_min, 60 * to_min
    return dict(
        window=[from_min, to_min],
        full_shift_entry_wait=sum(r["node_wait_before_release_s"] for r in core_waits) / 60,
        window_entry_wait=sum(overlap(r["node_ready_s"], r["reserved_s"], lo, hi) for r in core_waits) / 60,
        link_crossings=len(transitions),
        full_shift_link_wait=sum(r["node_wait_before_release_s"] for r in transitions) / 60,
        link_wait_over_five=sum(r["node_wait_before_release_s"] > 300 for r in transitions),
        longest_continuous_full_min=max(((b - a) / 60 for a, b in full), default=0.),
        full_window_min=sum(overlap(a, b, lo, hi) for a, b in full) / 60,
        production_window=sum(r["tons"] for r in log["completed"]
                              if r["material"] == "spoil" and lo <= r["time_s"] < hi),
        starts_window={loader: sum(r["kind"] == "loading" and r["resource"] == loader and lo <= r["start_s"] < hi
                                   for r in log["services"]) for loader in LOADERS},
        spoil_trips_by_loader={loader: sum(r["loader"] == loader for r in log["completed"]) for loader in LOADERS},
    )


def main():
    design, results = read(HERE / "design.json"), read(HERE / "results.json")
    reviews = {}
    for seed in FOCUS_SEEDS:
        reviews[str(seed)] = by_method = {}
        for method in METHODS:
            row, = (r for r in results[method]["rows"] if r["seed"] == seed)
            source = (dict(run=row["path"], sha256=row["run_sha256"]) if method == METHODS[-1]
                      else design["archives"][f"{method}/{seed}"])
            by_method[method] = summary = details(trace(source["run"], source["sha256"]), seed)
            assert abs(summary["full_shift_link_wait"] - row["spillback_to_110_truck_min"]) < 1e-6
            print(seed, method, summary, flush=True)
    (HERE / "trace_summary.json").write_text(json.dumps(reviews, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()

"""Reprice completed movements by axle group. Operation logs are read only."""
from collections import defaultdict
import bisect
import csv
import gzip
import json
import math
from pathlib import Path
import statistics

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "research_extensions_20261118"
AXLES = {"front": 2, "rear": 8}
SHARES = {"rear_light": (.48, .40), "central": (.45, .35), "rear_heavy": (.42, .30)}
PRICE, LIFE_H, REF_SPEED, REF_MASS = 8000, 4000, 20, 145
PACE_LIMITS = (200, 300, 400)  # Hypothetical t km/h, never certified ratings.
GRID = [(share, wear, heat) for share in SHARES for wear in (1, 2, 3) for heat in (0, .25, .75)]


def reprice(result, manifest):
    edges = {(e["road"], e["direction"]): e for e in manifest["edges"]}
    cycle_bins = defaultdict(list)
    for trip in result["completed"]:
        cycle_bins[trip["vehicle"]].append(trip["time_s"])
    for times in cycle_bins.values():
        times.sort()
    travel = defaultdict(lambda: [0., 0., 0., 0.])
    wear = defaultdict(float)
    route_wear = defaultdict(float)
    prior_wear = 0.
    for event in result["road_events"]:
        if event["exit_s"] is None:
            continue
        edge = edges[event["road"], event["direction"]]
        km = edge["length_m"] / 1000
        q = event["payload_t"]
        gross = 58 + q
        mass_ratio = gross / REF_MASS
        prior_wear += 2 * km * mass_ratio**2
        duration = event["free_exit_s"] - event["entry_s"]
        # This grade proxy is a sensitivity, not a measured abrasion coefficient.
        grade_factor = min(abs(edge["grade_pct"]) / 8, 1)
        actual_speed = event["realized_speed_mps"] * 3.6
        wear["mechanical"] += km * mass_ratio**2
        vid = event["physical_vehicle"]
        interval = bisect.bisect_left(cycle_bins[vid], event["exit_s"])
        for name, (empty_front, loaded_front) in SHARES.items():
            front = empty_front + (loaded_front-empty_front) * min(q / 87, 1.)
            for axle, share in (("front", front), ("rear", 1-front)):
                ratio = gross * share / AXLES[axle] / (REF_MASS / sum(AXLES.values()))
                base = AXLES[axle] * PRICE / (LIFE_H * REF_SPEED) * km
                for power in (1, 2, 3):
                    wear[name, power, axle, "base"] += base * ratio**power
                    wear[name, power, axle, "grade"] += base * ratio**power * grade_factor
                if name == "central":
                    route_wear[edge["parent"], axle] += base * ratio**2 * (1 + .25 * grade_factor)
                row = travel[name, vid, interval, axle]
                row[0] += km
                row[1] += km * gross * share / AXLES[axle]
                row[2] += duration / 3600
                row[3] += km * max(0., actual_speed / REF_SPEED - 1.)**2
    assert math.isclose(prior_wear, result["kpi"]["wear_scenario_cny"], abs_tol=1e-4)
    thermal = defaultdict(list)
    for (name, vid, interval, axle), (km, load_km, move_h, _) in travel.items():
        ends = cycle_bins[vid]
        if 0 < interval < len(ends):
            hours = (ends[interval] - ends[interval-1]) / 3600
            if hours > 0:
                thermal[name, axle].append((load_km / hours, load_km / move_h, km))
    rows = []
    kpi = result["kpi"]
    for name, power, grade in GRID:
        row = {"share": name, "mass_exponent": power, "grade_coefficient": grade}
        for axle in AXLES:
            row[f"{axle}_wear_cny"] = wear[name, power, axle, "base"] + grade * wear[name, power, axle, "grade"]
        row["mechanical_cny"] = wear["mechanical"]
        row["conditional_cny_per_t"] = (
            kpi["conditional_cost_cny"] - prior_wear + row["front_wear_cny"]
            + row["rear_wear_cny"] + row["mechanical_cny"]
        ) / kpi["total_tons"]
        rows.append(row)
    therm = []
    for (name, axle), values in thermal.items():
        x = sorted(v[0] for v in values)
        for rating in PACE_LIMITS:
            therm.append({
                "share": name, "axle": axle, "scenario_reference_t_km_h": rating,
                "complete_cycles": len(x), "median_cycle_proxy": statistics.median(x),
                "p95_cycle_proxy": x[math.ceil(.95*len(x))-1], "peak_cycle_proxy": max(x),
                "median_moving_proxy": statistics.median(v[1] for v in values),
                "over_reference_fraction": sum(v > rating for v in x)/len(x),
            })
    route = [{"road": rid, "axle": axle, "conditional_wear_cny": money}
             for (rid, axle), money in route_wear.items()]
    return rows, therm, route


def read_archive(file):
    with gzip.open(file, "rt", encoding="utf8") as stream:
        return json.load(stream)


def write_rows(file, rows):
    with file.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    frozen = json.loads((PREVIOUS / "network_exploration_plan.json").read_text(encoding="utf8"))
    costs, heat, roads = [], [], []
    for job in frozen["jobs"]:
        mode, span, q, seed = (job[k] for k in ("mode", "narrow_m", "fraction", "seed"))
        name = f"mixed_{mode}_{span:g}m_q{q:g}_n100_s{seed}_T1260.json.gz"
        result = read_archive(PREVIOUS / "network_runs/v3" / name)
        model = json.loads((PREVIOUS / "network_model_manifests" / f"{mode}_{span}.json").read_text(encoding="utf8"))
        for dest, rows in zip((costs, heat, roads), reprice(result, model)):
            dest.extend({**job, **row} for row in rows)
    for name, rows in (("tyre_costs", costs), ("tyre_cycle_heat", heat), ("tyre_road_costs", roads)):
        write_rows(HERE / f"{name}.csv", rows)
    params = {"archived_runs": len(frozen["jobs"]), "nominal_tyre_groups": AXLES,
              "front_mass_fraction_empty_and_87t": SHARES, "price_cny": PRICE,
              "life_h": LIFE_H, "reference_km_h": REF_SPEED, "reference_mass_t": REF_MASS,
              "heat_references_t_km_h": PACE_LIMITS, "cost_rows": len(costs),
              "heat_rows": len(heat), "road_rows": len(roads),
              "scope": "Scenario estimates only. Rear group is aggregated, not asserted axle count. Cycle heat proxy includes stationary time; moving proxy shown separately. No tyre rating or maintenance certification."}
    (HERE / "tyre_assumptions.json").write_text(json.dumps(params, indent=2), encoding="utf8")
    print(params)

"""Local preflight and replay of serialized traffic and production events."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import math
import sys
import tempfile

from traffic_followup import ARMS, TrafficZones, PairedRun, configure
from traffic_event_base import Road
from physical_replay import audit as physical_replay
from tyre_replay import read_archive

HERE = Path(__file__).resolve().parent


def road(name, direction="ab", cross=None):
    d = {"road": name, "direction": direction}
    if cross:
        d["conflict_group"] = cross
    return d


def preflight():
    results = {}
    t = TrafficZones([Road("A", 20), Road("B", 20)], {"J": 5}, {}, {}, False, noise=0)
    t.add("a", [road("A",cross="J")])
    t.add("b", [road("B",cross="J")])
    run = t.run()
    assert run["audit"]["passed"]
    assert [z["reserved_s"] for z in run["traversals"]] == [0.,5.]
    results["intersection_mutex_and_wait"] = True

    t = TrafficZones([Road("A",100,1),Road("B",20,1)], {"J":5}, {}, {}, False, noise=0)
    t.add("slow",[road("A")],speed_mps=1)
    t.add("following",[road("B"),road("A",cross="J")],start=1)
    run = t.run()
    cross = next(x for x in run["traversals"] if x["vehicle"]=="following" and x["road"]=="A")
    assert cross["reserved_s"]>=100 and run["audit"]["passed"]
    results["blocked_exit_no_junction_entry"] = True

    for bay in (False,True):
        r = [Road("L",50,2,True,3),Road("M",30,1,not bay,3),Road("R",50,2,True,3)]
        b = {"L":"left","R":"right"} if bay else {z:"whole" for z in ("L","M","R")}
        t = TrafficZones(r,{},b,{"M":"bay"} if bay else {},True,noise=0)
        for i in range(6):
            seq = ("L","M","R") if i%2==0 else ("R","M","L")
            dr = "ab" if i%2==0 else "ba"
            t.add(str(i),[road(a,dr) for a in seq],start=i)
        run = t.run()
        assert run["complete"] and run["audit"]["passed"]
        data = {"road_events":run["traversals"],"zone_entries":t.entries,
                "manifest":{"blocks":b,"refuges":{"M":"bay"} if bay else {},
                            "platoon_cap":3,"opposite_wait_gate_s":45}}
        assert not zone_audit(data)
        results["opposed_drained_before_switch" if not bay else "bay_slot_capacity_and_simultaneous_meet"] = True
        if bay:
            a = next(z for z in run["traversals"] if z["vehicle"]=="0" and z["road"]=="L")
            b_row = next(z for z in run["traversals"] if z["vehicle"]=="1" and z["road"]=="R")
            assert max(a["entry_s"],b_row["entry_s"]) < min(a["exit_s"],b_row["exit_s"])
    t = TrafficZones([Road("N",200,10,True,3)],{},{"N":"whole"}, {}, True,noise=0)
    t.add("leader",[road("N")],speed_mps=4)
    t.add("opposite",[road("N","ba")],start=1,speed_mps=4)
    for i in range(8):
        t.add(f"train{i}",[road("N")],start=i+2,speed_mps=4)
    assert t.run()["complete"]
    direction_before_switch = [z for z in t.entries if z["direction"]=="ab" and z["time_s"] < next(a["time_s"] for a in t.entries if a["direction"]=="ba")]
    assert len(direction_before_switch)==4
    results["max_three_additional_with_opposition"] = True

    n, blocks, refuges = configure("calendar")
    sim = PairedRun(n,blocks,refuges,"calendar",seed=20883001,trucks=2,shift_min=240)
    node = sorted(n.junctions)[0]
    key = "J:"+node
    sim.published[key]=[(20,"A"),(21,"B")]
    sim.public_intents={("A",key):20,("B",key):21}
    sim.refresh_slots()
    assert sim.calendar_time(key,21)==30 and sim.calendar_time(key,10)==10
    before = sim.slot_snapshot.copy()
    sim.engine.event(100,"hidden_probe","secret")
    sim.refresh_slots()
    assert before==sim.slot_snapshot
    results["calendar_slot_insertion_and_future_event_isolation"] = True
    lengths = []
    for arm in ARMS:
        n,b,r = configure(arm)
        lengths.append([(e["road"],e["direction"],e["length_m"]) for e in n.edges.values()])
    assert all(q==lengths[0] for q in lengths)
    results["paired_physical_geometry"] = True
    (HERE/"preflight.json").write_text(json.dumps(results,indent=2),encoding="utf8")
    print(news := {"passed":len(results), "checks":results})


def zone_audit(data):
    errors = Counter()
    manifest = data["manifest"]
    blocks = manifest["blocks"]
    events = defaultdict(list)
    road_data = defaultdict(list)
    for row in data["road_events"]:
        road_data[row["vehicle"]].append(row)
        block = blocks.get(row["road"])
        if block and row["exit_s"] is not None:
            events[block].append((row["reserved_s"],1,row["direction"]))
            events[block].append((row["exit_s"],-1,row["direction"]))
    for block, intervals in events.items():
        occupancy = Counter()
        for t, delta, direction in sorted(intervals):
            occupancy[direction]+=delta
            if occupancy["ab"] and occupancy["ba"]:
                errors["shared_block_opposing_overlap"]+=1
    if "refuges" in manifest:
        claims = defaultdict(list)
        for z in data["zone_entries"]:
            refuge = z["refuge"]
            if not refuge:
                continue
            row = next((r for r in road_data[z["vehicle"]] if r["road"]==refuge[0]
                        and r["direction"]==refuge[1] and r["reserved_s"]>=z["time_s"]),None)
            if row is None or row["exit_s"] is None:
                errors["missing_refuge_claim_release"]+=1
            else:
                claims[tuple(refuge)].append((z["time_s"],row["exit_s"]))
        for intervals in claims.values():
            intervals.sort()
            if any(b[0]<a[1]-1e-7 for a,b in zip(intervals,intervals[1:])):
                errors["refuge_reserved_beyond_capacity"]+=1
    if manifest.get("arm") in ("platoon","bay"):
        if any(z["committed_with_opposition"]>manifest["platoon_cap"] for z in data["zone_entries"]):
            errors["platoon_rule"]+=1
    return errors


def full_audit(file, data=None):
    if data is None:
        data = read_archive(file)
    with tempfile.TemporaryDirectory(prefix="traffic_manifest_") as temp:
        manifest = Path(temp)/"manifest.json"
        manifest.write_text(json.dumps(data["manifest"]),encoding="utf8")
        report = physical_replay(file,manifest)
    extra = zone_audit(data)
    if data["pending_traffic"]:
        extra["pending_traffic"] = data["pending_traffic"]
    for row in data["road_events"]:
        if not 0<=row["origin_hold_s"] <= data["manifest"]["hold_max_s"]:
            extra["hold_bound"]+=1
        if not .9-1e-8<=row["execution_factor"]<=1.1+1e-8:
            extra["execution_noise_bound"]+=1
    report["followup_checks"] = dict(extra)
    report["passed"] = report["passed"] and not extra
    return report


if __name__ == "__main__":
    if len(sys.argv)==1:
        preflight()
    else:
        report=full_audit(Path(sys.argv[1]))
        print(json.dumps({k:v for k,v in report.items() if k!="errors"},indent=2))

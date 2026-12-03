"""Compare narrow-road transfer with directional queue-aware assignment."""
from bisect import bisect_right
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import argparse
import gzip
import json
import sys

HERE = Path(__file__).resolve().parent
SELECTIVE = HERE.parent/"research_selective_wait_20261130"
sys.path.insert(0,str(SELECTIVE))
from selective import SelectiveWait, road_setup, ARM, SOURCE, SETTINGS, SAFETY, PARAM
from selective import PLATOON_CAP, OPPOSITE_LIMIT, HOLD_LIMIT, hash_file
from flow import calendar_rows, HEADWAY

METHODS = ("narrow_selective","narrow_aware")
EXTERNAL_WEIGHT = .5


def incremental_conflict(eta, direction, duration, entries, states, initial, demand):
    index = bisect_right(entries,eta)-1
    di,last,clear = states[index] if index>=0 else initial
    start = (max(eta,last+HEADWAY,clear+HEADWAY-duration)
             if di==direction else max(eta,clear))
    external = 0.
    if index+1 < len(demand):
        next_eta,next_direction,_ = demand[index+1]
        if next_direction!=direction:
            external = max(0.,start+duration-max(clear,next_eta))
    return start-eta,external


class DirectionalWait(SelectiveWait):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.public_road_trips = {}
        self.public_loaded_legs = {}
        self.directional_state = {}

    @lru_cache(maxsize=8192)
    def route_blocks(self,a,b,q):
        route = self.net.route(a,b,q)
        starts = [0.]
        spans = []
        for i,edge in enumerate(route["edges"]):
            starts.append(starts[-1]+self.net.motion(edge,q)[0])
            block = self.engine.blocks.get(edge["road"])
            if block:
                if spans and spans[-1][0]==block and spans[-1][3]==i-1:
                    spans[-1] = (*spans[-1][:3],i)
                else:
                    spans.append((block,edge["direction"],i,i))
        return route["edges"],starts,spans

    def dispatch(self,vid,target,kind,q,t,**extra):
        origin = self.v[vid]["node"]
        super().dispatch(vid,target,kind,q,t,**extra)
        profile = self.route_blocks(origin,target,q)
        if profile[2]:
            key = f'{vid}:{self.v[vid]["trips"]}'
            lookup = {(e["road"],e["direction"]):i for i,e in enumerate(profile[0])}
            self.public_road_trips[key] = (vid,profile,lookup,-1,t)
        if kind in ("swap","unload","home"):
            self.public_loaded_legs.pop(vid,None)

    def publish_loaded(self,v,lid,did,departure):
        super().publish_loaded(v,lid,did,departure)
        a,b=(self.net.fac[fid]["node_id"] for fid in (lid,did))
        profile = self.route_blocks(a,b,v["q"])
        if profile[2]:
            self.public_loaded_legs[v["id"]] = (profile,departure)
        else:
            self.public_loaded_legs.pop(v["id"],None)

    def traffic_admitted(self,trip,edge,record):
        super().traffic_admitted(trip,edge,record)
        item = self.public_road_trips.get(trip)
        if item:
            vid,profile,lookup,_,_ = item
            self.public_road_trips[trip] = (vid,profile,lookup,lookup[edge["road"],edge["direction"]],record["entry_s"])

    def arrive(self,trip,t):
        self.public_road_trips.pop(trip,None)
        super().arrive(trip,t)

    def refresh_traffic(self):
        now = self.engine.now
        demand, active = defaultdict(list),defaultdict(list)
        by_entry = {}
        for evt in self.engine.pending:
            tid = evt["vid"]
            v = self.engine.vehicles[tid]
            if v["i"] < len(v["route"]):
                edge = v["route"][v["i"]]
                block = self.engine.blocks.get(edge["road"])
                if block and (not v["current"] or self.engine.blocks.get(v["current"]["road"])!=block):
                    by_entry[tid,block] = evt["ready"]
        for tid,(vid,profile,_,index,last_observed) in self.public_road_trips.items():
            if vid==self.subject:
                continue
            edges,starts,spans = profile
            basis = max(0,index)
            for block,direction,first,last in spans:
                if index>last:
                    continue
                duration = starts[last+1]-starts[first]
                if first<=index<=last:
                    remaining = starts[last+1]-starts[index]
                    # Use observed entries with an explicit delay allowance
                    # even if a vehicle is blocked after its nominal exit ETA.
                    clear=max(now+HEADWAY,last_observed+1.1*remaining)
                    if last+1 < len(edges):
                        receiving=edges[last+1]
                        lane=self.engine.occupancy.get(self.engine.pool(receiving),{})
                        if len(lane)>=self.engine.roads[receiving["road"]].capacity_per_direction:
                            projected_space = min(
                                z["record"]["entry_s"]+1.1*self.net.motion(receiving,z["record"]["payload_t"])[0]
                                for z in lane.values())
                            clear=max(clear,now+HEADWAY,projected_space)
                    active[block].append((direction,last_observed,clear))
                else:
                    eta=max(now,last_observed+starts[first]-starts[basis])
                    if (tid,block) in by_entry:
                        eta=max(now,by_entry[tid,block])
                    demand[block].append((eta,direction,duration))
        for vid,(profile,departure) in self.public_loaded_legs.items():
            if vid==self.subject or self.v[vid]["status"] not in ("loader","queue_loading"):
                continue
            _,starts,spans=profile
            for block,direction,first,last in spans:
                demand[block].append((max(now,departure)+starts[first],direction,starts[last+1]-starts[first]))
        for block in set(self.engine.blocks.values()):
            known=sorted(demand[block])
            arrivals,states,initial=calendar_rows(now,active[block],known)
            self.directional_state[block]=(arrivals,states,initial,known)

    def directional_cost(self,a,b,q,t):
        edges,starts,spans=self.route_blocks(a,b,q)
        delay=external=0.
        for block,direction,first,last in spans:
            forecast=self.directional_state.get(block)
            if not forecast:
                continue
            own,other=incremental_conflict(t+starts[first]+delay,direction,starts[last+1]-starts[first],*forecast)
            # The original route preview already prices current occupancy.
            # Charge only additional directional queueing.
            inside=edges[first:last+1]
            proxy=sum(len(self.engine.occupancy.get(self.engine.pool(e),{})) for e in inside)
            delay+=max(0.,own-proxy*PARAM["forecast_queue_s_per_occupant"])
            external+=other
        return delay,external

    def slot_delay(self,a,b,q,t):
        return self.directional_cost(a,b,q,t)[0]

    def offers(self,v,t):
        rows=[]
        for row in super().offers(v,t):
            score,lid,did,_,_,_,_,depart,_=row
            a,b=(self.net.fac[fid]["node_id"] for fid in (lid,did))
            before=self.directional_cost(v["node"],a,0,t)[1]
            after=self.directional_cost(a,b,v["q"],depart)[1]
            rows.append((score+EXTERNAL_WEIGHT*(before+after),*row[1:]))
        return sorted(rows)


def simulate(method,seed,path,trucks,shift):
    if path.exists():
        raise FileExistsError(path)
    net,blocks,refuges=road_setup("narrow")
    cls=DirectionalWait if method=="narrow_aware" else SelectiveWait
    sim=cls(net,blocks,refuges,ARM,seed=seed,trucks=trucks,payload_fraction=1,case="mixed",shift_min=shift)
    d=sim.run()
    assert not sim.pending_dispatch
    m={"edges":list(net.edges.values()),"traffic_roads":[r.__dict__ for r in net.roads],
       "facilities":list(net.fac.values()),"blocks":blocks,"refuges":refuges,"arm":ARM,
       "platoon_cap":PLATOON_CAP,"opposite_wait_gate_s":OPPOSITE_LIMIT,"hold_max_s":HOLD_LIMIT,
       "junctions":sorted(net.junctions),"source":net.source_sha}
    d.update(method=method,road_scenario="narrow",arm=ARM,stage="full",manifest=m,
             zone_entries=sim.engine.entries,launch_schedule_s=sim.launch,run_config={"narrow_m":300},
             stage_settings=SETTINGS,guard_log=sim.guard_log,guard_counts=dict(sim.guard_counts),
             canceled_loading=sim.canceled_loading,guard_assumptions=SAFETY,
             study_sha256=hash_file(Path(__file__)),config_sha256=hash_file(SOURCE),
             assignment=dict(sim.assignment_counts),batch_log=sim.batch_log,gating=dict(sim.gate_counts),
             wait_estimates=sim.wait_estimates,release_log=sim.releases,microbatch_hold=sim.hold_events)
    part=path.with_suffix(".partial")
    with gzip.open(part,"wt",encoding="utf8",compresslevel=3) as f:
        json.dump(d,f,ensure_ascii=False,separators=(",",":"))
    part.replace(path)
    print(method,seed,d["kpi"]["total_tons"],d["kpi"]["returned"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("method",choices=METHODS)
    p.add_argument("seed",type=int)
    p.add_argument("output",type=Path)
    p.add_argument("--trucks",type=int,default=100)
    p.add_argument("--shift",type=int,default=1260)
    a=p.parse_args()
    simulate(a.method,a.seed,a.output,a.trucks,a.shift)

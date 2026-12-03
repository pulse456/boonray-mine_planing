"""Short fixed and frozen D3QN release gates on the same ordinary-road MCF."""
from pathlib import Path
import argparse
from collections import Counter
import gzip
import json
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
ORDINARY = HERE.parent/"research_ordinary_roads_20261119"
sys.path.insert(0,str(ORDINARY))
from scenario import road_setup, ImmediateRun, ARM, PLATOON_CAP, OPPOSITE_LIMIT, HOLD_LIMIT
from scenario import SAFETY, SETTINGS, hash_file, MCF, CYCLE
from cycle import PARAM, FLOOR

SOURCE = HERE.parent / "ordinary_mcf_selection.json"
METHODS = ("fixed", "d3qn")
WINDOW = 15.
STEP = 3.
BATCH_CAP = 20


class FrozenGate:
    def __init__(self, source=SOURCE):
        selection = json.loads(source.read_text(encoding="utf-8-sig"))["candidate"]
        c = selection["config"]
        assert selection["id"] == "L2" and c["enhancement"]
        s, h = c["d3qn_state_size"], c["d3qn_hidden_size"]
        assert (s,h) == (18,16) and c["max_batch_size"] == BATCH_CAP
        self.urgency = float(c["force_swap_soc"] + c["urgent_soc_margin_pct"])
        self.bias = float(selection["method"]["cohort_bonus"])
        shapes = {"w1":(h,s),"b1":(h,),"w2":(h,h),"b2":(h,),
                  "value_w":(h,),"value_b":(1,),"advantage_w":(2,h),"advantage_b":(2,)}
        self.weights = {k:np.array(c[f"d3qn_{k}"],dtype=np.float32).reshape(shape) for k,shape in shapes.items()}

    def scores(self, state):
        w = self.weights
        h1 = np.maximum(0,w["w1"] @ np.asarray(state,dtype=np.float32) + w["b1"])
        h2 = np.maximum(0,w["w2"] @ h1 + w["b2"])
        value = float(w["value_w"] @ h2) + float(w["value_b"][0])
        advantage = w["advantage_w"] @ h2 + w["advantage_b"]
        return value + advantage - float(advantage.mean())


def average(x):
    return sum(x)/len(x) if x else 0.


class ShortBatch(ImmediateRun):
    def __init__(self, *args, method, **kwargs):
        super().__init__(*args, **kwargs)
        self.method = method
        self.gate = FrozenGate()
        self.pending_dispatch = {}
        self.wake_s = None
        self.queued_reviews = set()
        self.releases = []
        self.hold_events = []
        self.gate_counts = Counter()
        self.gate_samples = []
        self.good_tons = 0.

    def service_done(self, fid, vid, t):
        before = len(self.completed)
        super().service_done(fid,vid,t)
        if len(self.completed) > before:
            self.good_tons += self.completed[-1]["tons"]

    def request_review(self, time):
        self.wake_s = time
        if time not in self.queued_reviews:
            self.queued_reviews.add(time)
            self.schedule(time,("short_review",))

    def external(self, t, kind, key):
        action = self.callbacks[key]
        if action[0] == "decide":
            self.callbacks.pop(key)
            vid = action[1]
            assert vid not in self.pending_dispatch
            self.pending_dispatch[vid] = t
            self.request_review(t)
        elif action[0] == "short_review":
            self.callbacks.pop(key)
            self.queued_reviews.remove(t)
            if t != self.wake_s:
                return
            if self.engine.events and self.engine.events[0][0] == t:
                self.request_review(t)
                return
            self.wake_s = None
            self.review(t)
        else:
            super().external(t,kind,key)

    def observed_vehicle(self, vid, now):
        v = self.v[vid]
        idle_kwh = PARAM["aux_kw"] * (now-self.pending_dispatch[vid])/3600
        return dict(v,soc=v["soc"]-idle_kwh/(PARAM["battery_kwh"]/100))

    def features(self, vids, t, gap):
        vehicles = [self.observed_vehicle(vid,t) for vid in vids]
        socs = [v["soc"] for v in vehicles]
        # The original gate uses minutes, tonnes and fractions, while this
        # event engine stores seconds. Only observable calendar values enter.
        cover = {lid:max([t,self.calendar_cache[lid]["initial_cursor"],*self.calendar_cache[lid]["finishes"]])
                 for lid in self.loaders}
        load = [(finish-t)/60 for finish in cover.values()]
        swap = [self.service_wait(station,t)/60 for station in self.stations.values()]
        values = [min(1,len(vids)/BATCH_CAP),min(1.2,average(socs)/100),min(1.2,min(socs)/100),
                  average([s<=self.gate.urgency for s in socs]),min(2,gap/60*len(vids)/2),
                  min(2,gap/max(3.,WINDOW)),min(2,average(load)/20),min(2,max(load,default=0)/40),
                  min(2,average(swap)/20),min(2,max(swap,default=0)/40),max(0,(self.T-t)/self.T),
                  min(1.5,self.good_tons/max(100,len(self.v)*100*self.T/3600))]
        sets, risks, slacks = [],[],[]
        for v in vehicles:
            reachable = set()
            self.subject = v["id"]
            self.plan_cache = {}
            self.refresh_traffic()
            for row in self.offers(v,t):
                _, lid, did, arrival, *_ = row
                if lid in reachable:
                    continue
                cert, _ = self.guarded_candidate(v,self.loaders[lid],self.unloads[did],t)
                if cert:
                    reachable.add(lid)
                    risks.append(max(0,arrival+STEP-max(arrival,cover[lid]))/STEP)
                    finish = cert["projected_unload_end_s"] + cert["seconds"]
                    slacks.append(max(0,min(1,(self.T-finish)/7200)))
            sets.append(reachable)
        overlap = [len(a & b)/max(1,len(a | b)) for i,a in enumerate(sets) for b in sets[i+1:]]
        return values + [max(risks,default=0),average(risks),average(overlap),
                         average([len(x)/max(1,len(self.loaders)) for x in sets]),min(slacks,default=0),
                         average([bool(x) for x in sets])]

    def release_short(self, vids, t, reason):
        self.gate_counts[reason] += 1
        availability = []
        for vid in vids:
            since = self.pending_dispatch.pop(vid)
            availability.append(since)
            elapsed = t-since
            assert -1e-8 <= elapsed <= WINDOW+1e-8
            if elapsed > 1e-8:
                self.consume(vid,PARAM["aux_kw"]*elapsed/3600,t,"microbatch_hold")
                self.hold_events.append({"vehicle":vid,"ready_s":since,"release_s":t,
                                         "node":self.v[vid]["node"]})
        self.releases.append({"time_s":t,"vids":vids,"ready_s":availability,"reason":reason})
        self.flush(vids,t)

    def review(self, t):
        while self.pending_dispatch:
            vids = list(self.pending_dispatch)[:BATCH_CAP]
            deadline = min(self.T,self.pending_dispatch[vids[0]]+WINDOW)
            reason = None
            if len(vids) == BATCH_CAP:
                reason = "batch_cap"
            elif deadline <= t+1e-8:
                reason = "window_cap"
            elif any(self.observed_vehicle(vid,t)["soc"] <= self.gate.urgency for vid in vids):
                reason = "urgent_soc"
            else:
                self.prepare_public_calendars()
                for vid in vids:
                    v = self.observed_vehicle(vid,deadline)
                    if not self.exit_options(v["node"],v["soc"],deadline,v,SETTINGS["dynamic_min_pad_s"]):
                        reason = "return_guard"
                        break
            if reason is None and self.method == "d3qn":
                step = min(STEP,deadline-t)
                state = self.features(vids,t,step)
                wait, clear = map(float,self.gate.scores(state))
                public_cohort = len(vids)>1 or any(
                    self.v[vid]["status"] in ("loader","queue_loading","unload","swap")
                    for vid in self.v if vid not in self.pending_dispatch)
                margin = clear-wait-(self.gate.bias if public_cohort else 0.)
                self.gate_counts["scored"] += 1
                self.gate_counts["raw_wait"] += clear <= wait
                self.gate_counts["bias_flipped_to_wait"] += clear > wait and margin <= 0.
                if len(self.gate_samples) < 20:
                    self.gate_samples.append(dict(time=t,features=state,raw_margin=clear-wait,margin=margin))
                if margin > 0.:
                    reason = "d3qn_clear"
                else:
                    self.gate_counts["d3qn_wait"] += 1
                    self.request_review(t+step)
                    return
            if reason is None:
                self.request_review(deadline)
                return
            self.release_short(vids,t,reason)


def run(method, seed, path, trucks, shift):
    if path.exists():
        raise FileExistsError(path)
    net, blocks, refuges = road_setup("ordinary")
    sim = ShortBatch(net,blocks,refuges,ARM,method=method,seed=seed,trucks=trucks,payload_fraction=1,
                     case="mixed",shift_min=shift)
    data = sim.run()
    assert not sim.pending_dispatch
    manifest = {"edges":list(net.edges.values()),"traffic_roads":[r.__dict__ for r in net.roads],
                "facilities":list(net.fac.values()),"blocks":blocks,"refuges":refuges,"arm":ARM,
                "platoon_cap":PLATOON_CAP,"opposite_wait_gate_s":OPPOSITE_LIMIT,"hold_max_s":HOLD_LIMIT,
                "junctions":sorted(net.junctions),"source":net.source_sha}
    data.update(method=method,road_scenario="ordinary",arm=ARM,stage="full",manifest=manifest,
                zone_entries=sim.engine.entries,launch_schedule_s=sim.launch,run_config={"narrow_m":300},
                stage_settings=SETTINGS,guard_log=sim.guard_log,guard_counts=dict(sim.guard_counts),
                canceled_loading=sim.canceled_loading,guard_assumptions=SAFETY,
                study_sha256=hash_file(Path(__file__)),network_sha256=hash_file(SOURCE),
                assignment=dict(sim.assignment_counts),batch_log=sim.batch_log,gating=dict(sim.gate_counts),
                gate_samples=sim.gate_samples,release_log=sim.releases,microbatch_hold=sim.hold_events)
    partial = path.with_suffix(".partial")
    with gzip.open(partial,"wt",encoding="utf8",compresslevel=3) as file:
        json.dump(data,file,ensure_ascii=False,separators=(",",":"))
    partial.replace(path)
    print(method,seed,data["kpi"]["returned"],data["kpi"]["total_tons"],data["gating"],flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("method",choices=METHODS)
    p.add_argument("seed",type=int)
    p.add_argument("output",type=Path)
    p.add_argument("--trucks",type=int,default=100)
    p.add_argument("--shift",type=int,default=1260)
    a = p.parse_args()
    run(a.method,a.seed,a.output,a.trucks,a.shift)

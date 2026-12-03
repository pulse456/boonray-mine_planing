"""Value-of-wait release rule on the frozen ordinary-road MCF."""
from pathlib import Path
import argparse
import gzip
import json
import sys

HERE = Path(__file__).resolve().parent
SHORT = HERE.parent/"research_short_batch_20261119"
sys.path.insert(0,str(SHORT))
from microbatch import ShortBatch, road_setup, ARM, SETTINGS, SAFETY, SOURCE, PARAM
from microbatch import PLATOON_CAP, OPPOSITE_LIMIT, HOLD_LIMIT, WINDOW, STEP, BATCH_CAP, hash_file
from immediate import assign, TICK_EPS

LOOKAHEAD = 9.


def triangular_cdf(multiple):
    if multiple <= .9:
        return 0.
    if multiple >= 1.1:
        return 1.
    return (multiple-.9)**2/.02 if multiple < 1. else 1.-(1.1-multiple)**2/.02


def predicted_completion(active,t,end):
    """Probability and approximate time, conditional on the observed ongoing service."""
    elapsed, base = t-active["start_s"], active["base_s"]
    f0 = triangular_cdf(elapsed/base)
    f1 = triangular_cdf((end-active["start_s"])/base)
    if f1 <= f0:
        return 0.,end
    middle = (f0+f1)/2
    multiplier = .9+(.02*middle)**.5 if middle <= .5 else 1.1-(.02*(1-middle))**.5
    return (f1-f0)/(1-f0), active["start_s"]+base*multiplier


def competing(a,b):
    return (a.resource==b.resource and a.start < b.start+b.duration-TICK_EPS
            and b.start < a.start+a.duration-TICK_EPS)


def expected_benefit(p, sequential_cost, joint_cost, delay, probe_step):
    return p*(sequential_cost-joint_cost-delay) - (1-p)*probe_step


class SelectiveWait(ShortBatch):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,method="selective",**kwargs)
        self.wait_estimates = []

    def near_ready(self,t,end,material):
        for service in (*self.unloads.values(),*self.stations.values()):
            active = service["active"]
            if not active:
                continue
            vid = active["vehicle"]
            v = self.v[vid]
            if v["material"]!=material or (service["kind"]=="swapping" and v.get("after_swap")!="work"):
                continue
            probability,due = predicted_completion(active,t,end)
            if probability:
                # The service is already underway. No future outcome is read.
                v = dict(v)
                if service["kind"]=="swapping":
                    v["soc"]=100.
                else:
                    v["soc"]-=PARAM["aux_kw"]*(due-active["start_s"])/3600/(PARAM["battery_kwh"]/100)
                yield probability,due,v

    def options_for(self,v,t):
        vid = v["id"]
        original = self.v[vid]
        self.v[vid] = v
        try:
            return self.choices(vid,t)[0]
        finally:
            self.v[vid] = original

    def gain(self,vid,t,end):
        v = self.observed_vehicle(vid,t)
        predictions = list(self.near_ready(t,end,v["material"]))
        if not predictions:
            return None,"no_near_request"
        now = self.options_for(v,t)
        first = now[0]
        if first.key[0]!="transport":
            return None,"nonproduction_first_action"
        loader = self.loaders[first.resource]
        if self.service_wait(loader,first.row[3]) <= TICK_EPS:
            return None,"supply_guard"
        best = None
        reason = "no_shared_opportunity"
        for probability,due,incoming in predictions:
            other = self.options_for(incoming,due)
            if other[0].key[0]!="transport" or not competing(first,other[0]):
                continue
            reason = "no_positive_gain"
            # Give CLEAR its preferred first task. Reprice the incoming
            # vehicle's alternate options under that task's service overlap.
            sequential = first.cost + min(
                x.cost + (max(0.,first.start+first.duration-x.start) if competing(first,x) else 0.)
                for x in other)
            w = self.observed_vehicle(vid,due)
            waiting = self.options_for(w,due)
            if waiting[0].key[0]!="transport":
                continue
            groups = {vid:waiting,incoming["id"]:other}
            joint = assign(groups,self.T)
            if len(joint)!=2:
                continue
            score = expected_benefit(probability,sequential,sum(x.cost for x in joint.values()),
                                     due-t,min(STEP,end-t))
            if score > 0. and (best is None or score>best["net_expected_s"]):
                best = dict(time_s=t,vehicle=vid,incoming=incoming["id"],predicted_ready_s=due,
                            probability=probability,net_expected_s=score)
        return best,reason

    def review(self,t):
        while self.pending_dispatch:
            vids = list(self.pending_dispatch)[:BATCH_CAP]
            vid = vids[0]
            deadline = min(self.T,self.pending_dispatch[vid]+WINDOW)
            reason = None
            if len(vids)>1:
                reason = "ready_cohort"
            elif deadline <= t+TICK_EPS:
                reason = "window_cap"
            elif self.observed_vehicle(vid,t)["soc"] <= self.gate.urgency:
                reason = "urgent_soc"
            else:
                self.prepare_public_calendars()
                end = min(deadline,t+LOOKAHEAD)
                v = self.observed_vehicle(vid,end)
                if not self.exit_options(v["node"],v["soc"],end,v,SETTINGS["dynamic_min_pad_s"]):
                    reason = "return_guard"
                else:
                    gain,reason = self.gain(vid,t,end)
                    if gain:
                        self.wait_estimates.append(gain)
                        self.gate_counts["wait_review"] += 1
                        self.request_review(min(end,t+STEP))
                        return
            self.release_short(vids,t,reason)


def run(seed,path,trucks,shift):
    if path.exists():
        raise FileExistsError(path)
    net,blocks,refuges = road_setup("ordinary")
    sim = SelectiveWait(net,blocks,refuges,ARM,seed=seed,trucks=trucks,payload_fraction=1,
                        case="mixed",shift_min=shift)
    data = sim.run()
    assert not sim.pending_dispatch
    manifest = {"edges":list(net.edges.values()),"traffic_roads":[r.__dict__ for r in net.roads],
                "facilities":list(net.fac.values()),"blocks":blocks,"refuges":refuges,"arm":ARM,
                "platoon_cap":PLATOON_CAP,"opposite_wait_gate_s":OPPOSITE_LIMIT,
                "hold_max_s":HOLD_LIMIT,"junctions":sorted(net.junctions),"source":net.source_sha}
    data.update(method="selective",road_scenario="ordinary",arm=ARM,stage="full",manifest=manifest,
                zone_entries=sim.engine.entries,launch_schedule_s=sim.launch,run_config={"narrow_m":300},
                stage_settings=SETTINGS,guard_log=sim.guard_log,guard_counts=dict(sim.guard_counts),
                canceled_loading=sim.canceled_loading,guard_assumptions=SAFETY,
                study_sha256=hash_file(Path(__file__)),config_sha256=hash_file(SOURCE),
                assignment=dict(sim.assignment_counts),batch_log=sim.batch_log,gating=dict(sim.gate_counts),
                wait_estimates=sim.wait_estimates,release_log=sim.releases,microbatch_hold=sim.hold_events)
    temp = path.with_suffix(".partial")
    with gzip.open(temp,"wt",encoding="utf8",compresslevel=3) as file:
        json.dump(data,file,ensure_ascii=False,separators=(",",":"))
    temp.replace(path)
    print(seed,data["kpi"]["total_tons"],data["kpi"]["returned"],data["gating"],flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("seed",type=int)
    p.add_argument("output",type=Path)
    p.add_argument("--trucks",type=int,default=100)
    p.add_argument("--shift",type=int,default=1260)
    a = p.parse_args()
    run(a.seed,a.output,a.trucks,a.shift)

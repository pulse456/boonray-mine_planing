"""Return feasibility experiment. Imports the frozen traffic engine read-only."""
from collections import Counter
from functools import lru_cache
from pathlib import Path
import argparse
import gzip
import json
import sys

P = Path(__file__).resolve().parent
OLD = P.parent / "research_traffic_tyre_followup_20261118"
sys.path.insert(0, str(OLD))
from frozen_network import PARAM
from traffic_followup import PairedRun, configure, digest

ARMS = ("calendar", "platoon")
SEEDS = (20883001, 20883002, 20883003)
FLOOR = 19.
KWH_PER_POINT = 8.
SAFETY = {"travel_noise": .1, "base_traffic_allowance_s": 120.,
          "per_narrow_block_s": 180., "per_junction_s": 5.,
          "service_wait_fraction": .1, "additional_service_slots": 1,
          "note": "Engineering queue and restart allowance, independent of energy-forecast draws. No calibration on paired outcomes."}


class GuardedRun(PairedRun):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.guard_log = []
        self.canceled_loading = []
        self.hold_exit = {}
        self.blocked_loader = {}
        self.guard_counts = Counter()

    @lru_cache(maxsize=8192)
    def road_envelope(self, a, b, payload):
        """Upper movement energy, under the specified time factor and zero regen."""
        route = self.net.route(a, b, payload)
        if not route["edges"]:
            return 0., 0., 0.
        traction, restarts, narrow, crossings = 0., [], set(), 0
        for edge in route["edges"]:
            nominal, _, speed = self.net.motion(edge, payload)
            endpoints = [self.net.motion(edge, payload, nominal*k)[1] for k in (.9,1.1)]
            traction += max(0., *endpoints)
            restarts.append(.5*(58+payload)*1000*(speed/.9)**2/3600000/PARAM["traction_efficiency"])
            block = self.engine.blocks.get(edge["road"])
            if block:
                narrow.add(block)
            crossings += bool(edge.get("conflict_group"))
        delay = SAFETY["base_traffic_allowance_s"]+SAFETY["per_narrow_block_s"]*len(narrow)+SAFETY["per_junction_s"]*crossings
        # This allowance budgets limiting stop events. It is not a hard upper
        # bound on an unregulated queue and does not use any future event draw.
        restart_budget = sum(sorted(restarts, reverse=True)[:2+len(narrow)])
        return traction + PARAM["aux_kw"]*delay/3600 + restart_budget, route["time_s"]*1.1+delay, delay

    def wait_envelope(self, resource, eta, nominal_s):
        wait = self.service_wait(resource, eta)
        return wait*(1+SAFETY["service_wait_fraction"])+nominal_s*SAFETY["additional_service_slots"]

    def exit_options(self, node, soc, t, v, pad, first=None):
        # Home is a physical, fixed destination. Direct return is examined
        # first, and swap alternatives are selected if the direct exit fails.
        candidates = []
        h_power, h_secs, _ = self.road_envelope(node, v["home"], 0)
        direct = soc - h_power/KWH_PER_POINT
        if direct >= FLOOR and t+h_secs+pad <= self.T:
            candidates.append({"kind":"home","target":v["home"],"soc_margin":direct-FLOOR,
                               "minimum_soc":FLOOR+h_power/KWH_PER_POINT,"seconds":h_secs})
        if not candidates or first:
            for fid, station in self.stations.items():
                sn = self.net.fac[fid]["node_id"]
                e, dt, _ = self.road_envelope(node, sn, 0)
                arrive = soc-e/KWH_PER_POINT
                if arrive < FLOOR:
                    continue
                wait = self.wait_envelope(station,t+dt,station["base_s"])
                eh,dh,_ = self.road_envelope(sn,v["home"],0)
                total = dt+wait+station["base_s"]*1.1+dh
                if 100-eh/KWH_PER_POINT>=FLOOR and t+total+pad<=self.T:
                    candidates.append({"kind":"swap","target":fid,"soc_margin":arrive-FLOOR,
                                       "minimum_soc":FLOOR+e/KWH_PER_POINT,"seconds":total})
        if first:
            carried = next((item for item in candidates if (item["kind"],item["target"])==(first["kind"],first["target"])), None)
            if carried:
                return carried
        return min(candidates,key=lambda c:c["seconds"]) if candidates else None

    def loading_minutes(self, v, loader):
        limit = min(87,55*PARAM["bulk_density_t_m3"][v["material"]])
        return 30+(loader["base_s"]-30)*v["q"]/limit

    def guarded_candidate(self, v, loader, dump, t, check_on_site=False):
        a = self.net.fac[loader["fid"]]["node_id"]
        b = self.net.fac[dump["fid"]]["node_id"]
        empty_e, empty_t, _ = self.road_envelope(v["node"],a,0)
        load = self.loading_minutes(v,loader)
        wait_l = 0 if check_on_site else self.wait_envelope(loader,t+empty_t,load)
        haul_e, haul_t, _ = self.road_envelope(a,b,v["q"])
        arrive_b = t+empty_t+wait_l+load*1.1+haul_t
        wait_d = self.wait_envelope(dump,arrive_b,dump["base_s"])
        service_time = wait_l+wait_d+1.1*(load+dump["base_s"])
        low_soc = v["soc"]-(empty_e+haul_e+PARAM["aux_kw"]*service_time/3600)/KWH_PER_POINT
        end = arrive_b+wait_d+dump["base_s"]*1.1
        if low_soc<PARAM["transport_soc_floor"]:
            return None, low_soc
        cert = self.exit_options(b,low_soc,end,v,PARAM["exit_margin_min"]*60)
        return cert, low_soc

    def decide(self, vid, t):
        v = self.v[vid]
        if v["returned"]:
            return
        self.plan_cache = {}
        self.prepare_public_calendars()
        previous_certificate = self.hold_exit.pop(vid,None)
        excluded = self.blocked_loader.pop(vid,None)
        low_options = 0
        offers = []
        for lid,loader in self.loaders.items():
            if loader["material"]!=v["material"] or lid==excluded:
                continue
            a = self.net.fac[lid]["node_id"]
            _,et,ee = self.planned(v["node"],a,0,t)
            load = self.loading_minutes(v,loader)
            wait_l = self.service_wait(loader,t+et)
            for did,dump in self.unloads.items():
                if dump["material"]!=v["material"]:
                    continue
                b = self.net.fac[did]["node_id"]
                _,ht,eh = self.planned(a,b,v["q"],t+et+wait_l+load)
                dump_eta = t+et+wait_l+load+ht
                wait_d = self.service_wait(dump,dump_eta)
                score = et+wait_l+1.1*load+ht+wait_d+1.1*dump["base_s"]
                point_soc = v["soc"]-(.9*(ee+eh)+PARAM["aux_kw"]*(wait_l+load+wait_d+dump["base_s"])/3600)/KWH_PER_POINT
                offers.append((score,lid,did,t+et,dump_eta,point_soc))
        for _,lid,did,eta_l,eta_d,point_soc in sorted(offers):
            certificate, low_soc = self.guarded_candidate(v,self.loaders[lid],self.unloads[did],t)
            if certificate is None:
                low_options+=1
                continue
            self.guard_counts["higher_ranked_candidates_filtered"]+=low_options
            if low_options:
                self.guard_counts["production_rerouted"]+=1
            self.hold_exit[vid] = certificate
            v["intent"] = (lid,did)
            v["public_intent"] = {"loader":lid,"unload":did,"loader_eta_s":eta_l,"unload_eta_s":eta_d}
            self.decisions.append({"time_s":t,"vehicle":vid,"action":"transport","loader":lid,"unload":did,"soc":v["soc"],
                                   "point_unload_soc":point_soc,"lower_unload_soc":low_soc,
                                   "exit":certificate,"higher_ranked_rejections":low_options})
            self.dispatch(vid,self.net.fac[lid]["node_id"],"loader",0,t)
            return
        self.guard_counts["higher_ranked_candidates_filtered"]+=low_options
        exit_cert = self.exit_options(v["node"],v["soc"],t,v,0,previous_certificate)
        work_swaps=[]
        if t+PARAM["exit_margin_min"]*60<self.T and v["soc"]<80:
            for fid,station in self.stations.items():
                sn = self.net.fac[fid]["node_id"]
                e,dt,_ = self.road_envelope(v["node"],sn,0)
                if v["soc"]-e/KWH_PER_POINT<FLOOR:
                    continue
                wait = self.wait_envelope(station,t+dt,station["base_s"])
                eh,dh,_ = self.road_envelope(sn,v["home"],0)
                ready = t+dt+wait+station["base_s"]*1.1
                if ready+max(90*60,dh)<=self.T and 100-eh/KWH_PER_POINT>=FLOOR:
                    work_swaps.append((dt+wait,fid))
        if work_swaps:
            _,target = min(work_swaps)
            v["after_swap"]="work"
            self.guard_counts["swap_to_continue"]+=1
            self.guard_log.append({"vehicle":vid,"time_s":t,"action":"swap_to_continue","station":target,"soc":v["soc"],"rejected":low_options})
            self.dispatch(vid,self.net.fac[target]["node_id"],"swap",0,t,station=target)
        elif exit_cert:
            self.guard_log.append({"vehicle":vid,"time_s":t,"action":"exit","soc":v["soc"],"exit":exit_cert,"rejected":low_options})
            if exit_cert["kind"]=="home":
                self.dispatch(vid,v["home"],"home",0,t)
            else:
                v["after_swap"]="home"
                target=exit_cert["target"]
                self.dispatch(vid,self.net.fac[target]["node_id"],"swap",0,t,station=target)
        else:
            self.violations.append({"kind":"no_exit_certificate","vehicle":vid,"time_s":t,"soc":v["soc"]})
            v["status"]="stranded"

    def start_service(self, service, t):
        if service["kind"]!="loading" or service["active"] is not None:
            return super().start_service(service,t)
        while service["queue"]:
            vid, ready = service["queue"][0]
            v = self.v[vid]
            self.prepare_public_calendars()
            soc_before = v["soc"]
            queue_kwh = PARAM["aux_kw"]*(t-ready)/3600
            available = dict(v,soc=soc_before-queue_kwh/KWH_PER_POINT)
            did = v["intent"][1]
            certificate, low_soc = self.guarded_candidate(available,service,self.unloads[did],t,True)
            self.guard_counts["preload_checks"]+=1
            if not certificate:
                # Vehicle is already at the intended compatible shovel. Try
                # a different legal outlet before canceling the loading slot.
                alternates=[]
                for target,dump in self.unloads.items():
                    if dump["material"]!=v["material"] or target==did:
                        continue
                    c,soc = self.guarded_candidate(available,service,dump,t,True)
                    if c:
                        b=self.net.fac[target]["node_id"]
                        route=self.net.route(v["node"],b,v["q"])
                        alternates.append((route["time_s"],target,c,soc))
                if alternates:
                    _,did,certificate,low_soc=min(alternates)
                    v["intent"]=(service["fid"],did)
                    v["public_intent"]["unload"]=did
                    self.guard_counts["preload_outlet_changes"]+=1
            if certificate:
                self.hold_exit[vid]=certificate
                self.guard_log.append({"vehicle":vid,"time_s":t,"action":"preload_accept","loader":service["fid"],
                                       "unload":did,"soc_net_queue":available["soc"],"low_unload_soc":low_soc,"exit":certificate})
                return super().start_service(service,t)
            service["queue"].popleft()
            self.waits["loading_s"]+=t-ready
            self.consume(vid,queue_kwh,t,"canceled_queue:"+service["fid"])
            self.canceled_loading.append({"vehicle":vid,"resource":service["fid"],"enter_s":ready,"end_s":t,"queue_kwh":queue_kwh})
            self.guard_counts["preload_cancellations"]+=1
            self.blocked_loader[vid]=service["fid"]
            v["status"]="ready"
            v["public_intent"]={}
            self.hold_exit.pop(vid,None)
            self.schedule(t,("decide",vid))


def run(arm, seed, destination, trucks=100, shift=1260):
    n,blocks,refuges=configure(arm)
    sim=GuardedRun(n,blocks,refuges,arm,seed=seed,trucks=trucks,payload_fraction=1.,case="mixed",shift_min=shift)
    result=sim.run()
    manifest={"edges":list(n.edges.values()),"traffic_roads":[r.__dict__ for r in n.roads],
              "facilities":list(n.fac.values()),"blocks":blocks,"refuges":refuges,"arm":arm,
              "platoon_cap":3,"opposite_wait_gate_s":45.,"hold_max_s":30.,"junctions":sorted(n.junctions),
              "source":n.source_sha}
    result.update(arm=arm,manifest=manifest,zone_entries=sim.engine.entries,run_config={"narrow_m":300},
                  guard_log=sim.guard_log,guard_counts=dict(sim.guard_counts),canceled_loading=sim.canceled_loading,
                  guard_assumptions=SAFETY,guard_sha256=digest(Path(__file__)))
    if destination.exists():
        raise FileExistsError(destination)
    tmp=destination.with_suffix(".partial")
    with gzip.open(tmp,"wt",encoding="utf8",compresslevel=4) as stream:
        json.dump(result,stream,ensure_ascii=False,separators=(",",":"))
    tmp.replace(destination)
    print(arm,seed,result["kpi"]["total_tons"],result["kpi"]["returned"],result["audit"]["passed"],result["guard_counts"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("arm",choices=ARMS)
    p.add_argument("seed",type=int)
    p.add_argument("destination",type=Path)
    p.add_argument("--trucks",type=int,default=100)
    p.add_argument("--shift",type=int,default=1260)
    a=p.parse_args()
    run(a.arm,a.seed,a.destination,a.trucks,a.shift)

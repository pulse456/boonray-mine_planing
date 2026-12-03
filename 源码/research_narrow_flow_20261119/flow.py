"""Queue-aware dispatch with the frozen return feasibility gate."""
from bisect import bisect_right
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import argparse
import gzip
import json
import sys

HERE=Path(__file__).resolve().parent
GUARD=HERE.parent/"research_return_guard_20261118"
sys.path.insert(0,str(GUARD))
from return_guard import GuardedRun, PARAM, FLOOR, SAFETY, ARMS, SEEDS, configure
from traffic_followup import TrafficZones, PLATOON_CAP, OPPOSITE_LIMIT, HOLD_LIMIT

CORRIDOR="S00077@102"
HEADWAY=PARAM["headway_s"]
SETTINGS={"corridor":CORRIDOR,"competing_directions":"oldest-first at focal zone",
          "lookahead":"one completed task after swapping, followed by a plausible subsequent cycle",
          "queue_cost":"marginal delay from occupied block, in-transit forecasts and committed loaded legs"}


def hash_file(file):
    return sha256(file.read_bytes()).hexdigest()


class FocusGate(TrafficZones):
    def admit_extra(self,pending,vehicle,step):
        block=self.blocks.get(step["road"],"")
        if self.platoon and block.startswith(CORRIDOR+":"):
            # Reuse the existing oldest-first competition rule at this block.
            # Without an opposing request, the normal same-direction headway applies.
            self.platoon=False
            try:
                return super().admit_extra(pending,vehicle,step)
            finally:
                self.platoon=True
        return super().admit_extra(pending,vehicle,step)


def calendar_rows(now,active,demand):
    """Forecast reservations using only current observations and public ETAs."""
    direction,last,clear=None,now,now
    if active:
        direction=active[0][0]
        last=max(now,max(z[1] for z in active))
        clear=max(now,max(z[2] for z in active))
    initial=(direction,last,clear)
    starts,states=[],[]
    for eta,di,duration in sorted(demand):
        eta=max(now,eta)
        if direction==di:
            entry=max(eta,last+HEADWAY,clear+HEADWAY-duration)
        else:
            entry=max(eta,clear)
        clear=max(clear,entry+duration)
        last,direction=entry,di
        starts.append(eta)
        states.append((direction,last,clear))
    return starts,states,initial


class FlowRun(GuardedRun):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        old=self.engine
        self.engine=FocusGate(self.net.roads,old.crossing_s,old.blocks,old.refuges,old.platoon,
                             noise=0,seed=self.seed,on_finish=self.arrive,on_road_exit=self.road_exit,
                             on_external=self.external,execution_model=self.execution)
        self.engine.events,self.engine.seq=old.events,old.seq
        self.engine.admission_callback=self.traffic_admitted
        self.intents={}
        self.active_public={}
        self.loaded_eta={}
        self.production_rows=[]
        self.flow_snapshot=([],[],(None,0.,0.))
        self.subject=None

    @lru_cache(maxsize=8192)
    def corridor_profile(self,a,b,q):
        route=self.net.route(a,b,q)
        ids=[i for i,e in enumerate(route["edges"])
             if self.engine.blocks.get(e["road"],"").startswith(CORRIDOR+":")]
        if not ids:
            return None
        first,last=ids[0],ids[-1]
        edges=route["edges"]
        durations=[self.net.motion(e,q)[0] for e in edges]
        prefixes={}
        suffix=sum(durations[:first])
        for i,e in enumerate(edges[:last+1]):
            prefixes[e["road"],e["direction"]]=(i,max(0,suffix),sum(durations[i:last+1]))
            suffix-=durations[i]
        return (edges[first]["direction"],sum(durations[:first]),sum(durations[first:last+1]),
                route["time_s"],first,last,prefixes)

    def refresh_traffic(self):
        now=self.engine.now
        observed={}
        for pending in self.engine.pending:
            trip=pending["vid"]
            vehicle=self.engine.vehicles[trip]
            if vehicle["i"]>=len(vehicle["route"]) or trip not in self.intents:
                continue
            edge=vehicle["route"][vehicle["i"]]
            if self.engine.blocks.get(edge["road"],"").startswith(CORRIDOR+":"):
                observed[trip]=pending["ready"]
        demand=[]
        for tid,(eta,direction,duration) in self.intents.items():
            if self.trips[tid]["vehicle"]!=self.subject:
                demand.append((max(now,observed.get(tid,eta)),direction,duration))
        for vid,(eta,direction,duration) in self.loaded_eta.items():
            if vid!=self.subject and self.v[vid]["status"] in ("loader","queue_loading"):
                demand.append((max(now,eta),direction,duration))
        self.flow_snapshot=calendar_rows(now,list(self.active_public.values()),demand)

    def slot_delay(self,a,b,q,t):
        p=self.corridor_profile(a,b,q)
        if not p:
            return 0.
        direction,approach,duration,*_=p
        eta=t+approach
        arrivals,states,initial=self.flow_snapshot
        i=bisect_right(arrivals,eta)-1
        di,last,clear=states[i] if i>=0 else initial
        if di==direction:
            entry=max(eta,last+HEADWAY,clear+HEADWAY-duration)
        else:
            entry=max(eta,clear)
        return entry-eta

    def publish_loaded(self,v,lid,did,departure):
        a=self.net.fac[lid]["node_id"]
        b=self.net.fac[did]["node_id"]
        pr=self.corridor_profile(a,b,v["q"])
        if pr:
            self.loaded_eta[v["id"]]=(departure+pr[1],pr[0],pr[2])
        else:
            self.loaded_eta.pop(v["id"],None)

    def dispatch(self,vid,target,kind,q,t,**extra):
        v=self.v[vid]
        source=v["node"]
        pr=self.corridor_profile(source,target,q)
        super().dispatch(vid,target,kind,q,t,**extra)
        tid=f'{vid}:{v["trips"]}'
        self.trips[tid]["corridor_profile"]=pr
        if kind in ("unload","swap","home"):
            self.loaded_eta.pop(vid,None)
        if pr:
            self.intents[tid]=(t+pr[1],pr[0],pr[2])

    def traffic_admitted(self,trip,edge,record):
        super().traffic_admitted(trip,edge,record)
        pr=self.trips[trip].get("corridor_profile")
        if not pr:
            return
        item=pr[-1].get((edge["road"],edge["direction"]))
        if item is None:
            return
        i,approach,remain=item
        entry=record["entry_s"]  # published physical entry or configured clearance
        if i<pr[4]:
            self.intents[trip]=(entry+approach,pr[0],pr[2])
        else:
            self.intents.pop(trip,None)
            self.active_public[trip]=(pr[0],entry,entry+remain*1.1)

    def road_exit(self,trip,edge,record,t):
        super().road_exit(trip,edge,record,t)
        pr=self.trips[trip].get("corridor_profile")
        if pr:
            i=pr[-1].get((edge["road"],edge["direction"]),(-1,))[0]
            if i==pr[5]:
                self.active_public.pop(trip,None)

    def arrive(self,trip,t):
        self.intents.pop(trip,None)
        self.active_public.pop(trip,None)
        super().arrive(trip,t)

    def start_service(self,s,t):
        old=s["active"]
        super().start_service(s,t)
        active=s["active"]
        if s["kind"]=="loading" and active is not None and active is not old:
            v=self.v[active["vehicle"]]
            self.publish_loaded(v,s["fid"],v["intent"][1],t+active["base_s"])

    def offers(self,v,t):
        rows=[]
        for lid,loader in self.loaders.items():
            if loader["material"]!=v["material"] or lid==self.blocked_loader.get(v["id"]):
                continue
            a=self.net.fac[lid]["node_id"]
            _,et,ee=self.planned(v["node"],a,0,t)
            penalty_e=self.slot_delay(v["node"],a,0,t)
            base=self.loading_minutes(v,loader)
            eta_load=t+et
            wait_l=self.service_wait(loader,eta_load)
            depart=t+et+wait_l+base
            for did,dump in self.unloads.items():
                if dump["material"]!=v["material"]:
                    continue
                b=self.net.fac[did]["node_id"]
                _,ht,eh=self.planned(a,b,v["q"],depart)
                penalty_h=self.slot_delay(a,b,v["q"],depart+penalty_e)
                eta_dump=depart+ht
                w=self.service_wait(dump,eta_dump)
                shifted=max(eta_dump+w,eta_dump+penalty_e+penalty_h+self.service_wait(dump,eta_dump+penalty_e+penalty_h))
                point=v["soc"]-(.9*(ee+eh)+PARAM["aux_kw"]*(wait_l+base+w+dump["base_s"])/3600)/8
                original=eta_dump+w-t+.1*base+1.1*dump["base_s"]
                score=shifted-t+.1*base+1.1*dump["base_s"]
                rows.append((score,lid,did,eta_load+penalty_e,eta_dump+penalty_e+penalty_h,
                             point,original,depart+penalty_e,penalty_e+penalty_h))
        return sorted(rows)

    def best_eligible(self,v,t,offers):
        rejected=0
        for row in offers:
            _,lid,did,*_=row
            certificate,low=self.guarded_candidate(v,self.loaders[lid],self.unloads[did],t)
            if certificate:
                return row,certificate,low,rejected
            rejected+=1
        return None,None,None,rejected

    def choose_swap(self,v,t):
        if t+PARAM["exit_margin_min"]*60>=self.T or v["soc"]>=80:
            return None
        candidates=[]
        for fid,station in self.stations.items():
            sn=self.net.fac[fid]["node_id"]
            energy,dt,_=self.road_envelope(v["node"],sn,0)
            if v["soc"]-energy/8<FLOOR:
                continue
            due=t+dt
            wait=self.wait_envelope(station,due,station["base_s"])
            eh,dh,_=self.road_envelope(sn,v["home"],0)
            if 100-eh/8<FLOOR:
                continue
            ready=due+wait+station["base_s"]*1.1
            if ready+max(90*60,dh)>self.T:
                continue
            point_delay=min(self.slot_delay(v["node"],sn,0,t),dt)
            # Congestion shifts the operating ETA. The independent
            # feasibility check retains the engineering path/time budget.
            pt=t+self.planned(v["node"],sn,0,t)[1]+point_delay
            actual_est=pt+self.service_wait(station,pt)+station["base_s"]
            view=dict(v,node=sn,soc=100.)
            shortlist=self.offers(view,actual_est)
            row,cert,low,_=self.best_eligible(view,max(ready,actual_est),shortlist)
            if cert:
                next_done=actual_est+row[0]
                candidates.append((next_done,fid,ready,row[0],row[2]))
        return min(candidates) if candidates else None

    def decide(self,vid,t):
        v=self.v[vid]
        if v["returned"]:
            return
        self.subject=vid
        self.plan_cache={}
        self.prepare_public_calendars()
        self.refresh_traffic()
        carried=self.hold_exit.pop(vid,None)
        offers=self.offers(v,t)
        self.blocked_loader.pop(vid,None)
        row,certificate,low,rejected=self.best_eligible(v,t,offers)
        self.guard_counts["higher_ranked_candidates_filtered"]+=rejected
        chosen_swap=None
        if not row:
            chosen_swap=self.choose_swap(v,t)
        elif rejected and v["soc"]<80:
            # For edge cases only: require the swap to enable an earlier
            # feasible next production completion, not simply an early arrival.
            opt=self.choose_swap(v,t)
            if opt and opt[0]<t+row[0]:
                chosen_swap=opt
        if chosen_swap:
            done,target,ready,cycle,_=chosen_swap
            v["after_swap"]="work"
            self.guard_counts["swap_to_continue"]+=1
            self.guard_counts["swap_before_slow_reassignment"]+=bool(row)
            self.guard_log.append({"vehicle":vid,"time_s":t,"action":"swap_to_continue","station":target,
                                   "soc":v["soc"],"rejected":rejected,"first_next_unload_eta":done,
                                   "swap_ready_safety_eta":ready})
            self.dispatch(vid,self.net.fac[target]["node_id"],"swap",0,t,station=target)
            return
        if row:
            score,lid,did,eta_l,eta_d,point,original,departure,corridor_delay=row
            self.guard_counts["production_rerouted"]+=bool(rejected)
            before=min(offers,key=lambda item:(item[6],item[1],item[2]))
            if (lid,did)!=(before[1],before[2]):
                self.guard_counts["different_from_original_ranking"]+=1
            self.hold_exit[vid]=certificate
            v["intent"]=(lid,did)
            v["public_intent"]={"loader":lid,"unload":did,"loader_eta_s":eta_l,"unload_eta_s":eta_d}
            self.publish_loaded(v,lid,did,departure)
            self.decisions.append({"time_s":t,"vehicle":vid,"action":"transport","loader":lid,"unload":did,
                                  "soc":v["soc"],"point_unload_soc":point,"lower_unload_soc":low,"exit":certificate,
                                  "higher_ranked_rejections":rejected,"corridor_penalty_s":corridor_delay})
            self.dispatch(vid,self.net.fac[lid]["node_id"],"loader",0,t)
            return
        exit_cert=self.exit_options(v["node"],v["soc"],t,v,0,carried)
        if not exit_cert:
            self.violations.append({"kind":"no_exit_certificate","vehicle":vid,"time_s":t,"soc":v["soc"]})
            v["status"]="stranded"
            return
        self.guard_log.append({"vehicle":vid,"time_s":t,"action":"exit","soc":v["soc"],"exit":exit_cert,"rejected":rejected})
        if exit_cert["kind"]=="home":
            self.dispatch(vid,v["home"],"home",0,t)
        else:
            v["after_swap"]="home"
            target=exit_cert["target"]
            self.dispatch(vid,self.net.fac[target]["node_id"],"swap",0,t,station=target)


def run(arm,seed,output,trucks,shift):
    n,blocks,refuges=configure(arm)
    sim=FlowRun(n,blocks,refuges,arm,seed=seed,trucks=trucks,payload_fraction=1,case="mixed",shift_min=shift)
    d=sim.run()
    m={"edges":list(n.edges.values()),"traffic_roads":[r.__dict__ for r in n.roads],
       "facilities":list(n.fac.values()),"blocks":blocks,"refuges":refuges,"arm":arm,
       "platoon_cap":PLATOON_CAP,"opposite_wait_gate_s":OPPOSITE_LIMIT,"hold_max_s":HOLD_LIMIT,
       "junctions":sorted(n.junctions),"source":n.source_sha}
    d.update(arm=arm,manifest=m,zone_entries=sim.engine.entries,run_config={"narrow_m":300},
             guard_log=sim.guard_log,guard_counts=dict(sim.guard_counts),canceled_loading=sim.canceled_loading,
             guard_assumptions=SAFETY,flow_settings=SETTINGS,flow_sha256=hash_file(Path(__file__)))
    if output.exists():
        raise FileExistsError(output)
    part=output.with_suffix(".partial")
    with gzip.open(part,"wt",encoding="utf8",compresslevel=4) as f:
        json.dump(d,f,ensure_ascii=False,separators=(",",":"))
    part.replace(output)
    print(arm,seed,d["kpi"]["total_tons"],d["kpi"]["returned"],d["audit"]["passed"],d["guard_counts"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("arm",choices=ARMS)
    parser.add_argument("seed",type=int)
    parser.add_argument("output",type=Path)
    parser.add_argument("--trucks",type=int,default=100)
    parser.add_argument("--shift",type=int,default=1260)
    args=parser.parse_args()
    run(args.arm,args.seed,args.output,args.trucks,args.shift)

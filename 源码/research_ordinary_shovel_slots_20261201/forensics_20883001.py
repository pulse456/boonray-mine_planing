"""Read-only reconstruction of decision snapshots from two completed shifts."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
import gzip
import json

from run_slots import SlotDispatch, prior, slots
from frozen_network import uniform

FOCUS = 20883001
SOURCES = ("FAC_005", "FAC_009")


def idle_start(eta, duration, services, ends):
    i = bisect_right(ends, eta)
    while i < len(ends):
        if eta + duration <= services[i]["start_s"]:
            return eta
        eta = ends[i]
        i += 1
    return eta


def read(path):
    with gzip.open(path, "rt", encoding="utf8") as file:
        return json.load(file)


class ArchivedState:
    def __init__(self, record):
        self.raw = record
        self.net, blocks, refuges = prior.road_setup("ordinary")
        assert record["source_sha256"] == self.net.source_sha and not blocks
        assert not record["canceled_loading"]
        self.sim = SlotDispatch(self.net, blocks, refuges, prior.ARM, seed=record["seed"],
                                trucks=100, payload_fraction=1, case="mixed", shift_min=1260)
        self.loc = {f["id"]: f["node_id"] for f in self.net.fac.values()}
        self.events = defaultdict(list)
        self.by = defaultdict(lambda: defaultdict(list))
        for e in sorted(record["services"], key=lambda x: x["start_s"]):
            self.events[e["resource"]].append(e)
            self.by[e["vehicle"]][e["kind"]].append(e)
        self.occupied = defaultdict(lambda: ([], []))
        for e in record["road_events"]:
            begin, end = self.occupied[e["road"],e["direction"]]
            begin.append(e["reserved_s"])
            end.append(e["exit_s"])
        self.occupied = {k: (sorted(a),sorted(b)) for k,(a,b) in self.occupied.items()}
        self.jobs = []
        ordinals = Counter()
        for e in record["decisions"]:
            vid = e["vehicle"]
            i = ordinals[vid]
            ordinals[vid] += 1
            l = self.by[vid]["loading"][i]
            u = self.by[vid]["unloading"][i]
            past = [s for typ in ("swapping","unloading") for s in self.by[vid][typ]
                    if s["end_s"] <= e["time_s"]+1e-7]
            origin = self.loc[max(past,key=lambda s:s["end_s"])["resource"]] if past else record["vehicles"][vid]["home"]
            q = record["vehicles"][vid]["q"]
            t = e["time_s"]
            a,b = self.loc[e["loader"]],self.loc[e["unload"]]
            loading_eta = t + self.forecast(origin,a,0,t)[0]*1.1/.95
            current = self.loader_calendar(e["loader"],t)
            ix = bisect_right(current["etas"],loading_eta)
            cursor = current["finishes"][ix-1] if ix else current["initial_cursor"]
            leave = max(loading_eta,cursor)+l["base_s"]
            initial_u = leave+self.forecast(a,b,q,leave,observed_at=t)[0]*1.1/.95
            active_u = l["start_s"]+l["base_s"]+self.forecast(a,self.loc[u["resource"]],q,
                        l["start_s"]+l["base_s"],observed_at=l["start_s"])[0]
            travelling_u = l["end_s"]+self.forecast(a,self.loc[u["resource"]],q,l["end_s"])[0]
            self.jobs.append((e,l,u,origin,q,loading_eta,initial_u,active_u,travelling_u))
        assert all(n == len(self.by[v]["loading"]) == len(self.by[v]["unloading"]) for v,n in ordinals.items())
        swaps = defaultdict(list)
        for e in record["guard_log"]:
            if e["action"]=="swap_to_continue" or (e["action"]=="exit" and e["exit"]["kind"]=="swap"):
                swaps[e["vehicle"]].append(e)
        self.travel_swaps=[]
        for vid,events in swaps.items():
            assert len(events)==len(self.by[vid]["swapping"])
            for decision,service in zip(events,self.by[vid]["swapping"],strict=True):
                t=decision["time_s"]
                earlier=[e for ty in ("unloading","swapping") for e in self.by[vid][ty] if e["end_s"]<=t+1e-7]
                origin=self.loc[max(earlier,key=lambda e:e["end_s"])["resource"]] if earlier else record["vehicles"][vid]["home"]
                delay,energy=self.forecast(origin,self.loc[service["resource"]],0,t)
                self.travel_swaps.append((decision,service,t+delay,decision["soc"]-energy/8))

    def num(self,key,t):
        res,ex = self.occupied.get(key, ((),()))
        return bisect_right(res,t)-bisect_right(ex,t)

    def forecast(self,a,b,q,t,observed_at=None):
        observed = t if observed_at is None else observed_at
        route = self.net.route(a,b,q)
        bucket = int(t//300)
        dt=energy=0.
        for edge in route["edges"]:
            dr=edge["direction"]
            count=self.num((edge["road"],dr),observed)
            factor=1+.05*(2*uniform(FOCUS,"forecast_travel",edge["parent"]+"|"+dr,bucket)-1)
            sec,kwh,_=self.net.motion(edge,q)
            dt += sec*factor+10*count
            energy += max(0,kwh)+8*10*count/3600
        factor=1+.1*(2*uniform(FOCUS,"forecast_energy",str((a,b)) if route["edges"] else "zero",bucket)-1)
        return dt,energy*factor

    def loader_calendar(self,fid,t,before=None):
        active=next((e for e in self.events[fid] if e["start_s"]<=t<e["end_s"]),None)
        free=max(t,active["start_s"]+active["base_s"]) if active else t
        known=[]
        for e,l,u,origin,q,eta,iu,au,tu in self.jobs:
            if e is before:
                break
            if e["loader"]==fid and e["time_s"]<=t<l["start_s"]:
                known.append((l["queue_enter_s"] if l["queue_enter_s"]<=t else max(t,eta),e["vehicle"],l["base_s"]))
        cursor=free
        arrivals=[]
        ends=[]
        for eta,vid,duration in sorted(known):
            cursor=max(cursor,eta)+duration
            arrivals.append(eta)
            ends.append(cursor)
        return dict(etas=arrivals,finishes=ends,initial_cursor=free)

    def candidate(self, job):
        e,l,u,origin,q,*_=job
        time=e["time_s"]
        sim=self.sim
        sim.engine.now=time
        sim.plan_cache={}
        sim.engine.occupancy=defaultdict(dict)
        for key in self.occupied:
            sim.engine.occupancy[key]=dict.fromkeys(range(self.num(key,time)))
        for vid,v in self.raw["vehicles"].items():
            sim.v[vid]=dict(id=vid,home=v["home"],node=v["home"],q=v["q"],material=v["material"],
                            status="ready",soc=100.,returned=False,public_intent={})
        for fid,service in sim.services.items():
            service["queue"].clear()
            active=None
            for i in self.events[fid]:
                if i["start_s"]<=time<i["end_s"]:
                    active=i
                if i["queue_enter_s"]<=time<i["start_s"]:
                    service["queue"].append((i["vehicle"],i["queue_enter_s"]))
                    if i["kind"]=="swapping":
                        sim.v[i["vehicle"]]["soc"]=i["returned_soc"]+8*(i["start_s"]-i["queue_enter_s"])/3600/8
            service["active"]=active
            service["expected_end"]=active["start_s"]+active["base_s"] if active else time
            if service["kind"]=="swapping":
                charging=[i["end_s"]+75*60*(1-i["returned_soc"]/100) for i in self.events[fid]
                          if i["end_s"]<=time<i["end_s"]+75*60*(1-i["returned_soc"]/100)]
                service["charging_public"]=charging
                service["full"]=5-len(charging)-bool(active)
        # Only accepted decisions prior to this request contribute an intent.
        for dec,load,unload,src,payload,eta,iu,au,tu in self.jobs:
            if dec is e:
                break
            if not dec["time_s"]<=time<unload["queue_enter_s"]:
                continue
            v=sim.v[dec["vehicle"]]
            if time<load["queue_enter_s"]:
                status,where,when="loader",dec["unload"],iu
            elif time<load["start_s"]:
                status,where,when="queue_loading",dec["unload"],iu
            elif time<load["end_s"]:
                status,where,when="queue_loading",unload["resource"],au
            else:
                status,where,when="unload",unload["resource"],tu
            v.update(status=status,public_intent=dict(loader=dec["loader"],loader_eta_s=eta,unload=where,unload_eta_s=when))
        for d,s,eta,soc in self.travel_swaps:
            if d["time_s"]<time<s["queue_enter_s"]:
                sim.v[d["vehicle"]].update(status="swap",public_intent={
                    "station":s["resource"],"station_eta_s":eta,"station_arrival_soc_pred":soc})
        sim.v[e["vehicle"]].update(node=origin,soc=e["soc"],status="ready",public_intent={})
        sim.slot_counts.clear()
        options,_=sim.choices(e["vehicle"],time)
        ranked,evidence=sim.slot_choices(options,time)
        selected=next((c for c in options if c.key==("transport",e["loader"],e["unload"])),None)
        guarded=[c for c in options if c.key[0]=="transport" and c.key[1]=="FAC_010"]
        cal=sim.calendar_cache["FAC_010"]
        eta=self.forecast(origin,self.loc["FAC_010"],0,time)[0]
        route=self.net.route(origin,self.loc["FAC_010"],0)["time_s"]
        original_key=options[0].key
        base=options[0]
        can_fit=lambda value:slots.fits_gaps(cal,(time+value,time+value*1.05),288*1.10)
        def m(v):
            return round(v/60,2)
        results=dict(source=e["loader"],vid=e["vehicle"],time=m(time),outlet=u["resource"],
                     nominal=m(route),forecast=m(eta),conservative=m(eta*1.1/.95),
                     local=original_key,bins=dict(sim.slot_counts),guarded=len(guarded),
                     gap_native=can_fit(eta*1.1/.95),gap_point=can_fit(eta),gap_static=can_fit(route))
        pos=bisect_right(cal["etas"],time+eta*1.1/.95)
        prev=cal["finishes"][pos-1] if pos else cal["initial_cursor"]
        next_eta=cal["etas"][pos] if pos<len(cal["etas"]) else None
        after=[(a,b) for a,b,*_ in self.jobs if a["loader"]==e["loader"] and a["time_s"]>time
               and b["queue_enter_s"]<l["queue_enter_s"]<b["end_s"]]
        future_wait=sum(max(0,min(l["start_s"],b["end_s"])-max(l["queue_enter_s"],b["start_s"])) for a,b in after)
        results.update(public_room=m(next_eta-max(prev,time+eta*1.1/.95*1.05)) if next_eta is not None else None,
                       public_wait=m(max(0,prev-time-eta*1.1/.95)),known_at_target=len(cal["etas"]),
                       true_src_wait=m(l["start_s"]-l["queue_enter_s"]),
                       future_forerunners=len(after),future_wait=m(future_wait))
        if base.key[0]=="transport" and guarded:
            before=[sim.profile(base,time,s) for s in (0,.05)]
            def score(c):
                after=[sim.profile(c,time,s) for s in (0,.05)]
                return min(b[1]-a[1] for b,a in zip(before,after,strict=True)),min(b[0]-a[0] for b,a in zip(before,after,strict=True))
            best=max(guarded,key=score)
            results.update(src_wait=m(min(x[4] for x in before)),gain=m(score(best)[0]),waiting_gain=m(score(best)[1]),
                           best_outlet=best.key[2])
        if selected:
            results["original_plan_own_wait"]=m(sim.profile(selected,time)[4])
        return results

    def hindsight(self, job):
        e,l,u,origin,q,eta,*_=job
        cap=self.events["FAC_010"]
        ends=[x["end_s"] for x in cap]
        fid,t=e["loader"],e["time_s"]
        wait=l["start_s"]-l["queue_enter_s"]
        if fid not in SOURCES or not 3600<=t<1140*60 or wait<20*60:
            return None
        old=self.loc[fid]
        dest=self.loc[u["resource"]]
        alt=self.loc["FAC_010"]
        alt_t=self.net.route(origin,alt,0)["time_s"]
        delta=alt_t+self.net.route(alt,dest,q)["time_s"]-self.net.route(origin,old,0)["time_s"]-self.net.route(old,dest,q)["time_s"]
        fx=tuple(t+alt_t*(1+k) for k in (0,.05))
        fit=all(idle_start(x,288,cap,ends)==x for x in fx)
        gain=wait-max(delta,1.05*delta)-(288-l["base_s"])
        return round(gain/60,2) if fit and gain>=120 else None


def main():
    plan=prior.read(slots.HERE/"plan.json")
    summary=prior.read(slots.HERE/"results.json")
    for label,pointer in (("previous",plan["guard_archive"][str(FOCUS)]["run_path"]),
                          ("actual",summary["shovel_slot_mcf"]["rows"][0]["run_path"])):
        snap=ArchivedState(read(pointer))
        etas=[abs(next(j[5] for j in reversed(snap.jobs) if j[0]["vehicle"]==vid)-v["public_intent"]["loader_eta_s"])
              for vid,v in snap.raw["vehicles"].items()]
        print(label,"last commitment ETA reconstruction error seconds",median(etas),max(etas),flush=True)
        details=[]
        for fid in ("FAC_009","FAC_010"):
            errs=[]
            queues=[]
            for d,l,u,orig,q,eta,*_ in snap.jobs:
                if d["loader"]==fid and 3600<=d["time_s"]<1140*60:
                    measured=l["queue_enter_s"]-d["time_s"]
                    nominal=snap.net.route(orig,snap.loc[fid],0)["time_s"]
                    calc=snap.forecast(orig,snap.loc[fid],0,d["time_s"])[0]
                    c=eta-d["time_s"]
                    errs.append(((nominal-measured)/60,(calc-measured)/60,(c-measured)/60))
                    cal=snap.loader_calendar(fid,d["time_s"],before=d)
                    actual_wait=(l["start_s"]-l["queue_enter_s"])/60
                    def forecast_wait(arrival):
                        i=bisect_right(cal["etas"],arrival)
                        ready=cal["finishes"][i-1] if i else cal["initial_cursor"]
                        return max(0,ready-arrival)/60
                    queues.append(tuple(forecast_wait(v)-actual_wait for v in (
                        eta,d["time_s"]+calc,l["queue_enter_s"])))
            print(label,fid,"ETA errors nominal point conservative N",len(errs),
                  [tuple(round(a,3) for a in (median(x),median(map(abs,x)),sum(v>0 for v in x)/len(x)))
                   for x in zip(*errs)],flush=True)
            print(label,fid,"queue error using conservative ETA, point ETA, or realized ETA",
                  [tuple(round(a,3) for a in (median(x),median(map(abs,x)),sum(v<0 for v in x)/len(x)))
                   for x in zip(*queues)],flush=True)
        for j in snap.jobs:
            gain=snap.hindsight(j)
            if gain is None:
                continue
            r=snap.candidate(j)
            r.update(hindsight_gain=gain)
            print(label,r,flush=True)
            details.append(r)
        print(label,"stage by source",Counter((r["source"],next(iter(k for k in r["bins"] if k not in
              ("source_FAC_005","source_FAC_009")),str(r["local"]))) for r in details),flush=True)
        print(label,"passes same-calendar gap checks conservative and point",len(details),
              sum(r["gap_native"] for r in details),sum(r["gap_point"] for r in details),flush=True)


if __name__=="__main__":
    main()

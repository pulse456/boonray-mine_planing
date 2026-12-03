"""Point-ETA slot matching and prospective FAC_009 demand on ordinary roads."""

from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "research_ordinary_shovel_slots_20261201"
sys.path.insert(0,str(PREVIOUS))
from slots import (SlotDispatch, OPENING_S, SOURCE_MIN_WAIT, MIN_CHAIN_GAIN_S, fits_gaps,
                   TARGET, ETA_SHIFT_FRACTION, SERVICE_MARGIN, QUEUE_COST_WEIGHT)
from shovel_guard import waiting_components

FOCAL = "FAC_009"
LONG = "FAC_005"
PRIOR_TO_FOCAL = 1.
PRIOR_OTHER = 5.
PRIORITY_S = 30.


def book(cursor, jobs):
    etas, finishes = [], []
    free = cursor
    for eta, vid, duration in sorted(jobs):
        cursor = max(cursor,eta)+duration
        etas.append(eta)
        finishes.append(cursor)
    return {"initial_cursor":free,"etas":etas,"finishes":finishes}


def service_due(active, now):
    return max(now,active["start_s"]+active["base_s"])


def prospect_share(focal, total):
    return (focal+PRIOR_TO_FOCAL)/(total+PRIOR_TO_FOCAL+PRIOR_OTHER)


class PointSlotDispatch(SlotDispatch):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.underway = {}
        self.loader_choices = defaultdict(Counter)
        self.eta_updates = Counter()
        self.point_checks = Counter()

    @lru_cache(maxsize=16384)
    def point_factor(self,parent,direction,bucket):
        return self.field("forecast_travel",parent+"|"+direction,bucket*300,.05)

    @lru_cache(maxsize=8192)
    def route_segments(self,origin,target,q):
        return tuple((e["parent"],e["direction"],self.net.motion(e,q)[0])
                     for e in self.net.route(origin,target,q)["edges"])

    def preview_time(self,segments,now):
        return self.preview_bucket(segments,int(now//300))

    @lru_cache(maxsize=65536)
    def preview_bucket(self,segments,bucket):
        return sum(seconds*self.point_factor(road,direction,bucket) for road,direction,seconds in segments)

    def point_time(self,origin,target,q,now):
        return self.preview_time(self.route_segments(origin,target,q),now)

    def dispatch(self,vid,target,kind,q,t,**extra):
        origin=self.v[vid]["node"]
        super().dispatch(vid,target,kind,q,t,**extra)
        if kind in ("loader","unload"):
            tid=f'{vid}:{self.v[vid]["trips"]}'
            segments=self.route_segments(origin,target,q)
            self.underway[tid]=(kind,vid,segments,-1,t)
            if kind=="loader" and self.v[vid]["material"]=="spoil" and t>=OPENING_S:
                self.loader_choices[origin][self.v[vid]["intent"][0]]+=1

    def traffic_admitted(self,trip,edge,record):
        super().traffic_admitted(trip,edge,record)
        if trip in self.underway:
            kind,vid,segments,_,_=self.underway[trip]
            index=self.engine.vehicles[trip]["i"]-1
            self.underway[trip]=(kind,vid,segments,index,record["entry_s"])
            if record["reserved_s"]>=OPENING_S:
                self.eta_updates[kind]+=1

    def arrive(self,trip,t):
        self.underway.pop(trip,None)
        super().arrive(trip,t)

    def remaining_eta(self,segments,index,entered,now,shift):
        scale=1+shift
        if index<0:
            return max(entered,now)+scale*self.preview_time(segments,now)
        known_edge_end=entered+scale*self.preview_time(segments[index:index+1],now)
        return max(now,known_edge_end)+scale*self.preview_time(segments[index+1:],now)

    def hard_jobs(self,t,shift):
        loaders, dumps = defaultdict(list),defaultdict(list)
        for kind,vid,segments,index,entered in self.underway.values():
            v=self.v[vid]
            lid,did=v["intent"]
            eta=self.remaining_eta(segments,index,entered,t,shift)
            if kind=="loader":
                loaders[lid].append((eta,vid,self.loading_minutes(v,self.loaders[lid])))
            else:
                dumps[did].append((eta,vid,self.unloads[did]["base_s"]))
        for lid,loader in self.loaders.items():
            active=loader["active"]
            queued=[(eta,vid,self.loading_minutes(self.v[vid],loader)) for vid,eta in loader["queue"]]
            cursor=service_due(active,t) if active else t
            if active:
                self.add_dump_intent(dumps,active["vehicle"],lid,cursor,shift)
            for eta,vid,duration in sorted([*queued,*loaders[lid]]):
                cursor=max(cursor,eta)+duration
                self.add_dump_intent(dumps,vid,lid,cursor,shift)
            loaders[lid].extend(queued)
        return loaders,dumps

    def add_dump_intent(self,dumps,vid,lid,departure,shift):
        v=self.v[vid]
        did=v["intent"][1]
        travel=self.point_time(self.net.fac[lid]["node_id"],self.net.fac[did]["node_id"],v["q"],departure)
        dumps[did].append((departure+(1+shift)*travel,vid,self.unloads[did]["base_s"]))

    def anticipated_arrivals(self,t,shift):
        """Use visible service progress and past routing shares, with fractional demand."""
        jobs=[]
        target=self.net.fac[FOCAL]["node_id"]
        duration=self.loaders[FOCAL]["base_s"]
        for facility in (*self.unloads.values(),*self.stations.values()):
            active=facility["active"]
            if not active:
                continue
            cursor=service_due(active,t)
            origin=self.net.fac[facility["fid"]]["node_id"]
            past=self.loader_choices.get(origin,{})
            share=prospect_share(past.get(FOCAL,0),sum(past.values()))
            work=[(active["vehicle"],cursor)]
            if facility["kind"]=="unloading":
                for vid,_ in facility["queue"]:
                    cursor+=facility["base_s"]
                    work.append((vid,cursor))
            for vid,due in work:
                v=self.v[vid]
                if v["material"]!="spoil" or (facility["kind"]=="swapping" and v.get("after_swap")!="work"):
                    continue
                travel=self.point_time(origin,target,0,due)
                jobs.append((due+(1+shift)*travel,vid,duration*share))
        return jobs

    def calendars(self,t,shift):
        loaders,dumps=self.hard_jobs(t,shift)
        result={}
        score={}
        for facilities,jobs in ((self.loaders,loaders),(self.unloads,dumps)):
            for fid,facility in facilities.items():
                active=facility["active"]
                cursor=service_due(active,t) if active else t
                promises=[*jobs[fid]]
                if facility["kind"]=="unloading":
                    promises.extend((eta,vid,facility["base_s"]) for vid,eta in facility["queue"])
                result[fid]=book(cursor,promises)
                score[fid]=result[fid]
        soft=self.anticipated_arrivals(t,shift)
        score[FOCAL]=book(result[FOCAL]["initial_cursor"],[*loaders[FOCAL],*soft])
        return result,score,soft

    def timeline(self,c,t,point,shift):
        _,lid,did=c.key
        v=self.v[c.vid]
        start,target=self.net.fac[lid]["node_id"],self.net.fac[did]["node_id"]
        eta=t+(1+shift)*self.point_time(v["node"],start,0,t)
        own,extra=waiting_components(point[lid],eta,c.duration)
        departure=eta+own+c.duration
        unload_eta=departure+(1+shift)*self.point_time(start,target,v["q"],departure)
        unloading=self.unloads[did]["base_s"]
        wu,others_u=waiting_components(point[did],unload_eta,unloading)
        completed=unload_eta+wu+unloading
        swap_wait=0.
        if c.certificate["kind"]=="swap":
            station=self.stations[c.certificate["target"]]
            road=self.point_time(target,self.net.fac[station["fid"]]["node_id"],0,completed)
            swap_wait=self.service_wait(station,completed+(1+shift)*road)
        return eta,own,own+extra,completed,own+extra+wu+others_u+swap_wait

    def slot_choices(self,options,t):
        incumbent=options[0]
        if incumbent.key[0]!="transport" or incumbent.key[1] not in (FOCAL,LONG):
            return options,{}
        source=incumbent.key[1]
        self.slot_counts[f"source_{source}"]+=1
        eligible=[c for c in options if c.key[0]=="transport" and c.key[1]==TARGET]
        if not eligible:
            self.slot_counts["no_guarded_target"]+=1
            return options,{}
        scenarios=(0.,ETA_SHIFT_FRACTION)
        calendars=[self.calendars(t,s) for s in scenarios]
        before=[self.timeline(incumbent,t,score,s) for (_,score,_),s in zip(calendars,scenarios,strict=True)]
        source_wait=min(x[1] for x in before)
        if source==LONG and source_wait<SOURCE_MIN_WAIT[LONG]:
            self.slot_counts["source_005_queue_short"]+=1
            return options,{}
        first=eligible[0]
        precheck=[self.timeline(first,t,hard,s) for (hard,_,_),s in zip(calendars,scenarios,strict=True)]
        arrivals=tuple(r[0] for r in precheck)
        if not all(fits_gaps(hard[TARGET],arrivals,first.duration*SERVICE_MARGIN) for hard,_,_ in calendars):
            self.slot_counts["no_full_gap"]+=1
            return options,{}
        ref_eta=before[0][0]
        predicted=sum(duration/60 for eta,_,duration in calendars[0][2] if eta<=ref_eta)
        if source==FOCAL:
            self.point_checks["source_checks"]+=1
            if predicted>0:
                self.point_checks["source_with_prospective_demand"]+=1
        ranked=[]
        evidence={}
        for c in options:
            if c.key[0]=="transport" and c.key[1]==TARGET:
                after=[self.timeline(c,t,score,s) for (_,score,_),s in zip(calendars,scenarios,strict=True)]
                load=min(b[2]-a[2] for b,a in zip(before,after,strict=True))
                gain=min(b[3]-a[3] for b,a in zip(before,after,strict=True))
                full=min(b[4]-a[4] for b,a in zip(before,after,strict=True))
                if load>1e-8 and gain>=MIN_CHAIN_GAIN_S and full>1e-8:
                    priority=PRIORITY_S if source==FOCAL and source_wait>=SOURCE_MIN_WAIT[FOCAL] else 0.
                    evidence[c.key]=dict(origin=source,target=TARGET,point_eta=arrivals[0],delayed_eta=arrivals[1],
                                         conservative_eta=c.row[3],source_wait_s=source_wait,
                                         expected_inbound_work_min=predicted,loading_saving_s=load,
                                         completion_gain_s=gain,chain_wait_saving_s=full)
                    self.slot_counts[f"ranked_{source}"]+=1
                    c=replace(c,cost=min(c.cost,incumbent.cost-gain-QUEUE_COST_WEIGHT*load-priority),
                              start=after[0][0]+after[0][1])
            ranked.append(c)
        if not evidence:
            self.slot_counts["chain_gain_too_small"]+=1
        return sorted(ranked,key=lambda c:c.cost),evidence

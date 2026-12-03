"""Forecast complete loading gaps while preserving the ordinary-road release rule."""

from bisect import bisect_right
from collections import Counter
from dataclasses import replace
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
GUARD = HERE.parent / "research_ordinary_shovel_guard_20261201"
sys.path.insert(0, str(GUARD))
from shovel_guard import ShovelGuardDispatch, TOLERANCE_S, differences
from dispatch import ETA_SHIFT_FRACTION
from immediate import assign
from selective import SelectiveWait

OPENING_S = 10 * 60
TARGET = "FAC_010"
SOURCE_MIN_WAIT = {"FAC_009": 12 * 60, "FAC_005": 20 * 60}
MIN_CHAIN_GAIN_S = 2 * 60
MAX_SLOT_WAIT_S = 60.
SERVICE_MARGIN = 1.10
QUEUE_COST_WEIGHT = .5


def fits_gaps(calendar, arrivals, duration):
    """Check that both point arrivals fit the same full loading window."""
    starts = sorted(arrivals)
    etas = calendar["etas"]
    index = bisect_right(etas, starts[0])
    previous_end = calendar["finishes"][index-1] if index else calendar["initial_cursor"]
    latest = max(previous_end, starts[1])
    if any(previous_end-eta > MAX_SLOT_WAIT_S for eta in starts):
        return False
    if index < len(etas) and latest+duration > etas[index]+TOLERANCE_S:
        return False
    return True


class SlotDispatch(ShovelGuardDispatch):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.slot_counts = Counter()
        self.slot_events = []
        self.rank_slots = False
        self.slot_evidence = {}
        self.swap_departure = None
        self.swap_checks = Counter()

    def choices(self, vid, t):
        options, rejected = super().choices(vid,t)
        if not self.rank_slots:
            return options,rejected
        eligible, evidence = self.slot_choices(options,t)
        self.slot_evidence[vid] = evidence
        return eligible,rejected

    def slot_choices(self, options, t):
        incumbent = options[0]
        if incumbent.key[0] != "transport" or incumbent.key[1] not in SOURCE_MIN_WAIT:
            return options,{}
        source = incumbent.key[1]
        self.slot_counts[f"source_{source}"] += 1
        target_options = [c for c in options if c.key[0]=="transport" and c.key[1]==TARGET]
        if not target_options:
            self.slot_counts["no_guarded_target"] += 1
            return options,{}
        base_profiles = tuple(self.profile(incumbent,t,s) for s in (0.,ETA_SHIFT_FRACTION))
        if min(p[4] for p in base_profiles) < SOURCE_MIN_WAIT[source]:
            self.slot_counts["source_queue_short"] += 1
            return options,{}
        eta = target_options[0].row[3]
        later = eta+(eta-t)*ETA_SHIFT_FRACTION
        nominal_loading = target_options[0].duration
        cal = self.calendar_cache[TARGET]
        if not fits_gaps(cal,(eta,later),nominal_loading*SERVICE_MARGIN):
            self.slot_counts["no_full_gap"] += 1
            return options,{}
        before = self.shovel_profile(incumbent,t)
        after = self.shovel_profile(target_options[0],t)
        loading_delta = differences(before,after)
        if max(loading_delta) >= -TOLERANCE_S:
            self.slot_counts["combined_wait_no_gain"] += 1
            return options,{}
        evidence = {}
        ranked = []
        for c in options:
            if c.key[0]=="transport" and c.key[1]==TARGET:
                alt_profiles = tuple(self.profile(c,t,s) for s in (0.,ETA_SHIFT_FRACTION))
                gains = tuple(b[1]-a[1] for b,a in zip(base_profiles,alt_profiles,strict=True))
                net_wait_gains = tuple(b[0]-a[0] for b,a in zip(base_profiles,alt_profiles,strict=True))
                if min(gains)>=MIN_CHAIN_GAIN_S and min(net_wait_gains)>0:
                    self.slot_counts[f"ranked_{source}"] += 1
                    saving = -max(loading_delta)
                    evidence[c.key] = dict(origin=source,target=TARGET,point_eta=eta,delayed_eta=later,
                                           loading_before=before,loading_after=after,
                                           loading_saving_s=saving,completion_gain_s=min(gains),
                                           chain_wait_saving_s=min(net_wait_gains))
                    c = replace(c,cost=c.cost-QUEUE_COST_WEIGHT*saving)
            ranked.append(c)
        if not evidence:
            self.slot_counts["chain_gain_too_small"] += 1
        return sorted(ranked,key=lambda c:c.cost),evidence

    def flush(self, requests, t):
        if t < OPENING_S:
            return SelectiveWait.flush(self,requests,t)
        if len(requests)==1:
            vid = requests[0]
            if self.v[vid]["material"]=="spoil":
                options,rejected = self.choices(vid,t)
                ranked,evidence = self.slot_choices(options,t)
                if ranked[0].key in evidence:
                    self.slot_evidence[vid] = evidence
                    self.assignment_counts["release_epochs"] += 1
                    self.assignment_counts["requests"] += 1
                    self.assignment_counts["singleton_epochs"] += 1
                    self.commit_transport(ranked[0],t,rejected)
                    self.slot_evidence.clear()
                    return
            return SelectiveWait.flush(self,requests,t)
        self.rank_slots = True
        try:
            self.flush_ranked_batch(requests,t)
        finally:
            self.rank_slots = False
            self.slot_evidence.clear()

    def flush_ranked_batch(self, requests, t):
        remaining = dict.fromkeys(requests)
        assert len(remaining)==len(requests)
        self.assignment_counts.update(release_epochs=1,requests=len(requests),multi_epochs=1,
                                      multi_requests=len(requests))
        self.assignment_counts["largest_batch"] = max(self.assignment_counts["largest_batch"],len(requests))
        rounds = []
        while remaining:
            groups = {vid:self.choices(vid,t)[0] for vid in remaining}
            selected = assign(groups,self.T)
            priority = {vid for vid,c in selected.items() if c.key in self.slot_evidence.get(vid,{})}
            self.assignment_counts["mcf_solves"] += 1
            self.assignment_counts["same_time_deferrals"] += len(groups)-len(selected)
            committed = []
            for vid,c in selected.items():
                options,rejected = self.choices(vid,t)
                fresh = next((new for new in options if new.key==c.key),None)
                if fresh is None or (vid in priority and c.key not in self.slot_evidence.get(vid,{})):
                    self.assignment_counts["commit_recheck_rejections"] += 1
                    self.slot_counts["slot_lost_at_commit"] += vid in priority
                    continue
                self.assignment_counts["different_from_local_first"] += fresh.key!=options[0].key
                if fresh.key[0]=="transport":
                    self.commit_transport(fresh,t,rejected)
                else:
                    super().decide(vid,t)
                committed.append(dict(vehicle=vid,action=list(fresh.key),cost_s=fresh.cost))
                del remaining[vid]
            assert committed, "No admissible commitment after refreshing the loading slots"
            rounds.append(committed)
        self.batch_log.append(dict(time_s=t,requests=requests,rounds=rounds))

    def commit_transport(self, choice, t, rejected):
        evidence = self.slot_evidence.get(choice.vid,{}).get(choice.key)
        super().commit_transport(choice,t,rejected)
        if evidence:
            self.slot_events.append(dict(vehicle=choice.vid,time_s=t,outlet=choice.key[2],**evidence))
            self.slot_counts[f"committed_{evidence['origin']}"] += 1

    def choose_swap(self, v, t):
        if t < OPENING_S:
            return super().choose_swap(v,t)
        predecessor = self.swap_departure
        self.swap_departure = t
        try:
            return super().choose_swap(v,t)
        finally:
            self.swap_departure = predecessor

    def best_eligible(self, v, t, offers):
        result = super().best_eligible(v,t,offers)
        if self.swap_departure is None or not result[0]:
            return result
        self.swap_checks["station_continuations_checked"] += 1
        # Time t already includes the conservative pack and bay readiness.
        delay = ETA_SHIFT_FRACTION * max(0.,t-self.swap_departure)
        delayed = t+delay
        delayed_result = super().best_eligible(v,delayed,self.offers(v,delayed))
        if not delayed_result[0]:
            self.swap_checks["station_continuations_rejected"] += 1
            return None,None,None,result[3]
        return result

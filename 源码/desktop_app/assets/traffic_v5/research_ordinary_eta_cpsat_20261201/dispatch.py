"""Shared arrival-calendar dispatcher with interchangeable online assignment."""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from time import perf_counter
import math
import sys


HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "research_selective_wait_20261130"
sys.path.insert(0, str(BASE))
from selective import SelectiveWait
from immediate import assign

WINDOW_S = 60 * 60
EXTERNAL_WEIGHT = .5
EXTERNAL_CAP_S = 5 * 60
MIN_WAIT_SAVING_S = 30.
ETA_SHIFT_FRACTION = .05
CP_TIME_S = .1
CP_DETERMINISTIC = .03


def insertion_delay(calendar, eta, duration, cutoff):
    """Additional wait of already known jobs under a nominal FIFO insertion."""
    etas, ends = calendar["etas"], calendar["finishes"]
    i = bisect_right(etas, eta)
    previous = ends[i-1] if i else calendar["initial_cursor"]
    cursor = max(previous, eta) + duration
    extra = 0.
    for j in range(i, len(etas)):
        if etas[j] > cutoff:
            break
        original_start = max(previous, etas[j])
        new_start = max(cursor, etas[j])
        delay = new_start - original_start
        if delay <= 0:
            break
        extra += delay
        previous = ends[j]
        cursor = previous + delay
    return extra


def candidate_improves(base, option, base_stress, option_stress, late):
    """Guard predicted material output and require a real wait reduction."""
    waterline = min(base[1], base_stress[1])
    saves = min(base[0]-option[0], base_stress[0]-option_stress[0])
    return (saves >= MIN_WAIT_SAVING_S
            and option[4] < base[4] and option_stress[4] < base_stress[4]
            and max(option[1], option_stress[1]) <= max(base[1], base_stress[1])
            and (not late or max(option[1], option_stress[1]) <= waterline))


def optimize_cp(groups, intervals, now, horizon):
    """Select compatible first actions with explicit load/unload/swap intervals."""
    from ortools.sat.python import cp_model
    model = cp_model.CpModel()
    resource_intervals = defaultdict(list)
    deferred = []
    options = []
    terms = []
    for vid, choices in groups.items():
        picks = []
        defer = model.new_bool_var(f"defer_{vid}")
        deferred.append(defer)
        # A deferred request enters the next solve at the same simulation time.
        terms.append(round(100*(len(groups)+1)*horizon)*defer)
        for c in choices:
            selected = model.new_bool_var(f"x{len(options)}")
            picks.append(selected)
            options.append((selected, c))
            terms.append(round(100*c.cost)*selected)
            for resource, start, duration in intervals[vid, c.key]:
                start_tick = max(0, math.floor((start-now)*10 + 1e-7))
                end_tick = max(start_tick+1, math.ceil((start+duration-now)*10 - 1e-7))
                if duration > 0 and start <= now+WINDOW_S:
                    resource_intervals[resource].append(model.new_optional_fixed_size_interval_var(
                        start_tick, end_tick-start_tick, selected, f"r{len(options)}_{resource}"))
        model.add_exactly_one([*picks, defer])
    model.add(sum(deferred) <= len(groups)-1)
    for entries in resource_intervals.values():
        if len(entries) > 1:
            model.add_no_overlap(entries)
    model.minimize(sum(terms))
    # Always give the solver an admissible one-action incumbent.
    first, initial = min(options, key=lambda pair: pair[1].cost)
    for selected, _ in options:
        model.add_hint(selected, int(selected is first))
    for vid, var in zip(groups, deferred):
        model.add_hint(var, int(vid != initial.vid))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 118
    solver.parameters.max_time_in_seconds = CP_TIME_S
    solver.parameters.max_deterministic_time = CP_DETERMINISTIC
    status = solver.solve(model)
    verdict = solver.status_name(status)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {c.vid:c for var,c in options if solver.value(var)}, verdict, solver.wall_time
    # A missed deadline keeps one safe action and triggers same-time re-solving.
    return {initial.vid:initial}, verdict, solver.wall_time


class ArrivalDispatch(SelectiveWait):
    def __init__(self, *args, solver, **kwargs):
        super().__init__(*args, **kwargs)
        self.solver = solver
        self.solve_log = []
        self.release_times = []
        self.diversion_log = []

    def profile(self, c, t, shift=0.):
        _, lid, did, el, ed, _, _, depart, _ = c.row
        loading, unloading = self.loaders[lid], self.unloads[did]
        eta_l = t + (el-t)*(1+shift)
        s_l = eta_l+self.service_wait(loading, eta_l)
        travel = max(0., ed-depart)*(1+shift)
        eta_d = s_l+c.duration+travel
        s_d = eta_d+self.service_wait(unloading, eta_d)
        end = s_d+unloading["base_s"]
        reg = max(0.,s_l-eta_l)+max(0.,s_d-eta_d)
        if c.certificate["kind"] == "swap":
            station = self.stations[c.certificate["target"]]
            src, dst = self.net.fac[did]["node_id"], self.net.fac[station["fid"]]["node_id"]
            road = self.net.route(src,dst,0.)["time_s"]
            reg += self.service_wait(station,end+road*(1+shift))
        return (reg, end, s_l, s_d, s_l-eta_l)

    def shared_choices(self, vid, t):
        options, rejected = super().choices(vid, t)
        first = options[0]
        if first.key[0] != "transport":
            return options, rejected, first
        base = self.profile(first,t)
        base_stress = self.profile(first,t,ETA_SHIFT_FRACTION)
        late = self.T-t <= 120*60
        result = []
        for c in options:
            _, lid, did = c.key
            point = self.profile(c,t)
            if lid != first.key[1] and not candidate_improves(
                    base,point,base_stress,self.profile(c,t,ETA_SHIFT_FRACTION),late):
                continue
            sl = point[2]
            change = insertion_delay(self.calendar_cache[lid],c.row[3],c.duration,t+WINDOW_S)
            change += insertion_delay(self.calendar_cache[did],c.row[4],self.unloads[did]["base_s"],t+WINDOW_S)
            score = c.cost + EXTERNAL_WEIGHT*min(EXTERNAL_CAP_S,change)
            result.append(replace(c,cost=score,start=sl))
        assert result
        return sorted(result,key=lambda x:(x.cost,x.key)), rejected, first

    def intervals(self, c, t):
        if c.key[0] == "transport":
            sd = self.profile(c,t)[3]
            dump = c.key[2]
            return ((c.resource,c.start,c.duration),(dump,sd,self.unloads[dump]["base_s"]))
        if c.key[0] == "swap":
            return ((c.resource,c.start,c.duration),)
        return ()

    def protected_commit(self, c, rejected, incumbent, t):
        if c.key[0] != "transport":
            # Existing physical swap selection and return logic, with pack
            # availability recalculated after each commitment.
            return super().decide(c.vid,t)
        if c.key[1] != incumbent.key[1]:
            a = self.profile(incumbent,t)
            b = self.profile(c,t)
            self.diversion_log.append(dict(vehicle=c.vid, time_s=t, material=self.v[c.vid]["material"],
                                           origin=incumbent.key[1], alternative=c.key[1], outlet=c.key[2],
                                           wait_saved_s=a[0]-b[0], completion_saved_s=a[1]-b[1]))
        self.commit_transport(c,t,rejected)

    def flush(self, requests, t):
        start_epoch = perf_counter()
        remaining = dict.fromkeys(requests)
        assert len(remaining) == len(requests)
        self.assignment_counts["release_epochs"] += 1
        self.assignment_counts["requests"] += len(requests)
        multi = len(requests) > 1
        self.assignment_counts["multi_epochs" if multi else "singleton_epochs"] += 1
        if multi:
            self.assignment_counts["multi_requests"] += len(requests)
            self.assignment_counts["largest_batch"] = max(self.assignment_counts["largest_batch"],len(requests))
        rounds = []
        while remaining:
            groups = {}
            intervals = {}
            for vid in remaining:
                choices, _, _ = self.shared_choices(vid,t)
                groups[vid] = choices
                for c in choices:
                    intervals[vid,c.key] = self.intervals(c,t)
            if len(groups) == 1:
                vid, = groups
                selected, solve_status = {vid:groups[vid][0]}, "singleton"
            else:
                call_start = perf_counter()
                if self.solver == "eta_cpsat":
                    selected, solve_status, native = optimize_cp(groups,intervals,t,self.T)
                else:
                    native_start = perf_counter()
                    selected = assign(groups,self.T)
                    native = perf_counter()-native_start
                    solve_status = "OPTIMAL"
                self.solve_log.append(dict(time_s=t,batch_n=len(groups),candidates=sum(map(len,groups.values())),
                                           selected=len(selected),status=solve_status,
                                           milliseconds=(perf_counter()-call_start)*1000, native_ms=native*1000))
                self.assignment_counts["cpsat_solves" if self.solver=="eta_cpsat" else "mcf_solves"] += 1
                self.assignment_counts["same_time_deferrals"] += len(groups)-len(selected)
            committed = []
            for vid, old in sorted(selected.items(),key=lambda item:(item[1].start,item[0])):
                available, rejected, first = self.shared_choices(vid,t)
                current = next((c for c in available if c.key==old.key),None)
                if current is None:
                    self.assignment_counts["commit_recheck_rejections"] += 1
                    continue
                self.protected_commit(current,rejected,first,t)
                committed.append(dict(vehicle=vid,action=list(current.key),cost_s=current.cost))
                del remaining[vid]
            if not committed:
                raise RuntimeError("Assignment could not commit an admissible action")
            rounds.append(committed)
        if multi:
            self.batch_log.append(dict(time_s=t,requests=requests,rounds=rounds))
        self.release_times.append(dict(time_s=t,batch_n=len(requests),milliseconds=(perf_counter()-start_epoch)*1000))

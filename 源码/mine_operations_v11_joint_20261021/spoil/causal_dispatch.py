"""One causal clock for all MCF policies; enhanced state and analytic prices."""
import heapq
import math
import time
from dataclasses import dataclass
import numpy as np
from src.centralized_dispatcher import (CentralizedMinCostFlowDispatcher,
    LearnedAdaptiveBatchDispatcher, batch_decision_time)
from src.hrl_sota_dispatcher import ZhaoHRLTriggerMCFDispatcher, ZhaoHRLTriggerConfig


@dataclass(frozen=True)
class EnhancedConfig(ZhaoHRLTriggerConfig):
    enhancement: bool = False
    alpha: float = 0.0
    beta: float = 0.0
    clock_step_min: float = 0.05


class CausalClock:
    """Heap timestamps advance the environment but are never policy features."""
    current_time = 0.0

    def waiting_preserves_return(self, batch, now, delay):
        """Waiting may not consume the last feasible observed home-return tail.

        Uses current location/SOC and planned demand only, not future actual
        service draws. Direct return is checked first; low-SOC cases use the
        common swap-admission projection for all already accepted requests.
        """
        if delay <= 1e-9 or not self.base.return_required:
            return True
        for _, tid in batch:
            truck = self.base.trucks[tid]
            direct_now = self.base.direct_return_feasible(
                truck.loc_id, truck.truck_type, truck.soc, now, 19.,
                home_parking_id=truck.home_parking_id)
            if direct_now is not None:
                if direct_now['finish'] + delay > self.base.shift_min + 1e-9:
                    return False
                continue
            # A direct tail can be unavailable because a swap is required.
            # Probe the same public admission contract at the proposed clock.
            if not any(self.base.swap_action_feasible(truck, s, now + delay, 19.)
                       for s in self.base.stations):
                return False
        return True

    def fallback_option(self, truck, now):
        # Another full swap cannot repair resource infeasibility for a vehicle
        # that already has ample energy. Prefer its feasible home-return tail.
        if truck.soc >= self.config.preventive_swap_soc and now >= self.base.shift_min - 90.:
            direct = self.return_bid(truck, now)
            if direct is not None:return direct
        return super().fallback_option(truck, now)

    def resource_pressure(self, now):
        waits = [max(0, self.base.forecast_finish(s.shovel_id, now) - now) for s in self.base.shovels]
        waits += [self.base.predicted_station_wait(s, now) for s in self.base.stations]
        return min(2, sum(waits) / max(1, len(waits)) / 10)

    def run(self):
        base = self.base
        for tid in base.trucks:
            base.push(0.0, tid)
        pending = {}
        due = math.inf
        self.clock_decisions = 0
        self.return_deadline_forced_clears = 0
        self.public_clock_log = []
        while base.events or pending:
            external = base.events[0][0] if base.events else math.inf
            now = min(external, due)
            if now > base.shift_min or not math.isfinite(now):
                break
            self.current_time = now
            base.observed_time = now
            # Consume observed arrivals only. Future candidates remain private.
            while base.events and base.events[0][0] <= now + 1e-10:
                at, seq, tid = heapq.heappop(base.events)
                if base.handle_internal_event(tid, at):
                    continue
                base.release_observed_completion(tid, at)
                if base.apply_pending_truck_risk_event(base.trucks[tid], at) > at:
                    continue
                if tid in pending:
                    raise RuntimeError('Duplicate pending dispatch request')
                pending[tid] = at
            if not pending:
                due = math.inf
                continue
            first = min(pending.values())
            elapsed = now - first
            window = self.effective_window(first) if hasattr(self, 'effective_window') else self.config.batch_window_min
            step = min(0.05, max(0, window - elapsed))
            ids = sorted(pending, key=lambda tid: (pending[tid], tid))
            batch = [(now, tid) for tid in ids[:self.config.max_batch_size]]
            wait = False
            if len(pending) < self.config.max_batch_size and step > 1e-9:
                if type(self) is ClockedFixed:
                    wait = elapsed + 1e-9 < self.config.batch_window_min
                    step = max(0, self.config.batch_window_min - elapsed)
                else:
                    self.clock_decisions += 1
                    wait, reason = self.can_include_batch_candidate(batch, now + step, batch[0][1], first)
            if wait and not self.waiting_preserves_return(batch, now, step):
                wait = False
                self.return_deadline_forced_clears += 1
            if wait:
                due = now + step
                continue
            chosen = [base.trucks[tid] for _, tid in batch]
            chosen.sort(key=lambda t: (t.soc, t.truck_id))
            for truck in chosen:
                available = pending.pop(truck.truck_id)
                if now > available:
                    base.add_trace(truck, available, now, truck.loc_id, truck.loc_id,
                                   'dispatch_hold', None, truck.loc_id)
            self.batch_count += 1
            self.batch_window_observations.append(elapsed)
            self.batch_size_observations.append(len(chosen))
            base.kpi['dispatch_count'] += len(chosen)
            started = time.perf_counter()
            assignments = self.clear_batch(chosen, now)
            base.decision_elapsed_ms.append((time.perf_counter() - started) * 1000)
            assigned = {truck.truck_id for truck, action in assignments}
            for truck, action in assignments:
                self.execute_assignment(truck, action, now)
            for truck in chosen:
                if truck.truck_id not in assigned:
                    self.execute_assignment(truck, self.fallback_option(truck, now), now)
            due = now if pending else math.inf
        self.current_time = base.shift_min
        kpi = base.finish()
        if getattr(self, 'training_agent', None) is not None:
            self.training_agent.finish_episode(self.objective_value())
        kpi.update(batch_count=self.batch_count, assignment_count=self.assignment_count,
                   transport_assignments=self.transport_assignments,
                   post_assignment_repairs=self.post_assignment_repairs,
                   clock_decisions=self.clock_decisions,
                   return_deadline_forced_clears=self.return_deadline_forced_clears,
                   swap_admission_rejections=base.swap_admission_rejections,
                   mean_batch_size=sum(self.batch_size_observations) / max(1, len(self.batch_size_observations)),
                   mean_batch_window_min=sum(self.batch_window_observations) / max(1, len(self.batch_window_observations)))
        return kpi


class ClockedFixed(CausalClock, CentralizedMinCostFlowDispatcher):
    pass


class ClockedSS(CausalClock, LearnedAdaptiveBatchDispatcher):
    pass


class ClockedD3QN(CausalClock, ZhaoHRLTriggerMCFDispatcher):
    def state_vector(self, batch, candidate_time):
        now = self.current_time
        gap = max(0, candidate_time - now)  # chosen wait interval, not hidden arrival
        socs = [self.base.trucks[tid].soc for _, tid in batch]
        load = [max(0, self.base.forecast_finish(s.shovel_id, now) - now) for s in self.base.shovels]
        swap = [self.base.predicted_station_wait(s, now) for s in self.base.stations]
        tons, queue = self.base.observable_totals(now)
        normalizer = 216000.0 if not getattr(self.config, 'enhancement', False) else max(100, len(self.base.trucks) * 100 * self.base.shift_min / 60)
        state = [min(1, len(batch) / self.config.max_batch_size), min(1.2, np.mean(socs) / 100),
                 min(1.2, min(socs) / 100), np.mean(np.array(socs) <= self.config.force_swap_soc + self.config.urgent_soc_margin_pct),
                 min(2, gap * len(batch) / 2), min(2, gap / max(.05, self.config.batch_window_min)),
                 min(2, np.mean(load) / 20), min(2, max(load, default=0) / 40),
                 min(2, np.mean(swap) / 20), min(2, max(swap, default=0) / 40),
                 max(0, (self.base.shift_min - now) / self.base.shift_min), min(1.5, tons / normalizer)]
        if getattr(self.config, 'enhancement', False):
            state += self.enhanced_features(batch, now, gap)
        return np.asarray(state, dtype=np.float32)

    def objective_value(self):
        tons, queue = self.base.observable_totals(self.current_time)
        # Queue is observed, not a future service draw. Same reward for retrained
        # plain D3QN and A/B; do not reward machine-dependent milliseconds.
        return tons / 1000 - 0.001 * queue - 1000 * self.base.kpi['hard_constraint_violations']

    def candidate_context(self, batch, now):
        token = (now, len(self.base.reservations), tuple(tid for _, tid in batch))
        if getattr(self, '_context_token', None) == token:
            return self._contexts
        contexts = {}
        for _, tid in batch:
            t = self.base.trucks[tid]
            choices = []
            for s in self.base.shovels:
                e = self.base.estimate_cycle(t.loc_id, t.truck_type, t.soc, s, now,
                     safety_soc=self.config.safety_soc, home_parking_id=t.home_parking_id)
                if e is not None:
                    arrival = now + self.base.route(t.loc_id, s.shovel_id, t.truck_type, 'empty').travel_time_min
                    cover = self.base.forecast_finish(s.shovel_id, now)
                    avoidable = max(0, arrival + .05 - max(arrival, cover)) / .05
                    choices.append((s.shovel_id, e, avoidable))
            contexts[tid] = choices
        self._context_token, self._contexts = token, contexts
        return contexts

    def enhanced_features(self, batch, now, gap):
        contexts = self.candidate_context(batch, now)
        risks = [x[2] for choices in contexts.values() for x in choices]
        sets = [set(sid for sid, e, risk in x) for x in contexts.values()]
        overlap = [len(a & b) / max(1, len(a | b)) for i, a in enumerate(sets) for b in sets[i+1:]]
        slack = [max(0, min(1, (self.base.shift_min - e['return_finish']) / 120))
                 for choices in contexts.values() for sid, e, risk in choices]
        return [max(risks, default=0), float(np.mean(risks)) if risks else 0,
                float(np.mean(overlap)) if overlap else 0,
                np.mean([len(s) / max(1, len(self.base.shovels)) for s in sets]),
                min(slack, default=0), sum(bool(s) for s in sets) / max(1, len(sets))]


class EnhancedD3QN(ClockedD3QN):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.price_diagnostics = {'priced_transport_candidates': 0, 'starvation_credit_min': 0., 'external_pressure_min': 0.}

    def transport_bid(self, truck, shovel, now, duplicate_idx):
        bid = super().transport_bid(truck, shovel, now, duplicate_idx)
        if bid is None or (self.config.alpha == 0 and self.config.beta == 0):
            return bid
        e = self.base.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, shovel, now,
             safety_soc=self.config.safety_soc, home_parking_id=truck.home_parking_id)
        arrival = now + self.base.route(truck.loc_id, shovel.shovel_id, truck.truck_type, 'empty').travel_time_min
        cover = self.base.forecast_finish(shovel.shovel_id, now)
        # Credit only service achievable after arrival, never unavoidable idle
        # time spent travelling to a remote face. Duplicate slots share credit.
        credit = shovel.loading_min if cover <= arrival else 0.
        credit /= (1 + duplicate_idx)
        horizon = 30.
        dump = e['dump_id']
        occupied = sum(max(0, min(now + horizon, end) - max(now, start))
                       for task in self.base.public_commitments.values()
                       for rid, start, end in task['resources'] if rid == dump)
        pressure = self.base.unload_time(shovel.material) * min(1, occupied / horizon)
        bid = dict(bid)
        bid['cost'] += -self.config.alpha * credit + self.config.beta * pressure
        self.price_diagnostics['priced_transport_candidates'] += 1
        self.price_diagnostics['starvation_credit_min'] += credit
        self.price_diagnostics['external_pressure_min'] += pressure
        return bid

    def swap_bid(self, truck, station, now, slot_idx=0):
        bid = super().swap_bid(truck, station, now, slot_idx)
        if bid is None or self.config.beta == 0:
            return bid
        public_ready, _ = self.base.public_station_state(station)
        fraction = sum(ready > now for ready in public_ready) / max(1, len(public_ready))
        bid = dict(bid)
        bid['cost'] += self.config.beta * self.base.swap_service_time * fraction
        return bid

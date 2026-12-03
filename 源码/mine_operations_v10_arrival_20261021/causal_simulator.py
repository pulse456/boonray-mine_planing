"""Public conservative commitments, separate from sampled execution calendars.

Only task-ready events are exposed at their actual occurrence. Loading draws
are private to execution; planning uses the declared loading upper bound.
"""
from contextlib import contextmanager
import math
import heapq
from charging_simulator import ChargingMixin


class CausalPlanningMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.public_commitments = {}
        self.observed_time = 0.0
        self.swap_admission_rejections = 0
        self._observations = []
        self._observed_queue_rate = 0
        self._observed_queue_minutes = 0.
        self._observed_tons = 0.
        self._observation_clock = 0.
        self._public_revision = 0
        self._forecast_token = None
        self._forecast_map = {}
        self._admission_cache = {}

    def release_observed_completion(self, truck_id, now):
        self.observed_time = float(now)
        self.public_commitments.pop(truck_id, None)
        self._public_revision += 1
        self._estimate_cache_token = None

    def forecast_finish(self, resource_id, now):
        if self._forecast_token != self._public_revision:
            values = {}
            for task in self.public_commitments.values():
                for rid, start, end in task['resources']:
                    values[rid] = max(values.get(rid, 0.), end)
            self._forecast_map = values
            self._forecast_token = self._public_revision
        return max(float(now), self._forecast_map.get(resource_id, 0.))

    @contextmanager
    def public_calendar(self, now):
        resources = [(s, s.shovel_id) for s in self.shovels]
        resources += [(d, d.resource_id) for ds in self.dump_servers.values() for d in ds]
        saved = [(r, r.available_at) for r, _ in resources]
        try:
            for r, rid in resources:
                r.available_at = self.forecast_finish(rid, now)
            yield
        finally:
            for r, value in saved:
                r.available_at = value

    def _estimate_cycle_uncached(self, *args, **kwargs):
        now = args[4] if len(args) > 4 else kwargs['now']
        with self.public_calendar(now):
            return super()._estimate_cycle_uncached(*args, **kwargs)

    def schedule_production(self, truck, now, shovel, **kwargs):
        estimate = self.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, shovel, now,
                                      safety_soc=self.scenario['transport_reserve_soc_pct'],
                                      home_parking_id=truck.home_parking_id,
                                      dump_id_override=kwargs.get('dump_id_override'))
        if estimate is None:
            return self.schedule_safe_exit(truck, now)
        route = self.apply_road_congestion(self.route(truck.loc_id, shovel.shovel_id, truck.truck_type, 'empty'), now)
        duration = shovel.loading_min * (1 + self.scenario['loading_time_variation_pct'])
        start = max(now + route.travel_time_min, self.forecast_finish(shovel.shovel_id, now))
        start = self.resource_service_start(shovel.shovel_id, start, duration)
        dump_duration = self.unload_time(shovel.material)
        resources = [(shovel.shovel_id, start, start + duration),
                     (estimate['dump_id'], estimate['finish'] - dump_duration, estimate['finish'])]
        # Install a public plan from model values, never from the sampled trace.
        before = truck.completed
        result = super().schedule_production(truck, now, shovel, **kwargs)
        if truck.completed > before:
            self.public_commitments[truck.truck_id] = {'resources': resources, 'finish': estimate['finish']}
            self._public_revision += 1
            self._estimate_cache_token = None
            event = self.production_events[-1]
            heapq.heappush(self._observations, (event['time'], 'tons', event['payload_t']))
        return result

    def add_trace(self, truck, start, end, start_id, end_id, state, *args, **kwargs):
        super().add_trace(truck, start, end, start_id, end_id, state, *args, **kwargs)
        if state in {'queue_load', 'queue_dump', 'queue_swap'} and end > start:
            heapq.heappush(self._observations, (start, 'queue', 1))
            heapq.heappush(self._observations, (end, 'queue', -1))

    def pending_swap_projection(self, extra=None):
        items = [(p['predicted_arrival'], p.get('order', 0), tid, p)
                 for tid, p in self.pending_swap_arrivals.items()]
        if extra is not None:
            tid, p = extra
            items.append((p['arrival'], p['order'], tid, p))
        calendars = {s.station_id: [list(s.full_battery_ready), s.service_available_at]
                     for s in self.stations}
        result = {}
        for arrival, order, tid, p in sorted(items):
            sid = p['station'].station_id
            ready, bay = calendars[sid]
            slot = min(range(len(ready)), key=lambda i: (ready[i], i))
            start = self.resource_service_start(sid, max(arrival, bay, ready[slot]), self.swap_service_time)
            finish = start + self.swap_service_time
            arrival_soc = self.trucks[tid].soc - p['planned_route_soc_pct']
            ready[slot] = finish + self.charge_minutes(max(0, min(100, arrival_soc)))
            calendars[sid][1] = finish
            result[tid] = finish
        return result

    def swap_action_feasible(self, truck, station, now, safety_soc=None, soc_delta_scale=1.0):
        key=(truck.truck_id,station.station_id,now,truck.soc,truck.loc_id,safety_soc,soc_delta_scale,self.pending_swap_revision,len(self.reservations))
        if key in self._admission_cache:return self._admission_cache[key]
        value=self._swap_action_feasible_uncached(truck,station,now,safety_soc,soc_delta_scale)
        if len(self._admission_cache)>4096:self._admission_cache.clear()
        self._admission_cache[key]=value
        return value

    def _swap_action_feasible_uncached(self, truck, station, now, safety_soc=None, soc_delta_scale=1.0):
        if not super().swap_action_feasible(truck, station, now, safety_soc, soc_delta_scale):
            return False
        if not self.return_required:
            return True
        route = self.apply_road_congestion(self.route(truck.loc_id, station.station_id, truck.truck_type, 'empty'), now)
        proposed = {'arrival': now + route.travel_time_min, 'order': self.event_seq + 1,
                    'station': station, 'planned_route_soc_pct': route.soc_delta_pct}
        # Admission may not destroy any already accepted truck's home-return tail.
        projection = self.pending_swap_projection((truck.truck_id, proposed))
        stations = {tid: p['station'].station_id for tid, p in self.pending_swap_arrivals.items()}
        stations[truck.truck_id] = station.station_id
        for tid, finish in projection.items():
            t = self.trucks[tid]
            home = self.route(stations[tid], t.home_parking_id, t.truck_type, 'empty')
            if finish + home.travel_time_min > self.shift_min + 1e-8:
                self.swap_admission_rejections += 1
                return False
        return True

    def schedule_swap(self, truck, now, station, reason):
        if not self.swap_action_feasible(truck, station, now, 19.0):
            direct = self.direct_return_feasible(truck.loc_id, truck.truck_type, truck.soc,
                                                 now, 19.0, home_parking_id=truck.home_parking_id)
            if direct is not None:
                return self.schedule_return(truck, now)
            feasible = [s for s in self.stations if self.swap_action_feasible(truck, s, now, 19.0)]
            if not feasible:
                self.record_hard_constraint_violation(truck, now, 'no_feasible_swap_admission_or_return')
                return
            station = min(feasible, key=lambda s: self.route_to_station(truck, s, now)[0])
        super().schedule_swap(truck, now, station, reason)
        self.pending_swap_arrivals[truck.truck_id]['order'] = self.event_seq

    def predicted_station_wait(self, station, arrival):
        key=(station.station_id,arrival,self.pending_swap_revision,len(self.reservations))
        if key in self._swap_wait_cache:return self._swap_wait_cache[key]
        value=self._predicted_station_wait_uncached(station,arrival)
        if len(self._swap_wait_cache)>10000:self._swap_wait_cache.clear()
        self._swap_wait_cache[key]=value
        return value

    def _predicted_station_wait_uncached(self, station, arrival):
        # Match equal-time execution sequence, not alphabetical truck identity.
        ready = list(station.full_battery_ready)
        bay = station.service_available_at
        pending = sorted((p['predicted_arrival'], p.get('order', 0), tid, p)
                         for tid, p in self.pending_swap_arrivals.items()
                         if p['station'].station_id == station.station_id and p['predicted_arrival'] <= arrival)
        for at, order, tid, p in pending:
            slot = min(range(len(ready)), key=lambda i: (ready[i], i))
            start = self.resource_service_start(station.station_id, max(at, bay, ready[slot]), self.swap_service_time)
            bay = start + self.swap_service_time
            predicted_soc = self.trucks[tid].soc - p['planned_route_soc_pct']
            ready[slot] = bay + self.charge_minutes(max(0, min(100, predicted_soc)))
        start = self.resource_service_start(station.station_id, max(arrival, bay, min(ready)), self.swap_service_time)
        return max(0, start - arrival)

    def observable_totals(self, now):
        if now < self._observation_clock - 1e-8:
            raise RuntimeError('Public observation clock moved backwards')
        while self._observations and self._observations[0][0] <= now + 1e-9:
            at, kind, value = heapq.heappop(self._observations)
            at = max(at, self._observation_clock)
            self._observed_queue_minutes += (at - self._observation_clock) * self._observed_queue_rate
            self._observation_clock = at
            if kind == 'queue':self._observed_queue_rate += value
            else:self._observed_tons += value
        self._observed_queue_minutes += (now - self._observation_clock) * self._observed_queue_rate
        self._observation_clock = now
        return self._observed_tons, self._observed_queue_minutes

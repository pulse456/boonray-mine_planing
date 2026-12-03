"""Joint routine uncertainty with a public bounded commitment calendar.

All guards use declared supports, not sampled future execution durations.
SOC observations remain exact. Energy errors affect the route forecast only.
"""
from contextlib import contextmanager
from dataclasses import replace
from joint_fields import SPEC, route_factor, service_factor


class JointNoiseMixin:
    def __init__(self, *args, **kwargs):
        kwargs['scenario'] = dict(kwargs.get('scenario', {}), **SPEC)
        kwargs['scenario']['joint_seed'] = int(kwargs.get('seed', 0))
        self._bounded_planning = False
        self._execution_energy = {}
        self._production_energy = []
        self.public_station_calendars = {}
        self.service_noise_records = []
        super().__init__(*args, **kwargs)
        self.public_station_calendars = {
            s.station_id: ([0.]*len(s.full_battery_ready), 0.) for s in self.stations}
        self.scenario['service_baselines'] = {s.shovel_id:s.loading_min for s in self.shovels}

    def _decorate_route(self, route):
        point = route.soc_delta_pct * route_factor(self.seed, route, 'energy_forecast', self.scenario)
        if self._bounded_planning:
            point /= 1-self.scenario['energy_forecast_fraction']
        return replace(route, soc_delta_pct=point)

    def route(self, *args, **kwargs):
        return self._decorate_route(super().route(*args, **kwargs))

    def route_candidates(self, *args, **kwargs):
        return tuple(self._decorate_route(r) for r in super().route_candidates(*args, **kwargs))

    def _actual_soc(self, route):
        r = self.route_network.shortest_route(route.from_id, route.to_id,
                                              route.truck_type, route.payload_state)
        return r.soc_delta_pct * self.realized_energy_factor

    def apply_road_congestion(self, route, start, *, commit=False, truck_id=None):
        answer = super().apply_road_congestion(route, start, commit=commit, truck_id=truck_id)
        # The legacy geometry/time cache does not key on SOC demand or planning
        # mode. Never let its cached point demand erase an incoming bound.
        answer = replace(answer, soc_delta_pct=route.soc_delta_pct)
        nominal = answer.base_travel_time_min
        forecast = nominal * route_factor(self.seed, route, 'forecast_travel', self.scenario, start)
        if not commit:
            duration = nominal*(1+self.scenario['execution_travel_fraction']) if self._bounded_planning else forecast
            return replace(answer, travel_time_min=duration)
        actual = nominal * route_factor(self.seed, route, 'execution_travel', self.scenario, start)
        answer = replace(answer, travel_time_min=actual)
        answer.forecast_travel_time_min = forecast
        answer.departure_min = float(start)
        actual_soc = self._actual_soc(route)
        self._execution_energy[route.soc_delta_pct] = actual_soc
        if self._production_energy is not None:
            self._production_energy.append((route.soc_delta_pct, actual_soc))
            if len(self._production_energy) == 2:
                self._execution_energy[sum(p for p, a in self._production_energy)] = sum(a for p, a in self._production_energy)
        self.road_travel_reservations[-1].update(end=start+actual, forecast_travel_time_min=forecast)
        return answer

    def realized_soc_delta(self, planned_soc_delta_pct):
        # Called by private execution only, after the route has been committed.
        return self._execution_energy.get(float(planned_soc_delta_pct), float(planned_soc_delta_pct))

    def road_congestion_upper_bound(self, route):
        point = route.soc_delta_pct
        if not self._bounded_planning:
            point /= 1-self.scenario['energy_forecast_fraction']
        return replace(route, travel_time_min=route.base_travel_time_min*(1+self.scenario['execution_travel_fraction']),
                       soc_delta_pct=point)

    @contextmanager
    def bounded_planning(self):
        old = self._bounded_planning
        self._bounded_planning = True
        try:
            yield
        finally:
            self._bounded_planning = old

    def _estimate_cycle_uncached(self, *args, **kwargs):
        with self.bounded_planning():
            return super()._estimate_cycle_uncached(*args, **kwargs)

    def direct_return_feasible(self, *args, **kwargs):
        with self.bounded_planning():
            return super().direct_return_feasible(*args, **kwargs)

    def return_plan(self, *args, **kwargs):
        with self.bounded_planning():
            return super().return_plan(*args, **kwargs)

    def swap_action_feasible(self, *args, **kwargs):
        with self.bounded_planning():
            return super().swap_action_feasible(*args, **kwargs)

    def public_station_state(self, station):
        ready, bay = self.public_station_calendars[station.station_id]
        return list(ready), bay

    @contextmanager
    def public_calendar(self, now):
        with super().public_calendar(now):
            yield

    def unload_time(self, material):
        return super().unload_time(material)*(1+self.scenario['unloading_time_variation_pct'])

    @property
    def swap_service_time(self):
        return super().swap_service_time*(1+self.scenario['swap_time_variation_pct'])

    def sample_loading_time(self, shovel):
        factor = service_factor(self.seed, 'loading', shovel.shovel_id, shovel.jobs,
                                self.scenario['loading_time_variation_pct'])
        self.service_noise_records.append(('loading', shovel.shovel_id, shovel.jobs, factor))
        return shovel.loading_min*factor

    def sample_unloading_time(self, material, dump):
        factor = service_factor(self.seed, 'unloading', dump.resource_id, dump.jobs,
                                self.scenario['unloading_time_variation_pct'])
        self.service_noise_records.append(('unloading', dump.resource_id, dump.jobs, factor))
        base = 3. if material == 'coal' else 2.3
        return base*float(self.scenario['dump_time_factor'])*factor

    def sample_swap_time(self, station):
        factor = service_factor(self.seed, 'swapping', station.station_id, station.service_count,
                                self.scenario['swap_time_variation_pct'])
        self.service_noise_records.append(('swapping', station.station_id, station.service_count, factor))
        return self.scenario['swap_service_minutes']*factor

    def schedule_production(self, *args, **kwargs):
        self._production_energy = []
        try:
            return super().schedule_production(*args, **kwargs)
        finally:
            self._production_energy = None

    def schedule_swap(self, *args, **kwargs):
        super().schedule_swap(*args, **kwargs)
        truck = args[0]
        p = self.pending_swap_arrivals.get(truck.truck_id)
        if p is not None:
            # Private execution SOC is retained separately; it is not a feature.
            p['executed_route_soc_pct'] = self._execution_energy[p['planned_route_soc_pct']]
            route = super().route(truck.loc_id, p['station'].station_id, truck.truck_type, 'empty')
            p['arrival'] = p['depart']+route.base_travel_time_min*(1+self.scenario['execution_travel_fraction'])
            p['planned_route_soc_pct'] /= 1-self.scenario['energy_forecast_fraction']

    def handle_internal_event(self, truck_id, now):
        p = self.pending_swap_arrivals.get(truck_id)
        if p is None:
            return False
        station = p['station']
        # The event's actual arrival is revealed only when popped by the engine.
        p['arrival'] = float(now)
        self._execution_energy[p['planned_route_soc_pct']] = p['executed_route_soc_pct']
        result = super().handle_internal_event(truck_id, now)
        event = self.charging_events[-1] if self.charging_events else None
        if event is not None and event['truck_id'] == truck_id:
            ready, bay = self.public_station_state(station)
            index = min(range(len(ready)), key=lambda i: (ready[i], i))
            start = max(now, bay, ready[index])
            finish = start+self.swap_service_time
            ready[index] = finish+self.charge_minutes(event['arrival_soc_pct'])
            self.public_station_calendars[station.station_id] = (ready, finish)
        return result

    def basic_should_swap(self, truck, now):
        station = self.choose_station_basic(truck)
        old = station.service_available_at
        station.service_available_at = self.public_station_state(station)[1]
        try:
            return super().basic_should_swap(truck, now)
        finally:
            station.service_available_at = old

    def add_trace(self, *args, **kwargs):
        n = len(self.trace_segments)
        super().add_trace(*args, **kwargs)
        route = kwargs.get('route') or (args[9] if len(args) > 9 else None)
        if route is None and len(args) > 8:
            route = args[8]
        if len(self.trace_segments) > n and route is not None:
            tr = self.trace_segments[-1]
            tr['realized_soc_delta_pct'] = self._actual_soc(route)
            tr['travel_departure_min'] = float(args[1])
            tr['forecast_travel_time_min'] = getattr(route, 'forecast_travel_time_min', route.travel_time_min)
        elif len(self.trace_segments) > n:
            tr = self.trace_segments[-1]
            kind = {'loading':'loading', 'dumping':'unloading', 'swapping':'swapping'}.get(tr['state'])
            if kind:
                record = next(x for x in reversed(self.service_noise_records)
                              if x[0] == kind and x[1] == tr['target_id'])
                tr['service_ordinal'] = record[2]

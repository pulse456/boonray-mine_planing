"""Immediate MCF with arrival-aligned calendar prices and limited successor cost.

Analytic proxies, not a new flow solver or an exact multi-stage schedule.
All weights fixed before validation: alpha=.5, beta=.5, gamma=.25.
"""
from causal_dispatch import ClockedFixed
import math


class ArrivalLookaheadMCF(ClockedFixed):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.arrival_diagnostics = {'transport_prices':0,'swap_prices':0,'supply_credit_min':0.,
                                    'calendar_marginal_min':0.,'successor_min':0.}
        self._cost_cache = {}
        self._potential_arrivals = {}
        self._current_batch = ()

    def clear_batch(self, trucks, now):
        self._current_batch = tuple(trucks)
        self._cost_cache = {}
        self._potential_arrivals = {}
        return super().clear_batch(trucks, now)

    def preview(self, origin, target, typ, payload, depart):
        return self.base.apply_road_congestion(self.base.route(origin,target,typ,payload),depart)

    def marginal_occupation(self, resource, arrival, service_start, duration):
        horizon = 30.0
        right = arrival+horizon
        intervals = sorted((max(arrival,s),min(right,e))
                           for task in self.base.public_commitments.values()
                           for rid,s,e in task['resources'] if rid==resource and e>arrival and s<right)
        # Union, so multiple public commitments never invent >100% physical occupancy.
        busy=0.;end=-math.inf
        for s,e in intervals:
            busy += max(0., e-max(s,end))
            end=max(end,e)
        own=max(0.,min(right,service_start+duration)-max(arrival,service_start))
        rho=busy/horizon
        # Remove isolated self-service term. Only contextual incremental load remains.
        return 2*rho*own

    def potential_arrivals(self, shovel, now):
        if shovel.shovel_id not in self._potential_arrivals:
            arrivals=[]
            for tid,task in self.base.public_commitments.items():
                finish=task['finish']
                if finish < now or finish > now+60:
                    continue
                endpoint=task['resources'][-1][0]
                travel=self.preview(endpoint,shovel.shovel_id,'dn145','empty',finish).travel_time_min
                arrivals.append((finish+travel,tid))
            for t in self._current_batch:
                travel=self.preview(t.loc_id,shovel.shovel_id,t.truck_type,'empty',now).travel_time_min
                arrivals.append((now+travel,t.truck_id))
            self._potential_arrivals[shovel.shovel_id]=sorted(arrivals)
        return self._potential_arrivals[shovel.shovel_id]

    def successor(self, location, soc, finish, typ, home):
        horizon=60.0
        # Shortlist two faces by public predicted empty travel, not hidden actual times.
        choices=sorted((self.preview(location,s.shovel_id,typ,'empty',finish).travel_time_min,
                        s.shovel_id,s) for s in self.base.shovels)[:2]
        values=[]
        for _,sid,s in choices:
            e=self.base.estimate_cycle(location,typ,soc,s,finish,
                safety_soc=self.config.safety_soc,home_parking_id=home)
            if e is not None:
                values.append(min(horizon,e['cycle_time']))
        return min(values,default=horizon)

    def transport_bid(self, truck, shovel, now, duplicate_idx):
        bid=super().transport_bid(truck,shovel,now,duplicate_idx)
        if bid is None:
            return None
        key=('transport',truck.truck_id,shovel.shovel_id,now)
        if key not in self._cost_cache:
            e=self.base.estimate_cycle(truck.loc_id,truck.truck_type,truck.soc,shovel,now,
                safety_soc=self.config.safety_soc,home_parking_id=truck.home_parking_id)
            arrival=now+self.preview(truck.loc_id,shovel.shovel_id,truck.truck_type,'empty',now).travel_time_min
            cover=self.base.forecast_finish(shovel.shovel_id,now)
            alternative=next((at for at,tid in self.potential_arrivals(shovel,now) if tid!=truck.truck_id),arrival+30)
            # No credit for idle before this vehicle can arrive; common scale avoids
            # automatically rewarding slower loaders just for having longer service.
            ref=sum(s.loading_min for s in self.base.shovels)/len(self.base.shovels)
            credit=max(0.,min(ref,alternative-max(arrival,cover)))
            duration=shovel.loading_min*(1+self.base.scenario['loading_time_variation_pct'])
            pressure=self.marginal_occupation(shovel.shovel_id,arrival,max(arrival,cover),duration)
            unload=self.base.unload_time(shovel.material)
            dump_start=e['finish']-unload
            dump_arrival=dump_start-e['dump_wait']
            pressure+=self.marginal_occupation(e['dump_id'],dump_arrival,dump_start,unload)
            future=self.successor(e['dump_id'],e['remaining_soc'],e['finish'],truck.truck_type,truck.home_parking_id)
            self._cost_cache[key]=(credit,pressure,future)
            self.arrival_diagnostics['transport_prices']+=1
            self.arrival_diagnostics['supply_credit_min']+=credit
            self.arrival_diagnostics['calendar_marginal_min']+=pressure
            self.arrival_diagnostics['successor_min']+=future
        credit,pressure,future=self._cost_cache[key]
        return dict(bid,cost=bid['cost']-.5*credit/(1+duplicate_idx)+.5*pressure+.25*future)

    def swap_bid(self, truck, station, now, slot_idx=0):
        bid=super().swap_bid(truck,station,now,slot_idx)
        if bid is None:
            return None
        key=('swap',truck.truck_id,station.station_id,now)
        if key not in self._cost_cache:
            route=self.preview(truck.loc_id,station.station_id,truck.truck_type,'empty',now)
            arrival=now+route.travel_time_min
            wait=self.base.predicted_station_wait(station,arrival)
            finish=arrival+wait+self.base.swap_service_time
            horizon=30.
            n=max(1,len(station.full_battery_ready))
            rho=sum(max(0.,min(horizon,ready-arrival)) for ready in station.full_battery_ready)/(n*horizon)
            charge=self.base.charge_minutes(max(0.,truck.soc-route.soc_delta_pct))
            own=max(0.,min(arrival+horizon,finish+charge)-max(arrival,finish))/(n*horizon)
            pressure=2*horizon*rho*own
            future=self.successor(station.station_id,100.,finish,truck.truck_type,truck.home_parking_id)
            self._cost_cache[key]=(pressure,future)
            self.arrival_diagnostics['swap_prices']+=1
            self.arrival_diagnostics['calendar_marginal_min']+=pressure
            self.arrival_diagnostics['successor_min']+=future
        pressure,future=self._cost_cache[key]
        return dict(bid,cost=bid['cost']+.5*pressure+.25*future)

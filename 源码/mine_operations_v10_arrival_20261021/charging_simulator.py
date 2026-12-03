"""Arrival-event swap service: actual returned SOC is revealed only at arrival."""
from charging import charging_minutes

class ChargingMixin:
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.pending_swap_arrivals={}
        self.charging_events=[]
        self.swap_arrival_events=[]
        self.pending_swap_revision=0
        self._swap_wait_cache={}

    def predicted_station_wait(self,station,arrival):
        key=(station.station_id,float(arrival),self.pending_swap_revision,len(self.reservations))
        if key in self._swap_wait_cache:return self._swap_wait_cache[key]
        ready=list(station.full_battery_ready);available=station.service_available_at
        pending=[(p['arrival'],tid,p) for tid,p in self.pending_swap_arrivals.items() if p['station'].station_id==station.station_id and p['arrival']<=arrival]
        for at,tid,p in sorted(pending,key=lambda x:(x[0],x[1])):
            slot=min(range(len(ready)),key=lambda i:(ready[i],i))
            start=self.resource_service_start(station.station_id,max(at,available,ready[slot]),self.swap_service_time)
            finish=start+self.swap_service_time
            predicted_soc=self.trucks[tid].soc-p['planned_route_soc_pct']
            # Forecast ONLY from the departure observation and planned demand.
            ready[slot]=finish+self.charge_minutes(max(0.,min(100.,predicted_soc)))
            available=finish
        start=self.resource_service_start(station.station_id,max(arrival,available,min(ready)),self.swap_service_time)
        wait=max(0.,start-arrival);self._swap_wait_cache[key]=wait
        return wait

    def charge_minutes(self,soc):
        return charging_minutes(soc,reference_soc_pct=self.scenario['charge_reference_soc_pct'],reference_minutes=self.scenario['charge_reference_minutes'],target_soc_pct=100.)

    @property
    def swap_service_time(self):
        return float(self.scenario['swap_service_minutes'])*float(self.scenario.get('swap_service_factor',1.))

    def direct_return_feasible(self,from_id,truck_type,soc,start,safety_soc,soc_delta_scale=1.,home_parking_id=None):
        # Production terminal reserve is separate from emergency return reserve.
        return super().direct_return_feasible(from_id,truck_type,soc,start,float(self.scenario['return_reserve_soc_pct']),soc_delta_scale,home_parking_id=home_parking_id)

    def schedule_swap(self,truck,now,station,reason):
        origin=truck.loc_id
        predicted_route=self.apply_road_congestion(self.route(origin,station.station_id,truck.truck_type,'empty'),now)
        route=self.apply_road_congestion(self.route(origin,station.station_id,truck.truck_type,'empty'),now,commit=True,truck_id=truck.truck_id)
        arrival=now+route.travel_time_min
        self.add_trace(truck,now,arrival,origin,station.station_id,'to_swap',None,station.station_id,route)
        # Log the realized journey, but do not expose the future SOC/charge duration
        # in station availability or current truck state before the arrival event.
        self.pending_swap_arrivals[truck.truck_id]={'arrival':arrival,'predicted_arrival':now+predicted_route.travel_time_min,'depart':now,'station':station,'reason':reason,'planned_route_soc_pct':route.soc_delta_pct,'travel_min':route.travel_time_min}
        self.pending_swap_revision+=1;self._swap_wait_cache.clear()
        truck.active_until=arrival;truck.state='to_swap'
        self.push(arrival,truck.truck_id)

    def handle_internal_event(self,truck_id,now):
        item=self.pending_swap_arrivals.get(truck_id)
        if item is None:return False
        if abs(now-item['arrival'])>1e-7:raise RuntimeError('Swap arrival event clock mismatch')
        del self.pending_swap_arrivals[truck_id]
        self.pending_swap_revision+=1;self._swap_wait_cache.clear()
        truck=self.trucks[truck_id];station=item['station'];station_id=station.station_id
        arrival_soc=truck.soc-self.realized_soc_delta(item['planned_route_soc_pct'])
        self.swap_arrival_events.append({'truck_id':truck_id,'truck_type':truck.truck_type,'station_id':station_id,'time':now,'soc_pct':arrival_soc})
        if arrival_soc < -1e-7:
            truck.soc=arrival_soc;truck.loc_id=station_id
            self.record_hard_constraint_violation(truck,now,'energy_exhausted_on_swap_journey')
            return True
        truck.soc=arrival_soc;self.soc_observations.append(arrival_soc)
        if arrival_soc<15 and not truck.low_soc_flag:
            self.kpi['low_soc_events']+=1;truck.low_soc_flag=True
            self.low_soc_events.append({'time':round(now,3),'truck_id':truck_id})
        slot=min(range(len(station.full_battery_ready)),key=lambda i:(station.full_battery_ready[i],i))
        previous_ready=station.full_battery_ready[slot]
        start=self.resource_service_start(station_id,max(now,station.service_available_at,previous_ready),self.swap_service_time,record=True,entity_id=truck_id)
        finish=start+self.swap_service_time;wait=start-now
        charge=self.charge_minutes(arrival_soc);ready=finish+charge
        station.full_battery_ready[slot]=ready;station.service_available_at=finish
        station.busy_min+=self.swap_service_time;station.service_count+=1;station.wait_times.append(wait)
        self.add_trace(truck,now,start,station_id,station_id,'queue_swap',None,station_id)
        self.add_trace(truck,start,finish,station_id,station_id,'swapping',None,station_id)
        self.add_reservation(station_id,truck_id,start,finish,'battery_swap')
        self.charging_events.append({'truck_id':truck_id,'truck_type':truck.truck_type,'station_id':station_id,'slot_index':slot,'arrival_time':now,'arrival_soc_pct':arrival_soc,'service_start':start,'service_end':finish,'charge_start':finish,'charge_minutes':charge,'ready_at':ready,'previous_ready_at':previous_ready,'source':'observed_at_arrival','reference_soc_pct':self.scenario['charge_reference_soc_pct'],'reference_minutes':self.scenario['charge_reference_minutes']})
        factor=self.in_shift_factor(item['depart'],finish)
        truck.productive_min+=(item['travel_min']+self.swap_service_time)*factor
        truck.queue_min+=wait*factor;truck.swap_queue_min+=wait*factor
        self.kpi['truck_queue_min']+=wait*factor;self.kpi['swap_queue_min']+=wait*factor
        self.kpi['swap_count']+=1
        if item['reason']=='forced':self.kpi['forced_swap_count']+=1
        elif item['reason']=='preventive':self.kpi['preventive_swap_count']+=1
        if finish<=self.shift_min:
            self.swap_events.append({'time':round(finish,3),'truck_id':truck_id,'station_id':station_id,'reason':item['reason'],'wait_min':round(wait,3)})
        truck.soc=100.;truck.loc='station';truck.loc_id=station_id;truck.active_until=finish;truck.state='swapping'
        if finish<=self.shift_min:self.push(finish,truck_id)
        return True

    def dispatch_truck(self,truck,now):
        if self.handle_internal_event(truck.truck_id,now):return
        return super().dispatch_truck(truck,now)

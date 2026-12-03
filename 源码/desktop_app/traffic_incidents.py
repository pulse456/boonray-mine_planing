"""Runtime extension of the custom traffic preset. Frozen engines stay read-only."""
from collections import Counter
import heapq
import math

from frozen_network import PARAM
from incident_plan import FACILITY_KINDS, realize_incidents, ROAD_KINDS
from return_guard import GuardedRun
from traffic_custom import ConfiguredNetwork, ConfiguredRun
from traffic_followup import TrafficZones


def restricts(event, direction):
    return event['kind'] == 'road_full' or event['direction'] == direction


class IncidentNetwork(ConfiguredNetwork):
    def __init__(self, folder, original_folder):
        super().__init__(folder,original_folder)
        self.restrictions={}
        self.lengths={road['id']:road['length_m'] for road in self.mine['roads']}

    def route(self,a,b,q=0):
        if not self.restrictions:
            return super().route(a,b,q)
        key=(a,b,round(q,4))
        if key in self.path_cache:
            return self.path_cache[key]
        costs={a:0.}
        previous={}
        remaining=[(0.,a)]
        while remaining:
            cost,node=heapq.heappop(remaining)
            if cost!=costs[node]:
                continue
            if node==b:
                break
            for edge in self.adj[node]:
                travel,_,_=self.motion(edge,q)
                # Including an estimated repair cost leaves a delayed exit option
                # when no alternate path exists. Admission still enforces closure.
                penalty=sum(z['repair_min']*60 for z in self.restrictions.get(edge['parent'],())
                            if restricts(z,edge['direction']))
                candidate=cost+travel+penalty*edge['length_m']/self.lengths[edge['parent']]
                destination=edge['to']
                if candidate<costs.get(destination,math.inf):
                    costs[destination]=candidate
                    previous[destination]=(node,edge)
                    heapq.heappush(remaining,(candidate,destination))
        if b not in costs:
            raise ValueError(f'道路不可达：{a} → {b}')
        edges=[]
        node=b
        while node!=a:
            node,edge=previous[node]
            edges.append(edge)
        edges.reverse()
        times=[self.motion(edge,q) for edge in edges]
        route=dict(edges=edges,time_s=sum(dt for dt,_,_ in times),
                   energy_kwh_conservative=sum(max(0,e) for _,e,_ in times),
                   distance_m=sum(edge['length_m'] for edge in edges))
        self.path_cache[key]=route
        return route

    def repair_wait(self,route,t):
        now=t
        for edge in route['edges']:
            for z in self.restrictions.get(edge['parent'],()):
                if restricts(z,edge['direction']):
                    t=max(t,z['end_s'])
        return t-now


class IncidentTraffic(TrafficZones):
    def __init__(self, *args, net, **kwargs):
        super().__init__(*args,**kwargs)
        self.net=net
        self.disabled={}

    def front_and_time(self,vid):
        front,earliest=super().front_and_time(vid)
        return front,max(earliest,self.disabled.get(vid,0.))

    def admit_extra(self, pending, vehicle, step):
        events=self.net.restrictions.get(step['parent'],())
        if any(restricts(z,step['direction']) for z in events):
            return False
        return super().admit_extra(pending,vehicle,step)


class IncidentRun(ConfiguredRun):
    def __init__(self, network, plan, *, seed, trucks, shift_min):
        super().__init__(network,network.blocks,{},'platoon',seed=seed,trucks=trucks,shift_min=shift_min)
        old=self.engine
        self.engine=IncidentTraffic(network.roads,old.crossing_s,network.blocks,{},True,
                                   net=network,noise=0,seed=self.seed,on_finish=self.arrive,
                                   on_road_exit=self.road_exit,on_external=self.external,
                                   execution_model=self.execution)
        self.engine.events,self.engine.seq=old.events,old.seq
        self.engine.admission_callback=self.traffic_admitted
        self.incident_log=[]
        self.pending_road={}
        self.active_services={}
        for row in realize_incidents(plan,seed):
            if row['kind'] in ROAD_KINDS:
                self.pending_road[row['kind']]=row
            else:
                self.schedule(row['eligible_s'],('incident_start',row))

    def invalidate_plans(self):
        self.net.path_cache.clear()
        self.plan_cache.clear()
        self.calendar_cache=None
        GuardedRun.road_envelope.cache_clear()

    def traffic_admitted(self, trip, edge, record):
        super().traffic_admitted(trip,edge,record)
        if not self.pending_road:
            return
        when=record['free_exit_s']
        for kind,event in tuple(self.pending_road.items()):
            # An eligible truck fails near the end of its current section,
            # after moving there and before releasing its road slot.
            if event['target']==edge['parent'] and event['eligible_s']<=when<self.T:
                self.pending_road.pop(kind)
                payload=dict(event,trip=trip,vehicle=self.trips[trip]['vehicle'],
                             edge=edge['road'],direction=edge['direction'])
                self.schedule(when,('incident_start',payload))
                break

    def external(self,t,kind,key):
        action=self.callbacks[key]
        if action[0] not in {'incident_start','incident_end'}:
            return super().external(t,kind,key)
        self.callbacks.pop(key)
        event=action[1]
        road=event['kind'] in ROAD_KINDS
        if action[0]=='incident_start':
            event=dict(event,start_s=t,end_s=t+event['repair_min']*60)
            self.incident_log.append(event)
            if road:
                self.net.restrictions.setdefault(event['target'],[]).append(event)
                self.engine.disabled[event['trip']]=event['end_s']
            else:
                self.active_services[event['target']]=event
            self.invalidate_plans()
            self.schedule(event['end_s'],('incident_end',event))
        else:
            if road:
                active=self.net.restrictions[event['target']]
                active.remove(event)
                if not active:
                    del self.net.restrictions[event['target']]
                self.engine.disabled.pop(event['trip'],None)
            else:
                self.active_services.pop(event['target'],None)
            self.invalidate_plans()
            if not road:
                self.start_service(self.services[event['target']],t)

    def preview(self,route,t,q):
        wait=self.net.repair_wait(route,t)
        duration,energy,first_gap,slots=super().preview(route,t+wait,q)
        return duration+wait,energy+PARAM['aux_kw']*wait/3600,first_gap,slots

    def road_envelope(self,a,b,payload):
        energy,seconds,delay=super().road_envelope(a,b,payload)
        if self.net.restrictions:
            wait=self.net.repair_wait(self.net.route(a,b,payload),self.engine.now)
            return energy+PARAM['aux_kw']*wait/3600,seconds+wait,delay+wait
        return energy,seconds,delay

    def service_wait(self,s,t):
        wait=super().service_wait(s,t)
        event=self.active_services.get(s['fid'])
        return wait+(max(0.,event['end_s']-t) if event else 0.)

    def start_service(self,service,t):
        if service['fid'] in self.active_services:
            return
        super().start_service(service,t)


def verify_incident_replay(data,mine,selected):
    checks=Counter()
    seed=data['seed']
    from incident_plan import validate_incidents
    config=validate_incidents(selected,mine,int(data['shift_min']))
    expected={z['kind']:z for z in realize_incidents(config,seed)}
    seen=set()
    edges={(e['road'],e['direction']):e for e in data['manifest']['edges']}
    for incident in data.get('incident_events',[]):
        kind=incident['kind']
        start,end=incident['start_s'],incident['end_s']
        plan=expected.get(kind)
        if kind in seen or not plan or any(incident[k]!=v for k,v in plan.items()):
            checks['incident_unexpected']+=1
            continue
        seen.add(kind)
        if abs(end-start-plan['repair_min']*60)>1e-6 or start<plan['eligible_s']-1e-6:
            checks['incident_timing']+=1
        if kind in ROAD_KINDS:
            affected=[row for row in data['road_events']
                      if edges[row['road'],row['direction']]['parent']==plan['target']]
            if not any(z['physical_vehicle']==incident['vehicle'] and z['direction']==incident['direction']
                       and z['road']==incident['edge'] and abs(z['free_exit_s']-start)<1e-6
                       and (z['exit_s'] is None or z['exit_s']>=end-1e-6) for z in affected):
                checks['disabled_truck_position']+=1
            checks['road_admission_during_repair']+=sum(start<=z['reserved_s']<end and restricts(incident,z['direction']) for z in affected)
        elif kind in FACILITY_KINDS:
            if abs(start-plan['eligible_s'])>1e-6:
                checks['incident_timing']+=1
            checks['service_started_during_repair']+=sum(z['resource']==incident['target'] and start<=z['start_s']<end for z in data['services'])
    checks['missing_facility_incident']+=sum(k not in seen for k in expected if k in FACILITY_KINDS)
    return {key:num for key,num in checks.items() if num}

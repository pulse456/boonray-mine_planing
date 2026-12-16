"""Render the serialized research event clock without replaying the dispatcher."""
import math
from bisect import bisect_right
from collections import defaultdict
from replay_events import WaitEvent
from incident_plan import LABELS as INCIDENT_LABELS, ROAD_KINDS


class Timeline:
    def __init__(self, rows, clock):
        self.rows = sorted(rows, key=clock)
        self.times = [clock(row) for row in self.rows]

    def at(self, time):
        index = bisect_right(self.times, time) - 1
        return self.rows[index] if index >= 0 else None


class IntervalCount:
    def __init__(self, intervals):
        self.starts = sorted(a for a, _ in intervals)
        self.ends = sorted(b for _, b in intervals)

    def at(self, time):
        return bisect_right(self.starts, time) - bisect_right(self.ends, time)


class TrafficReplay:
    def __init__(self, data, mine):
        self.shift = data['shift_min']
        self.vehicles = data['vehicles']
        self.launches = data.get('launch_schedule_s', {})
        holds=defaultdict(list)
        for event in data.get('microbatch_hold',[]):
            holds[event['vehicle']].append(event)
        self.holds={vid:Timeline(rows,lambda row:row['ready_s']) for vid,rows in holds.items()}
        self.facilities = {f['id']: f for f in data['manifest']['facilities']}
        self.homes = {f['node_id']: f for f in self.facilities.values() if f['type']=='parking'}
        self.blocks = data['manifest']['blocks']
        self.edges = {(edge['road'], edge['direction']): edge for edge in data['manifest']['edges']}
        self.incidents=data.get('incident_events',[])
        self.road_specs = {road['id']:road for road in data['manifest']['traffic_roads']}
        self.paths = {}
        self.block_markers = {}
        self.passing_markers={}
        parent_edges = defaultdict(list)
        unique_edges = {edge['road']:edge for edge in self.edges.values()}
        for edge in unique_edges.values():
            parent_edges[edge['parent']].append(edge)
        roads = {road['id']: road for road in mine['roads']}
        origin = mine['metadata']['origin_lonlat']
        xscale = math.cos(math.radians(origin[1]))
        for rid, edges in parent_edges.items():
            road = roads[rid]
            points = road['geometry_lonlat']
            lengths = [0.]
            for a, b in zip(points, points[1:]):
                lengths.append(lengths[-1]+math.hypot((b[0]-a[0])*xscale, b[1]-a[1]))
            offset = 0.
            for edge in sorted(edges, key=lambda e: int(e['road'].rsplit(':T', 1)[-1])):
                lo = edge.get('start_fraction',offset/road['length_m'])*road['length_m']
                hi = edge.get('end_fraction',(lo+edge['length_m'])/road['length_m'])*road['length_m']
                offset = hi
                self.paths[edge['road']] = (road, lo, hi, points, lengths)
                block = self.blocks.get(edge['road'])
                if block and block not in self.block_markers:
                    self.block_markers[block] = self.position(edge['road'], 'ab', 0)[0]
                limit=edge.get('passing_speed_kmh')
                if limit is not None and rid not in self.passing_markers:
                    point,_,_=self.position(edge['road'],'ab',.5)
                    self.passing_markers[rid]=dict(point=point,label=f'会车区 · {limit:g} km/h')

        by_vehicle = defaultdict(list)
        soc = defaultdict(list)
        service = defaultdict(list)
        station = defaultdict(list)
        packs = defaultdict(list)
        forecasts = defaultdict(list)
        for event in data['road_events']:
            by_vehicle[event['physical_vehicle']].append(event)
        for event in data['soc_events']:
            soc[event['vehicle']].append(event)
        for event in data['services']:
            service[event['vehicle']].append(event)
            if event['kind']=='swapping':
                station[event['resource']].append(event)
        for event in data.get('canceled_loading', []):
            service[event['vehicle']].append(dict(event, kind='canceled_loading', queue_enter_s=event['enter_s'],
                                                   start_s=event['end_s']))
        for event in data['pack_events']:
            packs[event['station']].append(event)
        for event in [*data.get('decisions', []), *data.get('guard_log', [])]:
            if event.get('exit') and 'soc_margin' in event['exit']:
                forecasts[event['vehicle']].append(event)
        self.home_trips = {row['vehicle'] for vid, rows in by_vehicle.items()
                           for row in rows if self.vehicles[vid]['returned']
                           and row['exit_s'] == self.vehicles[vid]['return_time']}
        self.soc = {vid: Timeline(rows, lambda z: z['time_s']) for vid, rows in soc.items()}
        self.service = {vid: Timeline(rows, lambda z: z['queue_enter_s']) for vid, rows in service.items()}
        self.forecasts = {vid: Timeline(rows, lambda z: z['time_s']) for vid, rows in forecasts.items()}
        self.roads = {vid: Timeline(rows, lambda z: z['request_s']) for vid, rows in by_vehicle.items()}
        self.next_road = {vid: Timeline(rows, lambda z: z['node_ready_s']) for vid, rows in by_vehicle.items()}
        storages, crossings = defaultdict(list), defaultdict(list)
        for row in data['road_events']:
            spec=self.road_specs[row['road']]
            direction='shared' if spec['narrow'] else row['direction']
            storages[row['road'],direction].append((row['reserved_s'],self.end(row['exit_s'])))
            if row['conflict_group'] and row['entry_s']>row['reserved_s']:
                crossings[row['conflict_group']].append((row['reserved_s'],row['entry_s']))
        self.storage={key:IntervalCount(rows) for key,rows in storages.items()}
        self.crossings={key:IntervalCount(rows) for key,rows in crossings.items()}
        waiting = defaultdict(list)
        for timeline in self.roads.values():
            previous = None
            for row in timeline.rows:
                block = self.blocks.get(row['road'])
                if block and previous != (row['vehicle'], block) and row['reserved_s'] > row['node_ready_s']:
                    waiting[block, row['direction']].append((row['node_ready_s'], row['reserved_s']))
                previous = (row['vehicle'], block)
        # Count whole narrow-block occupancy by physical entry and last sub-segment exit.
        occupied = defaultdict(list)
        block_spans = {}
        for timeline in self.roads.values():
            for row in timeline.rows:
                block = self.blocks.get(row['road'])
                if block:
                    key = (row['vehicle'], block, row['direction'])
                    start, end = block_spans.get(key, (row['reserved_s'], self.end(row['exit_s'])))
                    block_spans[key] = min(start, row['reserved_s']), max(end, self.end(row['exit_s']))
        for (_, block, direction), span in block_spans.items():
            occupied[block, direction].append(span)
        self.waiting = {key: IntervalCount(rows) for key, rows in waiting.items()}
        self.occupied = {key: IntervalCount(rows) for key, rows in occupied.items()}
        self.stations = {}
        for fid, f in self.facilities.items():
            if f['type'] != 'swap_station':
                continue
            rows = station[fid]
            inventory = data['parameters']['packs_per_station']
            records = []
            for event in sorted(packs[fid], key=lambda z: z['time_s']):
                inventory += event['delta']
                records.append((event['time_s'], inventory))
            full_charge_s = 60 * data['parameters']['charge_empty_to_full_min']
            charging = [(row['end_s'], row['end_s']+full_charge_s*(1-row['returned_soc']/100))
                        for row in rows if row['end_s'] is not None and row['returned_soc'] is not None]
            charging.sort()
            self.stations[fid] = (
                Timeline(records, lambda z: z[0]),
                IntervalCount([(z['queue_enter_s'], z['start_s']) for z in rows]),
                IntervalCount([(z['start_s'], self.end(z['end_s'])) for z in rows]),
                charging, data['parameters']['packs_per_station'],
            )

    @staticmethod
    def end(value):
        return float('inf') if value is None else value

    def position(self, road_id, direction, fraction):
        road, lo, hi, points, lengths = self.paths[road_id]
        distance = lo + (hi-lo)*(fraction if direction=='ab' else 1-fraction)
        target = max(0., min(lengths[-1], distance/road['length_m']*lengths[-1]))
        index = max(0, min(bisect_right(lengths, target)-1, len(points)-2))
        a, b = points[index:index+2]
        f = (target-lengths[index])/max(1e-12, lengths[index+1]-lengths[index])
        point = [a[i]+(b[i]-a[i])*f for i in range(2)]
        heading = math.degrees(math.atan2((b[0]-a[0])*math.cos(math.radians(a[1])), -(b[1]-a[1])))
        height = road['z_start_m'] + (road['z_end_m']-road['z_start_m'])*distance/road['length_m']
        return point, heading+(180 if direction=='ba' else 0), height

    def waiting_state(self, target, current, time):
        parent=self.edges[target['road'],target['direction']]['parent']
        if any(event['target']==parent and event['start_s']<=time<event['end_s']
               and (event['kind']=='road_full' or (event['kind']=='road_partial' and event['direction']==target['direction']))
               for event in self.incidents):
            return 'incident_wait','道路故障等待'
        block=self.blocks.get(target['road'])
        outside=not current or self.blocks.get(current['road'])!=block
        if block and outside:
            opposite='ba' if target['direction']=='ab' else 'ab'
            conflict=self.occupied.get((block,opposite))
            if conflict and conflict.at(time):
                return 'single_wait','单车道放行等待'
        spec=self.road_specs[target['road']]
        direction='shared' if spec['narrow'] else target['direction']
        storage=self.storage.get((target['road'],direction))
        if storage and storage.at(time)>=spec['capacity_per_direction']:
            return 'downstream_wait','下游路段已满'
        crossing=self.crossings.get(target['conflict_group'])
        if crossing and crossing.at(time):
            return 'junction_wait','路口等待'
        if block and outside:
            return 'single_wait','单车道入口排队'
        return 'headway_wait','跟车／放行间隔等待'

    def wait_events(self):
        events=[]
        shift_end=self.shift*60

        def add(start,end,vehicle,kind,location):
            end=min(end,shift_end)
            if end>start:
                events.append(WaitEvent(start,end,vehicle,kind,location))

        for vid,start in self.launches.items():
            add(0,start,vid,'停车点等待发车',self.homes[self.vehicles[vid]['home']]['id'])
        for vid,timeline in self.holds.items():
            for hold in timeline.rows:
                add(hold['ready_s'],hold['release_s'],vid,'微批等待',hold['node'])
        for event in self.incidents:
            if event['kind'] in ROAD_KINDS:
                add(event['start_s'],event['end_s'],event['vehicle'],'故障车停驶维修',event['target'])
        for vid,timeline in self.service.items():
            for service in timeline.rows:
                kind={'loading':'装载排队','unloading':'卸载排队','swapping':'换电排队',
                      'canceled_loading':'装载前复核等待'}[service['kind']]
                add(service['queue_enter_s'],service['start_s'],vid,kind,service['resource'])
        for vid,timeline in self.roads.items():
            rows=timeline.rows
            for i,row in enumerate(rows):
                ready,reserved=row['node_ready_s'],row['reserved_s']
                location=self.edges[row['road'],row['direction']]['parent']
                if reserved>ready and ready<shift_end:
                    current=timeline.at(ready)
                    _,label=self.waiting_state(row,current if current is not row else None,ready)
                    add(ready,reserved,vid,label,location)
                end=self.end(row['exit_s'])
                if i+1<len(rows) and rows[i+1]['vehicle']==row['vehicle']:
                    end=min(end,rows[i+1]['node_ready_s'])
                add(row['free_exit_s'],end,vid,'跟车／放行间隔等待',location)
        return events

    def snapshot(self, time):
        active=[z for z in self.incidents if z['start_s']<=time<z['end_s']]
        disabled={z['vehicle']:z for z in active if z['kind'] in ROAD_KINDS}
        outages={z['target']:z for z in active if z['kind'] not in ROAD_KINDS}
        vehicles = []
        for vid, vehicle in self.vehicles.items():
            home = self.homes[vehicle['home']]
            route = self.roads[vid] if vid in self.roads else None
            road = route.at(time) if route else None
            next_road = self.next_road[vid].at(time) if route else None
            service = self.service[vid].at(time) if vid in self.service else None
            soc = self.soc[vid].at(time) if vid in self.soc else None
            certificate = self.forecasts[vid].at(time) if vid in self.forecasts else None
            point, height, heading = home['lonlat'], home['z_m'], 0.
            location, state, label = home['id'], 'idle', '待派'
            loaded = False
            traffic_kind = ''
            lane = None
            speed_kmh = None
            if time < self.launches.get(vid, 0):
                label = '停车点等待发车'
            if road:
                loaded = road['payload_t'] > 0
                fraction = min(1., max(0., (time-road['entry_s']) / max(.001, road['free_exit_s']-road['entry_s'])))
                point, heading, height = self.position(road['road'], road['direction'], fraction)
                location = self.edges[(road['road'],road['direction'])]['parent']
                lane = self.blocks.get(road['road'])
                if next_road and next_road['node_ready_s']<=time<next_road['reserved_s']:
                    state='traffic_wait'
                    traffic_kind,label=self.waiting_state(next_road,road if road is not next_road else None,time)
                elif time < road['reserved_s']:
                    state, label = 'idle', '待发车'
                elif time < road['entry_s']:
                    state, label = 'to_loader', '通过路口'
                    traffic_kind = 'junction_moving'
                elif time < road['free_exit_s']:
                    if road['vehicle'] in self.home_trips:state, label = 'returning', '返场途中'
                    else:state, label = ('loaded_haul', '重载运输') if loaded else ('to_loader', '空驶')
                    limit=self.edges[road['road'],road['direction']].get('passing_speed_kmh')
                    if limit is not None:
                        traffic_kind='passing'
                        speed_kmh=road['realized_speed_mps']*3.6
                        label+=(' · 会车限速减速' if road.get('passing_slowdown_s',0)>1e-6 else ' · 会车区通行')
                elif time < self.end(road['exit_s']):
                    state, label = 'traffic_wait', '跟车／放行间隔等待'
                    traffic_kind = 'headway_wait'
                else:
                    state, label = 'idle', '等待下一事件'
            if service and time < self.end(service['end_s']) and (
                    not road or service['queue_enter_s'] >= self.end(road['exit_s']) - 1e-6):
                facility = self.facilities[service['resource']]
                point, height, location = facility['lonlat'], facility['z_m'], facility['id']
                kind = service['kind']
                queued = time < service['start_s']
                loaded = kind == 'unloading'
                traffic_kind, lane, speed_kmh = '', None, None
                state, label = {
                    'loading': ('queue_load','等待装载') if queued else ('loading','装载'),
                    'unloading': ('queue_dump','等待卸载') if queued else ('unloading','卸载'),
                    'swapping': ('queue_swap','等待换电') if queued else ('swapping','换电'),
                    'canceled_loading': ('queue_load','装载前复核等待'),
                }[kind]
                if queued and facility['id'] in outages:
                    traffic_kind,label='incident_wait','设施停运等待'
            if vid in disabled:
                event=disabled[vid]
                point,heading,height=self.position(event['edge'],event['direction'],1)
                state,label,traffic_kind,location,speed_kmh='traffic_wait','故障车停驶维修','breakdown',event['target'],0.
            hold=self.holds[vid].at(time) if vid in self.holds else None
            if hold and time<hold['release_s']:
                state,label,traffic_kind,speed_kmh='dispatch_hold','微批等待','',0.
            returned = vehicle['returned'] and time >= vehicle['return_time']
            if returned:
                point, height, location = home['lonlat'], home['z_m'], home['id']
                state, label, loaded = 'idle', '已返场' if vehicle['return_time'] <= self.shift*60 else '超时返场', False
                traffic_kind, lane, speed_kmh = '', None, None
            elif time >= self.shift*60:
                label = '班末未返场 · ' + label
            margin = f"最近一次退出 SOC 裕度 {certificate['exit']['soc_margin']:.2f} 个百分点" if certificate else '暂无退出证书'
            vehicles.append(dict(id=vid, point=point, height_m=height, heading=heading,
                phase=(time-service['start_s'])/max(.001,service['end_s']-service['start_s']) if service and state in ('loading','unloading') else 0.,
                clockSec=time,
                soc=soc['after_soc'] if soc else 100., state=state, stateLabel=label, location=location,
                task=f"固定返场点 {home['id']} · {margin}", loaded=loaded, material=vehicle['material'],
                trafficKind=traffic_kind, single_lane=bool(lane), speed_kmh=speed_kmh,
                returned=bool(returned and vehicle['return_time']<=self.shift*60)))
        blocks = {}
        for block, point in self.block_markers.items():
            q = [self.waiting[key].at(time) if key in self.waiting else 0 for key in [(block,'ab'), (block,'ba')]]
            n = [self.occupied[key].at(time) if key in self.occupied else 0 for key in [(block,'ab'), (block,'ba')]]
            direction = '双向' if all(n) else 'AB' if n[0] else 'BA' if n[1] else '空闲'
            blocks[block] = dict(point=point, queue_ab=q[0], queue_ba=q[1], inside=sum(n), direction=direction)
        stations = {}
        for fid, (inventory, queue, busy, charging, nominal) in self.stations.items():
            reading = inventory.at(time)
            next_ready = min((ready for start, ready in charging if start <= time < ready), default=None)
            stations[fid] = dict(full=reading[1] if reading else nominal, queue=queue.at(time),
                                 service=busy.at(time), next_ready_s=next_ready)
        return vehicles, blocks, stations

    def incident_markers(self,time):
        markers=[]
        for z in self.incidents:
            if not z['start_s']<=time<z['end_s']:
                continue
            if z['kind'] in ROAD_KINDS:
                point,_,_=self.position(z['edge'],z['direction'],1)
                label=('全封闭' if z['kind']=='road_full' else '单向可通行')+' · '+z['vehicle']
            else:
                point=self.facilities[z['target']]['lonlat']
                label=INCIDENT_LABELS[z['kind']]+' · '+z['target']
            markers.append(dict(target=z['target'],point=point,kind=z['kind'],label=label,
                                remaining_min=(z['end_s']-time)/60))
        return markers

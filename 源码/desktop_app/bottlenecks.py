"""Reconstruct non-overlapping truck time from archived execution intervals."""
from collections import defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush


CATEGORIES=('行驶','装载','卸载','排队','换电','等待发车','返场后停放')
PRIORITY={'装载':0,'卸载':0,'换电':0,'行驶':1,'排队':2,'等待发车':3,'返场后停放':4}
SERVICE={'loading':'装载','unloading':'卸载','swapping':'换电'}
LEGACY_SERVICE={**SERVICE,'dumping':'卸载'}
LEGACY_DRIVE={'to_loader','loaded_haul','to_swap','returning','empty_return','empty_to_loader'}


@dataclass(frozen=True,slots=True)
class Interval:
    category: str
    activity: str
    vehicle: str
    place: str
    start: float
    end: float

    @property
    def seconds(self):return self.end-self.start

    @property
    def seek_time(self):return self.start+min(.01,self.seconds/2)


def _disjoint(rows):
    """Resolve coincident archive records once per truck using explicit priorities."""
    boundaries=sorted([(e.start,1,i) for i,e in enumerate(rows)]+[(e.end,0,i) for i,e in enumerate(rows)])
    active=set();priority=[];previous=None;last_index=None;result=[]
    for when,is_start,index in boundaries:
        if previous is not None and when>previous and priority:
            chosen=priority[0][1];row=rows[chosen]
            if chosen==last_index and result[-1].end==previous:
                segment=result[-1]
                result[-1]=Interval(segment.category,segment.activity,segment.vehicle,segment.place,segment.start,when)
            else:
                result.append(Interval(row.category,row.activity,row.vehicle,row.place,previous,when))
            last_index=chosen
        if is_start:
            active.add(index)
            heappush(priority,(PRIORITY[rows[index].category],index))
        else:active.remove(index)
        while priority and priority[0][1] not in active:heappop(priority)
        previous=when
    return result


def build_intervals(replay,legacy,waits,return_times,shift_s):
    by_vehicle=defaultdict(list)

    def add(kind,activity,truck,place,start,end):
        start=max(0.,start);end=min(shift_s,end)
        if end>start:by_vehicle[str(truck)].append(Interval(kind,activity,str(truck),place or '—',start,end))

    for wait in waits:
        kind='等待发车' if wait.kind=='停车点等待发车' else '排队'
        add(kind,wait.kind,wait.vehicle,wait.location,wait.start,wait.end)
    if replay:
        for truck,timeline in replay.roads.items():
            for row in timeline.rows:
                place=replay.edges[row['road'],row['direction']]['parent']
                kind='返场行驶' if row['vehicle'] in replay.home_trips else '重载行驶' if row['payload_t']>0 else '空载行驶'
                add('行驶',kind,truck,place,row['reserved_s'],row['free_exit_s'])
        for truck,timeline in replay.service.items():
            for row in timeline.rows:
                kind=SERVICE.get(row['kind'])
                if kind:add(kind,kind+'作业',truck,row['resource'],row['start_s'],replay.end(row['end_s']))
        for truck,row in replay.vehicles.items():
            if row['returned']:
                add('返场后停放','已返场',truck,replay.homes[row['home']]['id'],row['return_time'],shift_s)
        fleet=len(replay.vehicles)
    else:
        for row in legacy['trace_segments']:
            state=row['state']
            kind=LEGACY_SERVICE.get(state)
            if kind is None and state in LEGACY_DRIVE:kind='行驶'
            if kind:
                place=str(row.get('target_id') or row.get('to') or row.get('from') or '')
                add(kind,kind+'作业' if kind!='行驶' else '行驶段',row['truck_id'],place,row['start']*60,row['end']*60)
        for truck,row in legacy['initial_trucks'].items():
            if str(truck) in return_times:
                add('返场后停放','已返场',truck,row.get('home_parking_id',row['location_id']),return_times[str(truck)]*60,shift_s)
        fleet=len(legacy['initial_trucks'])

    totals={kind:0. for kind in CATEGORIES}
    results={kind:[] for kind in CATEGORIES}
    for raw in by_vehicle.values():
        for event in _disjoint(raw):
            results[event.category].append(event)
            totals[event.category]+=event.seconds
    for records in results.values():
        records.sort(key=lambda r:(-r.seconds,r.start,r.vehicle,r.place))
    return results,totals,fleet*shift_s


def rank_waits(events, by_hour=False, bucket_seconds=3600):
    """Aggregate queue time by location or clip it to the hours it overlaps."""
    totals = defaultdict(float)
    trucks = defaultdict(set)
    for event in events:
        if by_hour:
            first = int(event.start//bucket_seconds)
            last = int(event.end//bucket_seconds)
            slices = ((hour, max(0.,min(event.end,(hour+1)*bucket_seconds)-max(event.start,hour*bucket_seconds)))
                      for hour in range(first,last+1))
        else:
            slices = [(event.place,event.seconds)]
        for group, seconds in slices:
            if seconds>0:
                totals[group]+=seconds
                trucks[group].add(event.vehicle)
    return sorted(((group,total,len(trucks[group])) for group,total in totals.items()),
                  key=lambda row:(-row[1],row[0]))

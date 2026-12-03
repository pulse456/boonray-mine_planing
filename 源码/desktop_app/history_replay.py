"""Recorded GPS/SOC, derived stop and swap evidence, and replay comparisons."""
from bisect import bisect_right
from collections import defaultdict
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta
import math
from statistics import median

from history_match import MAX_GAP, RoadMatcher


@dataclass(frozen=True, slots=True)
class Sample:
    t: float
    point: tuple
    soc: float | None
    speed: float | None


@dataclass(frozen=True, slots=True)
class Stop:
    start: float
    end: float
    point: tuple
    place: str


@dataclass(frozen=True, slots=True)
class Swap:
    before_at: float
    after_at: float
    before: float
    after: float
    station: str
    point: tuple


@dataclass(frozen=True, slots=True)
class Readings:
    start: datetime
    samples: tuple


FIELDS=('vehicle_id','timestamp','longitude','latitude','soc_pct','speed_mps')


def read_tracks(path):
    if path.stat().st_size>25*1024*1024:raise ValueError('请按车辆和班次导出 25 MB 以内的 GPS/SOC CSV。')
    rows=defaultdict(dict)
    with path.open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream)
        if not set(FIELDS).issubset(reader.fieldnames or []):
            raise ValueError('CSV 缺少字段：'+', '.join(k for k in FIELDS if k not in (reader.fieldnames or [])))
        for i,row in enumerate(reader,2):
            try:
                if i>50001:raise ValueError('最多导入 50,000 个 GPS 采样点')
                truck=row['vehicle_id'].strip()
                when=datetime.fromisoformat(row['timestamp'].strip())
                point=(float(row['longitude']),float(row['latitude']))
                soc=float(row['soc_pct']) if row['soc_pct'].strip() else None
                speed=float(row['speed_mps']) if row['speed_mps'].strip() else None
                if not truck or not (-180<=point[0]<=180 and -90<=point[1]<=90):
                    raise ValueError('车辆编号或经纬度无效')
                if soc is not None and not 0<=soc<=100:raise ValueError('SOC 应为 0–100')
                if speed is not None and not 0<=speed<=60:raise ValueError('速度应为 0–60 m/s')
                value=point,soc,speed
                if when in rows[truck] and rows[truck][when]!=value:raise ValueError('同车同一时刻存在冲突观测')
                rows[truck][when]=value
            except (AttributeError,TypeError,ValueError) as exc:
                raise ValueError(f'GPS/SOC CSV 第 {i} 行：{exc}') from exc
    output={}
    for vehicle,values in rows.items():
        try:times=sorted(values)
        except TypeError as exc:raise ValueError(f'{vehicle} 的时间戳混用了有时区和无时区格式') from exc
        if len(times)>1:
            start=times[0]
            output[vehicle]=Readings(start,tuple(Sample((t-start).total_seconds(),*values[t]) for t in times))
    if not output:raise ValueError('至少需要一辆车的两个不同时刻 GPS 观测。')
    return output


class TrackReplay:
    def __init__(self,readings,matcher,mine):
        self.start=readings.start;self.samples=readings.samples;self.matcher=matcher
        self.times=tuple(s.t for s in self.samples)
        self.matches,self.links=matcher.trace(self.samples)
        self.roads=defaultdict(list)
        for i,path in enumerate(self.links):
            if path is None or path[1]<=.25:continue
            parts,distance=path
            duration=self.times[i]-self.times[i-1]
            elapsed=self.times[i-1]
            for idx,a,b in parts:
                if b<=a:continue
                edge=matcher.edges[idx]
                seconds=duration*(b-a)/distance
                self.roads[edge.road,edge.direction].append((elapsed,elapsed+seconds,b-a))
                elapsed+=seconds
        self.stops=[];self.swaps=[]
        facilities=mine['facilities']
        stations=[f for f in facilities if f['type']=='swap_station']
        start=None
        for i in range(len(self.samples)+1):
            sample=self.samples[i] if i<len(self.samples) else None
            stopped=sample and sample.speed is not None and sample.speed<=.3
            if start is not None:
                previous=self.samples[i-1]
                if (not stopped or sample.t-previous.t>MAX_GAP or
                        math.dist(matcher.xy(self.samples[start].point),matcher.xy(sample.point))>15):
                    if previous.t-self.samples[start].t>=30:
                        chunk=self.samples[start:i]
                        point=tuple(median(s.point[dim] for s in chunk) for dim in (0,1))
                        near,dist=self.nearest(point,facilities)
                        place=f'{near["id"]} 附近 · {dist:.0f} m' if near and dist<=65 else '未关联设施'
                        self.stops.append(Stop(chunk[0].t,previous.t,point,place))
                    start=None
            if stopped and start is None:start=i
        for a,b in zip(self.samples,self.samples[1:]):
            if (b.t-a.t<=MAX_GAP and a.soc is not None and b.soc is not None and b.soc-a.soc>=20
                    and a.speed is not None and b.speed is not None and max(a.speed,b.speed)<=.3
                    and math.dist(matcher.xy(a.point),matcher.xy(b.point))<=15):
                station,dist=self.nearest(b.point,stations)
                if station and dist<=65:
                    self.swaps.append(Swap(a.t,b.t,a.soc,b.soc,station['id'],b.point))

    def nearest(self,point,facilities):
        xy=self.matcher.xy(point)
        distance=lambda f:math.dist(xy,self.matcher.xy(f['lonlat']))
        nearest=min(facilities,key=distance,default=None)
        return nearest,(distance(nearest) if nearest else math.inf)

    def label(self,t):
        return (self.start+timedelta(seconds=t)).isoformat(sep=' ',timespec='seconds')

    def at(self,t):
        if not self.times[0]<=t<=self.times[-1]:return None
        i=bisect_right(self.times,t)-1
        a=self.samples[i];match=self.matches[i]
        point=a.point;road=None;raw=a.point
        if match:
            edge=self.matcher.edges[match.edge];point=self.matcher.ll(edge.xy(match.station));road=edge.road
        if t>a.t+1e-6 and i+1<len(self.samples):
            b=self.samples[i+1]
            if b.t-a.t>MAX_GAP:return None
            f=(t-a.t)/(b.t-a.t)
            raw=tuple(x+(y-x)*f for x,y in zip(a.point,b.point))
            path=self.links[i+1]
            if path and path[1]>0:
                remaining=f*path[1]
                for index,start,end in path[0]:
                    if end<=start:continue
                    edge=self.matcher.edges[index]
                    if remaining<=end-start:
                        point=self.matcher.ll(edge.xy(start+remaining));road=edge.road;break
                    remaining-=end-start
            else:point=raw;road=None
        return point,raw,a.soc,road


def traffic_road_totals(replay,vehicle,lower,upper):
    totals=defaultdict(lambda: [0.,0.,None])
    timeline=replay.roads.get(vehicle)
    if timeline is None:return totals
    for row in timeline.rows:
        start,end=row['entry_s'],row['free_exit_s']
        begin,finish=max(start,lower),min(end,upper)
        if finish<=begin:continue
        edge=replay.edges[row['road'],row['direction']]
        store=totals[edge['parent'],edge['direction']]
        store[0]+=finish-begin;store[1]+=edge['length_m']*(finish-begin)/(end-start)
        if store[2] is None:store[2]=begin
    return totals


def observed_road_totals(track,lower,upper):
    totals={}
    for key,intervals in track.roads.items():
        seconds=distance=0.;first=None
        for start,end,meters in intervals:
            begin,finish=max(start,lower),min(end,upper)
            if finish<=begin:continue
            seconds+=finish-begin
            distance+=meters*(finish-begin)/(end-start)
            if first is None:first=begin
        if distance:totals[key]=[seconds,distance,first]
    return totals

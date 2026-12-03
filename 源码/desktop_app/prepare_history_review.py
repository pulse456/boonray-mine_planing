"""Derive multi-day evidence from raw GPS and a saved replay, without running the dispatcher."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import math
from pathlib import Path
from statistics import median
import sys

from core import ASSETS, Project, read, sha, write
from history_match import MAX_GAP, RoadMatcher
from history_replay import Readings, Sample, TrackReplay, observed_road_totals
from traffic_runtime import zip_read
from prepare_history_batch import FILES

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'real_mine_reconstruction/src'))
from stream_json import iter_json_array


RUN='archive_full_20883001'
FIRST=date(2026,6,8)
LAST=date(2026,6,14)
FOCUS={'S00227@249':-1,'S00204@246':-1,'S00193@142':-1,'S00183@141':1,'S00230@271':1}
LOAD={101:'empty',102:'loaded'}


def period(when):
    return when.hour//8


def records(raw):
    by_time={}
    for value in raw:
        lon,lat,soc,speed=(value.get(key) for key in ('longitude','latitude','soc','speed'))
        if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in (lon,lat,soc,speed)):
            continue
        if -180<=lon<=180 and -90<=lat<=90 and 0<=soc<=100 and 0<=speed<=60:
            by_time[datetime.fromisoformat(value['received_at'])]=((lon,lat),soc,speed)
    return sorted(by_time.items())


def track(rows,matcher,mine):
    start=rows[0][0]
    return TrackReplay(Readings(start,tuple(Sample((time-start).total_seconds(),*values)
                                            for time,values in rows)),matcher,mine)


def moving_fragments(raw,lower,upper):
    """Keep a three-second working trace within one declared task and time band."""
    origin=datetime.fromisoformat(raw[0]['received_at']) if raw else lower
    chosen=[];last=None
    for point in raw:
        if point.get('received_at') is None:continue
        t=datetime.fromisoformat(point['received_at'])
        if not lower<=t<=upper:continue
        # Downsample before map matching, leaving the original swap telemetry untouched.
        if last is None or (t-last).total_seconds()>=3:
            chosen.append(point);last=t
    bands=defaultdict(list)
    for t,values in records(chosen):
        if FIRST<=t.date()<=LAST and t>=origin:
            bands[t.date().isoformat(),period(t)].append((t,values))
    return {band:rows for band,rows in bands.items() if len(rows)>=10}


def inside(xy,polygon):
    x,y=xy
    return sum((a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]
               for a,b in zip(polygon,polygon[1:]+polygon[:1]))%2==1


def historical_area(xy,areas):
    covered=next((kind for kind in (155,105) if any(inside(xy,poly) for _,type_id,poly in areas if type_id==kind)),None)
    labels={label for label,kind,poly in areas if kind==covered and inside(xy,poly)}
    return next(iter(labels)) if len(labels)==1 else ''


def swap_events(rows,stations,areas,matcher):
    if len(rows)<2:return
    last_time=None
    lookahead=1
    for i,((ta,(a,ac)),(tb,(b,bc))) in enumerate(zip(rows,rows[1:])):
        if 104 not in (ac,bc):continue
        if not 0<(tb-ta).total_seconds()<=MAX_GAP or b[1]-a[1]<20 or max(a[2],b[2])>.3:continue
        if not FIRST<=tb.date()<=LAST or math.dist(matcher.xy(a[0]),matcher.xy(b[0]))>15:continue
        xy=matcher.xy(b[0])
        distances=sorted((math.dist(xy,location),name) for name,location in stations.items())
        distance,nearest=distances[0]
        gap=distances[1][0]-distance if len(distances)>1 else None
        station=nearest if distance<=65 and (gap is None or gap>=5) else ''
        area=historical_area(xy,areas)
        if area and (not station or distance>20):station=area
        if last_time is not None and (tb-last_time).total_seconds()<600:continue
        last_time=tb
        lower,upper=tb+timedelta(seconds=30),tb+timedelta(seconds=90)
        lookahead=max(i+2,lookahead)
        while lookahead<len(rows) and rows[lookahead][0]<lower:lookahead+=1
        nearby=[]
        for later,(values,_) in rows[lookahead:lookahead+95]:
            if later>upper:break
            if math.dist(matcher.xy(b[0]),matcher.xy(values[0]))<=65:nearby.append(values[1])
        stable=median(nearby) if len(nearby)>=5 else None
        yield [tb.isoformat(sep=' ',timespec='seconds'),period(tb),station,a[1],b[1],round(distance,1),stable,
               nearest,round(gap,1) if gap is not None else None,area]


def physical_station(name):
    return name.split('_P',1)[0]


def archive_values(data):
    edges={(z['road'],z['direction']):z for z in data['manifest']['edges']}
    pace=defaultdict(lambda:[0.,0.,0])
    end=data['shift_min']*60
    for row in data['road_events']:
        start,free=row['entry_s'],row['free_exit_s']
        seconds=min(end,free)-start
        if seconds<=0:continue
        edge=edges[row['road'],row['direction']]
        key=edge['parent'],edge['direction'],'loaded' if row['payload_t']>0 else 'empty'
        cell=pace[key];cell[0]+=seconds;cell[1]+=edge['length_m']*seconds/(free-start);cell[2]+=1
    swaps=defaultdict(list)
    states={(s['vehicle'],s['time_s']):s for s in data['soc_events'] if s['reason']=='new_full_pack'}
    for service in data['services']:
        if service['kind']!='swapping' or service['end_s'] is None or service['end_s']>end:continue
        state=states.get((service['vehicle'],service['end_s']))
        if state:swaps[physical_station(service['resource'])].append((state['before_soc'],state['after_soc']))
    return ([list(key)+values for key,values in sorted(pace.items()) if values[1]>=50],
            {station:[len(rows),median(s[0] for s in rows),median(s[1] for s in rows)]
             for station,rows in sorted(swaps.items())})


def prepare(project_file,raw,facilities_file):
    project=Project(project_file,recover=False)
    saved=next(r for r in project.results() if r['run_id']==RUN)
    mine_file=project.model_dir(saved.get('mine_revision',0))/'mine.json'
    mine=read(mine_file);replay_file=project.path(saved['replay_file'])
    if sha(replay_file)!=saved['replay_sha256']:raise ValueError('归档校验失败')
    data=zip_read(replay_file);sim_roads,sim_swaps=archive_values(data)
    matcher=RoadMatcher(mine)
    stations={f['id']:matcher.xy(f['lonlat']) for f in mine['facilities']
              if f['type']=='swap_station' and physical_station(f['id'])==f['id']}
    historical=read(facilities_file)['facilities']
    areas=[('历史换电点 '+('1' if '1' in f['name'] else '2'),f['resource_type_id'],
            [matcher.xy((p['x'],p['y'])) for p in f['polygon']])
           for f in historical if f['name'] in {'换电站点位1','换电站点位2','换电站1号','换电站2号'} and f['polygon']]
    boxes=[]
    for road in mine['roads']:
        if road['id'] not in FOCUS:continue
        xy=[matcher.xy(point) for point in road['geometry_lonlat']]
        boxes.append((min(p[0] for p in xy)-45,max(p[0] for p in xy)+45,
                      min(p[1] for p in xy)-45,max(p[1] for p in xy)+45))
    road_bins=defaultdict(lambda:[0.,0.]);swaps=[];support=[];counts=Counter()
    available={p.name.removesuffix('_data.json'):p for p in raw.glob('*_data.json')}
    names=[*FILES,*sorted(available.keys()-set(FILES))]
    for n,p in enumerate((available[name] for name in names if name in available),1):
        vehicle=f'实车-{n:02d}'
        regular={};focus={};swap_rows={}
        for task in iter_json_array(p):
            code=task.get('task_type_id')
            lower=datetime.fromisoformat(task['actual_start_time'])
            upper=datetime.fromisoformat(task['actual_end_time']) if task.get('actual_end_time') else lower
            if upper.date()<FIRST or lower.date()>LAST:continue
            counts[str(code)]+=1
            raw_points=task.get('rt_message',[])
            swap_points=raw_points if code==104 else [*raw_points[:100],*raw_points[-100:]]
            for t,v in records(swap_points):
                if t not in swap_rows or code==104:swap_rows[t]=(v,code)
            if code not in LOAD:continue
            for (day,band),rows in moving_fragments(raw_points,lower,upper).items():
                key=(day,band,LOAD[code])
                regular.setdefault(key,rows)
                if key in focus:continue
                for _,item in rows[::6]:
                    x,y=matcher.xy(item[0])
                    if any(x0<=x<=x1 and y0<=y<=y1 for x0,x1,y0,y1 in boxes):
                        focus[key]=rows;break
        swaps.extend([vehicle,*row] for row in swap_events(sorted(swap_rows.items()),stations,areas,matcher))
        for key,default in regular.items():
            candidate=focus.get(key)
            chosen=[(default,False)]
            if candidate is not None and candidate is not default:chosen.append((candidate,True))
            for rows,only_focus in chosen:
                matched=track(rows,matcher,mine)
                counts['matched_tasks']+=1
                for (road,direction),(seconds,distance,_) in observed_road_totals(matched,0,matched.times[-1]).items():
                    if only_focus and road not in FOCUS:continue
                    cell=road_bins[road,direction,*key,vehicle];cell[0]+=seconds;cell[1]+=distance
                support.append((key[0],key[1],vehicle))
        print(vehicle,'分层任务',len(regular),'检查点任务',len(focus),' 站点候选累计',len(swaps),flush=True)
    out=ASSETS/'history_replay/review.json'
    write(out,dict(schema='history-review.v1',run_id=RUN,mine_sha256=sha(mine_file),replay_sha256=sha(replay_file),
                   dates=[FIRST.isoformat(),LAST.isoformat()],focus=FOCUS,stations=sorted(stations),
                   historical_sites=sorted({row[3] for row in swaps if row[3] and row[3] not in stations}),
                   station_area_sha256=sha(facilities_file),
                   fine_roads=[list(k)+[round(v[0],4),round(v[1],4)] for k,v in sorted(road_bins.items()) if v[1]>=50],
                   sim_roads=sim_roads,swaps=swaps,sim_swaps=sim_swaps,task_counts=counts,
                   active_dates=sorted({s[0] for s in support}),vehicles=len({s[2] for s in support})))


if __name__=='__main__':
    prepare(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]))

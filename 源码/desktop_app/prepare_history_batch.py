"""Prepare anonymized historical clips against one existing simulation archive."""
from collections import defaultdict
import csv
from datetime import date, datetime, timedelta
import math
from pathlib import Path
import sys

from core import ASSETS, Project, read, write
from history_match import RoadMatcher
from history_replay import FIELDS, Readings, Sample, TrackReplay, observed_road_totals, traffic_road_totals
from traffic_replay import TrafficReplay
from traffic_runtime import zip_read

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'real_mine_reconstruction/src'))
from stream_json import iter_json_array


DAY=date(2026,6,8)
PERIODS=('00–08 时','08–16 时','16–24 时')
FILES=('TLE00860CR1450020','TLE00860ER1450011','TLE00860VR1450004','TLE00900AR1450052')


def observations(path):
    rows={}
    for task in iter_json_array(path):
        if datetime.fromisoformat(task['actual_start_time']).date()>DAY+timedelta(days=1):break
        for value in task.get('rt_message',[]):
            when=datetime.fromisoformat(value['received_at'])
            if when.date()<DAY-timedelta(days=1) or when.date()>DAY+timedelta(days=1):continue
            if when.date()!=DAY and (when.hour not in (0,23)):continue
            lon,lat,soc,speed=(value.get(key) for key in ('longitude','latitude','soc','speed'))
            if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in (lon,lat,soc,speed)):continue
            if -180<=lon<=180 and -90<=lat<=90 and 0<=soc<=100 and 0<=speed<=60:
                rows[when]=((lon,lat),soc,speed,task.get('task_type_id'))
    return sorted(rows.items())


def windows(rows,matcher,stations):
    anchors={}
    for (before,a),(after,b) in zip(rows,rows[1:]):
        period=after.hour//8
        if after.date()!=DAY or period in anchors or 104 not in (a[3],b[3]):continue
        if not 0<(after-before).total_seconds()<=20 or b[1]-a[1]<20 or max(a[2],b[2])>.3:continue
        xy=matcher.xy(b[0])
        if math.dist(xy,matcher.xy(a[0]))>15:continue
        if min(math.dist(xy,matcher.xy(f['lonlat'])) for f in stations)>65:continue
        anchors[period]=after
    for period,after in sorted(anchors.items()):
        lower,upper=after-timedelta(minutes=20),after+timedelta(minutes=12)
        raw=[(t,v) for t,v in rows if lower<=t<=upper]
        if len(raw)>=600:yield period,after,raw


def prepare(project_file,raw):
    project=Project(project_file,recover=False)
    saved=next(r for r in project.results() if r['run_id']=='archive_full_20883001')
    mine=read(project.model_dir(saved['mine_revision'])/'mine.json')
    data=zip_read(project.path(saved['replay_file']))
    replay=TrafficReplay(data,mine)
    stations=[f for f in mine['facilities'] if f['type']=='swap_station']
    matcher=RoadMatcher(mine)
    folder=ASSETS/'history_replay/batch';folder.mkdir(parents=True,exist_ok=True)
    used=set();clips=[]
    for n,file in enumerate(FILES,1):
        vehicle=f'实车-{n:02d}'
        for period,after,rows in windows(observations(raw/(file+'_data.json')),matcher,stations):
            origin=rows[0][0]
            track=TrackReplay(Readings(origin,tuple(Sample((stamp-origin).total_seconds(),*row[:3]) for stamp,row in rows)),matcher,mine)
            observed=next((e for e in track.swaps if abs(e.after_at-(after-origin).total_seconds())<.001),None)
            if observed is None:continue
            actual=observed_road_totals(track,0,track.times[-1])
            options=[]
            for run in data['services']:
                if run['kind']!='swapping' or run['resource']!=observed.station or run['vehicle'] in used:continue
                anchor=run['end_s']-observed.after_at
                if anchor<0 or anchor+track.times[-1]>replay.shift*60:continue
                sim=traffic_road_totals(replay,run['vehicle'],anchor,anchor+track.times[-1])
                common=[key for key in actual.keys()&sim.keys() if min(actual[key][1],sim[key][1])>=50]
                options.append((len(common),run['vehicle'],run['end_s'],anchor))
            if not options:
                print('No eligible archived swap',vehicle,PERIODS[period],observed.station)
                continue
            shared,sim,sim_end,anchor=max(options)
            used.add(sim)
            name=f'clip-{n:02d}-{period+1}.csv'
            with (folder/name).open('w',encoding='utf-8-sig',newline='') as stream:
                writer=csv.writer(stream);writer.writerow(FIELDS)
                for stamp,(point,soc,speed,_) in rows:writer.writerow((vehicle,stamp.isoformat(sep=' '),*point,soc,speed))
            clips.append(dict(file=name,actual=vehicle,period=PERIODS[period],simulation=sim,
                              anchor_s=anchor,swap_s=sim_end,observed_swap_s=observed.after_at))
            print(vehicle,PERIODS[period],sim,observed.station,len(rows),'roads',shared,flush=True)
    assert len(clips)>=8 and len({x['actual'] for x in clips})==4 and len({x['period'] for x in clips})==3
    write(folder/'index.json',dict(run_id=saved['run_id'],source='天池南矿 · 2026-06-08 实车匿名节选',
          alignment='先按实车与仿真换电站点配对，再按同向共同覆盖路段数选取不同的归档车辆。时钟以 SOC 跃升与换电完成对齐。',
          clips=clips))


if __name__=='__main__':
    prepare(Path(sys.argv[1]),Path(sys.argv[2]))

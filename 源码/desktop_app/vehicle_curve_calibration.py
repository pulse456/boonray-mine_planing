"""Local telemetry references for the vehicle-condition display."""
from math import cos, log1p, radians

import numpy as np


STATES = ('empty','loaded')
WINDOWS = ('interior','center','matched')
WINDOW_LABELS = {'interior':'同区间 10%–90%', 'center':'同区间 25%–75%', 'matched':'同路同向有效区间'}
SPEED_LABELS = {'observed':'同路同向实车', 'peer':'相近道路实车参照', 'scenario':'情景参考速度'}


def select_speed(cells):
    for name in WINDOWS:
        speed=cells.get(name,{}).get('speed')
        if not speed:
            continue
        q1,mid,q3=speed['q']
        daily=[day['median'] for day in speed['daily']]
        sparse=speed['n']<8 and (q3-q1>max(3.,.30*mid) or max(daily)-min(daily)>max(3.,.25*mid))
        if not sparse and mid>0:
            return speed
    return None


def select_soc(cells):
    """Use common windows to corroborate a road-wide rate before increasing its weight."""
    rates_by_window={}
    for name in WINDOWS:
        daily=cells.get(name,{}).get('soc',{}).get('daily',[])
        n=sum(day['n'] for day in daily)
        metres=sum(day['metres'] for day in daily)
        if n<8 or metres<1000 or len(daily)<2:
            continue
        drop=sum(day['drop_pp'] for day in daily)
        rates_by_window[name]=dict(window=name,n=n,days=len(daily),metres=metres,drop_pp=drop,daily=daily)
    road_rate=rates_by_window.get('matched')
    if not road_rate:
        return None
    metres=road_rate['metres']
    reference=1000*road_rate['drop_pp']/metres
    road_rate['weight']=min(.9,metres/(metres+3000))
    for name in WINDOWS[:2]:
        subset=rates_by_window.get(name)
        if not subset:
            continue
        daily=[1000*day['drop_pp']/day['metres'] for day in subset['daily'] if day['n']>=4 and day['metres']>=300]
        if len(daily)<3:
            continue
        q1,median,q3=np.quantile(daily,[.25,.5,.75])
        nearby=abs(median-reference)<=max(.45,.35*abs(reference))
        if nearby and q3-q1<=max(.45,.5*abs(median)):
            road_rate['weight']=min(.95,metres/(metres+600))
            road_rate['confirmed_window']=name
            break
    return road_rate


def attach_curve_evidence(road, records):
    road['curve_observed']={
        state:dict(speed=select_speed(records.get(state,{})),
                   soc=select_soc(records.get(state,{})))
        for state in STATES
    }


def has_curve_speed(road):
    return any(cell['speed'] for cell in road['curve_observed'].values())


def has_curve_soc(road):
    return any(cell['soc'] for cell in road['curve_observed'].values())


def curve_speed_references(roads):
    places={road['key']:np.mean(road['geometry'],axis=0) for road in roads}
    scale=np.array([111.2*cos(radians(places[roads[0]['key']][1])),111.2])
    donors={state:[] for state in STATES}
    paired=[]
    for road in roads:
        values={}
        for state,cell in road['curve_observed'].items():
            if cell['speed']:
                values[state]=cell['speed']['q'][1]
                donors[state].append((road,values[state]))
        if len(values)==2:
            paired.append((road,[values[state] for state in STATES]))

    def nearest(road, reference):
        candidates={}
        for donor,value in reference:
            if donor['road']==road['road']:
                continue
            grade_gap=abs(donor['grade_pct']-road['grade_pct'])
            separation=float(np.linalg.norm((places[donor['key']]-places[road['key']])*scale))
            length_gap=abs(log1p(donor['length_m'])-log1p(road['length_m']))
            score=(grade_gap>2,grade_gap+.55*separation+.35*length_gap,donor['key'])
            rid=donor['road']
            if rid not in candidates or score<candidates[rid][0]:
                candidates[rid]=(score,value)
        return sorted(candidates.values())[:9]

    for road in roads:
        common=[]
        if not has_curve_speed(road):
            common=[value for score,value in nearest(road,paired) if not score[0]]
            if len(common)<3 and road['grade_pct']<-3:
                downhill=[(r,value) for r,value in paired if r['grade_pct']<-3 and
                          abs(r['grade_pct']-road['grade_pct'])<=3]
                common=[value for _,value in nearest(road,downhill)]
        if len(common)>=3:
            road['group_speed']=[dict(kmh=mid,source='peer') for mid in np.median(common,axis=0).tolist()]
            continue
        refs=[]
        for i,state in enumerate(STATES):
            speed=road['curve_observed'][state]['speed']
            if speed:
                refs.append(dict(kmh=speed['q'][1],source='observed'))
                continue
            references=nearest(road,donors[state])
            if references:
                nearby=[value for score,value in references if not score[0]]
                kmh=float(np.median(nearby if len(nearby)>=3 else [value for _,value in references]))
                refs.append(dict(kmh=kmh,source='peer'))
            else:
                refs.append(dict(kmh=(20.,15.)[i],source='scenario'))
        road['group_speed']=refs

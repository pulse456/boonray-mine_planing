"""Summaries of archived vehicle observations by road, clock band and station."""
from collections import defaultdict
from statistics import median


PERIODS=('00–08 时','08–16 时','16–24 时')
LOADS={'empty':'空载（推断）','loaded':'重载（推断）'}
LIMIT=20
SOC_SCREEN=95


def number(value,suffix='',signed=False):
    return '—' if value is None else format(value,'+.1f' if signed else '.1f')+suffix


def road_rows(data,date=None,period=None,load=None,direction=None,focus_only=True):
    archive={tuple(row[:3]):[100*row[3]/row[4],row[5]] for row in data['sim_roads']}
    groups=defaultdict(lambda:defaultdict(list))
    focus=data['focus']
    for road,way,day,band,payload,truck,seconds,distance in data['fine_roads']:
        if focus_only and (road not in focus or way!='ba'):continue
        if date and day!=date or period is not None and band!=period:continue
        if load and payload!=load or direction and way!=direction:continue
        groups[road,way,payload,band][day].append((truck,100*seconds/distance))
    if focus_only and direction in (None,'ba'):
        for road in focus:
            for payload in ([load] if load else LOADS):
                for band in ([period] if period is not None else range(len(PERIODS))):
                    groups.setdefault((road,'ba',payload,band),{})

    rows=[]
    for (road,way,payload,band),day_groups in sorted(groups.items()):
        sim,n=archive.get((road,way,payload),(None,0))
        daily=[]
        for day,observations in sorted(day_groups.items()):
            pace=median(z[1] for z in observations)
            daily.append((day,len(observations),pace,(pace/sim-1)*100 if sim else None))
        real=median(z[2] for z in daily) if daily else None
        delta=(real/sim-1)*100 if sim and real is not None else None
        support=[z[3] for z in daily if z[1]>=2 and z[3] is not None]
        forward=sum(x>=LIMIT for x in support)
        backward=sum(x<=-LIMIT for x in support)
        if real is None:verdict='缺实车'
        elif sim is None:verdict='缺同工况归档'
        elif date:verdict='单日结果'
        elif len(support)<3:verdict='跨日样本不足'
        elif forward>=3 and forward/len(support)>=.8:verdict='持续偏慢'
        elif backward>=3 and backward/len(support)>=.8:verdict='持续偏快'
        elif forward and backward:verdict='偏差有反转'
        elif abs(delta)<LIMIT:verdict='未见持续大偏差'
        else:verdict='待补证据'
        rows.append(dict(road=road,direction=way,load=payload,period=band,days=len(daily),
                         vehicles=len({z[0] for observations in day_groups.values() for z in observations}),
                         samples=sum(z[1] for z in daily),eligible_days=len(support),positive_days=forward,
                         negative_days=backward,real=real,sim=sim,events=n,delta=delta,daily=daily,verdict=verdict,
                         focus=road in focus and way=='ba'))
    return rows


def station_rows(data,date=None,period=None,station=None):
    groups={name:[] for name in [*data['stations'],*data['historical_sites'],'']}
    for vehicle,when,band,name,before,after,distance,stable,nearest,gap,area in data['swaps']:
        if date and when[:10]!=date or period is not None and band!=period:continue
        groups[name].append((vehicle,when,before,after,distance,stable,nearest,gap,area))
    rows=[]
    for name,events in groups.items():
        if station is not None and station!=name:continue
        archived=data['sim_swaps'].get(name,[0,None,None])
        stable=[event[5] for event in events if event[5] is not None]
        after=[event[3] for event in events]
        rows.append(dict(station=name,count=len(events),days=len({e[1][:10] for e in events}),
                         vehicles=len({e[0] for e in events}),before=median(e[2] for e in events) if events else None,
                         after=median(after) if after else None,low=sum(x<SOC_SCREEN for x in after),
                         stable=median(stable) if stable else None,stable_n=len(stable),
                         stable_low=sum(x<SOC_SCREEN for x in stable),sim_n=archived[0],
                         sim_before=archived[1],sim_after=archived[2],events=events))
    return rows

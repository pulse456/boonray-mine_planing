"""Read-only multi-window evidence derived from real observations and one archived run."""
from collections import defaultdict
from dataclasses import dataclass
import math
from statistics import median

from core import read
from history_replay import TrackReplay, observed_road_totals, read_tracks, traffic_road_totals


@dataclass(frozen=True)
class Clip:
    spec: dict
    recordings: dict
    track: TrackReplay

    @property
    def label(self):
        return f'{self.spec["actual"]} · {self.spec["period"]}'


def place(point,track,facilities):
    facility,distance=track.nearest(point,facilities)
    if facility and distance<=65:return facility['id'],point
    x,y=track.matcher.xy(point)
    grid=(round(x/50)*50,round(y/50)*50)
    return f'未关联设施 ({grid[0]:+.0f}, {grid[1]:+.0f} m)',track.matcher.ll(grid)


class BatchEvidence:
    def __init__(self,folder,matcher,replay,mine,wait_events):
        self.spec=read(folder/'index.json')
        self.clips=[]
        bins=defaultdict(list);stops=defaultdict(lambda: [[],[]]);swaps=defaultdict(list)
        facilities=mine['facilities']
        waits=defaultdict(list)
        for item in wait_events:waits[item.vehicle].append(item)
        for clip_index,spec in enumerate(self.spec['clips']):
            recordings=read_tracks(folder/spec['file'])
            track=TrackReplay(recordings[spec['actual']],matcher,mine)
            self.clips.append(Clip(spec,recordings,track))
            sim_id=spec['simulation'];lower=spec['anchor_s'];upper=lower+track.times[-1]
            actual=observed_road_totals(track,0,track.times[-1])
            simulated=traffic_road_totals(replay,sim_id,lower,upper)
            for key in actual.keys()&simulated.keys():
                a,b=actual[key],simulated[key]
                if min(a[1],b[1])<50:continue
                ap,bp=a[0]*100/a[1],b[0]*100/b[1]
                if bp>0:bins[key].append((clip_index,ap,bp,(ap/bp-1)*100))
            for stop in track.stops:
                name,point=place(stop.point,track,facilities)
                stops[name][0].append((clip_index,stop.end-stop.start,point,stop.start+lower))
            for event in waits[sim_id]:
                begin,end=max(lower,event.start),min(upper,event.end)
                if end-begin<30:continue
                vehicles,_,_=replay.snapshot(begin+.001)
                current=next(v for v in vehicles if v['id']==sim_id)
                name,point=place(current['point'],track,facilities)
                stops[name][1].append((clip_index,end-begin,point,begin))
            observed=next(s for s in track.swaps if abs(s.after_at-spec['observed_swap_s'])<.001)
            soc=replay.soc[sim_id].at(spec['swap_s'])
            if soc['reason']=='new_full_pack':
                swaps[observed.station].append((clip_index,observed.before,observed.after,
                                               soc['before_soc'],soc['after_soc']))
        self.roads=self.road_rows(bins)
        self.stops=sorted(stops.items(),key=lambda pair:(-sum(map(len,pair[1])),pair[0]))
        self.swaps=sorted(swaps.items(),key=lambda pair:(-len(pair[1]),pair[0]))
        self.points=sum(len(clip.track.samples) for clip in self.clips)
        self.vehicles=len({clip.spec['actual'] for clip in self.clips})
        self.periods=len({clip.spec['period'] for clip in self.clips})

    def road_rows(self,bins):
        rows=[]
        for key,values in bins.items():
            clips=[self.clips[n] for n,*_ in values]
            vehicles=len({c.spec['actual'] for c in clips})
            periods=len({c.spec['period'] for c in clips})
            delta=median(row[3] for row in values)
            agreement=sum(math.copysign(1,row[3])==math.copysign(1,delta) for row in values)/len(values)
            review=len(values)>=3 and vehicles>=2 and periods>=2 and abs(delta)>=20 and agreement>=2/3
            rows.append(dict(key=key,clip_count=len(values),vehicles=vehicles,periods=periods,
                             actual=median(row[1] for row in values),simulation=median(row[2] for row in values),
                             delta=delta,agreement=agreement,review=review,clip=values[0][0]))
        return sorted(rows,key=lambda row:(not row['review'],-row['clip_count'],-abs(row['delta']),row['key']))

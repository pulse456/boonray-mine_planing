"""Build anonymized directional telemetry aggregates from task JSON exports."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import sys

import numpy as np
from scipy.spatial import cKDTree

from core import Project, read, write
from history_match import RoadMatcher
from vehicle_conditions import road_fingerprint

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'real_mine_reconstruction/src'))
from stream_json import iter_json_array


LOAD = {101:'empty', 102:'loaded'}
CALIBRATION_END = '2026-06-14'
CURVE_WINDOWS = {'interior': (.10,.90), 'center': (.25,.75)}


class DirectionalMatcher:
    def __init__(self,mine):
        self.base=RoadMatcher(mine)
        self.keys=sorted({(edge.road,edge.direction) for edge in self.base.edges})
        identifiers={key:i for i,key in enumerate(self.keys)}
        starts, vectors, indexes = [], [], []
        for edge_index,_,a,dx,dy,length in self.base.pieces:
            edge=self.base.edges[edge_index]
            # Note that code 0 is valid and -1 denotes an unmatched location.
            starts.append(a)
            vectors.append((dx,dy))
            indexes.append(identifiers[edge.road,edge.direction])
        self.a=np.asarray(starts)
        self.v=np.asarray(vectors)
        self.length=np.linalg.norm(self.v,axis=1)
        self.ids=np.asarray(indexes)
        self.tree=cKDTree(self.a+self.v*.5)
        self.centerlines={}
        for road in mine['roads']:
            xy=np.array([self.base.xy(point) for point in road['geometry_lonlat']])
            a=xy[:-1]
            v=np.diff(xy,axis=0)
            lengths=np.linalg.norm(v,axis=1)
            keep=lengths>1e-6
            lengths=lengths[keep]
            if len(lengths):
                self.centerlines[road['id']]=(a[keep],v[keep],lengths,np.r_[0,np.cumsum(lengths)[:-1]])

    def project_ab(self,road,points):
        """Use the same centerline station and transverse sign in both directions."""
        a,v,length,starts=self.centerlines[road]
        offsets=points[:,None,:]-a
        fraction=np.clip(np.einsum('nki,ki->nk',offsets,v)/length**2,0.,1.)
        error=np.linalg.norm(offsets-fraction[:,:,None]*v,axis=2)
        i=np.arange(len(points))
        j=error.argmin(axis=1)
        station=starts[j]+fraction[i,j]*length[j]
        offset=offsets[i,j]
        lateral=(v[j,0]*offset[:,1]-v[j,1]*offset[:,0])/length[j]
        return station,lateral,error[i,j],starts[-1]+length[-1]

    def identify(self,points,times,speed):
        xy=(points-self.base.origin)*[self.base.xscale,self.base.yscale]
        prev=np.maximum(np.arange(len(xy))-1,0)
        after=np.minimum(np.arange(len(xy))+1,len(xy)-1)
        displacement=xy[after]-xy[prev]
        spans=times[after]-times[prev]
        heading_norm=np.linalg.norm(displacement,axis=1)
        heading=displacement/np.maximum(heading_norm,1e-9)[:,None]
        _, candidates=self.tree.query(xy,k=min(20,len(self.a)))
        candidates=np.asarray(candidates).reshape(len(xy),-1)
        v=self.v[candidates]
        length=self.length[candidates]
        offset=xy[:,None,:]-self.a[candidates]
        fraction=np.clip(np.sum(offset*v,axis=2)/length**2,0.,1.)
        error=np.linalg.norm(offset-v*fraction[:,:,None],axis=2)
        dot=np.sum(heading[:,None,:]*v,axis=2)/length
        score=np.where((error<=20.)&(dot>=.7),error+12*(1-dot),np.inf)
        best=score.argmin(axis=1)
        row=np.arange(len(xy))
        cost=score[row,best]
        road=self.ids[candidates]
        road_id=road[row,best]
        second=np.where(road!=road_id[:,None],score,np.inf).min(axis=1)
        valid=np.isfinite(cost)&(second>cost+2)&(spans<=12)&(heading_norm>=5)&(speed>=.8)
        return np.where(valid,road_id,-1),xy


def evidence_intervals(codes,xy,t,v,soc):
    # Each interval belongs to a single directed road and uninterrupted task.
    # SOC readings are kept signed, including intervals with a zero difference.
    delta_t=np.diff(t)
    distance=np.linalg.norm(np.diff(xy,axis=0),axis=1)
    drop=soc[:-1]-soc[1:]
    same_day=np.floor(t[:-1]/86400)==np.floor(t[1:]/86400)
    moving=(delta_t>0)&(delta_t<=6)&(distance>=1)&(distance<=delta_t*17.)&same_day
    idx=np.flatnonzero(moving&(codes[:-1]==codes[1:])&(codes[:-1]>=0)&(np.abs(drop)<=2.0))
    for block in np.split(idx,np.flatnonzero((np.diff(idx)!=1)|(codes[idx[1:]]!=codes[idx[:-1]]))+1):
        if len(block)<2:
            continue
        span=block[0],block[-1]+1
        metres=float(distance[block].sum())
        if metres<12:
            continue
        i,j=span
        seconds=t[j]-t[i]
        yield codes[i],datetime.fromtimestamp(t[i],timezone.utc).date().isoformat(),metres,float(seconds),float(np.median(v[i:j+1]))*3.6,float(soc[i]-soc[j]),i,j


def matched_curve_windows(matcher, road, way, points, time, speed, soc):
    """Measure repeated passes between the same two projected road stations."""
    station,_,error,length=matcher.project_ab(road,points)
    if way=='ba':
        station=length-station
    if np.minimum(np.diff(station),0).sum()<-max(3.,.05*length):
        return
    chain=np.maximum.accumulate(station)
    chain,index=np.unique(chain,return_index=True)
    for name,(a,b) in CURVE_WINDOWS.items():
        start,end=a*length,b*length
        span=end-start
        if span<22 or chain[0]>start or chain[-1]<end:
            continue
        left=np.searchsorted(chain,start,side='right')
        right=np.searchsorted(chain,end,side='left')
        if left==0 or right>=len(chain):
            continue
        # A near-junction point beyond the comparison window does not affect
        # the same-station measurement. Check only the points it uses.
        if np.any(error[index[left-1:right+1]]>16):
            continue
        a_time,b_time=np.interp([start,end],chain,time[index])
        if b_time-a_time<4:
            continue
        samples=np.r_[np.interp(start,chain,speed[index]),speed[index[left:right]],
                      np.interp(end,chain,speed[index])]
        value=float(np.median(samples))*3.6
        a_soc,b_soc=np.interp([start,end],chain,soc[index])
        # SOC of very short passes is too sensitive to the sampling interval.
        energy=(span,float(a_soc-b_soc)) if span>=65 and b_time-a_time>=10 and abs(a_soc-b_soc)<=max(2.,.035*span) else None
        yield name,value,span,energy


def elevation_grade(xy,altitude,road_length):
    """Robust rise/run for a continuous traversal, using only GPS elevations."""
    distance=np.r_[0,np.cumsum(np.linalg.norm(np.diff(xy,axis=0),axis=1))]
    mask=np.isfinite(altitude)
    if mask.sum()<5:
        return None
    x,z=distance[mask],altitude[mask]
    if x[-1]-x[0]<max(35.,.50*road_length):
        return None
    if np.max(np.abs(np.diff(z)))>10 or np.ptp(z)<.05:
        return None
    i,j=np.triu_indices(len(x),1)
    dx=x[j]-x[i]
    valid=dx>=max(20.,.25*road_length)
    if valid.sum()<3:
        return None
    grade=float(np.median(100*(z[j[valid]]-z[i[valid]])/dx[valid]))
    residual=z-x*grade/100
    if abs(grade)>25 or np.median(np.abs(residual-np.median(residual)))>1.5:
        return None
    return grade


def aligned_grade(matcher,road,way,xy,altitude):
    """Compare altitude changes between the same two stations in each pass."""
    s,lateral,error,length=matcher.project_ab(road,xy)
    order=s if way=='ab' else -s
    if np.sum(np.maximum(0.,-np.diff(order)))>max(5.,.1*length):
        return None,None,None
    coverage=(round(float(s.min()),2),round(float(s.max()),2),round(float(np.median(lateral)),2))
    # Both lanes may sit 7–10 m away from the generalized centerline.
    good=np.isfinite(altitude)&(error<=16.)
    if good.sum()<5:
        return coverage,None,None
    s,first=np.unique(s[good],return_index=True)
    climbs=altitude[good][first]
    begin,end=np.array([.25,.75])*length
    if end-begin<30 or s[0]>begin or s[-1]<end:
        return coverage,None,None
    before=max(0,np.searchsorted(s,begin,side='right')-1)
    after=np.searchsorted(s,end)+1
    x,z=s[before:after],climbs[before:after]
    if np.max(np.diff(x))>min(22.,.32*length) or np.max(np.abs(np.diff(z)))>10 or np.ptp(z)<.05:
        return coverage,None,None
    # Fixed positions remove bias from the road portions selected in each direction.
    left,right=np.interp([begin,end],x,z)
    grade=100*(right-left)/(end-begin)
    residual=z-x*grade/100
    if abs(grade)>25 or np.median(np.abs(residual-np.median(residual)))>1.5:
        return coverage,None,None
    lo,middle,hi=np.interp([begin,(begin+end)/2,end],x,z)
    bend=100*((hi-middle)-(middle-lo))/((end-begin)/2)
    return coverage,float(grade),float(bend)


def read_vehicle(args):
    paths,mine_file,vehicle,*optional=args
    targets=frozenset(optional[0]) if optional else frozenset()
    capture_traces=len(optional)>1 and optional[1]
    capture_curve=len(optional)>2 and optional[2]
    mine=read(mine_file)
    matcher=DirectionalMatcher(mine)
    lengths={road['id']:road['length_m'] for road in mine['roads']}
    days=defaultdict(lambda: [[], []])
    slope=defaultdict(list)
    passes=defaultdict(list)
    traces=defaultdict(list)
    windows=defaultdict(lambda: [[],[]])
    counts=Counter()
    timestamps=set()
    for path in paths:
        for task in iter_json_array(path):
            load=LOAD.get(task.get('task_type_id'))
            if not load or not task.get('actual_end_time'):
                continue
            start,end=task['actual_start_time'],task['actual_end_time']
            if end<=start:
                continue
            rows=[]
            last=None
            for point in task.get('rt_message',[]):
                when=point.get('received_at')
                if not when or not start[:19]<=when[:19]<=end[:19]:
                    continue
                lon,lat,v,soc=(point.get(k) for k in ('longitude','latitude','speed','soc'))
                if None in (lon,lat,v,soc) or not(0<=v<=17 and 0<=soc<=100 and -180<=lon<=180 and -90<=lat<=90):
                    continue
                time=datetime.fromisoformat(when).replace(tzinfo=timezone.utc).timestamp()
                if (last is not None and time-last<1.8) or time in timestamps:
                    continue
                timestamps.add(time)
                z=point.get('altitude')
                pitch=point.get('pitch')
                rows.append((lon,lat,time,v,soc,z if isinstance(z,(int,float)) and -500<z<9000 and z!=0 else np.nan,
                             pitch if isinstance(pitch,(int,float)) and abs(pitch)<30 else np.nan))
                last=time
            if len(rows)<3:
                continue
            counts['tasks']+=1
            counts['gps_soc_samples']+=len(rows)
            data=np.asarray(rows)
            ids,xy=matcher.identify(data[:,:2],data[:,2],data[:,3])
            for code,day,metres,seconds,speed,drop,i,j in evidence_intervals(ids,xy,*data[:,2:5].T):
                road,way=matcher.keys[code]
                cell=days[road,way,load,day]
                cell[0].append((speed,metres))
                if metres>=65 and seconds>=10 and abs(drop)<=max(2.,metres*.035):
                    cell[1].append((metres,drop))
                if capture_curve and metres>=max(20.,.43*lengths[road]):
                    for name,value,span,energy in matched_curve_windows(
                            matcher,road,way,xy[i:j+1],data[i:j+1,2],data[i:j+1,3],data[i:j+1,4]):
                        window=windows[road,way,load,day,name]
                        window[0].append((value,span))
                        if energy is not None:
                            window[1].append(energy)
                if road in targets and metres>=16:
                    s,lateral,error,length=matcher.project_ab(road,xy[i:j+1])
                    order=s if way=='ab' else -s
                    z=data[i:j+1,5]
                    good=np.isfinite(z)&(error<=16.)
                    if capture_traces:
                        valid=error<=16.
                        if valid.sum()>=3 and np.ptp(s[valid])>=12:
                            raw=[(round(float(pos),2),round(float(easting),2),round(float(northing),2),
                                  round(float(elev),3) if np.isfinite(elev) else None)
                                 for pos,(easting,northing),elev in zip(s[valid],xy[i:j+1][valid],z[valid])]
                            traces[road].append((vehicle,way,day,raw))
                    if good.sum()>=5 and np.sum(np.maximum(0.,-np.diff(order)))<=max(5.,.10*length):
                        loc,first=np.unique(s[good],return_index=True)
                        alt=z[good][first]
                        if len(loc)>=5 and loc[-1]-loc[0]>=16 and np.ptp(alt)>=.05 and np.max(np.abs(np.diff(alt)))<=10:
                            passes[road].append((vehicle,way,day,round(float(np.median(lateral)),2),
                                                  loc.tolist(),alt.tolist()))
                if metres>=max(35.,.5*lengths[road]):
                    grade=elevation_grade(xy[i:j+1],data[i:j+1,5],lengths[road])
                    pitch=data[i:j+1,6]
                    if grade is not None:
                        valid_pitch=pitch[np.isfinite(pitch)]
                        attitude=float(np.tan(np.radians(np.median(valid_pitch)))*100) if len(valid_pitch)>=5 else None
                        coverage,aligned,bend=aligned_grade(matcher,road,way,xy[i:j+1],data[i:j+1,5])
                        slope[road,way,day].append((grade,attitude,coverage,aligned,bend))
    print('车辆',vehicle,'有效任务',counts['tasks'],'路段·方向·载荷·日期',len(days),flush=True)
    base=(dict(days),dict(slope),counts,dict(passes),dict(traces))
    return (*base,dict(windows)) if capture_curve else base


def summary(cells):
    speed=[value for v in cells for value,_ in v[0]]
    distance=[distance for v in cells for _,distance in v[0]]
    d,s=zip(*(value for v in cells for value in v[1])) if any(v[1] for v in cells) else ([],[])
    return dict(speed_n=len(speed),speed_m=round(sum(distance),1),
        speed_q=[round(float(x),2) for x in np.quantile(speed,[.25,.5,.75])],
        soc_n=len(d),soc_m=round(sum(d),1),soc_drop_pp=round(sum(s),5))


def build(project_file,raw_root,output,workers):
    project=Project(project_file,recover=False)
    mine_file=project.model_dir()/'mine.json'
    mine=read(mine_file)
    files=defaultdict(list)
    for path in sorted(raw_root.rglob('*_data.json')):
        files[path.name].append(path)
    if not files:
        raise ValueError('没有车辆任务与 GPS/SOC 数据文件')
    cells=defaultdict(list)
    slopes=defaultdict(list)
    counts=Counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs=[(paths,mine_file,i) for i, paths in enumerate(files.values(),1)]
        for i,(result,slope,stats,_,_) in enumerate(pool.map(read_vehicle,jobs),1):
            counts.update(stats)
            for (road,way,load,day),data in result.items():
                cells[road,way,load].append((i,day,data))
            for (road,way,day),rows in slope.items():
                slopes[road].append((i,way,day,rows))
    roads={row['id']:row for row in mine['roads']}
    evidence={}
    for (road,way,load),rows in sorted(cells.items()):
        all_data=summary([data for _,_,data in rows])
        days={day for _,day,_ in rows}
        if all_data['speed_n']<4 or len(days)<2:
            continue
        all_data.update(days=len(days),vehicles=len({v for v,_,_ in rows}),dates=[min(days),max(days)])
        earlier=[(day,data) for _,day,data in rows if day<=CALIBRATION_END]
        later=[(day,data) for _,day,data in rows if day>CALIBRATION_END]
        odd=[(day,data) for day,data in earlier if int(day[-2:])%2]
        even=[(day,data) for day,data in earlier if not int(day[-2:])%2]
        for label,subset in (('calibration',earlier),('holdout',later),('early_odd',odd),('early_even',even)):
            if subset:
                all_data[label]={**summary([data for _,data in subset]),'days':len({day for day,_ in subset}),
                                 'soc_days':len({day for day,data in subset if data[1]})}
        all_data['soc_days']=len({day for _,day,data in rows if data[1]})
        entry=evidence.setdefault(road,dict(fingerprint=road_fingerprint(roads[road]),directions={}))
        entry['directions'].setdefault(way,{})[load]=all_data
    for road,rows in slopes.items():
        by_day=defaultdict(list)
        by_way=defaultdict(list)
        center_by_day=defaultdict(list)
        center_by_way=defaultdict(list)
        footprints=defaultdict(list)
        aligned_vehicles=set()
        bends=[]
        for vehicle,way,day,values in rows:
            sign=1 if way=='ab' else -1
            for grade,_,coverage,aligned,bend in values:
                by_day[day].append(sign*grade)
                by_way[way].append(sign*grade)
                if coverage:
                    footprints[way].append(coverage)
                if aligned is not None:
                    center_by_day[day].append(aligned)
                    center_by_way[way].append(aligned)
                    aligned_vehicles.add(vehicle)
                    bends.append(bend)
        broad=grade_summary(by_day,by_way,{v for v,_,_,_ in rows})
        center=grade_summary(center_by_day,center_by_way,aligned_vehicles)
        footprints={way:dict(n=len(values),median=[round(float(x),2) for x in np.median(values,axis=0)])
                    for way,values in footprints.items()}
        bend=round(float(np.median(bends)),3) if bends else None
        lateral_gap=abs(footprints['ab']['median'][2]-footprints['ba']['median'][2]) if len(footprints)==2 else None
        verified=(center['n']>=12 and center['days']>=3 and center['vehicles']>=2
                  and all(center['directions'].get(way,{}).get('n',0)>=3 for way in ('ab','ba'))
                  and center['direction_gap_pp']<=2.5 and center['daily_iqr_pp']<=2.
                  and lateral_gap is not None and lateral_gap<=24. and abs(bend)<=4.)
        entry=evidence.setdefault(road,dict(fingerprint=road_fingerprint(roads[road]),directions={}))
        entry['elevation_grade']={**(center if center['n'] else broad), 'verified':bool(verified),
            'common_station':center,'unmatched_station':broad,'footprints':footprints,
            'common_station_half_grade_gap_pp':bend,'lateral_gap_m':lateral_gap}
    write(output,dict(schema='vehicle-road-evidence.v1',source='historical GPS/SOC telemetry',
                      calibration_end=CALIBRATION_END,vehicles=len(files),files=sum(map(len,files.values())),
                      mine_sha256=sha256(mine_file.read_bytes()).hexdigest(),counts=dict(counts),roads=evidence))
    print('带实车证据的物理道路',len(evidence),'统计',dict(counts),flush=True)


def grade_summary(by_day,by_way,vehicles):
    daily=[np.median(values) for values in by_day.values()]
    q=np.quantile(daily,[.25,.5,.75]) if daily else [None]*3
    directions={way:dict(n=len(values),ab_median_pct=round(float(np.median(values)),3))
                for way,values in by_way.items()}
    gap=abs(directions['ab']['ab_median_pct']-directions['ba']['ab_median_pct']) if len(directions)==2 else None
    return dict(ab_median_pct=round(float(q[1]),3) if daily else None,n=sum(map(len,by_way.values())),
                days=len(daily),vehicles=len(vehicles),daily_iqr_pp=round(float(q[2]-q[0]),3) if daily else None,
                directions=directions,direction_gap_pp=round(gap,3) if gap is not None else None)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('raw',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--workers',type=int,default=5)
    args=parser.parse_args()
    build(args.project,args.raw,args.output,args.workers)

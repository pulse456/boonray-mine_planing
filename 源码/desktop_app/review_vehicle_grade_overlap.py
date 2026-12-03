"""Review selected roads against repeated GPS passes over the same stations."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import ceil, floor
from pathlib import Path

import numpy as np

from core import Project, read, sha, write
from prepare_vehicle_road_evidence import read_vehicle


def support(interval,passes,length):
    start,end=interval
    selected=[]
    for vehicle,way,day,lateral,s,z in passes:
        if s[0]>start or s[-1]<end:
            continue
        i=np.searchsorted(s,start,side='right')-1
        j=np.searchsorted(s,end)+1
        if max(np.diff(s[i:j]))<=min(22.,.32*length):
            selected.append((vehicle,way,day,lateral,s[i:j],z[i:j]))
    return selected


def grade_stats(interval,passes):
    start,end=interval
    per_day=defaultdict(list)
    per_vehicle_day=defaultdict(list)
    directions=defaultdict(list)
    half_changes=[]
    for vehicle,way,day,lateral,s,z in passes:
        a,b,c=np.interp([start,(start+end)/2,end],s,z)
        grade=100*(c-a)/(end-start)
        offset=np.asarray(z)-np.asarray(s)*grade/100
        if abs(grade)>25 or np.median(np.abs(offset-np.median(offset)))>1.5:
            continue
        per_day[way,day].append(grade)
        per_vehicle_day[way,vehicle,day].append(grade)
        directions[way].append((vehicle,day,lateral,grade))
        half_changes.append(200*((c-b)-(b-a))/(end-start))
    stats={}
    for way,rows in sorted(directions.items()):
        daily=[float(np.median(values)) for (w,_),values in per_day.items() if w==way]
        a,b,c=np.quantile(daily,[.25,.5,.75])
        stats[way]=dict(n=len(rows),days=len(daily),vehicles=len({v for v,*_ in rows}),
                        day_keys=sorted({d for _,d,*_ in rows}),ab_median_pct=round(float(b),3),
                        daily_iqr_pp=round(float(c-a),3),
                        median_lateral_m=round(float(np.median([lateral for _,_,lateral,_ in rows])),2))
    if len(stats)<2:
        return dict(directions=stats,reason='有效高程缺少双向覆盖')
    ab,ba=(stats[w] for w in ('ab','ba'))
    days=len(set(ab['day_keys'])&set(ba['day_keys']))
    gap=round(abs(ab['ab_median_pct']-ba['ab_median_pct']),3)
    lateral_gap=round(abs(ab['median_lateral_m']-ba['median_lateral_m']),2)
    bend=round(float(np.median(half_changes)),3)
    pairs=[np.median(values)-np.median(per_vehicle_day['ba',vehicle,day])
           for (way,vehicle,day),values in per_vehicle_day.items()
           if way=='ab' and ('ba',vehicle,day) in per_vehicle_day]
    reason=''
    if min(ab['n'],ba['n'])<6 or min(ab['vehicles'],ba['vehicles'])<2 or days<2:
        reason='双向同日或车辆覆盖不足'
    elif gap>2.5 or max(ab['daily_iqr_pp'],ba['daily_iqr_pp'])>2:
        reason='同一位置的方向或日期间坡度离散'
    elif lateral_gap>24:
        reason='双向轨迹的横向间距过大'
    elif abs(bend)>4:
        reason='区间前后半段坡度差过大'
    return dict(directions=stats,paired_days=days,direction_gap_pp=gap,lateral_gap_m=lateral_gap,
                half_grade_gap_pp=bend,ab_median_pct=round((ab['ab_median_pct']+ba['ab_median_pct'])/2,3),
                paired_vehicle_days=len(pairs),
                paired_vehicle_day_ab_minus_ba_pp=round(float(np.median(pairs)),3) if pairs else None,
                reason=reason)


def choose_interval(passes,length,guards,min_length=None):
    """Select by spatial coverage alone, with equal support requirements by direction."""
    ends=np.arange(ceil(guards[0]),floor(length-guards[1])+1)
    per_way={way:[(v,day,s[0],s[-1]) for v,w,day,_,s,z in passes if w==way] for way in ('ab','ba')}
    packed={w:np.asarray([(lo,hi) for _,_,lo,hi in rows]).reshape(-1,2) for w,rows in per_way.items()}
    limit=max(30.,.50*length) if min_length is None else min_length
    for size in range(int(ends[-1]-ends[0]) if len(ends) else 0,ceil(limit)-1,-1):
        viable=[]
        for begin in ends[ends<=ends[-1]-size]:
            finish=begin+size
            cells=[]
            for w,array in packed.items():
                mask=np.flatnonzero((array[:,0]<=begin)&(array[:,1]>=finish))
                rows=per_way[w]
                cells.append((len(mask),{rows[i][1] for i in mask},{rows[i][0] for i in mask}))
            a,b=cells
            days=len(a[1]&b[1])
            if days>=2 and min(a[0],b[0])>=6 and min(len(a[2]),len(b[2]))>=2:
                viable.append((days,min(a[0],b[0]),-abs((begin+finish)/2-length/2),int(begin),int(finish)))
        if viable:
            return max(viable)[-2:]
    return None


def approved_local(result):
    if result['verified']:
        return {'interval_m':result['interval_m'],**result['comparison']}
    for row in result['diagnostic_only']:
        lo,hi=row['interval_m']
        if row['section']=='short_overlap' and hi-lo>=30 and not row['reason']:
            return row
    return None


def review(mine,passes_by_road,targets):
    roads={r['id']:r for r in mine['roads']}
    degree=Counter(node for r in mine['roads'] for node in (r['from'],r['to']))
    results={}
    for rid in targets:
        r=roads[rid]
        length=r['length_m']
        guards=[round(min(12.,.15*length),2) if degree[r[node]]>=3 else 0. for node in ('from','to')]
        passes=passes_by_road[rid]
        direction_counts=Counter(w for _,w,*_ in passes)
        typical={}
        for w in direction_counts:
            candidates=[(s[0],s[-1],l) for _,way,_,l,s,_ in passes if way==w]
            typical[w]=[round(float(x),2) for x in np.median(candidates,axis=0)]
        interval=choose_interval(passes,length,guards)
        clean=grade_stats(interval,support(interval,passes,length)) if interval else dict(reason='避开路口后缺少足够长的双向重叠')
        unguarded=choose_interval(passes,length,[0.,0.])
        edge=grade_stats(unguarded,support(unguarded,passes,length)) if unguarded else dict(reason='缺少足够长的双向重叠')
        verified=bool(interval and not clean['reason'])
        diagnostic=[]
        if interval:
            a,b=interval
            width=b-a
            for section,span in (('entrance_half',(a,a+width/2)),
                                 ('middle_half',(a+width/4,b-width/4)),
                                 ('exit_half',(a+width/2,b))):
                diagnostic.append(dict(section=section,interval_m=span,**grade_stats(span,support(span,passes,length))))
        else:
            # Shorter common intervals explain the coverage failure without qualifying
            # as a replacement for the road's existing scenario grade.
            short=choose_interval(passes,length,guards,min_length=12.)
            if short:
                diagnostic.append(dict(section='short_overlap',interval_m=short,
                                       **grade_stats(short,support(short,passes,length))))
        results[rid]=dict(length_m=round(length,2),junction_guard_m=guards,pass_counts=dict(direction_counts),
                          typical_station_ab_m=typical,interval_m=interval,comparison=clean,
                          including_junction_interval_m=unguarded,including_junction_comparison=edge,
                          diagnostic_only=diagnostic,verified=verified)
        results[rid]['approved_local']=approved_local(results[rid])
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('raw',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('roads',nargs='+')
    parser.add_argument('--workers',type=int,default=5)
    args=parser.parse_args()
    project=Project(args.project,recover=False)
    mine_file=project.model_dir()/'mine.json'
    paths=defaultdict(list)
    for path in sorted(args.raw.rglob('*_data.json')):
        paths[path.name].append(path)
    jobs=[(items,mine_file,i,args.roads) for i,items in enumerate(paths.values(),1)]
    passes=defaultdict(list)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for _,_,_,result,_ in pool.map(read_vehicle,jobs):
            for road,records in result.items():
                passes[road].extend(records)
    results=review(read(mine_file),passes,args.roads)
    write(args.output,dict(schema='grade-overlap-review.v1',mine_sha256=sha(mine_file),roads=results))
    for road,result in results.items():
        print(road,result['interval_m'],result['comparison'])


if __name__=='__main__':
    main()

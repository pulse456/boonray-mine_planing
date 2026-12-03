"""Package matched GPS paths and station profiles for the eight road reviews."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from core import Project, read, sha, write
from prepare_vehicle_road_evidence import read_vehicle
from review_vehicle_grade_overlap import support
from vehicle_conditions import road_fingerprint


def profile_rows(stations,passes,relative_to=None):
    values=defaultdict(list)
    for _,way,day,_,s,z in passes:
        s,z=np.asarray(s),np.asarray(z)
        use=(stations>=s[0])&(stations<=s[-1])
        if not use.any():
            continue
        # Keep interpolation local. Avoid bridging long telemetry gaps.
        x=stations[use]
        k=np.searchsorted(s,x,side='right').clip(1,len(s)-1)
        use[np.flatnonzero(use)]=(s[k]-s[k-1])<=22.
        y=np.interp(stations[use],s,z)
        if relative_to is not None:
            y-=np.interp(relative_to,s,z)
        for i,value in zip(np.flatnonzero(use),y):
            values[way,int(i),day].append(float(value))
    by_station=defaultdict(list)
    for (way,index,_),samples in values.items():
        by_station[way,index].append(float(np.median(samples)))
    return {way:[([round(float(q),3) for q in np.quantile(by_station[way,i],[.25,.5,.75])]
                   +[len(by_station[way,i])]) if by_station[way,i] else None
                 for i in range(len(stations))] for way in ('ab','ba')}


def grade_passes(interval,passes,length):
    selected=[]
    for vehicle,way,day,lateral,s,z in support(interval,passes,length):
        a,b=np.interp(interval,s,z)
        grade=100*(b-a)/(interval[1]-interval[0])
        residual=np.asarray(z)-np.asarray(s)*grade/100
        if abs(grade)<=25 and np.median(np.abs(residual-np.median(residual)))<=1.5:
            selected.append((vehicle,way,day,lateral,s,z))
    return selected


def compared_profiles(interval,passes,length):
    stations=np.linspace(*interval,min(121,int(interval[1]-interval[0])+1))
    station_values=np.round(stations,3).tolist()
    rows=grade_passes(interval,passes,length)
    return {'relative':dict(stations=station_values,directions=profile_rows(stations,rows,interval[0])),
            'absolute':dict(stations=station_values,directions=profile_rows(stations,rows))}


def build(project,raw,audit_path,out,workers):
    project=Project(project,recover=False)
    mine_file=project.model_dir()/'mine.json'
    digest=sha(mine_file)
    audit=read(audit_path)
    if audit['mine_sha256']!=digest:
        raise ValueError('高程审核与项目路网不对应')
    mine=read(mine_file)
    roads={r['id']:r for r in mine['roads']}
    inputs=defaultdict(list)
    for path in sorted(raw.rglob('*_data.json')):
        inputs[path.name].append(path)
    if not inputs:
        raise ValueError('没有 GPS 与车载高程档案')
    passes=defaultdict(list)
    traces=defaultdict(list)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs=[(paths,mine_file,i,list(audit['roads']),True) for i,paths in enumerate(inputs.values(),1)]
        for _,_,_,pass_rows,trace_rows in pool.map(read_vehicle,jobs):
            for rid,rows in pass_rows.items():
                passes[rid].extend(rows)
            for rid,rows in trace_rows.items():
                traces[rid].extend(rows)
    result={}
    for rid,reference in audit['roads'].items():
        length=reference['length_m']
        approved=reference['approved_local']
        short=next((r for r in reference['diagnostic_only'] if r['section']=='short_overlap'),None)
        comparison=approved or (dict(interval_m=reference['interval_m'],**reference['comparison'])
                                if reference['interval_m'] else short)
        interval=comparison['interval_m'] if comparison else None
        dated={way:sorted({day for _,w,day,_ in traces[rid] if w==way}) for way in ('ab','ba')}
        absolute=np.linspace(0.,length,min(161,int(length)+1))
        profiles={'absolute':dict(stations=np.round(absolute,3).tolist(),directions=profile_rows(absolute,passes[rid]))}
        if interval:
            profiles['relative']=compared_profiles(interval,passes[rid],length)['relative']
        subprofiles={row['section']:compared_profiles(row['interval_m'],passes[rid],length)
                     for row in reference['diagnostic_only'] if row['section']!='short_overlap'}
        result[rid]=dict(fingerprint=road_fingerprint(roads[rid]),audit=reference,
                         traces=traces[rid],dates=dated,profiles=profiles,subprofiles=subprofiles,comparison=comparison)
        print(rid,len(traces[rid]),{key:len(values) for key,values in dated.items()},flush=True)
    write(out,dict(schema='vehicle-grade-trace-view.v1',mine_sha256=digest,
                   origin_lonlat=mine['metadata']['origin_lonlat'],
                   earth_radius_m=mine['metadata']['earth_radius_m'],roads=result))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('raw',type=Path)
    parser.add_argument('audit',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--workers',type=int,default=5)
    args=parser.parse_args()
    build(args.project,args.raw,args.audit,args.output,args.workers)

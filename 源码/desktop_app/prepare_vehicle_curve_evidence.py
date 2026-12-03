"""Build display-only vehicle curve evidence from the complete GPS/SOC exports."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from core import Project, read, sha, write
from prepare_vehicle_road_evidence import CURVE_WINDOWS, read_vehicle
from vehicle_conditions import road_fingerprint


def summarize_speed(days, window):
    passes=[v for _,samples in days for v,_ in samples[0]]
    if len(passes)<4 or len(days)<2:
        return None
    q1,median,q3=np.quantile(passes,[.25,.5,.75])
    margin=max(5.,.3*median,3*(q3-q1))
    retained=[v for v in passes if q1-margin<=v<=q3+margin]
    # Only discard isolated extremes. Preserve distributions with substantial secondary modes.
    if len(passes)<12 or len(days)<3 or len(retained)<.9*len(passes):
        retained=passes
    daily=[]
    for day,samples in days:
        speeds=[v for v,_ in samples[0] if retained is passes or q1-margin<=v<=q3+margin]
        if speeds:
            daily.append(dict(date=day,n=len(speeds),median=round(float(np.median(speeds)),3)))
    if len(daily)<2:
        return None
    quantiles=np.quantile(retained,[.25,.5,.75]).round(3).tolist()
    return dict(window=window,n=len(retained),days=len(daily),q=quantiles,
                removed=len(passes)-len(retained),daily=daily)


def summarize_soc(days, window):
    daily=[]
    for day,samples in days:
        if not samples[1]:
            continue
        distance,drop=(sum(values) for values in zip(*samples[1]))
        daily.append(dict(date=day,n=len(samples[1]),metres=round(distance,2),drop_pp=round(drop,5)))
    return dict(window=window,daily=daily)


def build(project_file, raw, output, workers):
    project=Project(project_file,recover=False)
    mine_file=project.model_dir()/'mine.json'
    raw_files=defaultdict(list)
    for path in sorted(raw.rglob('*_data.json')):
        raw_files[path.name].append(path)
    if not raw_files:
        raise ValueError('没有找到车辆遥测导出文件')
    batches=defaultdict(dict)
    counts=Counter()
    jobs=[(paths,mine_file,i,(),False,True) for i,paths in enumerate(raw_files.values(),1)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for road_days,_,stats,_,_,windows in pool.map(read_vehicle,jobs):
            counts.update(stats)
            for (road,way,state,day,window),parts in windows.items():
                cell=batches[road,way,state,window].setdefault(day,[[],[]])
                cell[0].extend(parts[0])
                cell[1].extend(parts[1])
            for (road,way,state,day),parts in road_days.items():
                cell=batches[road,way,state,'matched'].setdefault(day,[[],[]])
                cell[0].extend(parts[0])
                cell[1].extend(parts[1])
    fingerprints={r['id']:road_fingerprint(r) for r in read(mine_file)['roads']}
    roads={}
    for (road,way,state,window),days in sorted(batches.items()):
        daily=sorted(days.items())
        speed=summarize_speed(daily,window)
        soc=summarize_soc(daily,window)
        if speed or soc['daily']:
            target=roads.setdefault(road,{'fingerprint':fingerprints[road],'directions':{}})
            target['directions'].setdefault(way,{}).setdefault(state,{})[window]=dict(speed=speed,soc=soc)
    dates=sorted({day for days in batches.values() for day in days})
    write(output,dict(schema='vehicle-curve-evidence.v1',mine_sha256=sha(mine_file),
                      vehicles=len(raw_files),files=sum(map(len,raw_files.values())),counts=dict(counts),
                      windows=CURVE_WINDOWS,date_range=[dates[0],dates[-1]],roads=roads))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('raw',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--workers',type=int,default=6)
    args=parser.parse_args()
    build(args.project,args.raw,args.output,args.workers)

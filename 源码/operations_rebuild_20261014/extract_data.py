"""Single targeted pass over mine GPS tasks, with multiscale geometry and provenance."""
from pathlib import Path
import sys,json,gzip,math,time,hashlib
from collections import Counter,defaultdict
from datetime import datetime
import numpy as np
from scipy.spatial import cKDTree

W=Path(__file__).resolve().parent
REPO=W.parent
TASK=REPO/'real_mine_reconstruction'
sys.path.insert(0,str(TASK))
from src.stream_json import iter_json_array

RAW=Path(r'C:\Users\pulse\Desktop\作业\课题组作业\伯镭矿车优化\boonray')
M=111320.0

def stamp(s):
    return datetime.fromisoformat(s).timestamp()

def slices50(lanes):
    out=[]
    for lane in lanes:
        pts=lane['points'];uid=str(lane.get('uid') or lane.get('name'));seq=0
        if len(pts)<2:continue
        start=dict(pts[0]);cursor=dict(start);remain=50.;arc=0.
        for target in pts[1:]:
            while True:
                lat=(cursor['y']+target['y'])/2
                dx=(target['x']-cursor['x'])*M*math.cos(math.radians(lat));dy=(target['y']-cursor['y'])*M
                length=math.hypot(dx,dy)
                if length<1e-6:cursor=dict(target);break
                if length+1e-8>=remain:
                    ratio=remain/length;cut={k:float(cursor.get(k,0))+(float(target.get(k,0))-float(cursor.get(k,0)))*ratio for k in ('x','y','z')}
                    arc+=remain
                    out.append(dict(segment_id=f'{uid}_F{seq:05d}',lane_uid=uid,distance_m=arc,
                                    x1=start['x'],y1=start['y'],z1=start.get('z'),x2=cut['x'],y2=cut['y'],z2=cut.get('z')))
                    seq+=1;start=dict(cut);cursor=dict(cut);remain=50.;arc=0.
                else:arc+=length;remain-=length;cursor=dict(target);break
        if arc>1.:
            out.append(dict(segment_id=f'{uid}_F{seq:05d}',lane_uid=uid,distance_m=arc,
                            x1=start['x'],y1=start['y'],z1=start.get('z'),x2=cursor['x'],y2=cursor['y'],z2=cursor.get('z')))
    return out

class Matcher:
    def __init__(self,rows,lat):
        self.rows=rows;self.lat=lat;self.mx=M*math.cos(math.radians(lat))
        self.a=np.array([[r['x1']*self.mx,r['y1']*M] for r in rows]);self.b=np.array([[r['x2']*self.mx,r['y2']*M] for r in rows])
        self.v=self.b-self.a;self.vv=np.maximum(np.sum(self.v**2,axis=1),1e-12)
        self.tree=cKDTree((self.a+self.b)/2)
        self.radius=25+np.max(np.sqrt(self.vv))/2+1
    def match(self,xy):
        candidates=self.tree.query_ball_point(xy,self.radius)
        result=[]
        for p,ids in zip(xy,candidates):
            if not ids:result.append((-1,0.));continue
            ids=np.array(ids);a=self.a[ids];v=self.v[ids]
            ratio=np.clip(np.sum((p-a)*v,axis=1)/self.vv[ids],0,1)
            dd=np.sum((p-a-ratio[:,None]*v)**2,axis=1);j=int(np.argmin(dd))
            result.append((int(ids[j]),float(ratio[j])) if dd[j]<=25**2 else (-1,0.))
        return result

def main():
    out=W/'data';out.mkdir(exist_ok=True)
    segments=json.loads((TASK/'outputs/real_road_segments.json').read_text(encoding='utf8'))['segments']
    lanes=json.loads((TASK/'outputs/real_lanes.json').read_text(encoding='utf8'))['lanes']
    rows50=slices50(lanes)
    lat=float(np.mean([r['y1'] for r in segments]));matchers={'30':Matcher(segments,lat),'50':Matcher(rows50,lat)}
    for scale,rows in [('30',segments),('50',rows50)]:
        (out/f'slices_{scale}.json').write_text(json.dumps({'scale_m':int(scale),'segments':rows},ensure_ascii=False),encoding='utf8')
    paths=sorted((RAW/'gps_data(1)'/'gps_data').glob('*.json'))+sorted((RAW/'gps_data(1)'/'批量下载-车辆数据6.14-7.8等10个文件'/'车辆数据6.14-7.8').glob('*.json'))
    counter=Counter();socsteps=Counter();odosteps=Counter();seen=set();dates=set();vehicles=set();files=[]
    profile=defaultdict(list);started=time.time()
    with gzip.open(out/'task_records.jsonl.gz','wt',encoding='utf8') as sink:
        for path in paths:
            count=0
            for task in iter_json_array(path):
                key=(task.get('sn'),task.get('task_id'))
                if key in seen:counter['duplicate_tasks']+=1;continue
                seen.add(key);counter['tasks']+=1;count+=1
                pts=task.get('rt_message') or [];counter['raw_points']+=len(pts)
                try:start=stamp(task['actual_start_time']);end=stamp(task['actual_end_time'])
                except (ValueError,TypeError,KeyError):counter['invalid_task_time']+=1;continue
                valid=[]
                for p in pts:
                    try:
                        ts=stamp(p['received_at']);lon=float(p['longitude']);la=float(p['latitude']);soc=float(p['soc'])
                        speed=float(p.get('speed') or 0)
                        if not(start-1<=ts<=end+1 and 0<=soc<=100 and 80<lon<100 and 40<la<50):continue
                        alt=p.get('altitude');odo=p.get('odometer')
                        valid.append((ts,lon,la,soc,speed,float(alt) if alt is not None else None,float(odo) if odo is not None else None))
                    except (ValueError,TypeError,KeyError):continue
                valid.sort(key=lambda p:p[0]);valid=list({p[0]:p for p in valid}.values())
                if len(valid)<2 or end<=start:counter['too_few_points']+=1;continue
                date=task['actual_start_time'][:10];dates.add(date);vehicles.add(str(task.get('sn')))
                for a,b in zip(valid,valid[1:]):
                    socsteps[round(abs(b[3]-a[3]),3)]+=1
                    if a[6] is not None and b[6] is not None:odosteps[round(abs(b[6]-a[6]),6)]+=1
                gap=max(b[0]-a[0] for a,b in zip(valid,valid[1:]));reset=any(b[3]-a[3]>10 for a,b in zip(valid,valid[1:]))
                picked=[valid[0]];last=valid[0][0]
                for p in valid[1:-1]:
                    if p[0]-last>=10:picked.append(p);last=p[0]
                if picked[-1]!=valid[-1]:picked.append(valid[-1])
                xy=np.array([[p[1]*matchers['30'].mx,p[2]*M] for p in picked])
                matches={s:m.match(xy) for s,m in matchers.items()}
                hist={s:defaultdict(float) for s in matchers};travel=0.;matched_distance={s:0. for s in matchers};stop=0.;jump=False;windows=[]
                winhist={s:defaultdict(float) for s in matchers};winstart=picked[0];winlen=0.;window_stop=0.
                for j,(a,b) in enumerate(zip(picked,picked[1:]),1):
                    dt=b[0]-a[0];motion=xy[j]-xy[j-1];distance=float(np.linalg.norm(motion))
                    moving=max(a[4],b[4])>=.5
                    if dt<=0:continue
                    if dt>60 or distance/dt>25:jump=True;continue
                    if not moving:stop+=dt/60;window_stop+=dt/60;continue
                    travel+=distance/1000;winlen+=distance/1000
                    for scale,matcher in matchers.items():
                        idx,ratio=matches[scale][j]
                        if idx<0:continue
                        row=matcher.rows[idx];direction='ab' if float(motion@matcher.v[idx])>=0 else 'ba'
                        hkey=f'{row["segment_id"]}|{direction}';hist[scale][hkey]+=distance/1000;winhist[scale][hkey]+=distance/1000
                        matched_distance[scale]+=distance/1000
                        if b[5] is not None:profile[(date,scale,str(row['segment_id']))].append(b[5])
                    if winlen>=.5:
                        windows.append({'distance_km':winlen,'soc_delta_pct':winstart[3]-b[3],
                                        'duration_min':(b[0]-winstart[0])/60,'stop_min':window_stop,
                                        'hist':{s:dict(h) for s,h in winhist.items()}})
                        winhist={s:defaultdict(float) for s in matchers};winstart=b;winlen=0.;window_stop=0.
                coverage=(valid[-1][0]-valid[0][0])/(end-start)
                odo=valid[-1][6]-valid[0][6] if valid[0][6] is not None and valid[-1][6] is not None else None
                reasons=[]
                if coverage<.9 or valid[0][0]-start>60 or end-valid[-1][0]>60:reasons.append('boundary_coverage')
                if gap>60 or jump:reasons.append('trajectory_gap_or_jump')
                if reset:reasons.append('soc_service_reset')
                if travel<.5:reasons.append('short_distance')
                if travel and min(matched_distance.values())/travel<.8:reasons.append('map_coverage')
                if odo is None or odo<=0 or (travel>0 and not .5<=odo/travel<=2):reasons.append('odometer_inconsistency')
                typ=str(task.get('task_type_id'));payload='loaded' if typ=='102' else 'empty' if typ in {'101','103','104'} else 'unknown'
                if typ not in {'101','102'}:reasons.append('non_haul_task')
                record={'task_id':str(task['task_id']),'vehicle':str(task.get('sn')),'task_type_id':typ,'payload_state':payload,
                        'date':date,'start_time':task['actual_start_time'],'end_time':task['actual_end_time'],
                        'duration_min':(end-start)/60,'observed_duration_min':(valid[-1][0]-valid[0][0])/60,
                        'point_count':len(pts),'valid_points':len(valid),'span_ratio':coverage,'max_gap_seconds':gap,
                        'distance_km':travel,'odometer_delta':odo,'soc_delta_pct':valid[0][3]-valid[-1][3],
                        'initial_soc_pct':valid[0][3],'stop_min':stop,'hist':{s:dict(h) for s,h in hist.items()},
                        'matched_fraction':{s:matched_distance[s]/max(travel,1e-9) for s in hist},
                        'quality_reasons':reasons,'valid_for_model':not reasons,'windows':windows if not reasons else [],
                        'raw_file':str(path),'payload_source':'task_type_spatial_inference','vehicle_type_source':'R145 family inferred from serial; nominal configurations separate'}
                sink.write(json.dumps(record,ensure_ascii=False)+'\n')
                for reason in reasons:counter['reject_'+reason]+=1
                if not reasons:counter['valid_model_tasks']+=1;counter['valid_model_windows']+=len(windows)
                if counter['tasks']%500==0:print(json.dumps({'tasks':counter['tasks'],'valid':counter['valid_model_tasks'],'seconds':round(time.time()-started)},ensure_ascii=False),flush=True)
            files.append({'path':str(path),'bytes':path.stat().st_size,'mtime_ns':path.stat().st_mtime_ns,'tasks_unique':count})
            print('finished '+path.name,flush=True)
    # Median profiles are kept per date to enforce training-only road calibration later.
    rows=[{'date':date,'scale':scale,'segment_id':sid,'altitude_median':float(np.median(v)),'count':len(v)} for (date,scale,sid),v in profile.items()]
    (out/'altitude_profiles_by_date.json').write_text(json.dumps(rows,ensure_ascii=False),encoding='utf8')
    meta={'schema':'mine-task-slice.v1','counts':dict(counter),'dates':sorted(dates),'vehicles':sorted(vehicles),
          'raw_files':files,'soc_step_frequency':socsteps.most_common(10),'odometer_step_frequency':odosteps.most_common(10),
          'slices':{'30':len(segments),'50':len(rows50)},'elapsed_seconds':time.time()-started,
          'protocol':{'map_distance_m':25,'sample_seconds':10,'min_interval_km':.5,'max_gap_seconds':60,
                      'min_task_span_ratio':.9,'endpoint_tolerance_seconds':60,'min_matched_distance_ratio':.8,
                      'odometer_to_gps_ratio':[.5,2.],'soc_service_jump_pct':10}}
    (out/'extraction_summary.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(meta['counts'],ensure_ascii=False),flush=True)

if __name__=='__main__':main()

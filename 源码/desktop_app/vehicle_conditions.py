"""Directed-road condition groups and estimates used by the vehicle workspace."""
import ast
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from math import atan, cos, isfinite, sin

import numpy as np

from core import ASSETS, read
from operations import road_directions
from vehicle_load import BATTERY_KWH, BOX_M3, CURB_T, PAYLOAD_T
from vehicle_curve_calibration import (STATES, attach_curve_evidence, curve_speed_references,
                                       has_curve_soc)

DEFAULT = dict(curb_t=CURB_T, payload_t=PAYLOAD_T, box_m3=BOX_M3,
               battery_kwh=BATTERY_KWH, speed_kmh=45.)
LIMITS = dict(curb_t=(1, 500), payload_t=(1, 500), box_m3=(1, 300),
              battery_kwh=(1, 5000), speed_kmh=(1, 100))
PROFILE_FILE = 'profiles/dn145_conditions.json'


def road_fingerprint(road):
    coordinates=[[round(x,7) for x in point] for point in road['geometry_lonlat']]
    return sha256(json.dumps(coordinates,separators=(',',':')).encode()).hexdigest()


def validate_profile(profile):
    result = {}
    for key, (low, high) in LIMITS.items():
        value = profile.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise ValueError(f'车辆属性 {key} 应在 {low} 至 {high} 之间')
        result[key] = float(value)
    return result


@lru_cache(maxsize=1)
def physical_parameters():
    source = (ASSETS/'traffic_v5/research_traffic_tyre_followup_20261118/frozen_network.py')
    for node in ast.parse(source.read_text(encoding='utf-8')).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id=='PARAM' for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError('缺少交通物理模型的参数')


@lru_cache(maxsize=1)
def historical_evidence():
    path=ASSETS/'vehicle_road_evidence.json'
    if not path.is_file():
        return {}
    index=read(path)
    roads=index['roads']
    local=ASSETS/'vehicle_grade_overlap.json'
    if local.is_file():
        audit=read(local)
        if audit['mine_sha256']==index['mine_sha256']:
            for key,row in audit['roads'].items():
                if key in roads and row.get('approved_local'):
                    roads[key]['overlap_grade']=row['approved_local']
    return roads


def directed_roads(mine, query, evidence=None):
    roads = {r['id']: r for r in mine['roads']}
    allowed = road_directions(mine)
    samples = {(r['segment_id'],r['direction'],r['payload_state']):r for r in query['rows'] if r['truck_type']=='dn145'}
    evidence=evidence or {}
    groups = defaultdict(list)
    segmented={s['road_id'] for s in mine['segments']}
    for segment in mine['segments']:
        rid=segment['road_id']; sid=segment['segment_id']
        metres=segment['distance_m']
        if not isfinite(metres) or metres<=0:
            continue
        for way in ('ab','ba'):
            direction=segment.get('direction') or 'both'
            if direction not in (way,'both','both_assumed','bidirectional') or allowed[rid] not in (way,'both'):
                continue
            rows=[samples.get((sid,way,state)) for state in STATES]
            grade=segment.get(f'grade_{way}_pct')
            valid=grade is not None and isfinite(grade)
            groups[rid,way].append((metres,grade if valid else 0.,rows,valid,segment.get('fraction_start',0.)))
    for rid,road in roads.items():
        for way in ('ab','ba'):
            if allowed[rid] in (way,'both') and road['length_m']>0 and rid not in segmented:
                groups[rid,way]=[(road['length_m'],0.,[None,None],False,0.)]
    result=[]
    for (rid,way), parts in sorted(groups.items()):
        distance=sum(part[0] for part in parts)
        road=roads[rid]
        history=evidence.get(rid,{})
        if history and road_fingerprint(road)!=history['fingerprint']:
            history={}
        query_rows=[r for _,_,rows,_,_ in parts for r in rows if r]
        grade_sources={r.get('grade_source') or 'unknown' for r in query_rows}
        if not all(part[3] for part in parts):
            grade_sources.add('assumed_flat')
        map_grade=sum(d*g for d,g,*_ in parts)/distance
        grade_evidence=history.get('elevation_grade')
        overlap=history.get('overlap_grade') if grade_sources=={'constrained_simulated_not_surveyed'} else None
        # GPS supplies a road-scale slope, not a surveyed profile for each slice.
        # Leave explicitly edited terrain alone and only replace scenario grades.
        use_gps=bool(grade_evidence and grade_evidence['verified']
                     and grade_sources=={'constrained_simulated_not_surveyed'})
        gps_grade=((overlap or grade_evidence)['ab_median_pct']*(1 if way=='ab' else -1)
                   if overlap or grade_evidence else None)
        grade=gps_grade if use_gps else map_grade
        profile=[(d,grade if use_gps else g) for d,g,*_ in parts]
        if overlap:
            start,end=overlap['interval_m']
            profile=[]
            offset=0.
            for d,g,*_ in sorted(parts,key=lambda part:part[4]):
                covered=max(0.,min(end,offset+d)-max(start,offset))
                if covered:
                    profile.append((covered,gps_grade))
                if d-covered>1e-8:
                    profile.append((d-covered,g))
                offset+=d
            grade=sum(d*g for d,g in profile)/distance
            use_gps=True
        speed=[];socs=[]
        for j in range(len(STATES)):
            cells=[part[2][j] for part in parts]
            complete=all(r and isfinite(r['travel_time_min']) and r['travel_time_min']>0 for r in cells)
            speed.append(.06*distance/sum(r['travel_time_min'] for r in cells) if complete else None)
            socs.append(sum(r['soc_delta_pct'] for r in cells) if all(r and isfinite(r['soc_delta_pct']) for r in cells) else None)
        result.append(dict(road=rid,way=way,key=f'{rid} / {way.upper()}',length_m=distance,
            grade_pct=grade,map_grade_pct=map_grade,profile=profile,
            gps_grade_pct=gps_grade,gps_grade_used=use_gps,grade_evidence=grade_evidence,
            grade_overlap=overlap,
            speed_kmh=speed,soc_pp=socs,sources=sorted({r['source'] for r in query_rows}),
            grade_sources=sorted(grade_sources or {'unknown'}),
            observed=history.get('directions',{}).get(way,{}),
            geometry=road['geometry_lonlat'] if way=='ab' else list(reversed(road['geometry_lonlat']))))
    for j in range(len(STATES)):
        donors=[(r['grade_pct'],r['speed_kmh'][j]) for r in result if r['speed_kmh'][j] is not None]
        for road in result:
            if road['speed_kmh'][j] is None:
                nearby=sorted(donors,key=lambda x:abs(x[0]-road['grade_pct']))[:7]
                road['speed_kmh'][j]=float(np.median([v for _,v in nearby])) if nearby else (20.,15.)[j]
                source='grade_speed_fallback' if nearby else 'default_speed_fallback'
                if source not in road['sources']:
                    road['sources'].append(source)
    return result


@lru_cache(maxsize=1)
def curve_evidence():
    path=ASSETS/'vehicle_curve_evidence.json'
    return read(path)['roads'] if path.is_file() else {}


def cluster_roads(roads):
    """Keep the fast near-level class confined to measured travel on near-level roads."""
    measured={}
    for road in roads:
        speeds=[r['kmh'] for r in road['group_speed'] if r['source']=='observed']
        if speeds and abs(road['grade_pct'])<=2 and 'assumed_flat' not in road['grade_sources']:
            measured[road['key']]=float(np.mean(speeds))
    # The two speed bands require at least five observed directions each.
    samples=np.array(sorted(measured.values()))
    gaps=[i for i in range(5,len(samples)-4) if samples[i-1]<samples[i]]
    cutoff=float('inf')
    if gaps:
        i=min(gaps,key=lambda j: j*samples[:j].var()+(len(samples)-j)*samples[j:].var())
        cutoff=float((samples[i-1]+samples[i])/2)
    partitions=defaultdict(list)
    for road in roads:
        grade=road['grade_pct']
        if grade<-3:
            code='G01'
        elif grade>=6:
            code='G05'
        elif grade>2:
            code='G04'
        elif measured.get(road['key'],-1)>cutoff:
            code='G03'
        else:
            code='G02'
        partitions[code].append(road)
    result=[]
    for code,members in sorted(partitions.items()):
        grades=[r['grade_pct'] for r in members]
        speeds=np.array([[ref['kmh'] for ref in r['group_speed']] for r in members])
        grade_mean=float(np.mean(grades))
        medians=np.median(speeds,axis=0)
        def rank(road):
            measured=sum(ref['source']=='observed' for ref in road['group_speed'])
            grade_gap=abs(road['grade_pct']-grade_mean)
            speed_gap=sum(abs(ref['kmh']-mid) for ref,mid in zip(road['group_speed'],medians))
            return (grade_gap>3, not has_curve_soc(road), -measured,
                    grade_gap+speed_gap/5, -road['length_m'],road['key'])
        result.append(dict(code=code,grade_pct=grade_mean,grade_min_pct=float(min(grades)),
                           grade_max_pct=float(max(grades)),median_speed_kmh=medians.tolist(),
                           roads=sorted(members,key=rank)))
    return result


def load_groups(project, mine):
    folder=project.model_dir(project.current_revision)
    roads=directed_roads(mine,read(folder/'query_joint_shrinkage_100.json'),historical_evidence())
    observations=curve_evidence()
    fingerprints={road['id']:road_fingerprint(road) for road in mine['roads']}
    for road in roads:
        record=observations.get(road['road'],{})
        matched=record.get('fingerprint')==fingerprints[road['road']]
        attach_curve_evidence(road,record['directions'].get(road['way'],{}) if matched else {})
    if roads:
        curve_speed_references(roads)
    for road in roads:
        road['energy_adjustment']=energy_adjustment(road)
    return cluster_roads(roads)


def effective_payload(profile, material):
    density=physical_parameters()['bulk_density_t_m3'].get(material)
    return min(profile['payload_t'],profile['box_m3']*density) if density else profile['payload_t']


def speed_anchors(road, use_history=True):
    if use_history and 'group_speed' in road:
        refs=road['group_speed']
        return [ref['kmh'] for ref in refs],[state for state,ref in zip(STATES,refs) if ref['source']=='observed']
    return list(road['speed_kmh']),[]


def longitudinal_resistance(grade,rolling):
    theta=atan(grade/100)
    return 9.81*(rolling*cos(theta)+sin(theta))


def energy_adjustment(road):
    """Shrink local SOC intensity residuals towards the physics model."""
    shifts=[0.,0.]
    supported=[]
    if not road.get('curve_observed'):
        return shifts,supported
    anchors,_=speed_anchors(road)
    baseline=[physical_estimate(road,DEFAULT,i*DEFAULT['payload_t'],anchors)['kwh_km'] for i in range(2)]
    traction_only=all(longitudinal_resistance(grade,physical_parameters()['rolling'])>0
                      for _,grade in road['profile'])
    for i,state in enumerate(STATES):
        cell=road['curve_observed'][state]['soc']
        if not cell or cell['weight']<=0.:
            continue
        rate=10*DEFAULT['battery_kwh']*cell['drop_pp']/cell['metres']
        observed=max(0.,rate) if traction_only else rate
        shifts[i]=cell['weight']*(observed-baseline[i])
        supported.append(state)
    return shifts,supported


def estimate(road, profile, load_t, use_history=True, use_soc=True):
    anchors,_=speed_anchors(road,use_history)
    result=physical_estimate(road,profile,load_t,anchors)
    shifts,states=road.get('energy_adjustment',([0.,0.],[]))
    if states and use_history and use_soc:
        fraction=load_t/profile['payload_t']
        # The historical evidence pertains to the reference vehicle. Give it
        # less influence when the configured vehicle mass differs substantially.
        reference_mass=DEFAULT['curb_t']+fraction*DEFAULT['payload_t']
        mass=profile['curb_t']+load_t
        relevance=min(reference_mass,mass)/max(reference_mass,mass)
        delta=relevance*((1-fraction)*shifts[0]+fraction*shifts[1])
        energy=result['energy_kwh']+delta*road['length_m']/1000
        p=physical_parameters()
        duration_h=result['travel_min']/60
        lower=(p['aux_kw']-p['regen_battery_power_kw'])*duration_h
        if all(longitudinal_resistance(grade,p['rolling'])>0 for _,grade in road['profile']):
            lower=0.
        upper=(p['power_kw']/p['traction_efficiency']+p['aux_kw'])*duration_h
        energy=max(lower,min(upper,energy))
        result.update(energy_kwh=energy,kwh_km=1000*energy/road['length_m'],
                      soc_pp=100*energy/profile['battery_kwh'])
    return result


def physical_estimate(road, profile, load_t, anchors):
    p=physical_parameters()
    mass=(profile['curb_t']+load_t)*1000
    f=load_t/profile['payload_t']
    empty,loaded=(min(profile['speed_kmh'],v)/3.6 for v in anchors)
    # Inverting tractive power gives a curved mass–speed response on climbs.
    # Negative effective grades use a pace blend because braking is a separate
    # regime and regenerative power is not the truck's total braking capacity.
    pace_target=1/((1-f)/empty+f/loaded)
    rated_limit=p['power_kw']*1000
    drag=.5*p['air_kg_m3']*p['CdA_m2']
    nominal=longitudinal_resistance(road['grade_pct'],p['rolling'])
    empty_power=(DEFAULT['curb_t']*1000*nominal+drag*empty**2)*empty
    loaded_power=((DEFAULT['curb_t']+DEFAULT['payload_t'])*1000*nominal+drag*loaded**2)*loaded
    reference=(1-f)*empty_power+f*loaded_power
    time_s=energy=0.
    for length,grade in road['profile']:
        gravity=mass*longitudinal_resistance(grade,p['rolling'])
        traction=gravity>0 and nominal>0
        limit=min(rated_limit,reference) if traction else rated_limit
        speed=profile['speed_kmh']/3.6 if traction else pace_target
        if (gravity+drag*speed**2)*speed>limit:
            lo,hi=0.,speed
            for _ in range(24):
                mid=(lo+hi)/2
                if (gravity+drag*mid**2)*mid>limit:
                    hi=mid
                else:
                    lo=mid
            speed=(lo+hi)/2
        speed=max(speed,.1)
        duration=length/speed
        work=(gravity+drag*speed**2)*length/3_600_000
        energy+=work/p['traction_efficiency'] if work>=0 else -min(
            -work*p['regen_efficiency'],p['regen_battery_power_kw']*duration/3600)
        energy+=p['aux_kw']*duration/3600
        time_s+=duration
    length=road['length_m']
    return dict(load_t=load_t,speed_kmh=3.6*length/time_s,energy_kwh=energy,kwh_km=energy/(length/1000),
                soc_pp=100*energy/profile['battery_kwh'],travel_min=time_s/60)

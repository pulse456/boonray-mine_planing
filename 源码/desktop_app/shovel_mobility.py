"""Bounded, seeded working-face shifts for optional SS-AMBC scenarios."""
from hashlib import sha256
from math import isclose, isfinite
import random

from mine_editor import point_at
from terrain_model import road_elevation


KEY = 'shovel_mobility_m_per_day'
DEFAULT_RATE = 40
MAX_RATE = 150
MODEL = 'local-shovel-reposition.v1'


def scenario_rate(scenario):
    rate=scenario.get(KEY,0)
    if isinstance(rate,bool) or not isinstance(rate,(float,int)) or not isfinite(rate) or not 0<=rate<=MAX_RATE:
        raise ValueError(f'电铲移位的参考日幅度应在 0 至 {MAX_RATE} 米之间')
    return float(rate)


def make_schedule(mine, active, seed, shift_min, rate):
    """Plan each local move in advance on the current road centreline."""
    if not rate:
        return {}
    roads={road['id']:road for road in mine['roads']}
    schedule={}
    active=set(active)
    for facility in mine['facilities']:
        fid=facility['id']
        if fid not in active or not facility['type'].endswith('_shovel'):
            continue
        road=roads.get(facility.get('road_id'))
        at=facility.get('road_fraction')
        if not road or road.get('blocked') or road.get('direction')=='closed' or at is None:
            continue
        length=road['length_m']
        if length<=0 or not 0<=at<=1:
            continue
        token=sha256(f'{MODEL}:{seed}:{fid}'.encode()).digest()
        rng=random.Random(int.from_bytes(token[:8],'big'))
        sign=rng.choice((-1,1)) if .25<=at<=.75 else (1 if at<.5 else -1)
        distance=min(rate*shift_min/1440*rng.uniform(.65,1.35),length*(1-at if sign>0 else at))
        if distance<.4 or shift_min<30:
            continue
        cadence=rng.uniform(200,340)
        count=max(1,round(shift_min/cadence))
        weights=[rng.uniform(.7,1.3) for _ in range(count)]
        parts=[]
        for index,weight in enumerate(weights):
            metres=distance*weight/sum(weights)
            start=shift_min*(index+rng.uniform(.22,.67))/count
            speed=rng.uniform(12,28)
            setup=rng.uniform(.8,1.8)
            finish=start+metres/speed+setup
            if finish>=shift_min:
                continue
            end_at=min(1.,max(0.,at+sign*metres/length))
            parts.append(dict(start_min=start,end_min=finish,from_fraction=at,to_fraction=end_at,
                              distance_m=abs(end_at-at)*length,speed_m_min=speed,setup_min=setup))
            at=end_at
        if parts:
            schedule[fid]=dict(road_id=road['id'],road_length_m=length,moves=parts)
    return schedule


def available_start(moves, start, duration):
    for move in moves:
        if start >= move['end_min']:
            continue
        if start+duration <= move['start_min']:
            break
        start=move['end_min']
    return start


def position(motion, road, time_min):
    """Interpolate a crawler only while driving. Setup completes at the new point."""
    moves=motion['moves']
    fraction=moves[0]['from_fraction']
    cumulative=0.
    active=False
    for move in moves:
        if time_min<move['start_min']:
            break
        part=min(1.,(time_min-move['start_min'])*move['speed_m_min']/max(move['distance_m'],1e-9))
        fraction=move['from_fraction']+part*(move['to_fraction']-move['from_fraction'])
        cumulative+=part*move['distance_m']
        if time_min<move['end_min']:
            active=True
            break
    xy=point_at(road['points_m'],fraction)
    return xy,road_elevation(road,fraction),cumulative,active


def shift_audit(log):
    schedule=log.get('scenario',{}).get('shovel_motion')
    if schedule is None:
        return []
    issues=[]
    shift=log['shift_min']
    allowed=set(log['scenario'].get('service_baselines',{}))
    for fid,plan in schedule.items():
        end=0.; last=None
        for move in plan['moves']:
            a=move['from_fraction'];b=move['to_fraction'];start=move['start_min']
            distance=abs(b-a)*plan['road_length_m']
            if (fid not in allowed or not 0<=a<=1 or not 0<=b<=1 or last is not None and not isclose(last,a)
                    or not 0<=end<=start<move['end_min']<=shift or not isclose(distance,move['distance_m'])
                    or move['speed_m_min']<=0 or not isclose(move['end_min']-start,move['setup_min']+distance/move['speed_m_min'])):
                issues.append(dict(kind='shovel_motion_timeline_invalid',resource_id=fid))
            end,last=move['end_min'],b
    for tr in log['trace_segments']:
        if tr['state']!='loading' or tr['target_id'] not in schedule:
            continue
        facility=tr['target_id']
        if any(tr['start'] < move['end_min']-.003 and tr['end'] > move['start_min']+.003
               for move in schedule[facility]['moves']):
            issues.append(dict(kind='loading_during_shovel_move',resource_id=facility,truck_id=tr['truck_id']))
    return issues

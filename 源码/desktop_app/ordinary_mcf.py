"""Run and review the archived ordinary-road ETA-demand controller."""
from collections import Counter
from functools import lru_cache
import sys

from core import ASSETS, read, sha

PRESET='point_demand_mcf'
CONTROL='selective_archive'
LABEL='到铲预测与车流 MCF'
CONTROL_LABEL='选择性等待＋MCF'
ROOT=ASSETS/'traffic_v5'
STUDY=ROOT/'research_ordinary_eta_demand_20261201'
CONFIGURED_RESOURCES=dict(truck_count=100,shift_min=1260,shovel_count=10,station_count=5,
                          battery_packs_per_station=5)


@lru_cache(maxsize=1)
def engine():
    for path,digest in read(ROOT/'ordinary_mcf_manifest.json').items():
        if sha(ROOT/path)!=digest:
            raise ValueError(f'到铲预测研究文件校验失败：{path}')
    sys.path.insert(0,str(STUDY))
    import run_point
    return run_point


def simulate(seed,path):
    engine().simulate(seed,path)


def diagnostics(data):
    hold=sum(z['release_s']-z['ready_s'] for z in data.get('microbatch_hold',[]))/60
    kpi=data['kpi']
    total=hold+sum(kpi[k] for k in ('loading_wait_truck_min','unloading_wait_truck_min',
                                   'swap_wait_truck_min','traffic_wait_truck_min'))
    total+=sum(data.get('launch_schedule_s',{}).values())/60
    home=min((z['soc'] for z in data['vehicles'].values() if z['returned']),default=None)
    return dict(loading_wait=kpi['loading_wait_truck_min'],waiting=total,home_soc=home,
                dispatch_hold=hold,returned=kpi['returned'],slot_diversions=len(data.get('slot_events',[])))


def audit(path,data,mode):
    driver=engine()
    prior=driver.prior
    expected_method=PRESET if mode==PRESET else 'selective'
    if data['method']!=expected_method or data['road_scenario']!='ordinary':
        raise ValueError('回放的道路条件或调度方法与预设不符')
    prior.install_hold_replay()
    evidence=prior.review(path,data)
    checks=Counter(evidence['guard_checks'])
    if data.get('remaining_dispatch'):
        checks['pending_dispatch']+=data['remaining_dispatch']
    if (data['manifest']['blocks'] or data['zone_entries']
            or any(z['narrow'] for z in data['manifest']['traffic_roads'])
            or data['parameters']['uncertainty']['risk_events']):
        checks['ordinary_road_scope']+=1
    if mode==PRESET:
        expected=read(STUDY/'plan.json')['sources']
        if expected['point_slots.py']!=data['study_sha256'] or expected['run_point.py']!=data['entrypoint_sha256']:
            checks['implementation_digest']+=1
        committed={(z['vehicle'],z['time_s'],z['loader'],z['unload']) for z in data['decisions']}
        module=driver.algorithm
        for z in data['slot_events']:
            key=z['vehicle'],z['time_s'],z['target'],z['outlet']
            if (key not in committed or z['target']!=module.TARGET or z['time_s']<module.OPENING_S
                or z['origin'] not in (module.FOCAL,module.LONG)
                or min(z['loading_saving_s'],z['chain_wait_saving_s'])<=0
                or z['completion_gain_s']<module.MIN_CHAIN_GAIN_S):
                checks['loader_slot_commitment']+=1
    evidence['guard_checks']=dict(checks)
    evidence['passed']=evidence['passed'] and not checks
    evidence['checks_scope']+=['ordinary road scope and microbatch hold']
    if mode==PRESET:
        evidence['checks_scope']+=['arrival slot and diversion commitment']
    return evidence

"""DN145 product specification used by new SS-AMBC desktop runs."""
import hashlib
import json
from math import isclose


PROFILE_KEY = 'dn145_load_spec'
SOURCE = 'https://en.boonray.com/p/zccp.html'
CURB_T = 58
GROSS_T = 145
BOX_M3 = 55
BATTERY_KWH = 800
PAYLOAD_T = GROSS_T - CURB_T
PROFILE = 'boonray-dn145-gross145-curb58.v1'
PROFILE_LABEL = f'DN145 · {PAYLOAD_T} t/趟（官网质量差口径）'
LEGACY_LABEL = '历史 SS-AMBC · 100 t/趟（归档设定）'


def label(scenario):
    return PROFILE_LABEL if scenario.get(PROFILE_KEY) == PROFILE else LEGACY_LABEL


def signature_inputs(scenario):
    if PROFILE_KEY not in scenario:
        return {}
    if scenario[PROFILE_KEY] != PROFILE:
        raise ValueError('不支持的 DN145 载重规格版本')
    return dict(profile=PROFILE, payload_t=PAYLOAD_T, curb_t=CURB_T, gross_t=GROSS_T,
                box_m3=BOX_M3, battery_kwh=BATTERY_KWH, source=SOURCE)


def verify_production(log, kpi):
    """Check the rated payload for each trip and reconcile the production totals."""
    totals = {'coal': 0., 'spoil': 0.}
    completed = 0
    for event in log['production_events']:
        if event['truck_type'] != 'dn145' or not isclose(event['payload_t'], PAYLOAD_T):
            raise ValueError('执行回放中的单趟载重不符合 DN145 方案规格')
        if event['time'] <= log['shift_min']:
            totals[event['material']] += event['payload_t']
            completed += 1
    expected = dict(coal_tons=totals['coal'], spoil_tons=totals['spoil'],
                    total_tons=sum(totals.values()), completed_trips=completed)
    if any(not isclose(kpi[key], value) for key, value in expected.items()):
        raise ValueError('运量汇总与 DN145 的逐趟执行记录不一致')


def attach_to_worker(worker, scenario):
    """Select the product-spec profile only for a new run in this worker process."""
    profile = signature_inputs(scenario)
    if not profile:
        return
    original_setup = worker.setup

    def setup(*args, **kwargs):
        engine = original_setup(*args, **kwargs)
        from src.simulator import TRUCK_TYPES
        TRUCK_TYPES['dn145']['payload_t'] = PAYLOAD_T
        identity = dict(parent=engine.table_hash, vehicle=profile)
        engine.table_hash = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        original_run = engine.run

        def run(*args, **kwargs):
            result = original_run(*args, **kwargs)
            log = result['replay_log']
            verify_production(log, result['kpi'])
            log['scenario']['vehicle_load_specification'] = profile
            result['vehicle_load_specification'] = profile
            return result

        engine.run = run
        return engine

    worker.setup = setup

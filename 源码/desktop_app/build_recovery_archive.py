"""Package the audited facility-outage study without running the simulator."""
from math import isclose
from pathlib import Path

from core import ASSETS, read, sha, write


LABELS = {
    'ss_ambc': '原 SS-AMBC',
    'forward_r14': '前瞻 R14',
    'station_calendar': '换电站日历',
    'preventive_review': '日历＋预防换电复核',
}


def build(root):
    protocol = read(root/'experiment_protocol_20261023/protocol.json')
    study = root/'research_swap_recovery_20261201'
    reference = root/'research_facility_incident_20261130'
    plan_file, report_file = study/'design.json', study/'analysis.json'
    plan, report = read(plan_file), read(report_file)
    prior = reference/'design.json'
    reference_plan = read(prior)
    seeds = plan['seeds']
    if (seeds != protocol['paired_seeds'] or plan['resources'] != protocol['resources']
            or plan['noise'] != protocol['joint_noise_spec']
            or sha(prior) != plan['prior_design_sha256']
            or sha(reference/'analysis.json') != plan['prior_analysis_sha256']
            or any(sha(study/Path(name).name) != expected for name, expected in plan['sources'].items())):
        raise ValueError('复运实验与既定比较协议或归档摘要不一致')

    cases = {'normal': [], 'fault': []}
    for method, label in LABELS.items():
        rows = report['rows'][method]
        if [row['seed'] for row in rows] != seeds:
            raise ValueError(f'{method} 缺少配对班次或存在重复班次')
        study_or_reference = reference if method in plan['reference_methods'] else study
        normal_method = method if method in plan['reference_methods'] else 'ss_ambc'
        design_sha = sha(study_or_reference/'design.json')
        records = {arm: [] for arm in cases}
        for row in rows:
            seed = row['seed']
            fault_file = study_or_reference/'runs'/f'{method}_{seed}.json'
            fault = read(fault_file)
            normal_ref = reference_plan['archive'][f'{normal_method}_{seed}']
            normal_file = Path(normal_ref['result'])
            normal = read(normal_file)
            if (fault['design_sha256'] != design_sha or fault['incidents'] != plan['incidents']
                    or fault['parameters']['policy_config_sha256'] != normal['parameters']['policy_config_sha256']
                    or normal_ref['replay_sha256'] != normal['replay_sha256']):
                raise ValueError(f'{method}/{seed} 的停运配置与对照不一致')
            for arm, result, replay in (('fault', fault, Path(fault['replay_file'])),
                                        ('normal', normal, Path(normal_ref['replay']))):
                metric = row[arm]
                kpi, params = result['kpi'], result['parameters']
                passed = result['audit']['passed'] and result.get('outage_audit', {'passed': True})['passed']
                waiting = sum(kpi[key] for key in ('load_queue_min', 'dump_queue_min', 'swap_queue_min', 'dispatch_hold_min'))
                if (params['seed'] != seed or result['case'] != 'mixed' or result['joint_noise_spec'] != plan['noise']
                        or result.get('parent_model_sha256', result['model_sha256']) != plan['parent_model_sha256']
                        or any(params.get(key) != value for key, value in plan['resources'].items())
                        or sha(replay) != result['replay_sha256'] or passed != (metric['audit'] and metric['outage_audit'])
                        or not isclose(waiting, metric['total_wait_truck_min'])
                        or any(kpi[key] != metric[key] for key in ('total_tons', 'coal_tons', 'spoil_tons', 'swap_count'))
                        or kpi['return_count'] != metric['returned']):
                    raise ValueError(f'{arm}/{method}/{seed} 的结果与回放、配置或统计口径不一致')
                records[arm].append(dict(seed=seed, audit=passed, digest=result['replay_sha256'],
                    violations=result['audit']['violation_count'] + len(result.get('outage_audit', {}).get('illegal_service_starts', [])),
                    kpi={**{key: kpi[key] for key in ('total_tons', 'coal_tons', 'spoil_tons', 'swap_count',
                                                     'equivalent_energy_kwh_assumed', 'distance_km_by_type')},
                         'arrival_soc': metric['min_arrival_soc']},
                    diagnostics=dict(loading_wait=metric['queue_load'], swap_wait=metric['queue_swap'],
                                     waiting=waiting, returned=metric['returned'])))
        for arm in cases:
            if arm == 'fault' or method == normal_method:
                cases[arm].append(dict(road=arm, method=method, label=label, records=records[arm]))
    return dict(schema='traffic-dispatch-matrix.v1', resources=plan['resources'], seeds=seeds,
                incidents=plan['incidents'], cells=cases['fault']+cases['normal'], source_sha256=sha(report_file))


if __name__ == '__main__':
    archive = build(Path(__file__).resolve().parents[1])
    write(ASSETS/'study_archive/recovery_matrix.json', archive)
    print({arm: sum(len(cell['records']) for cell in archive['cells'] if cell['road'] == arm)
           for arm in ('fault', 'normal')})

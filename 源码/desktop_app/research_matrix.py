"""Bundle and price archived paired traffic experiments."""
from collections import Counter
from gzip import open as gzip_open
from json import load
from math import isclose
from pathlib import Path
from statistics import mean

from core import ASSETS, evaluate, read, sha, write
from operations import RESOURCE_KEYS, cost_coverage
from ordinary_mcf import LABEL as ETA_LABEL, PRESET as ETA_METHOD, diagnostics as waiting_diagnostics

ASSET = ASSETS / 'study_archive/traffic_dispatch_matrix.json'


def archive_record(run, audit, row, digest, run_file):
    kpi = run['kpi']
    production = {key: kpi[key] for key in ('total_tons', 'coal_tons', 'spoil_tons')}
    if (any(not isclose(actual, row[k]) for k, actual in production.items())
            or not isclose(production['total_tons'], production['coal_tons'] + production['spoil_tons'])
            or audit['passed'] != row['audit_passed']):
        raise ValueError(f'归档摘要、回放审计和运行值不一致：{run_file}')
    violations = Counter()
    for field in ('error_counts', 'followup_checks', 'guard_checks'):
        violations.update(audit.get(field, {}))
    return dict(seed=run['seed'], digest=digest, audit=audit['passed'],
                violations=sum(violations.values()), kpi=dict(
                    **production, swap_count=kpi['swaps'], arrival_soc=kpi['min_swap_arrival_soc'],
                    equivalent_energy_kwh_assumed=kpi['battery_equivalent_kwh'],
                    distance_km_by_type={k: kpi[f'{k}_km'] for k in ('empty', 'loaded')}))


def eta_extension(root, track, resources, noise, seeds, baseline):
    folder=root/'research_ordinary_eta_demand_20261201'
    plan_file,summary_file=folder/'plan.json',folder/'results.json'
    track(plan_file)
    track(summary_file)
    plan,summary=read(plan_file),read(summary_file)
    if (plan['seeds'],plan['resources'],plan['noise'])!=(seeds,resources,noise):
        raise ValueError('到铲预测配对协议不一致')
    for name,digest in plan['sources'].items():
        if track(folder/name)!=digest:
            raise ValueError('到铲预测实现摘要不符')
    base_dir=root/'research_selective_wait_20261130'
    outcome=summary[ETA_METHOD]
    rows={r['seed']:r for r in outcome['rows']}
    if sorted(rows)!=seeds or len(outcome['rows'])!=len(seeds):
        raise ValueError('到铲预测归档缺少配对班次')
    records=[]
    for seed,control in zip(seeds,baseline['records']):
        row=rows[seed]
        stem=f'{ETA_METHOD}_{seed}'
        replay=folder/'runs'/f'{stem}.json.gz'
        review=folder/'replay'/f'{stem}.json'
        old=base_dir/'runs'/f'selective_{seed}.json.gz'
        old_review=base_dir/'replay'/f'selective_{seed}.json'
        digest=track(replay)
        source=plan['original_archive'][str(seed)]
        if (digest!=row['run_sha256'] or track(review)!=row['audit_sha256']
                or track(old)!=source['run_sha256'] or track(old_review)!=source['audit_sha256']
                or control['digest']!=source['run_sha256'] or control['seed']!=seed):
            raise ValueError(f'到铲预测与对照的归档摘要不一致：{seed}')
        with gzip_open(replay,'rt',encoding='utf8') as stream:
            run=load(stream)
        with gzip_open(old,'rt',encoding='utf8') as stream:
            original=load(stream)
        paired_keys=('parameters','manifest','launch_schedule_s','guard_assumptions','stage_settings',
                     'trucks','shift_min','payload_fraction','case','seed','road_scenario')
        if (any(run[k]!=original[k] for k in paired_keys) or run['road_scenario']!='ordinary'
                or run['method']!=ETA_METHOD or run['study_sha256']!=plan['sources']['point_slots.py']
                or run['entrypoint_sha256']!=plan['sources']['run_point.py'] or run['manifest']['blocks']):
            raise ValueError(f'到铲预测和对照的运行条件不相容：{seed}')
        for record,data,reported in ((control,original,next(z for z in summary['selective']['rows'] if z['seed']==seed)),
                                    (None,run,row)):
            diagnostics=waiting_diagnostics(data)
            for key,metric in [('waiting','total_wait_truck_min'),('loading_wait','loading_wait_truck_min'),
                               ('home_soc','min_home_soc'),('returned','returned')]:
                if not isclose(diagnostics[key],reported[metric]):
                    raise ValueError(f'到铲预测等待或安全指标与归档不一致：{seed}')
            if record is not None:
                record['diagnostics']=diagnostics
        record=archive_record(run,read(review),row,digest,replay)
        record['diagnostics']=waiting_diagnostics(run)
        records.append(record)
    return dict(road='ordinary',method=ETA_METHOD,label=ETA_LABEL,
                context='按到铲点预测和预计车流匹配装载时隙，沿用 3 个探索种子。',
                records=records)


def narrow_extension(root, track, resources, noise, seeds, map_digests):
    guard = root / 'research_coal_spoil_guard_20261130'
    aware = root / 'research_narrow_adaptive_20261130'
    plans = {folder: read(folder / 'plan.json') for folder in (guard, aware)}
    summaries = {folder: read(folder / 'results.json') for folder in plans}
    for folder, implementation in ((guard, 'refinement.py'), (aware, 'narrow_study.py')):
        plan = plans[folder]
        track(folder / 'plan.json')
        track(folder / 'results.json')
        if (plan['seeds'] != seeds or plan['noise'] != noise or plan['resources'] != resources
                or track(folder / implementation) != plan['implementation']):
            raise ValueError(f'窄路归档配置或实现摘要不一致：{folder}')
    plan = plans[guard]
    stress_seeds = list(range(20884002, 20884006))
    scenarios = (
        ('nominal', '常态', (4, .05)),
        ('entry_capacity', '入口限容', (3, .05)),
        ('eta_error', '预测误差扩大', (4, .10)),
        ('combined', '两项叠加', (3, .10)),
    )
    if (plan['independent_seeds'] != stress_seeds or not summaries[guard]['independent_executed']
            or plan['scenarios'] != {key: list(values) for key, _, values in scenarios}):
        raise ValueError('窄路压力测试的配对种子或情景配置不一致')

    def load_cell(folder, method, label, summary, paired_seeds, *, scenario=None, stress=False):
        rows = {row['seed']: row for row in summary['rows']}
        if sorted(rows) != paired_seeds or len(rows) != len(summary['rows']):
            raise ValueError(f'窄路归档的班次与种子不一致：{label}')
        records = []
        for seed in paired_seeds:
            row = rows[seed]
            stem = f'{scenario or method}_{seed}'
            stage = 'independent' if stress else 'runs'
            run_file = folder / stage / f'{stem}.json.gz'
            audit_file = folder / ('replay' if folder == aware else stage) / f'{stem}_audit.json'
            digest, audit_digest = track(run_file), track(audit_file)
            expected = summaries[aware]['sources'][stem] if folder == aware else row
            if digest != expected['run_sha256'] or audit_digest != expected['audit_sha256']:
                raise ValueError(f'窄路运行或独立审计摘要不一致：{stem}')
            if folder == aware and digest != plan['archives'][stem]:
                raise ValueError(f'分流方案引用的方向感知对照摘要不一致：{stem}')
            with gzip_open(run_file, 'rt', encoding='utf8') as stream:
                run = load(stream)
            audit = read(audit_file)
            if (run['seed'] != seed or run['case'] != 'mixed' or run['road_scenario'] != 'narrow'
                    or run['method'] != method or run['study_sha256'] != plans[folder]['implementation']
                    or run['config_sha256'] != plans[folder]['guard_source'] or run['source_sha256'] != map_digests
                    or (run['trucks'], run['shift_min'], run['payload_fraction']) !=
                    (resources['truck_count'], resources['shift_min'], 1)):
                raise ValueError(f'窄路运行版本或工况不一致：{stem}')
            if scenario:
                capacity, error = plan['scenarios'][scenario]
                if run['challenge'] != {'name': scenario, 'entry_capacity_per_direction': capacity,
                                        'forecast_travel_fraction': error}:
                    raise ValueError(f'窄路运行与压力情景不符：{stem}')
            record = archive_record(run, audit, row, digest, run_file)
            kpi = run['kpi']
            returned = [vehicle['soc'] for vehicle in run['vehicles'].values() if vehicle['returned']]
            home_soc = min(returned, default=None)
            waiting = sum(kpi[k] for k in ('loading_wait_truck_min', 'unloading_wait_truck_min',
                                          'swap_wait_truck_min', 'traffic_wait_truck_min'))
            waiting += sum(run['launch_schedule_s'].values()) / 60
            waiting += sum(h['release_s'] - h['ready_s'] for h in run['microbatch_hold']) / 60
            if (not isclose(waiting, row['total_wait_truck_min']) or home_soc != row['min_home_soc']
                    or len(returned) != kpi['returned'] or len(returned) != row['returned']
                    or kpi['min_swap_arrival_soc'] != row['min_swap_arrival_soc']):
                raise ValueError(f'窄路运行等待或 SOC 指标不一致：{stem}')
            roads = {road: 0.0 for road in plan['focus']}
            for event in run['road_events']:
                road = event['road'].split(':T', 1)[0]
                if road in roads:
                    roads[road] += event['extra_delay_s'] / 60
            if any(not isclose(value, row['roads'][road]['total'], abs_tol=1e-8) for road, value in roads.items()):
                raise ValueError(f'窄路运行的重点路段等待不一致：{stem}')
            record['diagnostics'] = dict(waiting=waiting, home_soc=home_soc, road_wait=roads)
            records.append(record)
        if (sum(r['audit'] for r in records) != summary['replay_passes']
                or not isclose(mean(r['kpi']['total_tons'] for r in records), summary['means']['total_tons'])):
            raise ValueError(f'窄路汇总运量或审计数与逐班记录不一致：{label}')
        return dict(road='narrow', method=method, label=label, records=records)

    method = 'coal_spoil_guard'
    paired = [
        load_cell(aware, 'narrow_aware', '方向感知版', summaries[aware]['narrow_aware'], seeds),
        load_cell(guard, method, '窄路方向感知分流＋MCF', summaries[guard]['nominal'], seeds, scenario='nominal'),
    ]
    stress_cells = []
    for key, label, (capacity, error) in scenarios:
        cell = load_cell(guard, method, label, summaries[guard]['independent'][key],
                         stress_seeds, scenario=key, stress=True)
        cell['context'] = f'每方向入口容量 {capacity} 辆 · ETA 预测波动 ±{error:.0%}'
        stress_cells.append(cell)
    return paired, dict(seeds=stress_seeds, cells=stress_cells)


def build():
    root = Path(__file__).resolve().parent.parent
    seeds = list(range(20883001, 20883004))
    sources = {}

    def track(path):
        digest = sha(path)
        sources[path.relative_to(root).as_posix()] = digest
        return digest

    directories = {name: root / f'research_{name}_20261119' for name in
                   ('dispatch_cycle', 'immediate_mcf', 'ordinary_roads', 'short_batch')}
    directories['selective_wait'] = root / 'research_selective_wait_20261130'
    plans = {}
    summaries = {}
    for name, directory in directories.items():
        for filename, store in (('plan.json', plans), ('results.json', summaries)):
            path = directory / filename
            track(path)
            store[name] = read(path)
    ordinary = plans['ordinary_roads']
    resources, noise = ordinary['resources'], ordinary['noise']
    if any(p['resources'] != resources or p['noise'] != noise for p in plans.values()):
        raise ValueError('交通研究归档的资源或扰动配置不一致')
    if noise != read(root / 'experiment_protocol_20261023/protocol.json')['joint_noise_spec']:
        raise ValueError('交通研究归档未采用登记的常态联合扰动协议')
    selective_plan = plans['selective_wait']
    if (selective_plan['seeds'] != seeds or selective_plan['road_scenario'] != 'ordinary'
            or track(directories['selective_wait'] / 'selective.py') != selective_plan['implementation']):
        raise ValueError('选择性等待的配对种子、道路条件或实现摘要不一致')

    designs = (
        ('ordinary', 'ordinary_roads', 'single', '逐车前瞻'),
        ('ordinary', 'ordinary_roads', 'mcf', '立即 MCF'),
        ('ordinary', 'short_batch', 'fixed', '固定 15 秒微批＋MCF'),
        ('ordinary', 'short_batch', 'd3qn', '冻结 D3QN 微批＋MCF'),
        ('ordinary', 'selective_wait', 'selective', '选择性等待＋MCF'),
        ('narrow', 'dispatch_cycle', 'dispatch', '分批发车与电铲分流'),
        ('narrow', 'dispatch_cycle', 'full', '完整派车与返场'),
        ('narrow', 'immediate_mcf', 'mcf', '立即 MCF'),
    )
    cells = []
    for road, name, method, label in designs:
        directory = directories[name]
        result = summaries[name][method]
        if name == 'ordinary_roads':
            result = result['ordinary']
        rows = result['rows']
        if len(rows) != len(seeds):
            raise ValueError(f'归档班次数与配对种子不符：{name}/{method}')
        records = []
        for seed, row in zip(seeds, rows):
            stem = str(seed) if name == 'immediate_mcf' else f'{method}_{seed}'
            run_file = directory / 'runs' / f'{stem}.json.gz'
            audit_file = directory / 'replay' / f'{stem}.json'
            digest = track(run_file)
            audit_digest = track(audit_file)
            if name == 'selective_wait':
                recorded = summaries[name]['sources'][stem]
                if digest != recorded['run_sha256'] or audit_digest != recorded['audit_sha256']:
                    raise ValueError(f'选择性等待的运行或独立审计摘要不符：{run_file}')
            with gzip_open(run_file, 'rt', encoding='utf8') as stream:
                run = load(stream)
            audit = read(audit_file)
            if run['seed'] != seed or row.get('seed', seed) != seed:
                raise ValueError(f'种子对应关系异常：{run_file}')
            if (run['trucks'], run['shift_min'], run['payload_fraction']) != (resources['truck_count'], resources['shift_min'], 1):
                raise ValueError(f'归档运行配置异常：{run_file}')
            if run.get('road_scenario', 'narrow') != road:
                raise ValueError(f'归档道路条件异常：{run_file}')
            if name == 'selective_wait' and (run['case'] != 'mixed' or run['method'] != method
                    or run['study_sha256'] != selective_plan['implementation']):
                raise ValueError(f'选择性等待的工况、方法或实现摘要不符：{run_file}')
            if name == 'ordinary_roads' and plans['short_batch']['archives'][stem] != digest:
                raise ValueError(f'短窗研究引用的普通道路基准摘要不符：{run_file}')
            if name in ('ordinary_roads', 'short_batch') and selective_plan['archives'][stem] != digest:
                raise ValueError(f'选择性等待研究引用的普通道路对照摘要不符：{run_file}')
            if name == 'immediate_mcf' and ordinary['narrow_archive_sha256'][f'mcf_{seed}'] != digest:
                raise ValueError(f'普通道路研究引用的窄路基准摘要不符：{run_file}')
            record=archive_record(run, audit, row, digest, run_file)
            if road=='ordinary':
                record['diagnostics']=waiting_diagnostics(run)
            records.append(record)
        cells.append(dict(road=road, method=method, label=label, records=records))
    paired, stress = narrow_extension(root, track, resources, noise, seeds, plans['dispatch_cycle']['map_sha256'])
    selective=next(cell for cell in cells if cell['method']=='selective')
    cells.append(eta_extension(root,track,resources,noise,seeds,selective))
    write(ASSET, dict(schema='traffic-dispatch-matrix.v1', resources=resources, noise=noise,
                      seeds=seeds, cells=cells + paired, narrow_stress=stress, sources=sources))


def traffic_cells(archive, road, costs, targets, *, stress=False):
    if archive['schema'] != 'traffic-dispatch-matrix.v1':
        raise ValueError('交通调度归档格式不受支持')
    resources = archive['resources']
    cells = []
    archive_cells = archive['narrow_stress']['cells'] if stress else archive['cells']
    for cell in archive_cells:
        if cell['road'] != road:
            continue
        es = []
        for record in cell['records']:
            kpi = record['kpi']
            result = dict(run_id=str(record['seed']), result_identity=record['digest'], kpi=kpi,
                          parameters=resources, audit={'passed': record['audit']})
            priced = evaluate(result, costs, targets)
            es.append(dict(seed=record['seed'], tonnes=kpi['total_tons'], coal=kpi['coal_tons'],
                           digest=record['digest'],
                           spoil=kpi['spoil_tons'], cost=priced['unit_cost'], amount=priced['total'],
                           arrival_soc=kpi['arrival_soc'], audit=record['audit'],
                           violations=record['violations'], meets=all(priced['target_met'].values()) if targets else None,
                           diagnostics=record.get('diagnostics')))
        tons = sum(r['tonnes'] for r in es)
        amount = [r['amount'] for r in es if r['amount'] is not None]
        cells.append(dict(configuration=[resources[k] for k in RESOURCE_KEYS], label=cell['label'],method=cell['method'],
                          context=cell.get('context'),
                          tonnes=mean(r['tonnes'] for r in es), cost=sum(amount)/tons if amount and tons else None,
                          counts=[sum(r['audit'] for r in es), len(es)], entries=es,cost_ready=not cost_coverage(costs),
                          target_count=sum(r['meets'] and r['audit'] for r in es) if targets else None))
    return cells


if __name__ == '__main__':
    build()

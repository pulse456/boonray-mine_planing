"""Fixed asset and contract charges, plus variable costs from saved execution."""
from collections import Counter, defaultdict
from csv import DictReader
import gzip
from itertools import product
import json
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import mean

from core import ASSETS, read, sha
from locations import SOFTWARE_HOME

PAPER_DIR = SOFTWARE_HOME / '论文五策略对照_V5.4.0_20261209'
REPRICE_DIR = '固定租赁与磨耗成本重算'
SETTINGS = ASSETS / 'paper_cost_settings.json'
DEFAULTS = ASSETS / 'paper_cost_default.json'
CASES = {'mixed': '煤剥混合', 'spoil': '纯剥离'}
METHODS = {'basic': 'Basic', 'fixed_1min': '1 min MCF', 'alns': 'ALNS', 'ga': 'GA', 'ssambc': 'SS-AMBC'}
PAPER_METHODS = {**METHODS, 'ssambc': 'BA-AMBS'}
FIXED = {'truck_depreciation': '车体折旧', 'battery_rent': '电池月租分摊',
         'shovel_depreciation': '电铲折旧', 'shovel_standing': '电铲固定运维',
         'station_depreciation': '换电站折旧', 'station_standing': '换电站固定运维',
         'transformer_capacity': '站点配电容量费'}
VARIABLE = {'traction_power': '矿卡购电', 'loading_power': '电铲购电',
            'tyre_wear': '轮胎磨耗', 'non_tyre_maintenance': '非轮胎维护'}
ROAD = {'to_loader', 'loaded_haul', 'to_swap', 'returning'}
BATCH_LABELS = ('平均释放次数/次','平均批量/辆','单车批次占比下界/%','WAIT/CLEAR评分次数',
                'WAIT/CLEAR评分比例/%','安全覆盖次数/占释放次数','返场期限强制释放次数','单请求平均调度等待/min')
FEE_GROUPS = {'fixed': '固定费用', 'variable': '可变费用'}
# Scope is the amount of equipment budgeted for the shift, including idle equipment.
FEE_SCOPES = {
    'site': ('全矿统一计费', ''), 'truck': ('按车辆数', '辆'),
    'shovel': ('按电铲数', '台'), 'station': ('按换电站数', '座'),
    'battery': ('按电池组数（含随车电池）', '组'), 'receiving': ('按原煤受料设施数', '处'),
    'dump': ('按排土点数', '处'), 'parking': ('按停车场数', '处'),
    'manual': ('按自填设施或人员数量', '单位'),
}
FEE_PERIODS = {'year': '年', 'month': '月', 'shift': '班', 'hour': '计划小时'}
FEE_USAGE = {'distance': ('按全车队行驶里程', 'km'), 'tonnage': ('按总运输量', '吨'),
             'swaps': ('按实际换电次数', '次'), 'shovel_busy': ('按电铲实际装载工时', '台·h')}
MAP_FACILITY_SCOPES = {'coal_unload': 'receiving', 'crusher': 'receiving',
                       'spoil_dump': 'dump', 'parking': 'parking'}


def settings():
    return read(SETTINGS)['scenarios']


def default_rates():
    return {**settings()['base'], **read(DEFAULTS)}


def cost_calendar(p):
    """Convert V5.4.1 profiles to editable days and shifts/day without rounding annual charges."""
    if 'working_days_per_year' in p:
        return p['working_days_per_year'], p['shifts_per_day']
    annual = p['shifts_per_year']
    days = min(366, ceil(annual))
    return days, annual / days


def facility_counts(mine):
    """Count other modeled facilities in the saved map, including unused ones."""
    counts = dict.fromkeys(MAP_FACILITY_SCOPES.values(), 0)
    for facility in mine['facilities']:
        scope = MAP_FACILITY_SCOPES.get(facility['type'])
        if scope:
            counts[scope] += 1
    return counts


def fee_unit(scope, period):
    if scope in FEE_USAGE:
        return '元/' + FEE_USAGE[scope][1]
    unit = FEE_SCOPES[scope][1]
    return '元/' + (unit + '·' if unit else '') + FEE_PERIODS[period]


def validate_custom_fees(items):
    names = set()
    for item in items:
        group, scope, period = (item[key] for key in ('group', 'scope', 'period'))
        name = item['name'].strip()
        if group not in FEE_GROUPS or not name or (group, name.casefold()) in names:
            raise ValueError('请填写费用名称，同类费用名称应唯一')
        names.add((group, name.casefold()))
        recurring = scope in FEE_SCOPES and period in FEE_PERIODS
        usage = group == 'variable' and scope in FEE_USAGE and period == 'usage'
        if not (recurring or usage):
            raise ValueError(f'“{name}”的费用类别和计费方式不匹配')
        if not isfinite(item['rate']) or item['rate'] < 0:
            raise ValueError(f'“{name}”的单价必须为有限的非负数')
        if scope == 'manual' and (not isfinite(item['quantity']) or item['quantity'] < 1
                                  or item['quantity'] % 1):
            raise ValueError(f'“{name}”的自填数量应为正整数')


def validate(p):
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) or v < 0
           for key, v in p.items() if key != 'custom_fees'):
        raise ValueError('费用参数必须为有限的非负数')
    if 'working_days_per_year' in p:
        days, shifts_per_day = cost_calendar(p)
        if not 1 <= days <= 366 or days % 1 or shifts_per_day <= 0:
            raise ValueError('年工作天数须为 1–366 的整数，每日计费班次须大于零')
    elif p['shifts_per_year'] <= 0:
        raise ValueError('年度计费班次须大于零')
    divisors = ('body_years', 'shovel_years', 'station_years', 'charge_efficiency',
                'tyre_life_h', 'tyre_ref_kmh', 'tyre_grade_reference_pct', 'front_rated_t', 'rear_rated_t')
    if any(p[key] <= 0 for key in divisors):
        raise ValueError('班次数、折旧年限、效率和轮胎参考尺度必须大于零')
    if any(p[key] > 1 for key in ('asset_residual_fraction', 'empty_front_share', 'charge_efficiency')):
        raise ValueError('残值率、空载前轴占比及充电效率不能超过 1')
    validate_custom_fees(p.get('custom_fees', ()))


def custom_charges(e, items, shifts, fixed_multiplier):
    hours = e['shift_h']
    quantities = {'site': 1, 'truck': e['truck_count'], 'shovel': e['shovel_count'], 'station': e['station_count'],
                  'battery': e['truck_count'] + e['station_count'] * e['packs_per_station'],
                  'distance': e['empty_km'] + e['loaded_km'], 'tonnage': e['tons'], 'swaps': e['swaps'],
                  'shovel_busy': e['shovel_busy_h'], **e.get('facility_counts', {})}
    factors = {'year': 1 / shifts, 'month': 12 / shifts, 'shift': 1, 'hour': hours, 'usage': 1}
    charges = []
    for item in items:
        scope = item['scope']
        quantity = item['quantity'] if scope == 'manual' else quantities.get(scope)
        if quantity is None:
            raise ValueError(f'“{item["name"]}”缺少归档设施数量，请核对归档或改用自填数量')
        factor = factors[item['period']]
        multiplier = fixed_multiplier if item['group'] == 'fixed' else 1
        charges.append({**item, 'quantity': quantity, 'factor': factor, 'multiplier': multiplier,
                        'unit': fee_unit(scope, item['period']), 'amount': item['rate'] * quantity * factor * multiplier})
    return charges


def item_column(item):
    return FEE_GROUPS[item['group']] + ' · ' + item['name'].strip()


def weighted_distance(histogram, reference):
    return sum(distance * min(grade / reference, 1) for grade, distance in histogram.items())


def exposure(result, replay_file, mine, grade_reference):
    """Extract actual loading time, travel distance and slope exposure without simulation."""
    if sha(replay_file) != result['replay_sha256']:
        raise ValueError('班次回放摘要不一致')
    with gzip.open(replay_file, 'rt', encoding='utf8') as handle:
        replay = json.load(handle)
    p, k = result['parameters'], result['kpi']
    duration = p['shift_min']
    km = defaultdict(float)
    grades = {'empty': defaultdict(float), 'loaded': defaultdict(float)}
    grade_km = defaultdict(float)
    if 'road_events' in replay:
        limit = duration * 60
        edges = {(edge['road'], edge['direction']): edge for edge in replay['manifest']['edges']}
        busy = sum(max(0, min(limit, item['end_s']) - max(0, item['start_s'])) / 3600
                   for item in replay['services'] if item['kind'] == 'loading' and item.get('end_s') is not None)
        for item in replay['road_events']:
            start, end = item['entry_s'], item.get('exit_s')
            if end is None or not start < end or start >= limit:
                continue
            edge = edges[item['road'], item['direction']]
            mode = 'loaded' if item['payload_t'] > 0 else 'empty'
            distance = edge['length_m'] / 1000 * max(0, min(limit, end) - max(0, start)) / (end - start)
            km[mode] += distance
            grades[mode][abs(edge['grade_pct'])] += distance
    else:
        log = replay.get('log', replay)
        if not isclose(duration, log['shift_min']):
            raise ValueError('班次回放时长与结果不一致')
        segments = {s['segment_id']: s for s in mine['segments']}
        paths = {}
        busy = 0.
        for item in log['trace_segments']:
            start, end = item['start'], item['end']
            span = max(0, min(duration, end) - max(0, start))
            if item['state'] == 'loading':
                busy += span / 60
            if item['state'] not in ROAD or not span:
                continue
            ref = item.get('path_catalog_ref')
            ids = replay['catalog'][ref]['segment_ids'] if ref is not None else item.get('segment_ids')
            if not ids:
                if item.get('distance_m', 0):
                    raise ValueError('该回放缺少道路切片，无法估算轮胎磨耗')
                continue
            key = ref if ref is not None else tuple(ids)
            if key not in paths:
                parts = [segments[i] for i in ids]
                histogram = defaultdict(float)
                for s in parts:
                    if not isclose(abs(s['grade_ab_pct']), abs(s['grade_ba_pct']), abs_tol=1e-5):
                        raise ValueError('道路两方向的坡度绝对值不一致')
                    histogram[abs(s['grade_ab_pct'])] += s['distance_m'] / 1000
                paths[key] = (sum(s['distance_m'] for s in parts) / 1000, histogram,
                              sum(s['distance_m'] * min(abs(s['grade_ab_pct']) / grade_reference, 1)
                                  for s in parts) / 1000)
            distance, histogram, weighted = paths[key]
            mode = 'loaded' if item['state'] == 'loaded_haul' else 'empty'
            fraction = span / (end - start)
            km[mode] += fraction * distance
            grade_km[mode] += fraction * weighted
            for grade, metres in histogram.items():
                grades[mode][grade] += fraction * metres
        for mode in ('empty', 'loaded'):
            if not isclose(k[f'{mode}_distance_km'], km[mode], rel_tol=1e-7, abs_tol=.004):
                raise ValueError(f'班次回放的 {mode} 里程与结果不一致')
        if abs(busy / (p['shovel_count'] * duration / 60) * 100 - k['avg_shovel_utilization_pct']) >= .06:
            raise ValueError('班次回放的装载时长与电铲利用率不一致')
    if 'road_events' in replay:
        grade_km = {mode: weighted_distance(hist, grade_reference) for mode, hist in grades.items()}
    return dict(shift_h=duration / 60, truck_count=p['truck_count'], shovel_count=p['shovel_count'],
                station_count=p['station_count'], packs_per_station=p['battery_packs_per_station'],
                vehicle_energy_kwh=k['equivalent_energy_kwh_assumed'], shovel_busy_h=busy, swaps=k['swap_count'],
                empty_km=km['empty'], loaded_km=km['loaded'], empty_grade_km=grade_km['empty'],
                loaded_grade_km=grade_km['loaded'], tons=k['total_tons'], coal_tons=k['coal_tons'],
                spoil_tons=k['spoil_tons'], replay_sha256=result['replay_sha256'],
                facility_counts=facility_counts(mine))


def price(e, p):
    """Apply the paper's cost equation to one shift. The UI aggregates priced shifts."""
    days, per_day = cost_calendar(p)
    shifts = days * per_day if 'working_days_per_year' in p else p['shifts_per_year']
    months = 12 / shifts
    residual = 1 - p['asset_residual_fraction']
    hours = e['shift_h']
    packs = e['truck_count'] + e['station_count'] * e['packs_per_station']
    fixed = {
        'truck_depreciation': e['truck_count'] * p['body_asset_cny'] * residual / p['body_years'] / shifts,
        'battery_rent': packs * p['battery_rent_cny_pack_month'] * months,
        'shovel_depreciation': e['shovel_count'] * p['shovel_asset_cny'] * residual / p['shovel_years'] / shifts,
        'shovel_standing': e['shovel_count'] * p['shovel_standing_cny_h'] * hours,
        'station_depreciation': e['station_count'] * p['station_asset_cny'] * residual / p['station_years'] / shifts,
        'station_standing': e['station_count'] * p['station_standing_cny_h'] * hours,
        'transformer_capacity': e['station_count'] * p['station_capacity_kva'] * p['capacity_cny_kva_month'] * months,
    }
    fixed = {key: value * p.get('fixed_multiplier', 1) for key, value in fixed.items()}
    unit = p['tyre_price_cny'] / p['tyre_life_h'] / p['tyre_ref_kmh']
    load = p['truck_empty_t'] + p['payload_t']
    front, rear = p['front_rated_t'], p['rear_rated_t']
    front_tyres = rear_tyres = 0.
    for mode, mass, front_mass in (
        ('empty', p['truck_empty_t'], p['empty_front_share'] * p['truck_empty_t']),
        ('loaded', load, load * front / (front + rear)),
    ):
        effective = e[f'{mode}_km'] + p['tyre_grade_coefficient'] * e[f'{mode}_grade_km']
        front_tyres += p['front_tyres'] * unit * effective * (front_mass / front) ** p['tyre_load_exponent']
        rear_tyres += p['rear_tyres'] * unit * effective * ((mass - front_mass) / rear) ** p['tyre_load_exponent']
    charge = e['vehicle_energy_kwh'] / p['charge_efficiency']
    idle = e['shovel_count'] * hours - e['shovel_busy_h']
    shovel = p['shovel_active_kw'] * e['shovel_busy_h'] + p['shovel_idle_kw'] * max(0, idle)
    variable = {'traction_power': p['electricity_cny_kwh'] * charge, 'loading_power': p['electricity_cny_kwh'] * shovel,
                'tyre_wear': front_tyres + rear_tyres,
                'non_tyre_maintenance': p['non_tyre_maintenance_cny_km'] * (e['empty_km'] + e['loaded_km'])}
    items = custom_charges(e, p.get('custom_fees', ()), shifts, p.get('fixed_multiplier', 1))
    custom_fixed = sum(i['amount'] for i in items if i['group'] == 'fixed')
    custom_variable = sum(i['amount'] for i in items if i['group'] == 'variable')
    f, v = sum(fixed.values()) + custom_fixed, sum(variable.values()) + custom_variable
    tons = e['tons']
    return {**e, **fixed, **variable, 'tyres_front': front_tyres, 'tyres_rear': rear_tyres,
            'working_days_per_year': days, 'shifts_per_day': per_day, 'shifts_per_year': shifts,
            'custom_fixed': custom_fixed, 'custom_variable': custom_variable, 'custom_charges': items,
            'traction_grid_kwh': charge, 'shovel_grid_kwh': shovel, 'fixed': f, 'variable': v, 'total': f + v,
            'variable_cny_t': v / tons if tons else None, 'cny_t': (f + v) / tons if tons else None}


def csv_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(DictReader(handle))


class PaperArchive:
    def __init__(self, root=PAPER_DIR):
        self.root = root
        self.design = read(root / 'campaign.json')
        self.records = csv_rows(root / '逐次结果.csv')
        self.original_costs = csv_rows(root / REPRICE_DIR / '逐班费用.csv')
        expected = {(c, m, s) for c in CASES for m in METHODS for s in self.design['seeds']}
        self.by_key = {(r['case'], r['method'], int(r['seed'])): r for r in self.records}
        cost_keys = {(r['case'], r['method'], int(r['seed'])) for r in self.original_costs}
        if len(expected) != 200 or set(self.by_key) != expected or cost_keys != expected or any(
                len(rows) != 200 for rows in (self.records, self.original_costs)):
            raise ValueError('五策略逐班档案未形成完整配对')

    def mine_path(self, case):
        spec = self.design['projects'][case]
        path = self.root / 'projects' / case / 'models'
        if spec['revision']:
            path = path / 'revisions' / f"r{spec['revision']:04d}"
        return path / 'mine.json'

    def run(self, key):
        case, method, seed = key
        row = self.by_key[key]
        result = read(self.root / 'runs' / f'{case}_{method}_{seed}.json')
        replay = (self.root / result['replay_file']).resolve()
        if (not replay.is_relative_to((self.root / 'runs').resolve())
                or (result['case'], result['method'], result['parameters']['seed']) != key
                or result['replay_file'] != row['replay_file']
                or result['joint_noise_spec'] != self.design['joint_noise']
                or not result['independent_rechecked'] or not all(result[x]['passed'] for x in ('audit','physical_audit'))):
            raise ValueError('班次与论文实验索引或审计不一致')
        return result, replay

    def reprice(self, p):
        validate(p)
        ref = settings()['base']['tyre_grade_reference_pct']
        if p['tyre_grade_reference_pct'] != ref:
            raise ValueError('论文批量表使用 8% 坡度参照。逐班回放费用支持更改坡度参照。')
        numeric = set(self.original_costs[0]) - {'case', 'method', 'replay_sha256'}
        counts = {}
        if any(i['scope'] in MAP_FACILITY_SCOPES.values() for i in p.get('custom_fees', ())):
            for case in CASES:
                path = self.mine_path(case)
                if sha(path) != self.design['projects'][case]['model_sha256']:
                    raise ValueError('论文归档的矿场快照摘要不一致')
                counts[case] = facility_counts(read(path))
        rows = []
        for row in self.original_costs:
            key = row['case'], row['method'], int(row['seed'])
            e = {k: float(v) if k in numeric else v for k, v in row.items()}
            if key[0] in counts:
                e['facility_counts'] = counts[key[0]]
            evidence = self.by_key[key]
            if not isclose(e['tons'], float(evidence['total_tons'])):
                raise ValueError('逐班费用台账的运量与配对档案不一致')
            rows.append(price(e, p))
        return rows

    def open_replay(self, window, key):
        from rerun_catalog import RerunReplay
        result, replay = self.run(key)
        case, method, _ = key
        record = {**result, 'display_method': PAPER_METHODS[method], 'study_source': '论文五策略对照 · 87 t/趟'}
        window.open_rerun_replay(RerunReplay(replay, self.mine_path(case),
                                            self.design['projects'][case]['model_sha256'], record))


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row['case'], row['method']].append(row)
    result = []
    for (case, method), items in groups.items():
        unit = lambda *fields: mean(sum(row[k] for k in fields) / row['tons'] for row in items)
        result.append(dict(case=case, method=method, n=len(items),
                           tons=mean(r['tons'] for r in items), empty_km=mean(r['empty_km'] for r in items),
                           swaps=mean(r['swaps'] for r in items), cny_t=unit('total'),
                           variable_cny_t=unit('variable'), fixed_cny_t=unit('fixed'),
                           power_cny_t=unit('traction_power', 'loading_power'),
                           tyre_cny_t=unit('tyre_wear'), maintenance_cny_t=unit('non_tyre_maintenance'),
                           custom_fixed_cny_t=unit('custom_fixed'), custom_variable_cny_t=unit('custom_variable'),
                           **{item_column(item) + ' / 元/t': mean(r['custom_charges'][index]['amount'] / r['tons']
                                                                for r in items)
                              for index, item in enumerate(items[0]['custom_charges'])}))
    return result


def paper_sensitivity(archive):
    """Evaluate the nine scenarios in the current paper using the same archived shifts."""
    presets = settings()
    base = default_rates()
    combinations = product(('low_fixed', 'base', 'high_fixed'), ('low_variable', 'base', 'high_variable'))
    result = []
    for fixed, variable in combinations:
        params = {**base, **(presets[fixed] if fixed != 'base' else {}),
                  **(presets[variable] if variable != 'base' else {})}
        rows = archive.reprice(params)
        summary = {(row['case'], row['method']): row['cny_t'] for row in summarize(rows)}
        for case in CASES:
            proposed, reference = (summary[case, method] for method in ('ssambc', 'alns'))
            fixed_total = mean(row['fixed'] for row in rows if row['case'] == case and row['method'] == 'ssambc')
            result.append(dict(case=case, fixed_scenario=fixed, variable_scenario=variable, fixed_total=fixed_total,
                               ba_ambs=proposed, alns=reference, delta_percent=100 * (proposed / reference - 1)))
    return result


def release_table(runs):
    values = []
    for case in CASES:
        kpis = runs[case]
        batches = sum(k['batch_count'] for k in kpis)
        demand = sum(round(k['batch_count'] * k['mean_batch_size']) for k in kpis)
        scores = Counter()
        for k in kpis:
            scores.update(k['trigger_observations'])
        wait, clear, override = (scores[f'd3qn_{name}_count'] for name in ('wait','clear','override'))
        total = wait + clear
        values.append([f'{batches/len(kpis):.2f}', f"{mean(k['mean_batch_size'] for k in kpis):.2f}",
                       '—' if case == 'mixed' else f'{max(0,(2*batches-demand)/batches*100):.2f}',
                       f'{wait}/{clear}', f'{100*wait/total:.2f}/{100*clear/total:.2f}',
                       f'{override} / {100*override/batches:.2f}%',
                       str(sum(k['return_deadline_forced_clears'] for k in kpis)),
                       f"{sum(k['dispatch_hold_min'] for k in kpis)/demand:.2f}"])
    return list(map(list, zip(*values)))

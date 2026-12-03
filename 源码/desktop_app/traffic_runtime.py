"""V5 research presets. The legacy SS-AMBC worker never imports this engine."""
import gzip
import json
import sys
from pathlib import Path

from core import ASSETS, read, sha, stamp, write
from locations import PROJECTS_HOME
from ordinary_mcf import CONFIGURED_RESOURCES, CONTROL, CONTROL_LABEL, LABEL, PRESET

ROOT = ASSETS / 'traffic_v5'
MODEL = ROOT / 'mine_map_v2_20261019/model'
VERSION = 'traffic-research.v1'
NAMES = {'custom':'自定义道路交通','ss_ambc': 'SS-AMBC', 'traffic': '交通与窄路压力（冻结）',
         'dispatch': '分批发车与电铲分流', 'full': '完整派车与返场', PRESET: LABEL}
ARMS = {'reference': '参考通行', 'calendar': '路口日历', 'platoon': '有限同向放行', 'bay': '会车点'}
CHECK_LABELS = {
    'physical road energy from archived durations': '按执行时长复核道路能耗',
    'SOC event replay and energy total': 'SOC 事件及累计能耗',
    'station arrival SOC reconstructed from queue and removed pack': '到站 SOC 与换下电池 SOC',
    'lane capacity and opposing exclusion': '道路容量及对向互斥',
    'headway and intersection clearance': '跟车间隔及路口清空',
    'physical vehicle travel overlap and path continuity': '车辆行驶重叠及路径连续性',
    'service location noise and exclusive resources': '服务地点、随机时长及资源互斥',
    'deterministic charging timeline and pack stock': '充电时间线及电池库存',
    'payload weight and volume': '载重及车厢容积',
    'material and production totals': '煤剥分项及总运量',
    'physical fixed-home position deadline and reserve': '固定停车点、返场期限及 SOC 预留',
    'frozen source SHA256': '冻结数据校验值',
    'published road policy and passing speed limits': '发布道路规则及会车限速',
    'incident windows and restricted admissions': '故障时窗、道路放行与设施停运',
    'ordinary road scope and microbatch hold': '普通道路条件与微批等待',
    'arrival slot and diversion commitment': '到铲时隙与改派任务提交',
}
TRAFFIC_SOURCE = ROOT / 'research_traffic_tyre_followup_20261118'
CYCLE_SOURCE = ROOT / 'research_dispatch_cycle_20261119'


def zip_read(path):
    with gzip.open(path, 'rt', encoding='utf8') as handle:
        return json.load(handle)


def verify_bundle():
    for relative, digest in read(ROOT / 'manifest.json').items():
        if sha(ROOT / relative) != digest:
            raise ValueError(f'研究模型文件校验失败：{relative}')


def load_engine():
    verify_bundle()
    for path in (CYCLE_SOURCE, TRAFFIC_SOURCE,ROOT/'research_return_guard_20261118'):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    sys.dont_write_bytecode = True


def frozen_compatible(model_dir,mine=None):
    original = read(MODEL/'mine.json')
    if mine is None:
        mine = read(model_dir/'mine.json')
    if any(mine.get(key)!=original.get(key) for key in ('roads','segments','nodes')):
        return False
    existing = {f['id']:f for f in mine['facilities']}
    return (all(existing.get(f['id'])==f for f in original['facilities'])
            and sha(model_dir/'query_joint_shrinkage_100.json')==sha(MODEL/'query_joint_shrinkage_100.json'))


def scenario_revision(project,mode):
    if mode in ('ss_ambc','custom'):
        return project.current_revision
    versions = [project.current_revision,*sorted(map(int,project.meta.get('mine_revisions',{})),reverse=True),0]
    for revision in dict.fromkeys(versions):
        if frozen_compatible(project.model_dir(revision)):
            return revision
    raise ValueError('项目没有兼容的冻结路网版本，请打开随附的煤剥混合示例。')


def inputs(project, revision, options):
    if not project.root.is_relative_to(PROJECTS_HOME.resolve()):
        raise ValueError('请在 V5 项目数据目录中创建或复制项目，再使用交通研究预设。')
    mode = options['preset']
    if mode not in ('custom','traffic', 'dispatch', 'full', PRESET):
        raise ValueError('未知交通研究预设')
    arm = options.get('arm') if mode == 'traffic' else 'platoon'
    if arm not in ARMS:
        raise ValueError('未知窄路与路口配置')
    normalized = {'preset': mode, 'arm': arm}
    for key, low, high in [('truck_count', 1, 100), ('shift_min', 120, 1260), ('seed', 0, 2147483647)]:
        value = options[key]
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f'{key} 应为 {low} 至 {high} 之间的整数')
        normalized[key] = value
    if project.meta['case'] != 'mixed':
        raise ValueError('当前研究预设采用煤剥混合矿场，请打开 V5 随附示例。')
    original = read(MODEL / 'mine.json')
    model_dir = project.model_dir(revision)
    mine = read(model_dir / 'mine.json')
    if mode!='custom' and not frozen_compatible(model_dir,mine):
        raise ValueError('冻结预设需要其原配套矿场版本和查询表。')
    if mode==PRESET:
        if any(normalized[k]!=CONFIGURED_RESOURCES[k] for k in ('truck_count','shift_min')):
            raise ValueError('到铲预测预设固定为 100 车、1260 分钟。')
        if options.get('incidents') or 20885001<=normalized['seed']<=20885020:
            raise ValueError('到铲预测预设为无故障普通道路，请使用独立软件示例种子。')
    if mode=='custom' and options.get('incidents'):
        from incident_plan import validate_incidents
        rows=validate_incidents(options['incidents'],mine,normalized['shift_min'])
        original_ids={f['id'] for f in original['facilities']}
        if any(z['kind'].endswith('_out') and z['target'] not in original_ids for z in rows):
            raise ValueError('停运事件须选择此预设启用的换电站或原煤受料点。')
        normalized['incidents']=rows
    normalized.update(shovel_count=10, station_count=5, battery_packs_per_station=5,
                      active_shovel_ids=[f['id'] for f in original['facilities'] if f['type'].endswith('_shovel')],
                      active_station_ids=[f['id'] for f in original['facilities'] if f['type']=='swap_station'])
    return normalized


def audit_file(path, mode, data=None, *, model_dir=None, incidents=None):
    load_engine()
    data = data if data is not None else zip_read(path)
    if mode == 'custom':
        from traffic_custom import audit
        evidence = audit(path,data,model_dir,MODEL,incidents=incidents)
    elif mode == 'traffic':
        from validate_followup import full_audit
        evidence = full_audit(path, data)
    elif mode in (PRESET,CONTROL):
        from ordinary_mcf import audit
        evidence=audit(path,data,mode)
    else:
        from study import replay
        evidence = replay(path, data)
    counts = {}
    for field in ('error_counts', 'followup_checks', 'guard_checks'):
        for key, quantity in evidence.get(field, {}).items():
            counts[key] = counts.get(key, 0) + quantity
    return {'passed': evidence['passed'], 'violation_count': sum(counts.values()),
            'error_counts': counts, 'details': evidence['errors'], 'margins': {},
            'checks_scope': evidence['checks_scope']}


def describe(options):
    if options['preset']==CONTROL:
        return CONTROL_LABEL
    label = NAMES[options['preset']]
    if options.get('incidents'):
        label += ' · 故障情景'
    return label + ' · ' + ARMS[options['arm']] if options['preset']=='traffic' else label


def tyre_policy(options):
    rules = {'price': (0, 10000000), 'life': (1, 1000000),
             'power': (1, 3), 'grade_weight': (0, 1)}
    if options.get('share') not in {'rear_light', 'central', 'rear_heavy'}:
        raise ValueError('请选择有效的前后轴载荷分配')
    for name, (low, high) in rules.items():
        value = options.get(name)
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(f'轮胎参数 {name} 须在 {low} 至 {high} 之间')
    return options


def result_record(project, revision, run_id, path, data, options, audit, *, archived=False):
    stats = data['kpi']
    identity = sha(path)
    kpi = dict(stats, swap_count=stats['swaps'], swap_arrival_soc_min_pct=stats['min_swap_arrival_soc'],
               empty_distance_km=stats['empty_km'], load_queue_min=stats['loading_wait_truck_min'],
               dump_queue_min=stats['unloading_wait_truck_min'], swap_queue_min=stats['swap_wait_truck_min'],
               equivalent_energy_kwh_assumed=stats['battery_equivalent_kwh'],
               unreturned_trucks=data['trucks'] - stats['returned'],
               distance_km_by_type={'empty': stats['empty_km'], 'loaded': stats['loaded_km']})
    if 'launch_schedule_s' in data:
        kpi['planned_launch_wait_truck_min'] = sum(data['launch_schedule_s'].values()) / 60
    if options['preset'] in (PRESET,CONTROL):
        from ordinary_mcf import diagnostics
        details=diagnostics(data)
        kpi.update(total_wait_truck_min=details['waiting'],min_home_soc=details['home_soc'],
                   dispatch_hold_truck_min=details['dispatch_hold'],eta_slot_diversions=details['slot_diversions'])
    record=dict(engine=VERSION, display_method=describe(options), case='mixed', run_id=run_id,
                bundle_id=project.meta['bundle_id'], mine_revision=revision,
                mine_model_sha256=sha(project.model_dir(revision)/'mine.json'),
                replay_file=path.relative_to(project.root).as_posix(), replay_sha256=identity,
                result_identity=identity, created=stamp(), kpi=kpi, audit=audit,
                parameters=options, study_source='既有归档回放' if archived else 'V5 研究情景计算',
                research_model_sha256=data['source_sha256'], traffic_manifest_sha256=sha(ROOT/'manifest.json'),
                uncertainty=data['parameters']['uncertainty'], selected_candidate=options['preset'],
                independent_rechecked=True)
    if options['preset'] in (PRESET,CONTROL):
        record['ordinary_mcf_manifest_sha256']=sha(ROOT/'ordinary_mcf_manifest.json')
    return record


def run(project, revision, job_id, options, status):
    load_engine()
    options = inputs(project, revision, options)
    folder = project.root / 'runs' / job_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'replay.json.gz'
    mode = options['preset']
    seed, trucks, shift = (options[key] for key in ('seed', 'truck_count', 'shift_min'))
    status(f'运行 {describe(options)}，执行道路占用与生产事件', progress=8)
    if mode == 'custom':
        from traffic_custom import simulate
        simulate(project.model_dir(revision),MODEL,seed,trucks,shift,path,incidents=options.get('incidents',()))
    elif mode == 'traffic':
        from traffic_followup import run as simulate
        simulate(options['arm'], seed, trucks, shift, path)
    elif mode == PRESET:
        from ordinary_mcf import simulate
        simulate(seed,path)
    else:
        from cycle import run as simulate
        simulate(mode, seed, path, trucks, shift)
    status('独立核查道路放行、能量、库存与返场', progress=88)
    data = zip_read(path)
    audit = audit_file(path, mode, data, model_dir=project.model_dir(revision),incidents=options.get('incidents'))
    record = result_record(project, revision, job_id, path, data, options, audit)
    dest = folder / 'result.json'
    write(dest, record)
    return dest


def tyre_wear(data, policy):
    """Reprice completed road movements by axle group using the study formula."""
    tyre_policy(policy)
    axle_counts = (2, 8)
    shares = {'rear_light': (.48,.40), 'central': (.45,.35), 'rear_heavy': (.42,.30)}
    empty_share, loaded_share = shares[policy['share']]
    price, life = policy['price'], policy['life']
    power, grade_weight = policy['power'], policy['grade_weight']
    edges = {(e['road'], e['direction']): e for e in data['manifest']['edges']}
    amounts = [0., 0.]
    for event in data['road_events']:
        if event['exit_s'] is None:
            continue
        edge = edges[event['road'], event['direction']]
        payload = event['payload_t']
        front = empty_share + (loaded_share-empty_share) * min(payload/87, 1.)
        grade = min(abs(edge['grade_pct']) / 8, 1.)
        unit = price / (life*20) * edge['length_m']/1000 * (1+grade_weight*grade)
        for index, (share, count) in enumerate(zip((front, 1-front), axle_counts)):
            ratio = (58+payload) * share / count / (145/10)
            amounts[index] += count * unit * ratio**power
    tons = data['kpi']['total_tons']
    return {'front': amounts[0], 'rear': amounts[1], 'total': sum(amounts),
            'per_ton': sum(amounts)/tons if tons else None}

"""Business services. No Qt, training, or changes to frozen research engines."""
from copy import deepcopy
from itertools import product
from pathlib import Path, PurePosixPath
import csv
import hashlib
import io
import json
import html
import math
import shutil
import statistics
import uuid
import zipfile

from core import ASSETS, Project, evaluate, read, sha, stamp, validate_scenario, write
from calculation_identity import computation_signatures

VERSION = '4.0.0'
RESOURCE_KEYS = ('truck_count', 'shovel_count', 'station_count', 'battery_packs_per_station')
COST_KEYS = ('energy_price_per_kwh', 'vehicle_fee_per_hour', 'shovel_fee_per_hour',
             'station_fee_per_hour', 'turnover_slot_fee_per_hour', 'swap_service_fee_per_event', 'maintenance_fee_per_km')
TARGET_KEYS = ('total_tons', 'coal_tons', 'spoil_tons')


def finite_positive(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(label + '必须为正有限数')
    return value


def validate_targets(targets):
    for key, value in targets.items():
        if key not in TARGET_KEYS:
            raise ValueError('未知生产目标：' + key)
        finite_positive(value, key)
    return dict(targets)


def selected_facilities(mine, scenario):
    shovels = [f for f in mine['facilities'] if f['type'] in {'coal_shovel', 'overburden_shovel'}]
    stations = [f for f in mine['facilities'] if f['type'] == 'swap_station']
    def select(items, field, count_key):
        identities = scenario.get(field)
        if identities is None:
            return items[:int(scenario[count_key])]
        if not isinstance(identities, list) or len(identities) != len(set(identities)):
            raise ValueError(field + '须为不重复的设施编号列表')
        lookup = {f['id']: f for f in items}
        if any(k not in lookup for k in identities):
            raise ValueError(field + '包含不属于当前矿场或类型不符的设施')
        if len(identities) != int(scenario[count_key]):
            raise ValueError(field + '与启用数量不一致')
        return [lookup[k] for k in identities]
    return select(shovels, 'active_shovel_ids', 'shovel_count'), select(stations, 'active_station_ids', 'station_count')


def road_directions(mine):
    aliases={'both_assumed':'both','bidirectional':'both','both':'both','ab':'ab','ba':'ba','closed':'closed'}
    result={}
    for r in mine.get('roads',[]):
        value='closed' if r.get('blocked') else r.get('direction') or r.get('direction_rule','both')
        if value not in aliases:raise ValueError('不支持的道路方向：'+r['id']+' / '+str(value))
        result[r['id']]=aliases[value]
    return result


def preflight(project, scenario):
    """Cheap directed reachability and input checks, before any expensive job."""
    issues = []
    def add(level, code, message, identity=None):
        issues.append(dict(level=level, code=code, message=message, object_id=identity))
    try:
        validate_scenario(scenario)
        mine = read(project.model_dir() / 'mine.json')
        shovels, stations = selected_facilities(mine, scenario)
        if len(shovels) != int(scenario['shovel_count']) or len(stations) != int(scenario['station_count']):
            raise ValueError('启用资源数量超过当前矿场可用设施数量')
        parks = [f for f in mine['facilities'] if f['type'] == 'parking']
        if not parks or not shovels or not stations:
            raise ValueError('至少需要停车场、电铲和换电站各一处')
        graph = {}
        directions=road_directions(mine)
        for s in mine['segments']:
            a, b = s['from_node'], s['to_node']
            direction = s.get('direction') or directions.get(s.get('road_id'),'both')
            if direction in {'both', 'ab'}: graph.setdefault(a, set()).add(b)
            if direction in {'both', 'ba'}: graph.setdefault(b, set()).add(a)
        cached = {}
        def reachable(fid):
            if fid not in cached:
                seen = {fid}; pending = [fid]
                while pending:
                    for nxt in graph.get(pending.pop(), ()):
                        if nxt not in seen: seen.add(nxt); pending.append(nxt)
                cached[fid] = seen
            return cached[fid]
        for f in shovels:
            dump_kind = 'coal_unload' if f['type'] == 'coal_shovel' else 'spoil_dump'
            dumps = [d for d in mine['facilities'] if d['type'] == dump_kind]
            origins = [p for p in parks if f['node_id'] in reachable(p['node_id'])]
            complete = [d for d in dumps if d['node_id'] in reachable(f['node_id'])
                        and all(p['node_id'] in reachable(d['node_id']) for p in parks)
                        and any(q['node_id'] in reachable(d['node_id'])
                                and all(p['node_id'] in reachable(q['node_id']) for p in parks) for q in stations)]
            if len(origins) != len(parks) or not complete:
                add('error', 'TASK_CHAIN_UNREACHABLE', f['label'] + '缺少从停车场经合法卸载、补能或返场的完整可达任务链', f['id'])
        remaining = shutil.disk_usage(project.root).free
        if remaining < 512 * 1024**2:
            add('error', 'DISK_SPACE', '项目所在磁盘剩余不足512 MB，请释放空间后运行')
        elif remaining < 2 * 1024**3:
            add('warning', 'DISK_SPACE', '磁盘剩余不足2 GB，批量计算前建议释放空间')
        if int(scenario['truck_count']) != 100 or int(scenario['shovel_count']) != 10 or int(scenario['station_count']) != 5:
            add('warning', 'TRANSFER_SCOPE', '当前资源配置属于条件性测算，不能直接继承论文100/10/5/5配置的验证结论')
        add('info', 'MODEL_SCOPE', '使用电牛145、800 kWh及冻结SS-AMBC；道路参数含迁移估计，显示填补不改变计算高程')
        add('info', 'UNCERTAINTY', '全程使用joint-routine.v1常态联合波动；不加入SOC观测误差、故障或封路')
    except (ValueError, KeyError, TypeError, OSError) as e:
        add('error', 'INVALID_INPUT', str(e))
    return dict(passed=not any(i['level'] == 'error' for i in issues), issues=issues, checked_at=stamp())


def save_plan(project, name, scenario, costs=None, targets=None):
    if not name.strip(): raise ValueError('请输入方案名称')
    validate_scenario(scenario); validate_targets(targets or {})
    report = preflight(project, scenario)
    if not report['passed']: raise ValueError('\n'.join(i['message'] for i in report['issues'] if i['level'] == 'error'))
    plan = dict(schema='operating-plan.v1', id=uuid.uuid4().hex, name=name.strip(), created=stamp(),
                mine_revision=project.current_revision, mine_sha256=sha(project.model_dir()/'mine.json'),
                scenario=deepcopy(scenario), costs=deepcopy(costs or {}), targets=deepcopy(targets or {}))
    write(project.root/'plans'/f'{plan["id"]}.json', plan)
    return plan


def plans(project):
    return [read(p) for p in sorted((project.root/'plans').glob('*.json'), key=lambda p:p.stat().st_mtime, reverse=True)]


def compatible_plan(project, plan):
    return plan['mine_sha256'] == sha(project.model_dir()/'mine.json')


def computation_signature(project, scenario, revision=None):
    return computation_signatures(project,scenario,revision)[0]


def build_candidates(base, trucks, shovels, stations, packs, limit=36):
    axes = [sorted(set(x)) for x in [trucks, shovels, stations, packs]]
    if any(not a for a in axes): raise ValueError('每种资源至少提供一个候选数量')
    count = math.prod(len(x) for x in axes)
    if count > limit: raise ValueError(f'当前共有{count}种组合，单批上限{limit}，请收窄候选范围')
    result = []
    for values in product(*axes):
        s = deepcopy(base); s.update(zip(RESOURCE_KEYS, values))
        for ids, key in [('active_shovel_ids','shovel_count'),('active_station_ids','station_count')]:
            if ids in s:
                if len(s[ids]) < s[key]: raise ValueError('显式勾选的设施不足，请先增加选择或减小候选数量')
                s[ids] = s[ids][:s[key]]
        validate_scenario(s);result.append(s)
    return result


def new_campaign(project, candidates, seeds, costs, targets):
    seeds = list(seeds)
    if not seeds or len(seeds) > 20 or len(set(seeds)) != len(seeds): raise ValueError('采用1—20个不重复共同种子')
    if not candidates:raise ValueError('至少需要一个候选方案')
    validate_targets(targets);cost_coverage(costs)
    rows=[]
    for index, candidate in enumerate(candidates):
        for seed in seeds:
            s=deepcopy(candidate);s['seed']=seed
            report=preflight(project,s)
            if not report['passed']: raise ValueError('\n'.join(i['message'] for i in report['issues'] if i['level']=='error'))
            rows.append(dict(candidate=index, scenario=s, signature=computation_signature(project,s), state='pending'))
    campaign=dict(schema='resource-campaign.v1', id=uuid.uuid4().hex, created=stamp(), state='ready',
                  mine_revision=project.current_revision, mine_sha256=sha(project.model_dir()/'mine.json'),
                  case=project.meta['case'], seeds=seeds, costs=deepcopy(costs), targets=deepcopy(targets), rows=rows,
                  scope='运营测算；候选集合内比较，不是新正式研究对比或全空间最优证明')
    write(project.root/'campaigns'/f'{campaign["id"]}.json',campaign)
    return campaign


def resolve_cached(project, signatures, revision=None):
    if isinstance(signatures,str):signatures=(signatures,)
    for r in project.results():
        if r.get('computation_signature') in signatures and (revision is None or r.get('mine_revision',0)==revision):
            replay=project.path(r['replay_file'])
            if replay.exists() and sha(replay)==r['replay_sha256']:
                return r
    return None


def cost_coverage(costs):
    required = set(COST_KEYS)
    if costs.get('swap_fee_includes_energy'): required.remove('energy_price_per_kwh')
    missing = sorted(k for k in required if costs.get(k) in (None,''))
    for k in COST_KEYS:
        if costs.get(k) not in (None,''):
            value=costs[k]
            if isinstance(value,bool) or not math.isfinite(float(value)) or float(value)<0: raise ValueError('费率必须为非负有限数：'+k)
    return missing


def compare_campaign(project,campaign):
    """All seeds must finish and pass. Failures never disappear from denominators."""
    missing=cost_coverage(campaign['costs']); groups={}
    for row in campaign['rows']: groups.setdefault(row['candidate'],[]).append(row)
    summaries=[]
    for index,rows in groups.items():
        runs=[];failures=[]
        for row in rows:
            if row['state']!='succeeded':failures.append(row['state']);continue
            path=project.root/'runs'/row['run_id']/'result.json'
            if not path.exists():failures.append('missing_result');continue
            r=read(path)
            if r.get('computation_signature')!=row['signature']: failures.append('incompatible_result');continue
            if not r['audit']['passed']:failures.append('audit_failed')
            runs.append(r)
        complete=len(runs)==len(rows) and not failures
        s=dict(candidate=index, scenario={k:v for k,v in rows[0]['scenario'].items() if k!='seed'},
               completed=len(runs), expected=len(rows), failures=failures, qualified=False,
               total_tons=None,coal_tons=None,spoil_tons=None,unit_cost=None,pareto=False)
        if runs:
            for key in ['total_tons','coal_tons','spoil_tons','empty_distance_km','swap_count','avg_shovel_utilization_pct','swap_queue_min']:
                values=[r['kpi'][key] for r in runs];s[key]=statistics.mean(values)
            vals=[r['kpi'].get('swap_arrival_soc_min_pct') for r in runs]
            vals=[v for v in vals if v is not None];s['lowest_arrival_soc_pct']=min(vals) if vals else None
            s['minimum_total_tons']=min(r['kpi']['total_tons'] for r in runs)
            s['target_pass_count']=sum(all(r['kpi'][k]>=v for k,v in campaign['targets'].items()) for r in runs)
            evaluations=[evaluate(r,campaign['costs'],campaign['targets']) for r in runs]
            if evaluations[0]['total'] is not None:
                s['total_cost']=statistics.mean(v['total'] for v in evaluations)
                tons=sum(r['kpi']['total_tons'] for r in runs)
                s['unit_cost']=sum(v['total'] for v in evaluations)/tons if tons>0 else None
            s['qualified']=complete and s['target_pass_count']==len(rows)
            s['economic_eligible']=s['qualified'] and not missing and s.get('unit_cost') is not None
        summaries.append(s)
    eligible=[s for s in summaries if s.get('economic_eligible')]
    for a in eligible:
        a['pareto']=not any(b['total_tons']>=a['total_tons'] and b['total_cost']<=a['total_cost'] and
                            (b['total_tons']>a['total_tons'] or b['total_cost']<a['total_cost']) for b in eligible if b is not a)
    recommend=min(eligible,key=lambda s:s['unit_cost'])['candidate'] if eligible else None
    return dict(created=stamp(),campaign_id=campaign['id'],summaries=summaries,recommended_candidate=recommend,
                missing_costs=missing, basis='统一已填费率、同模型与共同种子；所有种子审计通过且分别满足目标，才进入推荐。完整费用指本软件声明范围，并非企业全成本。',
                target_rule='每次运行分别检查煤、剥离与总量目标；均值达标不能代替逐次达标。',
                uncertainty='样本情景结果，不保证未来班次达标；未完成或失败方案保留。')


def export_comparison(project,campaign,folder):
    output=compare_campaign(project,campaign);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    stem=folder/f'方案比较_{campaign["id"][:8]}'
    write(stem.with_suffix('.json'),dict(campaign=campaign,comparison=output))
    fields=['candidate','completed','expected','total_tons','coal_tons','spoil_tons','minimum_total_tons',
            'unit_cost','lowest_arrival_soc_pct','swap_count','empty_distance_km','qualified','economic_eligible','pareto','failures']
    with stem.with_suffix('.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for s in output['summaries']:w.writerow(s)
    def show(value):
        if value is None:return '未计入'
        if isinstance(value,float):return f'{value:,.3f}'
        return html.escape(str(value))
    labels=['方案','资源配置','完成','总量 t','采煤 t','剥离 t','最低到站 SOC %','条件单位费用','状态']
    lines=[]
    for s in output['summaries']:
        status='候选内单位费用较低' if s['candidate']==output['recommended_candidate'] else '满足执行与目标' if s['qualified'] else '未完成或不满足执行/目标'
        config=s['scenario'];resource=f'{config["truck_count"]}车<br>{config["shovel_count"]}铲/{config["station_count"]}站<br>{config["battery_packs_per_station"]}电池/站'
        cells=[str(s['candidate']+1),resource,f'{s["completed"]}/{s["expected"]}']
        cells += [f'{s[k]:,.0f}' if s[k] is not None else '待计算' for k in ['total_tons','coal_tons','spoil_tons']]
        cells += [f'{s["lowest_arrival_soc_pct"]:.2f}' if s.get('lowest_arrival_soc_pct') is not None else '无到站事件',
                  f'{s["unit_cost"]:.3f}' if s['unit_cost'] is not None else '未计入',status]
        lines.append('<tr>'+''.join('<td>'+v+'</td>' for v in cells)+'</tr>')
    body='<!DOCTYPE html><html><head><meta charset="utf-8"><style>body{font-family:Microsoft YaHei,sans-serif;color:#263c50;font-size:10pt}table{border-collapse:collapse;width:100%;font-size:9pt}td,th{border:1px solid #cdd9e2;padding:5px}th{background:#e7eff7}h1{color:#173d5a;font-size:19pt}h2{font-size:13pt}</style></head><body>'
    body+='<h1>矿山资源方案比较报告</h1><p>项目：'+html.escape(project.meta['name'])+'　生成：'+output['created']+'</p>'
    body+='<p>矿场版本 r'+str(campaign['mine_revision']).zfill(4)+'　共同种子数 '+str(len(campaign['seeds']))+'　'+html.escape(campaign['scope'])+'</p>'
    body+='<table><tr>'+''.join('<th>'+label+'</th>' for label in labels)+'</tr>'+''.join(lines)+'</table>'
    body+='<p>'+html.escape(output['basis'])+'</p><p>'+html.escape(output['target_rule'])+'</p><p>'+html.escape(output['uncertainty'])+'</p>'
    names={'energy_price_per_kwh':('电价','费用单位/kWh'),'vehicle_fee_per_hour':('车辆费','费用单位/车·h'),
           'shovel_fee_per_hour':('电铲费','费用单位/台·h'),'station_fee_per_hour':('站点费','费用单位/站·h'),
           'turnover_slot_fee_per_hour':('周转电池费','费用单位/名额·h'),'swap_service_fee_per_event':('换电服务费','费用单位/次'),
           'maintenance_fee_per_km':('维护费','费用单位/km')}
    body+='<h2>统一计费假设</h2><table><tr><th>项目</th><th>费率</th><th>单位或说明</th></tr>'
    for key,(label,unit) in names.items():
        value=show(campaign['costs'].get(key))
        if key=='energy_price_per_kwh' and campaign['costs'].get('swap_fee_includes_energy'):value='包含在换电服务费中';unit='不重复计费'
        body+='<tr><td>'+label+'</td><td>'+value+'</td><td>'+unit+'</td></tr>'
    target_names={'total_tons':'总运输量','coal_tons':'采煤量','spoil_tons':'剥离量'}
    body+='</table><h2>生产目标</h2><p>'+('；'.join(target_names[k]+'至少'+f'{v:,.0f} t' for k,v in campaign['targets'].items()) or '未设置生产目标，仅比较产能与声明范围内费用。')+'</p>'
    body+='<p>未填费用项：'+html.escape('、'.join(names[k][0] for k in output['missing_costs']) or '无；仍仅覆盖所声明费用范围')+'</p></body></html>'
    stem.with_suffix('.html').write_text(body,encoding='utf8')
    return stem


def backup_project(project,destination):
    destination=Path(destination).resolve()
    if destination.is_relative_to(project.root):raise ValueError('备份请保存在当前项目文件夹之外，避免备份包含自身')
    destination.parent.mkdir(parents=True,exist_ok=True)
    tmp=destination.with_name(destination.name+'.writing');manifest={}
    try:
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for p in project.root.rglob('*'):
                if not p.is_file() or p.name=='.desktop.lock' or p.name.endswith('.writing'):continue
                key=p.relative_to(project.root).as_posix();data=p.read_bytes()
                manifest[key]=hashlib.sha256(data).hexdigest();z.writestr(key,data)
            z.writestr('_backup_manifest.json',json.dumps(dict(schema='project-backup.v1',created=stamp(),files=manifest),ensure_ascii=False))
        with zipfile.ZipFile(tmp) as z:
            if z.testzip():raise ValueError('备份压缩校验失败')
        tmp.replace(destination)
    finally:
        if tmp.exists():tmp.unlink()
    return dict(path=str(destination),files=len(manifest),sha256=sha(destination))


def restore_backup(archive,parent,name):
    parent=Path(parent).resolve();target=(parent/name).resolve()
    if target.parent!=parent or not name.strip() or target.exists():raise ValueError('恢复目录必须是父目录下尚不存在的新文件夹')
    if target.drive.upper()!='D:':raise ValueError('项目请恢复到D盘')
    # Validate every member before writing anything. No extraction of traversal or links.
    with zipfile.ZipFile(archive) as z:
        manifest=json.loads(z.read('_backup_manifest.json'))
        if manifest.get('schema')!='project-backup.v1':raise ValueError('不支持的备份格式')
        expected=set(manifest['files'])|{'_backup_manifest.json'}
        if len(z.namelist())!=len(set(z.namelist())) or set(z.namelist())!=expected:raise ValueError('备份成员与清单不一致')
        for info in z.infolist():
            key=info.filename;parts=PurePosixPath(key).parts
            if '\\' in key or ':' in key or '..' in parts or key.startswith('/') or (info.external_attr>>16)&0o170000==0o120000:
                raise ValueError('备份含不安全路径')
            if info.file_size>2*1024**3:raise ValueError('备份单文件超出支持范围')
        if sum(i.file_size for i in z.infolist())>shutil.disk_usage(parent).free-512*1024**2:raise ValueError('恢复所需磁盘空间不足')
        for key,digest in manifest['files'].items():
            if hashlib.sha256(z.read(key)).hexdigest()!=digest:raise ValueError('备份内容校验失败：'+key)
        staging=parent/('.restore_'+uuid.uuid4().hex);staging.mkdir()
        try:
            for key in manifest['files']:
                dest=staging/key;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(z.read(key))
            # Do not reinterpret pending tasks as still running after restore.
            for p in (staging/'jobs').glob('*.json'):
                job=read(p)
                job['project']=str(target/'project.json')
                if job['state'] in {'running','queued','cancelling'}:job.update(state='interrupted',message='备份恢复，原进程未恢复')
                write(p,job)
            Project(staging/'project.json',recover=False)
            staging.rename(target)
        except Exception:
            # Only the just-created staging directory is removed, after containment check.
            if staging.parent==parent and staging.name.startswith('.restore_'):shutil.rmtree(staging)
            raise
    return target/'project.json'


def diagnostic_bundle(project,destination,log_text=''):
    """Local, explicit export. Contains summaries, not raw telemetry or replay paths."""
    output=Path(destination)
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        summary=dict(version=VERSION,created=stamp(),case=project.meta['case'],revision=project.current_revision,
                     bundle=project.meta['bundle_id'],scenario=project.meta['scenario'])
        z.writestr('environment.json',json.dumps(summary,ensure_ascii=False,indent=2))
        jobs=[{k:r.get(k) for k in ['id','kind','state','message','created','updated']} for p in (project.root/'jobs').glob('*.json') for r in [read(p)]]
        z.writestr('jobs.json',json.dumps(jobs,ensure_ascii=False,indent=2))
        z.writestr('session_log.txt',log_text)
        z.writestr('说明.txt','本地诊断导出，未自动上传。日志可能含本机路径，请在发送给他人前检查。未包含原始遥测、完整回放和策略权重。')
    return output

"""Verify rerun artifacts and publish detailed, reproducible comparison tables."""
from collections import defaultdict
import argparse
import csv
from html import escape
from math import isclose
from statistics import mean

from core import ASSETS, Project, evaluate, read, sha, stamp, write
from operations import export_comparison
from rerun_workbench import LOCAL, OUT, REPLAY_PROJECT, TRAFFIC, V12, RECOVERY
from shovel_mobility import KEY


CAMPAIGN = '93e02d3f54a94fbe87c9844d19b8c9fd'
RESOURCE_FIELDS = ('truck_count','shovel_count','station_count','battery_packs_per_station')
FAMILY_LABELS = {V12:'资源扩容', TRAFFIC:'交通与到铲预测', RECOVERY:'设施停运与复运',
                 LOCAL:'项目交通算例', 'main':'百车换电配置与铲位移动'}
CORE_MEASURES = ('total_tons','coal_tons','spoil_tons','load_wait','swap_wait',
                 'total_wait','return_count','minimum_swap_soc','unit_cost')
PRODUCTION = ('total_tons','coal_tons','spoil_tons')
NAMES = dict(total_tons='运量 t',coal_tons='采煤 t',spoil_tons='剥离 t',load_wait='装载等待 车·min',
             swap_wait='换电等待 车·min',total_wait='总等待 车·min',return_count='返场车辆',
             minimum_swap_soc='最低到站 SOC %',unit_cost='单位费用 / t')
RESOURCE_METHODS = {row['method']:row['label'] for row in
                    read(ASSETS/'study_archive/resource_matrix.json')['cells']}


def all_present(out):
    return all((out/'runs'/j['id']/'result.json').is_file() for j in read(out/'manifest.json')['jobs'])


def saved_batch():
    project = Project(REPLAY_PROJECT/'project.json',recover=False)
    path = project.root/'campaigns'/f'{CAMPAIGN}.json'
    campaign = read(path)
    hit = []
    for row in campaign['rows']:
        job = read(project.root/'jobs'/f'{row["run_id"]}.json')
        if job['state'] != 'succeeded':
            raise ValueError(f'项目班次 {row["run_id"]} 当前状态 {job["state"]}')
        r = read(project.path(job['output']))
        if (r['computation_signature']!=row['signature']
                or sha(project.path(r['replay_file']))!=r['replay_sha256']):
            raise ValueError('项目班次的配置或回放校验不一致')
        vals = evaluate(r,campaign['costs'],campaign['targets'])
        row['state'] = 'succeeded'
        hit.append((row,r,vals))
    campaign['state'] = 'complete'
    write(path,campaign)
    # Same resource count with different working-face behavior is placed in
    # two selectable batches. Each native matrix key stays unambiguous.
    for moving,suffix in ((True,'移动铲位'),(False,'固定铲位')):
        picked = [dict(row,candidate=index) for index,row in enumerate(
            row for row,_,_ in hit if bool(row['scenario'].get(KEY))==moving)]
        sub = dict(campaign,id=f'{CAMPAIGN}-{suffix}',rows=picked,name=suffix)
        write(project.root/'campaigns'/f'{sub["id"]}.json',sub)
        export_comparison(project,sub,project.root/'reports'/suffix)
    return project,campaign,hit


def get_stats(result):
    k = result['kpi']
    v = {name:k[key] for name,key in
         (('total_tons','total_tons'),('coal_tons','coal_tons'),('spoil_tons','spoil_tons'))}
    if 'return_count' in k:
        v.update(load_wait=k['load_queue_min'],swap_wait=k['swap_queue_min'],
                 total_wait=sum(k[x] for x in ('load_queue_min','dump_queue_min',
                                               'swap_queue_min','dispatch_hold_min')),
                 return_count=k['return_count'],minimum_swap_soc=k['swap_arrival_soc_min_pct'],
                 unit_cost=result.get('unit_cost'))
    else:
        wait=k.get('total_wait_truck_min')
        if wait is None:
            wait=sum(k.get(x,0) for x in ('loading_wait_truck_min','unloading_wait_truck_min',
                       'swap_wait_truck_min','traffic_wait_truck_min','planned_launch_wait_truck_min',
                       'dispatch_hold_truck_min'))
        v.update(load_wait=k.get('loading_wait_truck_min'),swap_wait=k.get('swap_wait_truck_min'),
                 total_wait=result.get('diagnostics',{}).get('waiting',wait),
                 return_count=k['returned'],minimum_swap_soc=k.get('min_swap_arrival_soc'),
                 unit_cost=k.get('conditional_cny_per_t'))
    return v


def old_tons(job):
    row=job['old']
    return row['tonnes'] if job['family']==V12 else row.get('kpi',row)['total_tons']


def describe(job):
    family=job['family']
    if family == V12:
        design = job['design']
        return (job['case'], '/'.join(map(str,design['configuration'])), RESOURCE_METHODS[design['policy']], design['seed'])
    if family == LOCAL:
        opt = job['options']
        event = '故障' if opt.get('incidents') else '无故障'
        return (event, f'{opt["truck_count"]}车／{opt["shift_min"]}分钟',
                f'{opt["preset"]}/{opt["arm"]}', opt['seed'])
    conf = job['config']
    resources = '/'.join(str(conf[k]) for k in RESOURCE_FIELDS)
    condition = job['arm'] if family == RECOVERY else '/'.join(str(job[k]) for k in ('group','road'))
    return condition,resources,job['label'],job['seed']


def assess(saved, stats, resources, costs, goals):
    """Use the project tariff for every run, including the traffic engine."""
    kpi = saved['kpi']
    distance = kpi.get('distance_km_by_type')
    if distance is None:
        distance = {'empty':kpi['empty_km'],'loaded':kpi['loaded_km']}
    energy = kpi['equivalent_energy_kwh_assumed'] if 'equivalent_energy_kwh_assumed' in kpi else kpi['battery_equivalent_kwh']
    swaps = kpi['swap_count'] if 'swap_count' in kpi else kpi['swaps']
    normalized = dict(run_id=saved.get('run_id',''),result_identity=saved.get('result_identity',''),
                      kpi={**kpi,'distance_km_by_type':distance,'equivalent_energy_kwh_assumed':energy,'swap_count':swaps},
                      parameters=resources,audit=saved['audit'])
    result = evaluate(normalized,costs,goals)
    return dict(unit_cost=result['unit_cost'],total_cost=result['total'],cost_components=result['components'],
                target_met=result['target_met'],target_gap={k:stats[k]-goals[k] for k in PRODUCTION},
                shift_min=resources['shift_min'])


def configuration(job,saved):
    if job['family'] == V12:
        return {k:saved['parameters'][k] for k in (*RESOURCE_FIELDS,'shift_min')}
    return job['options'] if job['family'] == LOCAL else job['config']


def comparable(family,condition,shift_min):
    if family == V12 and condition == 'spoil':
        return '全剥离工况'
    if shift_min != 1260:
        return '非21小时班次'
    return '煤剥混合21小时'


def read_result(out, job, costs, goals):
    run = out/'runs'/job['id']/'result.json'
    saved = read(run)
    replay = run.parent/saved['rerun_replay']
    if saved['run_spec']!=job or sha(replay)!=saved['rerun_replay_sha256']:
        raise ValueError(f'Rerun identity or replay integrity failure: {job["id"]}')
    stats = get_stats(saved)
    total = stats['total_tons']
    if not isclose(total,stats['coal_tons']+stats['spoil_tons']):
        raise ValueError(f'Material totals do not balance: {job["id"]}')
    original = old_tons(job)
    verified = saved['audit']['passed'] and saved.get('outage_audit',{'passed':True})['passed']
    condition, resources, method, seed = describe(job)
    checking = assess(saved,stats,configuration(job,saved),costs,goals)
    stats.update(checking)
    scope = comparable(job['family'],condition,checking['shift_min'])
    return dict(id=job['id'], family=job['family'], condition=condition, resources=resources, method=method,
                seed=seed, audit=verified, original_tons=original, delta_tons=total-original, scope=scope,
                replay=str(replay), replay_sha256=saved['rerun_replay_sha256'], **stats)


def format_value(value):
    if value is None:
        return '—'
    if isinstance(value,bool):
        return '通过' if value else '未通过'
    if isinstance(value,(int,float)):
        return f'{value:,.3f}'.rstrip('0').rstrip('.') if not isinstance(value,int) else f'{value:,}'
    return value


def write_table(path, rows, fields):
    with path.open('w',encoding='utf-8-sig',newline='') as handle:
        output=csv.DictWriter(handle,fields,extrasaction='ignore')
        output.writeheader()
        output.writerows(rows)


def html_table(headers, rows):
    heading=''.join(f'<th>{escape(x)}</th>' for x in headers)
    body=''.join('<tr>'+''.join(f'<td>{escape(format_value(x))}</td>' for x in row)+'</tr>' for row in rows)
    return f'<table><thead><tr>{heading}</tr></thead><tbody>{body}</tbody></table>'


def observations(main,summary,rows):
    text=[]
    for condition in ('固定铲位','移动铲位'):
        setup=sorted((r for r in main if r['condition']==condition),key=lambda r:r['resources'])
        left,right=setup
        difference=right['total_tons']-left['total_tons']
        wait=right['swap_wait']-left['swap_wait']
        candidates=[r for r in setup if r['audit'] and all(r['target_met'].values())]
        winner=(f'达标方案中单位费用最低的是每站 {min(candidates,key=lambda r:r["unit_cost"])["resources"].split("/")[-1]} 块。'
                if candidates else '两组均未同时达到总运量、采煤和剥离目标。')
        text.append(f'{condition}下，每站从 5 块增至 6 块，班次运量变化 {difference:+,.0f} t，'
                    f'换电等待变化 {wait:+,.1f} 车·min。{winner}')
    for capacity in (5,6):
        fixed,moving=[next(r for r in main if r['condition']==cond and r['resources'].endswith(f'/{capacity}'))
                      for cond in ('固定铲位','移动铲位')]
        diff=moving['total_tons']-fixed['total_tons']
        text.append(f'每站 {capacity} 块的配对结果中，移动铲位使运量变化 {diff:+,.0f} t，'
                    f'采煤量变化 {moving["coal_tons"]-fixed["coal_tons"]:+,.0f} t，'
                    f'装载等待变化 {moving["load_wait"]-fixed["load_wait"]:+,.1f} 车·min。')
    comparisons=defaultdict(list)
    for group in summary:
        if group['family']==V12:
            comparisons[group['condition'],group['resources']].append(group)
    for (condition,resources),groups in comparisons.items():
        group=max(groups,key=lambda x:x['total_tons'])
        text.append(f'资源扩容中，{"煤剥混合" if condition=="mixed" else "全剥离"} {resources} 的已算方案中，'
                    f'{group["method"]} 平均运量最高，为 {group["total_tons"]:,.0f} t，'
                    f'完整审计通过 {group["passed"]}/{group["n"]}。')
    for condition,method in (('validation/ordinary','到铲预测与车流 MCF'),('paired/ordinary','到铲预测与车流 MCF')):
        group=[r for r in rows if r['family']==TRAFFIC and r['condition']==condition]
        left={r['seed']:r for r in group if '选择性等待' in r['method']}
        right={r['seed']:r for r in group if r['method']==method}
        if left.keys()!=right.keys() or not left:
            continue
        deltas=[right[s]['total_tons']-left[s]['total_tons'] for s in left]
        waiting=[right[s]['load_wait']-left[s]['load_wait'] for s in left]
        text.append(f'{"五班验证" if condition.startswith("validation") else "三班探索"}中，'
                    f'到铲预测与车流 MCF 相对选择性等待＋MCF 平均运量变化 {mean(deltas):+,.1f} t，'
                    f'装载等待变化 {mean(waiting):+,.1f} 车·min。')
    for r in summary:
        if r['family']!=RECOVERY or r['condition']!='fault':
            continue
        original_method=r['method'] if r['method'] in ('原 SS-AMBC','前瞻 R14') else '原 SS-AMBC'
        normal=next((x for x in summary if x['family']==RECOVERY and x['condition']=='normal'
                     and x['method']==original_method),None)
        if normal and normal['n']==r['n']:
            text.append(f'设施停运时，{r["method"]} 平均运量 {r["total_tons"]:,.0f} t，'
                        f'比其正常运行参照变化 {r["total_tons"]-normal["total_tons"]:+,.0f} t。')
    return text


def group_key(family,condition,resources,method,identity):
    # Local snapshots may use different model revisions even with the same
    # seed and named policy. Keep them individually traceable.
    return (family,condition,resources,method,identity if family == LOCAL else '')


def summarize_group(key,rows,expected):
    family,condition,resources,method,identity = key
    scope = rows[0]['scope']
    n = len(rows)
    totals = [r['total_cost'] for r in rows]
    production = sum(r['total_tons'] for r in rows)
    volumes = {k:sum(r['target_met'][k] for r in rows) for k in PRODUCTION}
    both = sum(r['audit'] and all(r['target_met'].values()) for r in rows)
    passed = sum(r['audit'] for r in rows)
    cost = sum(totals)/production if production and all(t is not None for t in totals) else None
    qualified = scope == '煤剥混合21小时' and n == expected and both == n and cost is not None
    means = {x:(mean(v) if (v:=[r[x] for r in rows if r[x] is not None]) else None) for x in CORE_MEASURES}
    means['unit_cost'] = cost
    return dict(family=family,condition=condition,resources=resources,method=method,scenario_id=identity,
                scope=scope,shift_min=rows[0]['shift_min'],expected=expected,n=n,passed=passed,
                passed_total=volumes['total_tons'],passed_coal=volumes['coal_tons'],passed_spoil=volumes['spoil_tons'],
                passed_all=sum(all(r['target_met'].values()) for r in rows),passed_all_audited=both,
                qualified=qualified,recommended=False,mean_total_cost=mean(totals) if all(t is not None for t in totals) else None,
                worst_soc=min((r['minimum_swap_soc'] for r in rows if r['minimum_swap_soc'] is not None),default=None),
                **means)


def recommend(summary):
    pools=defaultdict(list)
    for row in summary:
        key=(row['family'],'固定与移动铲位' if row['family']=='main' else row['condition'])
        pools[key].append(row)
    winners=[]
    for (family,condition),pool in pools.items():
        if any(row['n']!=row['expected'] for row in pool):
            continue
        good=[r for r in pool if r['qualified']]
        if good:
            best=min(r['unit_cost'] for r in good)
            for row in good:
                if isclose(row['unit_cost'],best,abs_tol=1e-9,rel_tol=0):
                    row['recommended']=True
                    winners.append(row)
    return winners


def publish(out, *, allow_partial=False, primary_only=False):
    project,campaign,active=saved_batch()
    costs,goals=campaign['costs'],campaign['targets']
    main=[]
    for row,r,fee in active:
        stats=get_stats(r)
        stats.update(assess(r,stats,row['scenario'],costs,goals))
        main.append(dict(id=r['run_id'], family='main', condition='移动铲位' if row['scenario'].get(KEY) else '固定铲位',
                         resources='/'.join(str(row['scenario'][k]) for k in RESOURCE_FIELDS), method='SS-AMBC',
                         seed=row['scenario']['seed'], audit=r['audit']['passed'], original_tons=None, delta_tons=None,
                         scope='煤剥混合21小时',replay=str(project.path(r['replay_file'])),
                         replay_sha256=r['replay_sha256'], **stats))
    manifest=read(out/'manifest.json')
    jobs=[] if primary_only else manifest['jobs']
    missing=[j['id'] for j in jobs if not (out/'runs'/j['id']/'result.json').is_file()]
    if missing and not allow_partial:
        raise ValueError(f'{len(missing)} runs remain. The completed suite is not ready to publish.')
    unresolved=set(missing)
    rows = [read_result(out,j,costs,goals) for j in jobs if j['id'] not in unresolved]+main
    for row in rows:
        row.update(pass_total=row['target_met']['total_tons'],pass_coal=row['target_met']['coal_tons'],
                   pass_spoil=row['target_met']['spoil_tons'],pass_all=all(row['target_met'].values()),
                   gap_total=row['target_gap']['total_tons'],gap_coal=row['target_gap']['coal_tons'],
                   gap_spoil=row['target_gap']['spoil_tons'])
        row.update({f'fee_{k}':v for k,v in row['cost_components'].items()})
    grouped = defaultdict(list)
    sizes = defaultdict(int)
    for job in jobs:
        condition,resources,method,_=describe(job)
        sizes[group_key(job['family'],condition,resources,method,job['id'])]+=1
    for row in rows:
        grouped[group_key(row['family'],row['condition'],row['resources'],row['method'],row['id'])].append(row)
    summary = [summarize_group(key,group,sizes.get(key,len(group))) for key,group in grouped.items()]
    prefix = '百车先行批' if primary_only else '阶段快照' if missing else '完整重跑'
    winners=recommend(summary) if not missing else []
    findings=observations(main,summary,rows)
    write(out/f'{prefix}汇总.json',dict(created=stamp(),completed=len(rows),missing=missing,main=main,
                                     summary=summary,findings=findings,recommended=winners,campaign=campaign,
                                     planned=len(jobs)+len(main)))
    write_table(out/f'{prefix}逐班.csv',rows,
                ['id','family','condition','resources','method','shift_min','scope','seed','audit',
                 'pass_total','pass_coal','pass_spoil','pass_all','gap_total','gap_coal','gap_spoil','total_cost',*CORE_MEASURES,
                 *(f'fee_{k}' for k in costs if k!='swap_fee_includes_energy'),
                 'original_tons','delta_tons','replay','replay_sha256'])
    write_table(out/f'{prefix}分组.csv',summary,
                ['family','condition','resources','method','scenario_id','shift_min','scope','expected','n','passed',
                 'passed_total','passed_coal','passed_spoil','passed_all','passed_all_audited','qualified',
                 'recommended','mean_total_cost',*CORE_MEASURES,'worst_soc'])
    headers=['工况','资源','方法','时长 min','审计','总量达标','采煤达标','剥离达标','三项达标且审计通过',
             '班均总费用','总运量 t','采煤 t','剥离 t','单位费用 / t','推荐']
    body=[]
    for key,label in FAMILY_LABELS.items():
        batch=[r for r in summary if r['family']==key]
        if batch:
            t=html_table(headers,((r['condition'],r['resources'],r['method'],r['shift_min'],
                                  *(f'{r[k]}/{r["expected"]}' for k in ('passed','passed_total','passed_coal',
                                                                     'passed_spoil','passed_all_audited')),
                                  r['mean_total_cost'],*(r[k] for k in PRODUCTION),r['unit_cost'],
                                  '组内最低' if r['recommended'] else '—') for r in batch))
            body.append(f'<h2>{label}</h2>{t}')
    status='百车移动与固定铲位先行批已完成。' if primary_only else f'共完成 {len(rows)} 次，尚有 {len(missing)} 次未完成。'
    note='百车主项目采用 87 t/趟和现有费率。资源与复运组采用 87 t/趟，使用原比较路网及固定铲位。交通组采用煤 49.5 t、剥离 87 t 的重量与容积规则。'
    goals = campaign['targets']
    target_note=(f'新版21小时煤剥混合班次目标为总运量 {goals["total_tons"]:,.0f} t、'
                 f'采煤 {goals["coal_tons"]:,.0f} t、剥离 {goals["spoil_tons"]:,.0f} t。'
                 '目标按单趟载重口径同比换算。全剥离和非21小时班次列出数值对照，分别评价。')
    tariff=(('energy_price_per_kwh','电价','千瓦时'),('vehicle_fee_per_hour','车辆','车小时'),
            ('shovel_fee_per_hour','电铲','台小时'),('station_fee_per_hour','站点','站小时'),
            ('turnover_slot_fee_per_hour','电池周转位','位小时'),('swap_service_fee_per_event','换电','次'),
            ('maintenance_fee_per_km','里程维护','公里'))
    rates='，'.join(f'{name} {costs[key]:g}/{unit}' for key,name,unit in tariff
                   if costs.get(key) is not None)+'。'
    picks=[f'{FAMILY_LABELS[r["family"]]} · {r["condition"]} · {r["resources"]} · {r["method"]}'
           f' · {r["unit_cost"]:.4f}/吨' for r in winners]
    (out/f'{prefix}报告.html').write_text(
        '<!doctype html><meta charset="utf-8"><title>工作台运营实验重跑</title>'
        '<style>body{font:15px Segoe UI,Microsoft YaHei,sans-serif;margin:36px;color:#182c3e}'
        'h1,h2{color:#164663}table{border-collapse:collapse;width:100%;margin-bottom:22px}'
        'th,td{padding:9px 10px;border-bottom:1px solid #d5e2eb;text-align:right}'
        'th{background:#eaf1f7}td:first-child,td:nth-child(3),th:first-child,th:nth-child(3){text-align:left}</style>'
        f'<h1>矿山运营决策工作台实验重跑</h1><p>{status}</p><p>{note}</p><p>{target_note}</p>'
        '<p>各次按项目示例费率重算。'+rates+' 单位费用按组内总费用除以总运量。组内每个班次均满足三项目标且通过审计的方案才可推荐。</p>'
        '<h2>各组达标方案中的最低单位费用</h2><ul>'+''.join(f'<li>{escape(item)}</li>' for item in picks)
        +'</ul>'
        '<h2>结果解读</h2><ul>'+''.join(f'<li>{escape(item)}</li>' for item in findings)
        +'</ul>'+''.join(body),
        encoding='utf-8')
    return dict(completed=len(rows),missing=len(missing),prefix=prefix)


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',default=OUT,type=type(OUT))
    p.add_argument('--allow-partial',action='store_true')
    p.add_argument('--primary-only',action='store_true')
    opts=p.parse_args()
    print(publish(opts.out,allow_partial=opts.allow_partial,primary_only=opts.primary_only))

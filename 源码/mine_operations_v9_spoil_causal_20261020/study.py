"""Seven frozen strategies on the original ten-shovel spoil-only facility map."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse
import hashlib
import json
import os
import statistics
import time

W = Path(__file__).resolve().parent
ENGINE = None
POLICIES = ['basic', 'immediate_mcf', 'fixed_0p050', 'ss_ambc', 'd3qn_mcf', 'ss_d3qn_a', 'ss_d3qn_b']
NAMES = dict(zip(POLICIES, ['Basic', '立即MCF', '固定MCF', '原SS-AMBC', '原D3QN', 'A', 'B']))
PARAMS = dict(shovel_count=10, station_count=5, battery_packs_per_station=5)
FLEETS = [60, 100, 140, 180, 220, 300]
SEEDS = list(range(20462001, 20462006))


def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))


def write(p, x):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x, ensure_ascii=False, indent=2), encoding='utf-8')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def init():
    global ENGINE
    from operations_engine import OperatingEngine
    ENGINE = OperatingEngine()


def preservation():
    roots = [W.parent / n for n in ['mine_operations_v4_spoil_20261020', 'mine_operations_v7_ssambc_20261020', 'mine_operations_v8_immediate_20261020']]
    paths = [p for root in roots for p in root.rglob('*') if p.is_file()
             and '__pycache__' not in p.parts and (p.suffix in ['.py', '.json'] and 'replays' not in p.parts)]
    return {str(p.relative_to(W.parent)):sha(p) for p in paths}


def invoke(policy, seed, truck_count, shift_min=1260):
    actual = 'fixed_0p050' if policy == 'immediate_mcf' else policy
    config = {'batch_window_min':0.0} if policy == 'immediate_mcf' else None
    return ENGINE.run(actual, seed=seed, truck_count=truck_count, shift_min=shift_min,
                      **PARAMS, config_override=config, include_log=True)


def worker(job):
    from operations_engine import hash_payload
    from replay_io import save, compact, expand
    from src.independent_audit import audit_serialized_log
    token = hash_payload({'model':ENGINE.table_hash,'job':job})
    out = W/'results/runs'/(token+'.json')
    replay = W/'results/replays'/(token+'.json.gz')
    if out.exists() and replay.exists():
        r = read(out)
        if r['replay_sha256'] == sha(replay):
            return r
    r = invoke(**job)
    log = r.pop('replay_log')
    assert expand(compact(log)) == log
    assert r['kpi']['coal_tons'] == 0
    assert all(x['material'] == 'spoil' for x in log['production_events'])
    fresh = audit_serialized_log(log, ENGINE.network, transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.0)
    assert fresh == r['audit']
    replay.parent.mkdir(parents=True, exist_ok=True)
    save(replay, log)
    # Count only completed jobs for haul-distance/tonne interpretation.
    routekm = sum(ENGINE.network.shortest_route(e['shovel_id'], e['dump_id'], 'dn145', 'loaded').distance_m/1000*e['payload_t']
                  for e in log['production_events'] if e['time'] <= log['shift_min'])
    r.update(label=job['policy'], independent_rechecked=True,
             completed_loaded_ton_km=routekm,
             replay_file=str(replay.relative_to(W)),replay_sha256=sha(replay))
    write(out,r)
    return r


def smoke():
    results = []
    for p in POLICIES:
        r = invoke(p, SEEDS[0], 60, shift_min=120)
        log = r.pop('replay_log')
        assert r['kpi']['coal_tons']==0
        assert len(ENGINE.network.mine['facilities']) == 26
        assert len({x['shovel_id'] for x in log['production_events']}) <= 10
        results.append({'policy':p,'audit':r['audit'],'physical':r['physical_audit'],'tons':r['kpi']['total_tons']})
    write(W/'results/smoke.json', {'model':ENGINE.table_hash,'cases':results})
    assert all(r['physical']['passed'] for r in results), 'Stop for engineering diagnosis'
    print('Seven smoke cases passed',flush=True)


def costs(r):
    p,k = r['parameters'],r['kpi']
    return k['equivalent_energy_kwh_assumed'] + p['shift_min']/60*(10*p['truck_count']+100*p['shovel_count']+20*p['station_count']+2*p['station_count']*p['battery_packs_per_station'])+20*k['swap_count']


def analyze(rows):
    from replay_io import load
    from scipy.stats import t
    import math
    groups, paired, eq = [], [], []
    metrics = ['total_tons','avg_shovel_utilization_pct','truck_queue_min','load_queue_min', 'dump_queue_min',
               'swap_queue_min','dispatch_hold_min','swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct',
               'batch_count','mean_batch_size','mean_batch_window_min','swap_count','empty_distance_ratio','equivalent_kwh_per_t',
               'charging_slot_utilization_pct','avg_swap_wait_min']
    def stat(xs):
        mean=statistics.mean(xs)
        half=float(t.ppf(.975,len(xs)-1))*statistics.stdev(xs)/math.sqrt(len(xs))
        return {'mean':mean,'ci95':[mean-half,mean+half]}
    for n in FLEETS:
        group = {'truck_count':n,'methods':{}}
        immediate = {r['parameters']['seed']:r for r in rows if r['label']=='immediate_mcf' and r['parameters']['truck_count']==n}
        for p in POLICIES:
            rr = [r for r in rows if r['label']==p and r['parameters']['truck_count']==n]
            # Basic has no MCF batches: zero is an internal placeholder only,
            # and is displayed as not applicable rather than a measured batch.
            mm = {k:statistics.mean(r['kpi'].get(k,0.0) for r in rr) for k in metrics}
            mm.update(full_passed=sum(r['audit']['passed'] for r in rr),physical_passed=sum(r['physical_audit']['passed'] for r in rr),
                      unit_cost=statistics.mean(costs(r)/r['kpi']['total_tons'] for r in rr),
                      completed_loaded_ton_km=statistics.mean(r['completed_loaded_ton_km'] for r in rr),
                      mean_completed_haul_km=statistics.mean(r['completed_loaded_ton_km']/r['kpi']['total_tons'] for r in rr),
                      worst_arrival_soc_pct=min(r['kpi']['swap_arrival_soc_min_pct'] for r in rr),
                      mean_shovel_jobs={s:statistics.mean(r['kpi']['shovel_jobs'][s] for r in rr) for s in rr[0]['kpi']['shovel_jobs']})
            if p != 'basic':
                mm['mcf_profile']={k:statistics.mean(r['kpi']['mcf_profile'][k] for r in rr) for k in rr[0]['kpi']['mcf_profile']}
            group['methods'][p] = mm
            right = {r['parameters']['seed']:r for r in rr}
            if p != 'immediate_mcf':
                gains=[100*(immediate[s]['kpi']['total_tons']/right[s]['kpi']['total_tons']-1) for s in SEEDS]
                delta=[immediate[s]['kpi']['total_tons']-right[s]['kpi']['total_tons'] for s in SEEDS]
                paired.append({'truck_count':n,'immediate_vs':p,'gain_pct':stat(gains),'delta_t':stat(delta),
                               'wins':sum(x>0 for x in delta),'ties':sum(x==0 for x in delta)})
            if p == 'ss_d3qn_a':
                for s in SEEDS:
                    left,rightrow=immediate[s],right[s]
                    eq.append({'truck_count':n,'seed':s,'same_execution_log':load(W/left['replay_file'])==load(W/rightrow['replay_file']),
                               'same_metrics':all(left['kpi'][k]==rightrow['kpi'][k] for k in metrics if k!='mean_batch_window_min')})
        groups.append(group)
    result={'stage':'frozen_policy_transfer_diagnostic_on_spoil_only','runs':len(rows),
            'groups':groups,'paired':paired,'a_equivalence':eq,'not_independent_confirmatory':True,
            'same_resource_scenario_for_all_policies':True,'no_training_or_tuning':True}
    write(W/'results/analysis.json',result)
    lines=['# 全剥离工况：立即MCF与冻结策略配对对比','',
           '沿用原V4的26设施、273条道路、10台剥离铲、5座换电站、每站5个电池周转名额。车队六档60/100/140/180/220/300。',
           '共七策略×六车队×五配对种子=210次；1260 min班次，800 kWh同质车队、100 t名义载荷、6 min换电、线性75 min充电参考。',
           '采用V7共同因果时钟、公共保守日历与修正后的独立审计，A/B与旧策略均冻结，无训练无调参。',
           '不是对旧V4结果的数值复现，不能把新旧工程差异归因于算法。非20种子正式确认。',
           '本轮新增只读性能计数，不改变MCF代价或分配。机器耗时在并行条件下记录，不能作为跨机器性能保证。','',
           '| 矿车 | 策略 | 运量t | 铲利用率% | 资源等待min/车 | 最低到站SOC均值% | 调度等待min/车 | 平均批量 | 完整/物理审计 | 示例费用/t |',
           '|---|---|---:|---:|---:|---:|---:|---:|---|---:|']
    for g in groups:
        n=g['truck_count']
        for p,m in g['methods'].items():
            batch_text = '不适用' if p == 'basic' else f"{m['mean_batch_size']:.3f}"
            lines.append(f"|{n}|{NAMES[p]}|{m['total_tons']:,.0f}|{m['avg_shovel_utilization_pct']:.2f}|{m['truck_queue_min']/n:.2f}|{m['swap_arrival_soc_min_pct']:.2f}|{m['dispatch_hold_min']/n:.3f}|{batch_text}|{m['full_passed']}/5；{m['physical_passed']}/5|{m['unit_cost']:.4f}|")
    lines += ['','资源等待为装载、卸载、换电累计队列/矿车数；到站SOC列是每运行最低值的五次均值，不是跨运行绝对最小值。','',
              '## 立即MCF的配对变化','', '| 矿车 | 对照 | 运量差t | 配对增幅% | 运量差95%区间 | 胜/平 |','|---|---|---:|---:|---|---|']
    for x in paired:
        lo,hi=x['delta_t']['ci95']
        lines.append(f"|{x['truck_count']}|{NAMES[x['immediate_vs']]}|{x['delta_t']['mean']:,.0f}|{x['gain_pct']['mean']:.2f}|[{lo:,.0f}, {hi:,.0f}]|{x['wins']}/{x['ties']}|")
    lines += ['','## 解释边界','',
              f"A与立即MCF执行回放相同：{sum(x['same_execution_log'] for x in eq)}/30；所列非计时指标相同：{sum(x['same_metrics'] for x in eq)}/30。",
              '区间仅为探索性配对统计，未用来声明多组正式显著性或等效。失败运行不剔除。',
              '未规定每工作面最低剥离量，因此吨位收益可能包含工作面和运距组合改变；应同时查看完成任务吨公里、平均重载运距与逐铲份额。',
              '不建道路拥堵、整站总功率或工作面进度配额；不能宣称企业实际利润或矿区全局运力上限。','']
    lines += ['## 立即MCF等待构成与任务组合','',
              '| 矿车 | 装载等待min/车 | 卸载等待min/车 | 换电等待min/车 | 换电次数 | 充电名额利用率% | 平均完成重载运距km | 完成任务吨公里 |',
              '|---|---:|---:|---:|---:|---:|---:|---:|']
    for g in groups:
        n=g['truck_count'];m=g['methods']['immediate_mcf']
        lines.append(f"|{n}|{m['load_queue_min']/n:.2f}|{m['dump_queue_min']/n:.2f}|{m['swap_queue_min']/n:.2f}|{m['swap_count']:.1f}|{m['charging_slot_utilization_pct']:.2f}|{m['mean_completed_haul_km']:.3f}|{m['completed_loaded_ton_km']:,.0f}|")
    lines += ['', '## 立即MCF求解开销诊断','',
              '| 矿车 | 单车批次占比% | 每次候选评估ms | 核心流求解ms | 清空合计ms | 最大网络节点（五次运行最大值的均值） | 最大网络弧（同口径） |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for g in groups:
        n=g['truck_count'];m=g['methods']['immediate_mcf']['mcf_profile']
        lines.append(f"|{n}|{100*m['single_vehicle_fraction']:.2f}|{m['mean_candidate_ms']:.4f}|{m['mean_solve_ms']:.4f}|{m['mean_clear_ms']:.4f}|{m['max_graph_nodes']:.1f}|{m['max_graph_arcs']:.1f}|")
    lines += ['', '以上是本机并行运行诊断，不是跨设备严格性能基准；清空计时不涵盖全部事件执行、神经触发特征或独立审计。',
              'Basic没有MCF批处理，其内部批次统计占位为0、报告显示不适用，不解释为实际MCF调用。','']
    (W/'全剥离工况MCF对比分析.md').write_text('\n'.join(lines),encoding='utf-8')
    return result


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--workers',type=int,default=6)
    ap.add_argument('--stage',choices=['smoke','run','finish'],default='run')
    args=ap.parse_args()
    for name in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:
        os.environ[name]='1'
    init()
    if args.stage=='smoke':
        smoke()
        return
    if args.stage=='finish':
        saved=read(W/'results/completed.json')
        assert saved['manifest']['model']==ENGINE.table_hash
        finish(saved['runs'],saved['manifest']['parent_hashes'])
        return
    engineering=read(W/'results/smoke.json')
    assert engineering['model']==ENGINE.table_hash
    before=preservation()
    jobs=[dict(policy=p,seed=s,truck_count=n) for n in FLEETS for p in POLICIES for s in SEEDS]
    manifest={'schema':'spoil-frozen-policies-v9.v1','model':ENGINE.table_hash,'runner':sha(W/'provenance/study_execution_frozen.py'),
              'jobs':jobs,'parent_hashes':before,'new_training':False,'no_formal_test_seed_access':True}
    target=W/'inputs/manifest.json'
    if target.exists():assert read(target)==manifest
    else:write(target,manifest)
    start=time.time();rows=[]
    with ProcessPoolExecutor(max_workers=args.workers,initializer=init) as pool:
        for f in as_completed([pool.submit(worker,j) for j in jobs]):
            rows.append(f.result())
            progress={'done':len(rows),'total':len(jobs),'full_passed':sum(r['audit']['passed'] for r in rows),
                      'physical_passed':sum(r['physical_audit']['passed'] for r in rows),'elapsed_sec':round(time.time()-start,1)}
            write(W/'results/progress.json',progress)
            if len(rows)%7==0:print(json.dumps(progress),flush=True)
    rows.sort(key=lambda r:(r['parameters']['truck_count'],r['label'],r['parameters']['seed']))
    write(W/'results/completed.json',{'manifest':manifest,'runs':rows})
    finish(rows,before)


def finish(rows,before):
    result=analyze(rows)
    repeats=[]
    for p in ['immediate_mcf','ss_d3qn_b']:
        repeated=invoke(p,SEEDS[-1],300)
        repeated.pop('replay_log')
        prior=next(r for r in rows if r['label']==p and r['parameters']['truck_count']==300 and r['parameters']['seed']==SEEDS[-1])
        comparable=[k for k in prior['kpi'] if 'decision_time' not in k and k not in ['mcf_profile','run_id']]
        assert all(prior['kpi'][k]==repeated['kpi'][k] for k in comparable)
        assert prior['audit']==repeated['audit']
        repeats.append({'policy':p,'non_timing_equal':True,'audit_equal':True})
    assert before==preservation()
    write(W/'results/verification.json',{'parents_unchanged':True,'scientific_runs':210,
          'smoke_runs':7,'extra_repeat_runs':2,'repeats':repeats,
          'execution_runner_sha256':sha(W/'provenance/study_execution_frozen.py'),
          'analysis_runner_sha256':sha(__file__),
          'full_passed':sum(r['audit']['passed'] for r in rows),
          'physical_passed':sum(r['physical_audit']['passed'] for r in rows)})
    print(json.dumps({'finished':True,'runs':len(rows),'a_same_logs':sum(x['same_execution_log'] for x in result['a_equivalence'])}),flush=True)


if __name__=='__main__':main()

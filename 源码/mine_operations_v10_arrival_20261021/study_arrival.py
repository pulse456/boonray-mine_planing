"""Frozen 90-run arrival/limited-lookahead experiment; no outcome-based tuning."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse
import hashlib
import json
import math
import os
import statistics
import time

W=Path(__file__).resolve().parent
ENGINE=None
POLICIES=['immediate_mcf','ss_d3qn_b','arrival_lookahead_mcf']
NAMES={'immediate_mcf':'立即MCF','ss_d3qn_b':'原B','arrival_lookahead_mcf':'到达感知前瞻MCF'}
FLEETS=[60,100,140,180,220,300]
SEEDS=list(range(20462001,20462006))
PARAMS=dict(shovel_count=10,station_count=5,battery_packs_per_station=5)


def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))


def write(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8')


def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def init():
    global ENGINE
    from operations_engine import OperatingEngine
    ENGINE=OperatingEngine()


def invoke(policy,seed,truck_count,shift_min=1260):
    return ENGINE.run('fixed_0p050' if policy=='immediate_mcf' else policy,
        seed=seed,truck_count=truck_count,shift_min=shift_min,**PARAMS,
        config_override={'batch_window_min':0.} if policy=='immediate_mcf' else None,include_log=True)


def worker(job):
    from operations_engine import hash_payload
    from replay_io import compact,expand,save
    from src.independent_audit import audit_serialized_log
    token=hash_payload({'model':ENGINE.table_hash,'job':job})
    out=W/'results/runs'/f'{token}.json';replay=W/'results/replays'/f'{token}.json.gz'
    if out.exists() and replay.exists():
        r=read(out)
        if sha(replay)==r['replay_sha256']:return r
    r=invoke(**job);log=r.pop('replay_log')
    assert expand(compact(log))==log
    assert r['kpi']['coal_tons']==0
    assert all(e['material']=='spoil' for e in log['production_events'])
    audit=audit_serialized_log(log,ENGINE.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    assert audit==r['audit']
    replay.parent.mkdir(parents=True,exist_ok=True);save(replay,log)
    tonkm=sum(ENGINE.network.shortest_route(e['shovel_id'],e['dump_id'],'dn145','loaded').distance_m/1000*e['payload_t']
              for e in log['production_events'] if e['time']<=log['shift_min'])
    r.update(label=job['policy'],completed_loaded_ton_km=tonkm,independent_rechecked=True,
             replay_file=str(replay.relative_to(W)),replay_sha256=sha(replay))
    write(out,r);return r


def preservation():
    old=W.parent/'mine_operations_v9_spoil_causal_20261020'
    paths=[p for p in old.rglob('*') if p.is_file() and '__pycache__' not in p.parts
           and p.suffix in ['.py','.json'] and 'replays' not in p.parts]
    return {str(p.relative_to(old)):sha(p) for p in paths}


def cost(r):
    p,k=r['parameters'],r['kpi']
    return k['equivalent_energy_kwh_assumed']+p['shift_min']/60*(10*p['truck_count']+100*p['shovel_count']+20*p['station_count']+2*p['station_count']*p['battery_packs_per_station'])+20*k['swap_count']


def analyze(rows):
    from scipy.stats import t
    groups=[];comparisons=[]
    metrics=['total_tons','avg_shovel_utilization_pct','truck_queue_min','load_queue_min','dump_queue_min','swap_queue_min',
             'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','dispatch_hold_min','swap_count','equivalent_kwh_per_t',
             'charging_slot_utilization_pct','decision_time_mean_ms']
    def stat(xs):
        avg=statistics.mean(xs);half=float(t.ppf(.975,len(xs)-1))*statistics.stdev(xs)/math.sqrt(len(xs))
        return {'mean':avg,'ci95':[avg-half,avg+half]}
    for n in FLEETS:
        g={'truck_count':n,'methods':{}}
        left={r['parameters']['seed']:r for r in rows if r['label']=='arrival_lookahead_mcf' and r['parameters']['truck_count']==n}
        for p in POLICIES:
            rr=[r for r in rows if r['label']==p and r['parameters']['truck_count']==n]
            m={k:statistics.mean(r['kpi'][k] for r in rr) for k in metrics}
            m.update(full_passed=sum(r['audit']['passed'] for r in rr),physical_passed=sum(r['physical_audit']['passed'] for r in rr),
                unit_example_cost=statistics.mean(cost(r)/r['kpi']['total_tons'] for r in rr),
                completed_loaded_ton_km=statistics.mean(r['completed_loaded_ton_km'] for r in rr),
                mean_completed_haul_km=statistics.mean(r['completed_loaded_ton_km']/r['kpi']['total_tons'] for r in rr),
                worst_swap_arrival_soc_pct=min(r['kpi']['swap_arrival_soc_min_pct'] for r in rr),
                travel_error_relative_mae_pct=statistics.mean(r['kpi']['travel_error_summary']['relative_mae_pct'] for r in rr),
                travel_error_relative_rmse_pct=statistics.mean(r['kpi']['travel_error_summary']['relative_rmse_pct'] for r in rr),
                failed_seeds=[r['parameters']['seed'] for r in rr if not r['audit']['passed']])
            g['methods'][p]=m
            if p!='arrival_lookahead_mcf':
                right={r['parameters']['seed']:r for r in rr}
                ds=[left[s]['kpi']['total_tons']-right[s]['kpi']['total_tons'] for s in SEEDS]
                gs=[100*(left[s]['kpi']['total_tons']/right[s]['kpi']['total_tons']-1) for s in SEEDS]
                comparisons.append({'truck_count':n,'new_vs':p,'delta_t':stat(ds),'paired_gain_pct':stat(gs),
                                    'wins':sum(x>0 for x in ds),'ties':sum(x==0 for x in ds)})
        groups.append(g)
    failures=[{'policy':r['label'],'truck_count':r['parameters']['truck_count'],'seed':r['parameters']['seed'],
               'violations':r['audit']['violations'],'tons':r['kpi']['total_tons']} for r in rows if not r['audit']['passed']]
    result={'stage':'existing_seed_exploratory_diagnostic','runs':len(rows),'groups':groups,'comparisons':comparisons,'failures':failures,
            'all_runs_in_means':True,'no_tuning':True,'return_time_guard_repaired':False,
            'old_deterministic_results_not_direct_controls':True}
    write(W/'results/analysis.json',result)
    lines=['# 到达时刻感知的边际资源代价＋有限前瞻MCF：全剥离工况','',
        '## 固定设计','',
        '六档车队60/100/140/180/220/300辆，10台剥离电铲、5换电站、每站5电池周转名额、1260 min班次。',
        '三方法（立即MCF、原冻结B、新方法）×六车队×五既有配对种子20462001—20462005，共90次。没有重训、调参或新增独立测试种子。',
        '保留800 kWh、名义100 t、6 min换电、0—100%线性75 min充电参考。未修复既有返场时序保护。', '',
        '预计行驶时间与实际行驶时间分别围绕原查询值作±5%均匀扰动，二者为不同哈希命名空间、按路线/车型/载荷/5 min出发桶固定的情景随机场。各方法共享相同种子和随机场，不共享实际未来时间。',
        '以上幅度是情景假设，不是实测误差；实际到达时间是执行真值，不人为篡改记录。SOC消耗不随本次时间扰动改变，故不是完整速度—能耗联合不确定性模型。',
        '旧V9确定性结果仅作背景，不与本轮带执行扰动的新方法直接计算方法增益。', '',
        '## 新方法','',
        '不使用学习型等待，立即清空。沿用共享MCF、候选可行性、资源预约与执行重检。',
        '供车奖励依据当前车辆到达后与其他已承诺任务/当前请求所能提供的供车时刻比较，使用共同服务尺度并封顶；不奖励到达前无法避免的闲置。',
        '装载与卸载压力以预计到达时刻起未来30 min的公共预约占用计算，采用去除孤立自服务项的二次占用增量代理；不是精确全局排队外部性。补能压力同样使用到站后的预计电池周转占用。',
        '对运输和换电统一加入任务结束后下一次生产机会的预计周期时间：按预计空驶时间保留两个工作面，做一次完整任务链检查，代价上限60 min。它是有限短名单前瞻，不是整班最优。',
        '系数预先固定α=0.5、β=0.5、γ=0.25；前两者延续B的强度，γ为未调参的工程假设，不称为经验证最优参数。', '',
        '## 结果均值','',
        '| 矿车 | 方法 | 运量t | 铲利用率% | 等待min/车 | 最低到站SOC均值% | 完整/物理审计 | 示例费用/t |',
        '|---|---|---:|---:|---:|---:|---|---:|']
    for g in groups:
        for p,m in g['methods'].items():
            lines.append(f"|{g['truck_count']}|{NAMES[p]}|{m['total_tons']:,.0f}|{m['avg_shovel_utilization_pct']:.2f}|{m['truck_queue_min']/g['truck_count']:.2f}|{m['swap_arrival_soc_min_pct']:.2f}|{m['full_passed']}/5；{m['physical_passed']}/5|{m['unit_example_cost']:.4f}|")
    lines+=['','等待为整班装载、卸载与换电累计队列/车辆数；SOC为每运行最低值的五次均值。费用仅为统一情景示例。','',
            '## 新方法相对同扰动对照','', '| 矿车 | 对照 | 运量差t | 配对变化% | 差值95%区间t | 胜/平 |','|---|---|---:|---:|---|---|']
    for x in comparisons:
        lo,hi=x['delta_t']['ci95']
        lines.append(f"|{x['truck_count']}|{NAMES[x['new_vs']]}|{x['delta_t']['mean']:,.0f}|{x['paired_gain_pct']['mean']:.2f}|[{lo:,.0f}, {hi:,.0f}]|{x['wins']}/{x['ties']}|")
    lines+=['','## 审计边界与失败记录','',
            f"完整审计通过{sum(r['audit']['passed'] for r in rows)}/90；所有失败运行仍计入均值，不把违规产量当作已验证可交付产量。",
            '到达误差可能使原有任务链准入与实际班末完成发生偏离；本轮遵照要求不增加缓冲或修复保护，也不放宽审计标准。',
            '以下列出失败身份和违规类型；详细事件回放位于results/replays。','']
    for f in failures:
        kinds=sorted({v['kind'] for v in f['violations']})
        lines.append(f"- {NAMES[f['policy']]}，{f['truck_count']}辆，种子{f['seed']}：{', '.join(kinds)}。")
    lines+=['','## 统计限制','',
            '本轮使用已经看过的五个验证种子，配对区间只作探索性诊断，不据此宣布正式显著性、等效或企业真实收益。',
            '没有工作面最低剥离量约束，仍需结合完成任务吨公里和工作面份额解释吨位；参数只允许一次冻结运行，不按结果继续微调。','']
    (W/'到达感知前瞻MCF全剥离实验报告.md').write_text('\n'.join(lines),encoding='utf-8')
    return result


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--workers',type=int,default=5);ap.add_argument('--analyze-only',action='store_true');args=ap.parse_args()
    for k in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[k]='1'
    init()
    if args.analyze_only:
        analyze(read(W/'results/completed.json')['runs']);return
    checks=read(W/'results/engineering.json')
    assert checks['model']==ENGINE.table_hash and checks['tests_passed']
    before=preservation()
    jobs=[dict(policy=p,seed=s,truck_count=n) for n in FLEETS for p in POLICIES for s in SEEDS]
    design={'schema':'arrival-lookahead-v10.v1','model':ENGINE.table_hash,'runner':sha(__file__),'parent_hashes':before,
            'jobs':jobs,'weights':{'alpha':.5,'beta':.5,'gamma':.25},'arrival_horizon_min':30,'successor_cap_min':60,
            'successor_shortlist':2,'forecast_fraction':.05,'execution_fraction':.05,'bucket_min':5,
            'return_time_guard_repaired':False,'new_training':False,'new_tuning':False}
    target=W/'inputs/arrival_design.json'
    if target.exists():assert read(target)==design
    else:write(target,design)
    rows=[];start=time.time()
    with ProcessPoolExecutor(max_workers=args.workers,initializer=init) as pool:
        for f in as_completed([pool.submit(worker,j) for j in jobs]):
            rows.append(f.result())
            progress={'done':len(rows),'total':90,'full_passed':sum(r['audit']['passed'] for r in rows),
                      'physical_passed':sum(r['physical_audit']['passed'] for r in rows),'elapsed_sec':round(time.time()-start,1)}
            write(W/'results/progress.json',progress)
            if len(rows)%5==0:print(json.dumps(progress),flush=True)
    rows.sort(key=lambda r:(r['parameters']['truck_count'],r['label'],r['parameters']['seed']))
    write(W/'results/completed.json',{'design':design,'runs':rows})
    analyze(rows)
    repeated=invoke('arrival_lookahead_mcf',SEEDS[-1],300)
    prior=next(r for r in rows if r['label']=='arrival_lookahead_mcf' and r['parameters']['truck_count']==300 and r['parameters']['seed']==SEEDS[-1])
    ignore={'run_id','mcf_profile'}
    fields=[k for k in prior['kpi'] if 'decision_time' not in k and k not in ignore]
    assert all(prior['kpi'][k]==repeated['kpi'][k] for k in fields)
    assert prior['audit']==repeated['audit']
    assert before==preservation()
    write(W/'results/verification.json',{'parent_unchanged':True,'scientific_runs':90,'extra_repeat_runs':1,
          'repeat_non_timing_equal':True,'repeat_audit_equal':True,'return_time_guard_repaired':False,
          'full_passed':sum(r['audit']['passed'] for r in rows)})
    print(json.dumps({'finished':True,'runs':90}),flush=True)


if __name__=='__main__':main()

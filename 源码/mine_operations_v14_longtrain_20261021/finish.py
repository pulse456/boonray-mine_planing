"""Independent replays, paired comparison, learning curves and delivery."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse
import copy
import hashlib
import json
import math
import statistics as st
import sys
import time
import zipfile
import extend as ex

W,R,V12,V13 = ex.W,ex.R,ex.V12,ex.V13
DEST = R.parent


def reference(case):
    ex.init(case)
    import direct_policy as dp
    from replay_io import load
    dp.TRAINING_SEED = None
    selected = ex.read(V13/'results/selection'/f'{case}.json')
    weights = ex.read(V13/'models'/f'{case}_episode12.json')
    rows = []
    for seed in ex.TEST:
        path = R/'reference12'/case/f'ep12_{seed}.json'
        if path.exists():
            r = ex.read(path)
        elif selected['checkpoint']==12:
            old = ex.read(V13/'results/test'/case/f'{seed}.json')
            r = copy.deepcopy(old)
            r['replay_log'] = load(V13/r['replay_file'])
            r['reused_from_v13'] = True
            r = ex.save_run(r,'reference12',12,seed)
        else:
            r = ex.save_run(ex.OLD.invoke(seed,weights,log=True),'reference12',12,seed)
        rows.append(r)
    ex.write(R/'reference12'/f'{case}.json',{'runs':rows})
    return {'case':case,'runs':len(rows),'reused':sum(r.get('reused_from_v13',False) for r in rows)}


def verify_case(case):
    sys.path[:0] = [str(V12/case),str(V12)]
    from joint_engine import OperatingEngine
    from src.independent_audit import audit_serialized_log
    from joint_fields import route_factor
    from replay_io import load
    engine = OperatingEngine()
    rows = []
    for stage in ['validation','test','reference12']:
        for path in sorted((R/stage/case).glob('ep*.json')):
            r = ex.read(path)
            logpath = R/r['replay_file']
            assert ex.sha(logpath)==r['replay_sha256']
            assert r['parameters_sha256']==ex.canonical(r['parameters'])
            log = load(logpath)
            checked = audit_serialized_log(log,engine.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
            assert checked==r['audit']
            assert r['kpi']['mcf_solver_calls']==0
            n = 0
            for seg in log['trace_segments']:
                if seg['state'] not in ['to_loader','loaded_haul','to_swap','returning']:
                    continue
                route = engine.network.shortest_route(seg['from'],seg['to'],seg['truck_type'],
                                  'loaded' if seg['state']=='loaded_haul' else 'empty')
                at = seg['travel_departure_min']
                forecast = route.travel_time_min*route_factor(log['scenario']['joint_seed'],route,'forecast_travel',log['scenario'],at)
                actual = route.travel_time_min*route_factor(log['scenario']['joint_seed'],route,'execution_travel',log['scenario'],at)
                assert abs(seg['forecast_travel_time_min']-forecast)<1e-6
                assert abs(seg['end']-seg['start']-actual)<.0011
                n += 1
            rows.append({'case':case,'stage':stage,'episode':r['checkpoint_episode'],
                         'seed':r['parameters']['seed'],'audit_passed':checked['passed'],
                         'violations':checked['violations'],'travel_records':n})
    return rows


def ci(xs):
    from scipy.stats import t
    m = st.mean(xs)
    h = float(t.ppf(.975,len(xs)-1))*st.stdev(xs)/math.sqrt(len(xs)) if len(xs)>1 else 0.
    return [m-h,m+h]


def group(case,label,rows):
    k = lambda name:[r['kpi'][name] for r in rows if r['kpi'].get(name) is not None]
    g = {'case':case,'label':label,'n':len(rows),'audit_passed':sum(r['audit']['passed'] for r in rows)}
    for name in ['total_tons','coal_tons','spoil_tons','avg_shovel_utilization_pct',
                 'swap_arrival_soc_min_pct','swap_arrival_soc_mean_pct','swap_count','dispatch_hold_min']:
        values = k(name)
        g[name] = st.mean(values) if values else None
    g['worst_arrival_soc_pct'] = min(k('swap_arrival_soc_min_pct')) if k('swap_arrival_soc_min_pct') else None
    g['queue_min_per_trip'] = st.mean(r['kpi']['truck_queue_min']/max(1,r['kpi']['completed_trips']) for r in rows)
    g['unit_example_cost'] = st.mean(ex.OLD.cost(r)/max(1,r['kpi']['total_tons']) for r in rows)
    return g


def figures():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes = plt.subplots(2,2,figsize=(12,8),constrained_layout=True)
    for index,case in enumerate(['mixed','spoil']):
        history = ex.read(R/'progress'/f'{case}.json')['history']
        completed = ex.read(R/'completion'/f'{case}.json')
        curve = completed['validation_curve']
        ep = [x['episode'] for x in history]
        q = [x['tons']/1000 for x in history]
        roll = [st.mean(q[max(0,i-9):i+1]) for i in range(len(q))]
        a,b = axes[index]
        a.plot(ep,q,alpha=.2,color='#5077aa',lw=.8,label='Exploratory training episodes')
        a.plot(ep,roll,color='#5077aa',lw=1.5,label='10-episode moving mean')
        a.plot([x['episode'] for x in curve],[x['mean_tons']/1000 for x in curve],'-o',color='#c95838',label='Greedy validation mean (3 seeds)')
        a.axvline(completed['selected_episode'],color='#3a8050',ls='--',lw=1,label='Selected checkpoint')
        a.set(title=case.capitalize()+' production',xlabel='Training episode',ylabel='Transport (1000 t)')
        a.legend(fontsize=7)
        b.plot([x['episode'] for x in curve],[x['mean_queue_min_per_trip'] for x in curve],'-o',color='#7955a0',label='Validation queue / trip')
        b.set(title=case.capitalize()+' validation diagnostics',xlabel='Training episode',ylabel='Queue per trip (min)')
        ax = b.twinx()
        ax.plot([x['episode'] for x in curve],[x['audit_passed']/3 for x in curve],'--s',color='#4a8b77',label='Audit pass fraction')
        ax.set(ylim=(-.05,1.05),ylabel='Audit fraction')
        for c in [a,b]:
            c.grid(alpha=.2)
    output = DEST/'直接任务D3QN训练与验证曲线.png'
    fig.savefig(output,dpi=180)
    plt.close(fig)
    return output


def analyze(verification):
    parent = ex.read(V12/'results/completed.json')['runs']
    baseline = [r for r in parent if r['label']=='immediate_mcf' and r['parameters']['seed'] in ex.TEST
                and [r['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']]==[100,10,5,5]]
    assert len(baseline)==10
    groups,paired,completed = [],[],{}
    for case in ['mixed','spoil']:
        long = ex.read(R/'test'/f'{case}.json')['runs']
        short = ex.read(R/'reference12'/f'{case}.json')['runs']
        old = ex.read(V13/'results/test'/f'{case}.json')['runs']
        immediate = [r for r in baseline if r['case']==case]
        for label,rr in [('立即MCF',immediate),('原小预算所选模型',old),('固定12班次权重',short),('延长训练所选模型',long)]:
            groups.append(group(case,label,rr))
        left = {r['parameters']['seed']:r for r in long}
        for label,rr in [('立即MCF',immediate),('固定12班次权重',short)]:
            right = {r['parameters']['seed']:r for r in rr}
            assert set(left)==set(right)==set(ex.TEST)
            ds = [left[s]['kpi']['total_tons']-right[s]['kpi']['total_tons'] for s in ex.TEST]
            paired.append({'case':case,'long_vs':label,'mean_difference_t':st.mean(ds),'descriptive_ci95_t':ci(ds),
                'mean_paired_relative_pct':st.mean(100*(left[s]['kpi']['total_tons']/max(1,right[s]['kpi']['total_tons'])-1) for s in ex.TEST),
                'wins':sum(x>0 for x in ds),'ties':sum(x==0 for x in ds)})
        completed[case] = ex.read(R/'completion'/f'{case}.json')
    out = {'groups':groups,'paired':paired,'completion':completed,'verification':verification,
           'interpretation':'Held-out empirical plateau, one initialization per map; no protection repair; five reused paired test seeds, not a newly sealed confirmatory sample.'}
    ex.write(R/'analysis.json',out)
    lines = ['# 直接任务D3QN延长训练与立即MCF配对比较','',
      '## 1. 实验范围与公平性','',
      '两类工况均保持100辆DN145、10台电铲、5座换电站、每站5个电池周转名额、1260分钟班次。道路/能耗与服务联合常态波动沿用V12；不增加SOC观测误差、充电噪声、故障或封路。没有修复返场保护，没有改变直接D3QN的动作、状态、奖励、学习率、探索率规则或网络。', '',
      '延长的仍是原始两层64单元Dueling Double-DQN，混合工况73个动作、全剥离97个动作；不调用MCF，不做教师模仿或MCF代价预训练。旧研究与旧结果不覆盖。大体积目标网络、优化器、回放池及随机状态断点保存于D盘，前12个班次按原种子重建并要求参数逐项相同，之后持续训练。', '',
      '每类至少训练100个班次，每20班次以固定3个独立于训练的环境种子关闭探索评估。最近4次验证的平均运量范围/均值不超过5%、每个20班次间隔的绝对线性趋势/均值不超过1%、每趟等待范围/均值不超过15%时判定经验平台期。600班次为防无限运行的计算保护上限，达到上限但不满足条件不称稳定。审计单列，不剔除失败、不以失败记录筛选停止时点。', '',
      '权重按验证平均运量优先、示例费用次之选择，审计单独报告。这一点不同于旧小预算报告的审计优先模型选择；因此增加固定第12班次权重的同种子对照，避免把选择顺序变化全部归因于训练增加。全剥离12班次结果与旧所选模型相同，直接复用；混合12班次仅补5次参考运行。', '',
      '最终测试仍使用20485001—20485005，与立即MCF逐种子对应，旧MCF记录全部复用。它们曾在旧报告中使用，因此本次是复核性配对比较，不宣传为全新封闭确认性试验。验证不使用这5个测试种子决定停止或选权重。', '',
      '## 2. 训练是否达到平台期','']
    for case,c in completed.items():
        title = '煤剥混合' if case=='mixed' else '全剥离'
        h = ex.read(R/'progress'/f'{case}.json')['history']
        lines += [f"### {title}",'',
          f"累计训练{c['training_episodes']}个班次，前12班次与原版本完全一致。平台期条件：{'满足' if c['stable'] else '未满足'}；停止原因：{c['stop_reason']}。验证选中第{c['selected_episode']}班次的权重，而非按测试结果选择。累计动作步数{h[-1]['steps']}，梯度更新{h[-1]['updates']}。",'',
          '| 检查点（训练班次） | 验证平均运量 t | 验证每趟等待 min | 审计通过/3 |', '|---:|---:|---:|---:|']
        for v in c['validation_curve']:
            lines += [f"| {v['episode']} | {v['mean_tons']:.0f} | {v['mean_queue_min_per_trip']:.2f} | {v['audit_passed']} |"]
        p = c['plateau']
        if 'production_span_fraction' in p:
            lines += ['',f"末4次验证平均运量相对范围为{100*p['production_span_fraction']:.2f}%，每检查点的绝对趋势为{100*p['absolute_slope_per20_fraction']:.2f}%，每趟等待相对范围为{100*p['wait_span_fraction']:.2f}%。"]
        lines += ['', '这里的稳定仅指固定验证集上的经验平台期，不能证明全局收敛、最优解或跨初始化稳定性。', '']
    lines += ['## 3. 同5个种子的运行结果','',
      '最低到站SOC均值是先求每次运行最低值、再对5次运行平均；最差值为5次中最低到站SOC。所有失败运行均计入均值。', '']
    for case in ['mixed','spoil']:
        lines += ['### '+('煤剥混合' if case=='mixed' else '全剥离'),'',
          '| 方法/权重 | 平均运量 t | 电铲利用率 % | 每趟等待 min | 运行最低到站SOC均值 % | 最差到站SOC % | 审计通过 |',
          '|---|---:|---:|---:|---:|---:|---|']
        for g in groups:
            if g['case']!=case:
                continue
            soc = g['swap_arrival_soc_min_pct']
            worst = g['worst_arrival_soc_pct']
            ss = '—' if soc is None else f'{soc:.2f}'
            ww = '—' if worst is None else f'{worst:.2f}'
            lines += [f"| {g['label']} | {g['total_tons']:.0f} | {g['avg_shovel_utilization_pct']:.2f} | {g['queue_min_per_trip']:.2f} | {ss} | {ww} | {g['audit_passed']}/5 |"]
        lines += ['', '| 延长训练相对 | 配对吨位差 t | 平均配对变化 % | 描述性95%区间 t | 胜/平/负 |', '|---|---:|---:|---|---|']
        for p in paired:
            if p['case']==case:
                lo,hi = p['descriptive_ci95_t']
                lines += [f"| {p['long_vs']} | {p['mean_difference_t']:+.0f} | {p['mean_paired_relative_pct']:+.2f} | [{lo:+.0f}, {hi:+.0f}] | {p['wins']}/{p['ties']}/{5-p['wins']-p['ties']} |"]
        lines += ['']
    lines += ['## 4. 如何理解结果','',
      '应分别回答：增加训练是否改善了固定12班次权重的表现；达到平台期后的模型是否仍落后立即MCF；失败是否仍由既有返场可执行性缺口造成。不能把“训练更久”自动解释为已充分解决动作空间探索、延迟奖励信用分配和资源协调。若平均运量进入平台期但仍有审计失败，只能说明当前算法和保护配置下的经验表现趋稳，不能作为合格运营方案推荐。', '',
      '训练与验证不读取将来实际扰动。延长训练的收益不得表述成新增调度算法；若与MCF仍有差距，应归结为当前直接学习实现与训练设置的适用性，不据单个初始化否定直接强化学习方法。MCF是标准分配内核，已有结构先验与候选代价；本轮不证明其求解器具有创新性。', '',
      '本轮没有修复返场保护。应同时列运输量、等待、到站SOC及完整审计，不能以到站电量仍为正替代返场合格，也不能删除未通过运行后重新排名。', '',
      '## 5. 论文表述建议','',
      '为避免直接任务学习基线因训练预算不足而低估性能，在保持状态表示、动作空间、奖励函数及执行保护一致的条件下延长D3QN训练，并利用独立于训练的固定验证种子监测策略表现。以连续检查点的运输量与等待变化判定经验平台期，测试种子不参与停止条件或模型选择。随后在相同100车、10铲、5站及每站5个电池周转名额条件下，与立即清空MCF开展同种子配对比较，完整报告运输量、资源利用率、等待、到站SOC及返场审计结果。该试验用于分析当前直接学习策略与结构化分配方法的差异，不将单次训练的平台期解释为强化学习的全局最优或性能上限。', '',
      '具体结果段请引用本报告表格中的实际数值；如平台期未建立，应明确写为预算上限内仍有波动，不使用“充分收敛”的表述。', '',
      '## 6. 归档与复现','',
      '实验归档/design.json锁定源文件、父版本散列与协议；progress记录逐班次指标；models保存各检查点推理权重；recovery保存优化器、目标网络、经验回放及随机状态；validation、test、reference12保存指标；replays保存无损事件回放。源码归档使用相邻V12/V13冻结目录作为依赖，不复制或覆盖它们。', '',
      f"独立复核{verification['verified_runs']}份验证/测试/参考回放，共检查{verification['travel_records_verified']}条行驶记录；新测试完整审计通过{verification['test_audit_passed']}/10。旧V12/V13文件散列一致。"]
    output = DEST/'直接任务D3QN延长训练与立即MCF比较报告.md'
    output.write_text('\n'.join(lines)+'\n',encoding='utf8')
    figures()
    print(json.dumps({'report':str(output),'groups':groups},ensure_ascii=True),flush=True)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--wait',action='store_true')
    args = parser.parse_args()
    while args.wait and not (R/'test_completion.json').exists():
        time.sleep(20)
    assert (R/'test_completion.json').exists(),'Training and selected-model tests are not finished'
    design = ex.read(R/'design.json')
    assert ex.sha(W/'extend.py')==design['source']
    assert all(ex.sha(V12/n)==digest for n,digest in design['v12_manifest'].items())
    assert all(ex.sha(V13/n)==digest for n,digest in design['v13_input_hashes'].items())
    with ProcessPoolExecutor(max_workers=2) as pool:
        refs = [f.result() for f in [pool.submit(reference,c) for c in ['mixed','spoil']]]
    ex.write(R/'reference12_completion.json',refs)
    verified = []
    with ProcessPoolExecutor(max_workers=2) as pool:
        for f in as_completed([pool.submit(verify_case,c) for c in ['mixed','spoil']]):
            verified += f.result()
    outcome = {'verified_runs':len(verified),'travel_records_verified':sum(x['travel_records'] for x in verified),
               'test_audit_passed':sum(x['audit_passed'] for x in verified if x['stage']=='test'),
               'parents_unchanged':True,'runs':verified}
    ex.write(R/'verification.json',outcome)
    ex.init('mixed') # Only required for the shared, unchanged cost helper.
    analyze(outcome)
    # Recovery tensors remain separately accessible; omit them from the small
    # source archive rather than duplicating gigabytes of replay-buffer states.
    archive = DEST/'延长训练源码与协议.zip'
    if not archive.exists():
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
            for p in W.glob('*.py'):
                z.write(p,str(Path(W.name)/p.name))
            z.write(R/'design.json','design.json')
    ex.write(DEST/'交付完成.json',{'completed':True,'stable':{c:ex.read(R/'completion'/f'{c}.json')['stable'] for c in ['mixed','spoil']},
               'report_sha256':ex.sha(DEST/'直接任务D3QN延长训练与立即MCF比较报告.md'),
               'curves_sha256':ex.sha(DEST/'直接任务D3QN训练与验证曲线.png'),'verification':{k:v for k,v in outcome.items() if k!='runs'}})


if __name__=='__main__':
    main()

"""Frozen evaluation, independent replay, and report for the LR continuation."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import argparse
import statistics as st
import sys
import time
import zipfile
import anneal as a
from anneal import ex, R, FIXED, W
import finish as utility


def evaluate_extra(case):
    ex.init(case)
    import direct_policy as dp
    dp.TRAINING_SEED = None
    utility.reference(case)
    selection = ex.read(R/'completion'/f'{case}.json')
    ep = selection['training_episodes']
    weights = ex.read(R/'models'/case/f'episode_{ep:04d}.json')
    rows = []
    for seed in ex.TEST:
        path = R/'terminal'/case/f'ep{ep}_{seed}.json'
        if path.exists():
            result = ex.read(path)
        elif ep==selection['selected_episode'] and selection['selected_phase']=='annealed':
            result = ex.read(R/'test'/case/f'ep{ep}_{seed}.json')
        else:
            result = ex.save_run(ex.OLD.invoke(seed,weights,log=True),'terminal',ep,seed)
        rows.append(result)
    ex.write(R/'terminal'/f'{case}.json',{'runs':rows})
    return case


def verify(case):
    # Reuse the independently checked unchanged auditor and forecast verifier.
    rows = utility.verify_case(case)
    from joint_engine import OperatingEngine
    from src.independent_audit import audit_serialized_log
    from replay_io import load
    engine = OperatingEngine()
    for result in ex.read(R/'terminal'/f'{case}.json')['runs']:
        logpath = R/result['replay_file']
        assert ex.sha(logpath)==result['replay_sha256']
        assert ex.canonical(result['parameters'])==result['parameters_sha256']
        check = audit_serialized_log(load(logpath),engine.network,
                      transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
        assert check==result['audit']
        assert result['kpi']['mcf_solver_calls']==0
        rows.append({'case':case,'stage':'terminal','seed':result['parameters']['seed'],
                     'episode':result['checkpoint_episode'],'audit_passed':check['passed'],
                     'violations':check['violations'],'travel_records':0})
    return rows


def paired(left,right):
    lm = {r['parameters']['seed']:r for r in left}
    rm = {r['parameters']['seed']:r for r in right}
    assert set(lm)==set(rm)==set(ex.TEST)
    diffs = [lm[s]['kpi']['total_tons']-rm[s]['kpi']['total_tons'] for s in ex.TEST]
    return {'difference_t':st.mean(diffs),'descriptive_ci95_t':utility.ci(diffs),
        'relative_difference_of_means_pct':100*(st.mean(lm[s]['kpi']['total_tons'] for s in ex.TEST)/st.mean(rm[s]['kpi']['total_tons'] for s in ex.TEST)-1),
        'wins':sum(d>0 for d in diffs),'ties':sum(d==0 for d in diffs),
        'per_seed_differences_t':dict(zip(ex.TEST,diffs))}


def behavior(result,root):
    from replay_io import load
    log = load(root/result['replay_file'])
    ev = log['return_events']
    counts = sorted(result['kpi']['shovel_jobs'].values(),reverse=True)
    return {'seed':result['parameters']['seed'],
        'mean_return_clock_min':st.mean(e['time'] for e in ev) if ev else None,
        'before_half_shift':sum(e['time']<630 for e in ev),
        'before_last90':sum(e['time']<1170 for e in ev),
        'returned':len(ev),'top2_shovel_share_pct':100*sum(counts[:2])/max(1,sum(counts)),
        'actions':result['kpi'].get('direct_action_counts'),
        'audit_violations':result['audit']['violations']}


def figures():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes = plt.subplots(2,2,figsize=(12,8),constrained_layout=True)
    for row,case in enumerate(['mixed','spoil']):
        c = ex.read(R/'completion'/f'{case}.json')
        curve = c['validation_curve']
        for phase,color in [('fixed','#75839b'),('annealed','#d26b39')]:
            vs = [v for v in curve if v['phase']==phase]
            axes[row,0].plot([v['episode'] for v in vs],[v['mean_tons']/1000 for v in vs],'-o',color=color,label=phase)
            axes[row,1].plot([v['episode'] for v in vs],[v['mean_queue_min_per_trip'] for v in vs],'-o',color=color,label=phase)
        for col in range(2):
            axes[row,col].axvline(c['base_episode'],ls='--',color='black',lw=.8,label='LR decay starts')
            axes[row,col].grid(alpha=.25)
            axes[row,col].set(xlabel='Cumulative training episodes',title=case.capitalize())
            axes[row,col].legend(fontsize=8)
        axes[row,0].set_ylabel('Greedy validation transport (1000 t)')
        axes[row,1].set_ylabel('Greedy validation queue per trip (min)')
    out = R.parent/'学习率衰减训练与验证曲线.png'
    fig.savefig(out,dpi=180)
    plt.close(fig)
    return out


def report(verification):
    ex.init('mixed')
    sys.path.insert(0,str(ex.V12/'mixed'))
    baseline = ex.read(ex.V12/'results/completed.json')['runs']
    out = {'cases':{},'verification':verification}
    lines = ['# 直接任务D3QN延长训练、学习率衰减与立即MCF比较','',
      '## 一、范围、协议与变化边界','',
      '本轮仅使用100辆电牛145（800 kWh）、10台电铲、5座换电站及每站5个电池周转名额，班次1260 min，分别考察煤剥混合与全剥离地图。没有扩展资源配置，也没有修复返场保护。道路、能耗及服务常态联合波动沿用冻结版本，调度器不读取未来实际扰动。', '',
      '直接任务D3QN从运输任务、换电、等待、返场动作中选择，而非仅控制微批清空；混合工况73个动作、全剥离97个动作，均不调用MCF。原两层64单元Dueling网络、奖励、动作掩码、探索率规则和执行保护不变。前12班次的精确重建已核实逐班次指标及全部推理权重相同。', '',
      '固定学习率阶段继续训练后仍存在振荡，经用户批准才增加后期学习率衰减。从完整断点恢复目标网络、Adam状态、经验回放池及随机状态，学习率由3×10⁻⁴在120个追加班次中指数下降至3×10⁻⁶，此后保持该非零学习率。固定学习率与衰减阶段分别记录，不将阶段差异全部解释为训练次数效应。', '',
      '每20班次关闭探索，在固定3个验证种子上评价。衰减阶段至少追加180班次；末4次验证要求平均运量相对范围≤5%、每检查点绝对线性趋势≤1%、每趟等待相对范围≤15%。最多追加360班次是计算保护上限，达到上限不自动代表稳定。审计失败保留，不作为删除样本或掩盖波动的理由。', '',
      '模型按两个阶段所有候选检查点的验证平均运量优先、示例费用次之选择，另评价最终训练检查点，区分“历史最佳”与“训练末期”。两种权重均在训练结束后才用同5个测试种子20485001—20485005评价，与立即MCF逐种子比较。MCF结果复用原归档，测试种子不参与停止或选权重。该测试集曾用于早期比较，不称全新封闭确认试验；单个初始化与5个种子的区间仅作描述性分析。', '',
      '## 二、实际训练与稳定性','']
    design = ex.read(R/'design.json')
    for case in ['mixed','spoil']:
        c = ex.read(R/'completion'/f'{case}.json')
        parent = design['parent_checkpoints'][case]
        tail = c['plateau']
        title = '煤剥混合' if case=='mixed' else '全剥离'
        lines += [f'### {title}','',
          f"固定学习率阶段记录至{parent['last_metrics_episode']}班次，最近完整断点为{c['base_episode']}班次。其后的{parent['metrics_without_full_state']}班次保留指标但未声称恢复其权重。衰减阶段追加{c['additional_episodes']}班次，连续权重链累计{c['training_episodes']}班次；经验平台期{'满足' if c['stable'] else '未满足'}。停止原因：{c['stop_reason']}。",'',
          f"末4次检查的运量相对范围{100*tail['production_span_fraction']:.2f}%，每检查点绝对趋势{100*tail['absolute_slope_per20_fraction']:.2f}%，每趟等待相对范围{100*tail['wait_span_fraction']:.2f}%。验证选中{c['selected_phase']}阶段第{c['selected_episode']}班次权重，训练末期为第{c['training_episodes']}班次。",'',
          '| 阶段 | 累计训练班次 | 学习率 | 验证运量 t | 每趟等待 min | 审计通过/3 |','|---|---:|---:|---:|---:|---:|']
        for v in c['validation_curve']:
            lr = v.get('learning_rate',3e-4)
            lines += [f"| {v['phase']} | {v['episode']} | {lr:.2g} | {v['mean_tons']:.0f} | {v['mean_queue_min_per_trip']:.2f} | {v['audit_passed']} |"]
        immediate = [r for r in baseline if r['case']==case and r['label']=='immediate_mcf'
          and r['parameters']['seed'] in ex.TEST and [r['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']]==[100,10,5,5]]
        groups = [('立即MCF',immediate,ex.V12),
          ('固定12班次权重',ex.read(R/'reference12'/f'{case}.json')['runs'],R),
          ('验证所选最佳权重',ex.read(R/'test'/f'{case}.json')['runs'],R),
          ('训练末期权重',ex.read(R/'terminal'/f'{case}.json')['runs'],R)]
        summaries = [utility.group(case,label,runs) for label,runs,_ in groups]
        diagnostics = {label:[behavior(r,root) for r in runs] for label,runs,root in groups}
        comparisons = {}
        for idx in [2,3]:
            for j in [0,1]:
                comparisons[f'{groups[idx][0]} vs {groups[j][0]}'] = paired(groups[idx][1],groups[j][1])
        out['cases'][case] = {'completion':c,'groups':summaries,'comparisons':comparisons,'behavior':diagnostics}
        lines += ['',f'## {title}：同种子比较','',
          '最低到站SOC均值为每次运行最低值的5次平均，不是全部换电事件的平均；失败运行全部计入。等待为每趟完成运输分摊的车辆排队分钟，不等同于换电等待。费用为相同假设下的示例费用，不代表企业实付成本。', '',
          '| 方法/权重 | 平均运量 t | 电铲利用率 % | 每趟等待 min | 最低到站SOC均值 % | 最差到站SOC % | 审计通过 |','|---|---:|---:|---:|---:|---:|---:|']
        for g in summaries:
            soc = '—' if g['swap_arrival_soc_min_pct'] is None else f"{g['swap_arrival_soc_min_pct']:.2f}"
            worst = '—' if g['worst_arrival_soc_pct'] is None else f"{g['worst_arrival_soc_pct']:.2f}"
            lines += [f"| {g['label']} | {g['total_tons']:.0f} | {g['avg_shovel_utilization_pct']:.2f} | {g['queue_min_per_trip']:.2f} | {soc} | {worst} | {g['audit_passed']}/5 |"]
        lines += ['', '| 比较 | 平均配对差 t | 均值相对变化 % | 描述性95%区间 t | 胜/平/负 |','|---|---:|---:|---|---|']
        for label,p in comparisons.items():
            lo,hi = p['descriptive_ci95_t']
            lines += [f"| {label} | {p['difference_t']:+.0f} | {p['relative_difference_of_means_pct']:+.2f} | [{lo:+.0f}, {hi:+.0f}] | {p['wins']}/{p['ties']}/{5-p['wins']-p['ties']} |"]
        lines += ['', '| 方法 | 平均返场时刻 min | 半班前返场车辆数 | 最后90min前返场车辆数 | 前两台电铲任务占比 % |','|---|---:|---:|---:|---:|']
        for label,ds in diagnostics.items():
            times = [d['mean_return_clock_min'] for d in ds if d['mean_return_clock_min'] is not None]
            lines += [f"| {label} | {st.mean(times):.1f} | {st.mean(d['before_half_shift'] for d in ds):.1f} | {st.mean(d['before_last90'] for d in ds):.1f} | {st.mean(d['top2_shovel_share_pct'] for d in ds):.1f} |"]
        lines += ['', '返场时刻仅统计实际完成返场事件，未返场车辆由审计另列。提前返场可能与当前候选掩码、等待惩罚和返场选择有关；任务集中、排队和运量并存的统计关系不是各因素的因果贡献。', '']
    lines += ['## 三、如何解释与论文表述','',
      '本轮区分了训练预算不足、训练振荡、策略表达与任务协调四类问题。增加训练和减小学习率可以检验小预算结论是否稳健，但不保证运量单调上升，也不等于奖励设计已与生产目标完全一致。若最佳检查点仍来自固定学习率阶段，而末期进入较低运量平台，说明减小步长稳定的是当前策略表现，不能写成“性能持续改善”。', '',
      '直接策略在当前没有可行运输候选时可能同时拥有换电和返场选项，选择较早返场会缩短后续生产时间；既有等待惩罚和大幅硬违规惩罚也可能影响策略取舍。本轮严格未修改这些规则。与立即MCF同配置的差距反映当前直接学习实现的表现，不代表所有D3QN方法都不适用；立即MCF达到更高运量时，也不能把直接策略的平台期当作系统物理运力上限。', '',
      '到站SOC与返场合格分别报告。到站电量为正不能替代固定停车点返场、资源占用和任务链审计；未通过运行不应作为可部署经济方案。固定学习率阶段与衰减阶段的失败均保留，未做返场修复。', '',
      '可写入论文的方法段：为检验直接任务强化学习基线对训练预算的敏感性，在保持网络结构、动作空间、奖励及执行保护一致的条件下延长训练，并在后期采用学习率衰减。通过固定验证种子上连续检查点的运输量和等待变化判定经验平台期，分别评价验证所选权重与训练末期权重，随后与立即清空MCF开展同种子配对比较。该评价仅描述当前实现的经验稳定性，不推断全局最优或跨初始化收敛。', '']
    for case,data in out['cases'].items():
        name = '煤剥混合' if case=='mixed' else '全剥离'
        gs = {g['label']:g for g in data['groups']}
        c = data['completion']
        best,terminal,base = gs['验证所选最佳权重'],gs['训练末期权重'],gs['立即MCF']
        change = 100*(best['total_tons']/base['total_tons']-1)
        lines += [f"结果段（{name}）：累计训练至{c['training_episodes']}班次后，连续验证{'达到预设经验平台期' if c['stable'] else '尚未达到预设经验平台期'}。验证所选权重在5个配对种子上的平均运输量为{best['total_tons']:.0f} t，训练末期为{terminal['total_tons']:.0f} t，立即MCF为{base['total_tons']:.0f} t；所选模型相对立即MCF变化{change:+.2f}%。所选模型与末期模型的完整审计分别通过{best['audit_passed']}/5和{terminal['audit_passed']}/5次。该结果应结合等待、提前返场及任务分配诊断分析，不能仅由训练次数推断方法优劣。",'']
    lines += ['## 四、归档与核验','',
      f"独立复核{len(verification['runs'])}份验证、测试、参考及末期回放。旅行预测与实际扰动逐条重算检查{sum(v['travel_records'] for v in verification['runs'])}条。旧V12/V13文件散列未变，直接D3QN测试的MCF调用均为0。",'',
      '实验归档保存固定学习率阶段，学习率衰减归档保存批准后的独立阶段；design.json、完整状态断点、推理权重、验证曲线、同种子测试、末期测试与无损回放均可追溯。训练中未保存完整断点的尾部班次只保留指标，不伪称为继续训练的起点。']
    ex.write(R/'analysis.json',out)
    path = R.parent/'直接任务D3QN延长训练与立即MCF比较报告_含学习率衰减.md'
    path.write_text('\n'.join(lines)+'\n',encoding='utf8')
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--wait',action='store_true')
    args = parser.parse_args()
    # Commit terminal evaluation before seeing either selected-model test.
    protocol = R/'terminal_evaluation_protocol.json'
    if not protocol.exists():
        ex.write(protocol,{'source_sha256':ex.sha(W/'complete.py'),'seeds':ex.TEST,
          'rule':'evaluate final checkpoint irrespective of validation-selected episode; no training or tuning after these tests'})
    else:
        assert ex.read(protocol)['source_sha256']==ex.sha(W/'complete.py')
    while args.wait and not (R/'test_completion.json').exists():
        time.sleep(20)
    assert (R/'test_completion.json').exists()
    design = ex.read(R/'design.json')
    assert ex.sha(W/'anneal.py')==design['source']
    fixed_design = ex.read(FIXED/'design.json')
    assert all(ex.sha(ex.V12/n)==v for n,v in fixed_design['v12_manifest'].items())
    assert all(ex.sha(ex.V13/n)==v for n,v in fixed_design['v13_input_hashes'].items())
    with ProcessPoolExecutor(max_workers=1) as p1, ProcessPoolExecutor(max_workers=1) as p2:
        tasks = [p1.submit(evaluate_extra,'mixed'),p2.submit(evaluate_extra,'spoil')]
        [f.result() for f in tasks]
    with ProcessPoolExecutor(max_workers=1) as p1, ProcessPoolExecutor(max_workers=1) as p2:
        tasks = [p1.submit(verify,'mixed'),p2.submit(verify,'spoil')]
        verified = [v for f in tasks for v in f.result()]
    verification = {'parents_unchanged':True,'runs':verified}
    ex.write(R/'verification.json',verification)
    path = report(verification)
    plot = figures()
    archive = R.parent/'学习率衰减阶段源码与协议.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for source in W.glob('*.py'):
            z.write(source,str(Path(W.name)/source.name))
        z.write(R/'design.json','design.json')
        z.write(protocol,protocol.name)
    ex.write(R.parent/'学习率衰减交付完成.json',{'complete':True,
        'report':str(path),'report_sha256':ex.sha(path),'plot_sha256':ex.sha(plot),
        'stable':{case:ex.read(R/'completion'/f'{case}.json')['stable'] for case in ['mixed','spoil']},
        'verification_runs':len(verified)})
    print(str(path),flush=True)


if __name__=='__main__':
    main()

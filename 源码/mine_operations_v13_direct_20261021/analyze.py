"""Read-only paired pilot analysis and an auditable methods note."""
from pathlib import Path
import gzip
import hashlib
import json
import math
import statistics as st
import sys
from scipy.stats import t

W = Path(__file__).resolve().parent
PARENT = W.parent/'mine_operations_v12_joint_20261021'
NAMES = {'basic':'Basic', 'immediate_mcf':'立即MCF', 'ss_ambc':'原SS-AMBC',
         'd3qn_mcf':'触发型D3QN-MCF', 'ss_d3qn_b':'B增强版', 'direct_masked_d3qn':'直接任务D3QN'}


def read(p):
    return json.loads(Path(p).read_text(encoding='utf8'))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def cost(r):
    p, k = r['parameters'], r['kpi']
    return k['equivalent_energy_kwh_assumed'] + p['shift_min']/60*(10*p['truck_count']+
        100*p['shovel_count']+20*p['station_count']+2*p['station_count']*p['battery_packs_per_station'])+20*k['swap_count']


def interval(xs):
    m = st.mean(xs)
    h = float(t.ppf(.975,len(xs)-1))*st.stdev(xs)/math.sqrt(len(xs)) if len(xs)>1 else 0
    return [m-h, m+h]


def main():
    design = read(W/'inputs/design.json')
    for n, digest in design['parent_sha256'].items():
        assert sha(PARENT/n)==digest, 'Parent changed: '+n
    for n, digest in design['source_sha256'].items():
        assert sha(W/n)==digest, 'Pilot source changed: '+n
    parent = read(PARENT/'results/completed.json')['runs']
    rows = []
    for case in ['mixed','spoil']:
        rows += read(W/'results/test'/f'{case}.json')['runs']
    assert len(rows)==10
    baselines = [r for r in parent if r['parameters']['seed'] in design['paired_test_seeds']
                 and [r['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']]==[100,10,5,5]]
    assert len(baselines)==50
    groups = []
    for case in ['mixed','spoil']:
        for method in NAMES:
            rr = sorted([r for r in rows+baselines if r['case']==case and r['label']==method], key=lambda r:r['parameters']['seed'])
            assert len(rr)==5
            g = {'case':case,'method':method,'n':len(rr),'passed':sum(r['audit']['passed'] for r in rr)}
            for key in ['total_tons','coal_tons','spoil_tons','avg_shovel_utilization_pct','swap_arrival_soc_min_pct',
                        'swap_arrival_soc_mean_pct','swap_arrival_soc_p05_pct','swap_count','dispatch_hold_min',
                        'equivalent_kwh_per_t','post_assignment_repairs','nonpositive_swap_arrivals',
                        'load_queue_min','dump_queue_min','swap_queue_min']:
                values = [r['kpi'][key] for r in rr if r['kpi'].get(key) is not None]
                g[key] = st.mean(values) if values else None
            mins = [r['kpi']['swap_arrival_soc_min_pct'] for r in rr if r['kpi']['swap_arrival_soc_min_pct'] is not None]
            g['worst_arrival_soc_pct'] = min(mins) if mins else None
            g['queue_min_per_trip'] = st.mean(r['kpi']['truck_queue_min']/max(1,r['kpi']['completed_trips']) for r in rr)
            g['unit_example_cost'] = st.mean(cost(r)/max(1,r['kpi']['total_tons']) for r in rr)
            jobs = [sorted(r['kpi']['shovel_jobs'].values(), reverse=True) for r in rr]
            g['mean_max_shovel_job_share_pct'] = st.mean(100*max(x)/max(1,sum(x)) for x in jobs)
            g['mean_top2_shovel_job_share_pct'] = st.mean(100*sum(x[:2])/max(1,sum(x)) for x in jobs)
            g['mean_active_shovel_count'] = st.mean(sum(v>0 for v in x) for x in jobs)
            g['seeds'] = [r['parameters']['seed'] for r in rr]
            if method=='direct_masked_d3qn':
                g['mean_action_counts'] = {k:st.mean(r['kpi']['direct_action_counts'].get(k,0) for r in rr) for k in ['transport','swap','wait','return']}
                g['action_count'] = rr[0]['kpi']['direct_action_count']
                g['mcf_solver_calls'] = sum(r['kpi']['mcf_solver_calls'] for r in rr)
            groups.append(g)
    paired = []
    for case in ['mixed','spoil']:
        left = {r['parameters']['seed']:r for r in rows if r['case']==case}
        for method in ['basic','immediate_mcf','d3qn_mcf','ss_d3qn_b']:
            right = {r['parameters']['seed']:r for r in baselines if r['case']==case and r['label']==method}
            ds = [left[s]['kpi']['total_tons']-right[s]['kpi']['total_tons'] for s in sorted(left)]
            paired.append({'case':case,'direct_vs':method,'mean_difference_t':st.mean(ds),
                           'mean_relative_pct':st.mean(100*(left[s]['kpi']['total_tons']/right[s]['kpi']['total_tons']-1) for s in sorted(left)),
                           'descriptive_ci95':interval(ds),'wins':sum(x>0 for x in ds),'ties':sum(x==0 for x in ds)})
    artifact_index = []
    for case in ['mixed','spoil']:
        for stage in ['validation','test']:
            for path in sorted((W/'results'/stage/case).glob('*.json')):
                r = read(path)
                # V13 changes the public policy label after calling the frozen
                # V12 engine; preserve its original engine hash and separately
                # identify the post-wrapper parameters without rewriting records.
                original = dict(r['parameters'], policy='fixed_0p050')
                canonical = lambda obj:hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
                assert canonical(original)==r['parameters_sha256']
                artifact_index.append({'file':str(path.relative_to(W)),'file_sha256':sha(path),
                    'engine_original_policy':'fixed_0p050','engine_original_parameters_sha256':r['parameters_sha256'],
                    'direct_parameters_sha256':canonical(r['parameters']),
                    'direct_weights_sha256':r['selected_weights_sha256'],
                    'direct_source_sha256':r['direct_policy_sha256']})
    result = {'schema':'direct-d3qn-pilot-analysis.v1','test_runs':10,'baseline_reused_runs':50,
              'groups':groups,'paired':paired,'parent_hashes_unchanged':True,
              'artifact_index':artifact_index,
              'warning':'Exploratory five-seed comparison, single training initialization, finite budget; not evidence of a converged direct RL upper bound.'}
    (W/'results/analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    lines = ['# MCF内部实现与直接任务D3QN小规模实验报告','',
      '## 结论摘要','',
      '底层MCF是标准最小费用流匹配，创新不能落在求解器本身。可讨论的贡献是矿区任务链建模、运输/换电统一候选、动态代价及执行审计的组合。直接任务D3QN已按100/10/5/5完成小规模试验，但当前预算内性能明显不足，且混合工况存在未完成返场记录，尚不具备作为成熟强基线的条件。不能用这组大差距反证直接强化学习无效，也不能用它证明MCF算法具有原创性。', '',
      '## 1. 当前MCF实际做了什么','',
      '核查对象为V12常态联合扰动版本。默认调用OR-Tools `SimpleMinCostFlow`。建立“源点→待调度车辆→候选任务槽位→汇点”的有向图，弧容量为1，车辆—任务弧携带代价，求解当前批次的一对一匹配。车辆数构成源点供给，代价乘1000取整。求解对象是筛选后的候选图，不是全班次全局最优问题。', '',
      '标准模型为 min Σ c(v,a)x(v,a)，每车选择一个任务，每个虚拟槽位最多分配一车，且x只能取可行候选弧。无候选或求解失败通过既有回退与执行保护处理。虚拟槽位不是新增实体电铲或并行换电工位。', '',
      '运输候选：枚举电铲及重复槽位；每个候选由完整任务链模型预先选出可行卸载点，计算运输周期、装卸等待、剩余SOC及后续补能/返场可行性。当前MCF并不把全部装载—卸载组合同时纳入网络。候选最多保留12个运输槽位、8个换电槽位；同一电铲的多个槽位可能占据多个名额，因此并不保证所有可行电铲都进入优化。', '',
      '换电候选：按当前SOC规则开放站点/槽位。低于31.2643%时优先只保留安全换电；低于50%时允许预防换电；到站SOC下限19%，运输储备21.5808%。这些是本研究冻结配置，不是通用车辆物理定律。', '',
      '本轮普通MCF运输代价：周期时间 +1.009×装载等待 +1.15×卸载等待 +0.04×超出平均承诺任务数 −0.0452×min(任务后SOC,50) −0.038×载重吨位。重复槽位项仍在代码内，但当前运输重复惩罚系数为0。周期时间已含等待，附加等待系数表示进一步强调等待损失。', '',
      '换电代价：空驶时间 +1.815×预计等待 +1.6208×超出平均服务次数 +4 +9×槽位序号 +安全裕度罚项；硬约束开启时不安全候选事先剔除。此处4是优化代价项，不是实际换电作业4分钟；实际基准换电时间为6分钟。综合代价不是企业货币成本。', '',
      '分配之后按车辆顺序预约/执行，重算完整任务链；失效候选交由共同回退修复。资源时间线、库存、SOC和固定停车点返场由独立回放审计。服务日历中的强时序耦合主要由候选预测、顺序预约与重检承担，不是全部作为MCF图内的精确时间扩展约束。', '',
      '## 2. 相比普通方法，创新应怎样界定','',
      'MCF求解器和源—车—任务—汇的二部匹配形式是标准技术，不属于原创算法。官方示例已有同类分配网络：https://developers.google.com/optimization/flow/assignment_min_cost_flow 。本项目可讨论的是面向矿区的建模与系统方法：完整运输/补能/返场任务链筛选、运输与换电候选统一、微批组织与分配解耦、资源预约重检及独立回放。相对固定分组Basic，这些机制提供动态选铲、选站及任务协调；但Basic差距不能全部归因于MCF求解器本身。', '',
      'B在共同MCF的候选代价上加入电铲供车补偿和下游承诺拥挤代价，属于代价建模改进。它没有改变MCF求解算法。当前V12的B未在所有配置显著超过立即MCF，所以不宜称为“新型MCF算法”或“普遍最优的联合调度”。是否具有学术原创性还需要针对已有矿车调度文献核对，不能仅据新增代码断定首创。', '',
      '尤其在异步请求下，多数批次接近单车，MCF主要表现为动态候选评分与选择；此时无法仅从运输量优势证明多车联合匹配是收益的唯一来源。把它作为可解释、可快速求解的分配内核，比把它包装成新的通用优化算法更稳妥。', '',
      '## 3. 本次直接任务D3QN如何实现','',
      '只做100辆DN145、10台电铲、5座换电站、每站5个电池周转名额，班次1260分钟。沿用V12两类矿区、能耗查询、联合常态扰动、容量和服务设置；不增加SOC观测误差、充电时间噪声、故障或封路。', '',
      '直接任务D3QN不调用MCF、不读取MCF代价、不做MCF教师预训练。混合工况73个动作（66个物料兼容的装卸点组合+5站+等待+返场），全剥离97个动作（90个组合+5站+等待+返场）。每个已观察到的车辆请求，网络直接选择运输装卸点、换电站、等待或返场。', '',
      '同一时刻多车仍按固定SOC/车辆编号顺序处理，每次动作之后更新公开预约。路径仍由既有路线查询计算，服务执行及安全重检仍由共同仿真内核完成。因此准确名称是“直接任务动作D3QN”，不是直接控制车速、路径几何、充电功率及所有车辆联合组合的端到端控制。', '',
      '状态由10项公开全局/车辆状态与每个动作14项描述量组成；混合1032维，全剥离1368维。动作描述包括可行标记、类型、预计周期、等待、SOC需求、预计余量、返场裕度及公开资源承诺。仅使用预测和已声明上界，不读取将来实际服务时间或行驶抽样。当前SOC与到站后SOC按既有口径准确观测。', '',
      '所有物料兼容的运输对均进入安全检查，不沿用MCF的top-k代价裁剪或31.2643%强制换电阈值。SOC低于99%时允许选择安全换电；返场仅在最后90分钟或无可行运输任务时开放，防止把班前退场视为有效运营决策；等待为1分钟、最多连续2次，且不得破坏安全返场。非法动作在执行选择和Double-DQN的下一状态目标两处均屏蔽。', '',
      '网络为两层64单元的Dueling网络，Double-DQN目标、经验回放、Huber损失、Adam学习率0.0003、gamma=0.999、软目标更新0.01，每4次动作更新，batch=64，回放上限20000。每个工况从随机权重开始，单个训练初始化，12个独立训练班次；第6与第12班次各存一个候选，在2个独立验证种子上按审计、运量、示例单位费用选取。共24个训练、8个验证、10个测试班次，短工程核验另存。', '',
      '奖励采用观察到的全局运量/1000−0.001×累计等待−1000×硬违规的相邻决策增量，不使用未来实际运量、不用MCF代价作奖励。训练环境20602001—20602012，验证20603001/2；测试复用V12的20485001—20485005，旧基线同种子同配置50次记录直接复用。', '',
      '这是扩大动作权限后的探索性试验，不是仅替换求解器的严格消融：动作空间、等待粒度、换电准入业务规则及模型训练起点均与触发型不同。小预算、单初始化不能证明直接强化学习已经收敛，更不能将有限结果当作该类算法的性能上限。', '',
      '## 4. 同5个种子的结果','']
    for case in ['mixed','spoil']:
        lines += ['### '+('煤剥混合' if case=='mixed' else '全剥离'),'',
          '| 方法 | 平均运输量 t | 电铲利用率 % | 每趟等待 min | 运行最低到站SOC均值 % | 最差到站SOC % | 换电次数 | 示例费用/t | 审计 |',
          '|---|---:|---:|---:|---:|---:|---:|---:|---|']
        for g in groups:
            if g['case']!=case:
                continue
            vals = [g['total_tons'],g['avg_shovel_utilization_pct'],g['queue_min_per_trip'],
                    g['swap_arrival_soc_min_pct'],g['worst_arrival_soc_pct'],g['swap_count'],g['unit_example_cost']]
            formatted = ['—' if v is None else (f'{v:.0f}' if i==0 else f'{v:.3f}') for i,v in enumerate(vals)]
            lines.append('| '+NAMES[g['method']]+' | '+' | '.join(formatted)+f" | {g['passed']}/5 |")
        lines += ['', '表中最低值先对每次运行取最低，再对5次运行平均；最差值是5次运行中的最低到站SOC，不是所有到站事件的平均。费用沿用V12的归一化假设，不是企业实际报价。', '',
                  '| 直接任务D3QN相对 | 配对吨位差 t | 平均配对变化 % | 描述性95%区间 t | 胜/平/负 |', '|---|---:|---:|---|---|']
        for p in paired:
            if p['case']==case:
                lo, hi = p['descriptive_ci95']
                lines.append(f"| {NAMES[p['direct_vs']]} | {p['mean_difference_t']:+.0f} | {p['mean_relative_pct']:+.2f} | [{lo:+.0f}, {hi:+.0f}] | {p['wins']}/{p['ties']}/{5-p['wins']-p['ties']} |")
        g = next(x for x in groups if x['case']==case and x['method']=='direct_masked_d3qn')
        sel = read(W/'results/selection'/f'{case}.json')
        train = read(W/'results/training'/f'{case}.json')
        trained_pass = sum(e['audit_passed'] for e in train['episodes'])
        selected_validation = [x for x in sel['validation'] if x['checkpoint']==sel['checkpoint']]
        lines += ['', f"验证选取第{sel['checkpoint']}个训练班次的权重，动作数{g['action_count']}，正式MCF调用次数{g['mcf_solver_calls']}。直接动作平均次数："+
                  '、'.join(f'{k} {v:.1f}' for k,v in g['mean_action_counts'].items())+'。',
                  f"直接方法平均采煤/剥离量分别为{g['coal_tons']:.0f}/{g['spoil_tons']:.0f} t，累计主动等待{g['dispatch_hold_min']:.1f} min。训练班次运输量轨迹为"+
                  '、'.join(str(int(r['tons'])) for r in train['episodes'])+' t。', '']
        lines += [f"训练审计通过{trained_pass}/12，选中权重的验证审计通过{sum(x['audit_passed'] for x in selected_validation)}/2；测试审计通过{g['passed']}/5。模型选择只是候选间排序，不代表候选达到生产发布要求。", '',
                  '| 方法 | 最大单铲任务占比 % | 前两铲任务占比 % | 有任务电铲数 |', '|---|---:|---:|---:|']
        for method in ['immediate_mcf','direct_masked_d3qn']:
            x = next(v for v in groups if v['case']==case and v['method']==method)
            lines += [f"| {NAMES[method]} | {x['mean_max_shovel_job_share_pct']:.2f} | {x['mean_top2_shovel_job_share_pct']:.2f} | {x['mean_active_shovel_count']:.1f} |"]
        lines += ['', '任务占比来自各铲已承诺的任务计数，用于诊断资源分配集中现象，不等同于各工作面的规定生产配额。直接方法的长装载等待与低平均利用率并存，提示车辆在少数资源上集中，不能解释成全矿所有电铲均已饱和。', '']
    diagnostic = read(W/'results/validation_failure_diagnostic.json')
    record = diagnostic['records'][0]
    event = diagnostic['hard_events'][0]
    charge = diagnostic['charging_events'][-1]
    lines += ['### 返场失败的独立诊断','',
      '混合测试中未通过的两次运行均保留；没有剔除它们后重新报均值。验证中还对已失败的20603002号种子做了一次无干预诊断复现，回放与原验证逐项一致，不作为新增测试样本。', '',
      f"该验证中，车辆{record['truck_id']}在{record['now']:.3f} min被允许前往{record['station']}，公开计划预计含返场在{record['predicted_return_finish']:.3f} min结束，班次为1260 min。实际换电在{charge['service_end']:.3f} min完成，剩余电量100%，但回家所需的上界时间为{record['bounded_home_travel']:.3f} min，已超过班末，因此触发{event['reason']}并未完成返场。", '',
      '这不是SOC变成负数，也不是纯粹的网络预测误差结论。它是扩大动作自由度后暴露的补能排队与返场可执行性缺口：现有公开日历的点到达顺序预测加单项时长上界，不能自动视为对所有随机到达顺序均成立的最坏情况排队保证。后续如将直接任务RL作为正式方法，需要独立完成该准入/预约边界的修正，并在共同工程版本下重比相关策略。本轮不为追求通过率修改原算法或重选测试权重。', '']
    lines += ['## 5. 结果应如何解释及写入论文','',
      '正式表格仅比较相同5个种子的均值，不能与上一份报告20个种子的均值混用。配对区间仅作探索性描述，不开展多轮测试调参后再宣称确认性显著。全部运行保留，审计不通过的记录不剔除。', '',
      '若直接任务D3QN运输量较低，说明当前实现与有限预算下，扩大动作空间并未自动带来更高收益。可能影响包括装卸组合扩展造成的搜索难度、从随机权重学习多资源协调、延迟全局奖励的信用分配，以及缺少MCF解析代价的结构先验。可用动作分布和等待诊断这些机制，但本轮没有足够受控消融来量化各因素的独立贡献。', '',
      '若最低SOC较高，应同时检查换电频率和运输任务是否减少。较高余量可能来自更早换电或更保守/低产的运行，不能单独证明安全管理更优。若运量提高，也需结合煤剥组成、吨公里与费用判断是否改变了工作组合。', '',
      '推荐论文表述：为检验将学习权限由清空触发扩展至具体任务选择的效果，构建带安全动作屏蔽的直接任务D3QN基线，在相同矿区、资源及外生扰动下比较其运输表现和执行结果。该基线直接选择装卸组合、补能站点及等待/返场动作，取消MCF任务匹配，保留共同的任务链可行性与执行审计。鉴于本轮训练预算与测试规模有限，结果用于分析混合优化结构的适用性，不用于确定端到端强化学习的性能上限。', '',
      '论文创新建议：将标准MCF定位为分配内核，将贡献落在矿区工况参数、任务链能量约束、学习型组织与资源预约审计的结合；B的动态边际代价须以相对共享MCF的额外实证收益支撑，不能把整套系统对Basic的收益全部记到新增代价或D3QN名下。', '',
      '## 6. 复现与证据','',
      '`study.py engineering/train/validate/test`依次执行；`analyze.py`生成结果。冻结设计记录V12全部Python/JSON输入散列及本轮源码散列；`models`保存两个候选权重；`results/test`与`results/replays`保存独立测试和无损回放。运行本材料仍需相邻冻结V12目录。旧版本文件未修改。', '',
      '兼容入口仍调用冻结引擎的fixed_0p050实例化路径，但在内存中将其调度类替换为DirectDispatcher，公共结果标记为direct_masked_d3qn。旧parameters_sha256字段保留引擎包装前散列；analysis.json的artifact_index另给包装后的参数散列、权重散列和实际文件散列，避免把兼容入口名称误当成正式策略。代码路径已阻断MCF清批调用，正式调用计数为0。', '',
      '源码定位：V12 `mixed/runtime/src/centralized_dispatcher.py`的transport_bid、swap_bid、bids_for_truck、clear_batch_ortools_min_cost_flow和execute_assignment；`mixed/causal_dispatch.py`的CausalClock、EnhancedD3QN；本轮`direct_policy.py`。']
    (W/'MCF实现与直接任务D3QN实验报告.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    print(json.dumps({'new_runs':10,'baseline_reused':50,'passed':sum(r['audit']['passed'] for r in rows),
                      'direct_summaries':[g for g in groups if g['method']=='direct_masked_d3qn']},ensure_ascii=False))


if __name__=='__main__':
    main()

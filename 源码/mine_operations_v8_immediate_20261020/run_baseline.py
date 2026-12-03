"""Post-selection diagnostic: immediate MCF, no parent artifacts modified."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse
import hashlib
import json
import statistics
import sys
import time

W = Path(__file__).resolve().parent
PARENT = W.parent / 'mine_operations_v7_ssambc_20261020'
sys.path.insert(0, str(PARENT))
ENGINE = None


def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))


def write(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def init():
    global ENGINE
    from operations_engine import OperatingEngine
    ENGINE = OperatingEngine()


def key(r):
    p = r['parameters']
    return tuple(p[k] for k in ['truck_count', 'shovel_count', 'station_count',
                                'battery_packs_per_station', 'seed'])


def worker(job):
    from operations_engine import hash_payload
    from replay_io import save, compact, expand
    from src.independent_audit import audit_serialized_log
    cfg = {'batch_window_min': 0.0}
    token = hash_payload({'engine': ENGINE.table_hash, 'job': job, 'override': cfg})
    out = W / 'results/runs' / (token + '.json')
    replay = W / 'results/replays' / (token + '.json.gz')
    if out.exists() and replay.exists():
        saved = read(out)
        assert saved['replay_sha256'] == sha(replay)
        return saved
    result = ENGINE.run('fixed_0p050', **job, config_override=cfg, include_log=True)
    log = result.pop('replay_log')
    assert expand(compact(log)) == log
    audit = audit_serialized_log(log, ENGINE.network,
                                transport_reserve_soc_pct=21.5808, swap_arrival_soc_pct=19.0)
    assert audit == result['audit']
    assert result['kpi']['dispatch_hold_min'] == 0
    assert abs(result['kpi']['mean_batch_window_min']) < 1e-8
    replay.parent.mkdir(parents=True, exist_ok=True)
    save(replay, log)
    result.update(label='immediate_mcf', engine_policy='fixed_0p050',
                  config_override=cfg, independent_rechecked=True,
                  replay_file=str(replay.relative_to(W)), replay_sha256=sha(replay))
    write(out, result)
    return result


def analyze(rows, reference):
    from replay_io import load
    from study import cost
    selection = read(PARENT / 'results/selection.json')['selected']
    labels = ['fixed_0p050', 'd3qn_mcf', 'd3qn_retrained_' + str(selection['d3qn_retrained']['model_seed']),
              'ss_d3qn_a_' + str(selection['ss_d3qn_a']['model_seed']),
              'ss_d3qn_b_' + str(selection['ss_d3qn_b']['model_seed'])]
    names = ['固定0.050 min MCF', '原冻结D3QN-MCF', '重训D3QN-MCF', 'A', 'B']
    all_rows = rows + [r for r in reference if r['label'] in labels]
    labels = ['immediate_mcf'] + labels
    names = ['立即清空MCF'] + names
    metrics = ['total_tons', 'coal_tons', 'spoil_tons', 'avg_shovel_utilization_pct',
               'truck_queue_min', 'load_queue_min', 'dump_queue_min', 'swap_queue_min',
               'dispatch_hold_min', 'swap_arrival_soc_min_pct', 'swap_arrival_soc_mean_pct',
               'batch_count', 'mean_batch_size', 'mean_batch_window_min']
    groups = []
    comparisons = []
    trace_equivalence = []
    for c in sorted({key(r)[:4] for r in rows}):
        group = {'configuration': c, 'methods': {}}
        left = {key(r)[4]: r for r in rows if key(r)[:4] == c}
        for label, name in zip(labels, names):
            rr = [r for r in all_rows if r['label'] == label and key(r)[:4] == c]
            m = {k: statistics.mean(r['kpi'][k] for r in rr) for k in metrics}
            m['unit_example_cost'] = statistics.mean(cost(r) / r['kpi']['total_tons'] for r in rr)
            m['resource_wait_min_per_truck'] = m['truck_queue_min'] / c[0]
            m['absolute_min_swap_arrival_soc_pct'] = min(r['kpi']['swap_arrival_soc_min_pct'] for r in rr)
            group['methods'][name] = m
            if label == 'immediate_mcf':
                continue
            right = {key(r)[4]: r for r in rr}
            comparisons.append({'configuration': c, 'reference': name,
                                'mean_delta_tons': statistics.mean(left[s]['kpi']['total_tons'] - right[s]['kpi']['total_tons'] for s in left),
                                'mean_paired_gain_pct': statistics.mean(100 * (left[s]['kpi']['total_tons'] / right[s]['kpi']['total_tons'] - 1) for s in left),
                                'wins': sum(left[s]['kpi']['total_tons'] > right[s]['kpi']['total_tons'] for s in left),
                                'ties': sum(left[s]['kpi']['total_tons'] == right[s]['kpi']['total_tons'] for s in left)})
            if name == 'A':
                for s in left:
                    a, b = left[s], right[s]
                    trace_equivalence.append({'configuration': c, 'seed': s,
                        'same_reported_metrics': all(a['kpi'][k] == b['kpi'][k] for k in metrics if k != 'mean_batch_window_min'),
                        'same_execution_log': load(W / a['replay_file']) == load(PARENT / b['replay_file'])})
        groups.append(group)
    result = {'stage': 'post_selection_diagnostic_on_existing_validation_seeds',
              'runs': len(rows), 'all_full_audits_passed': all(r['audit']['passed'] for r in rows),
              'all_physical_audits_passed': all(r['physical_audit']['passed'] for r in rows),
              'groups': groups, 'paired_comparisons': comparisons,
              'a_equivalence': trace_equivalence,
              'not_independent_confirmation': True}
    write(W / 'results/analysis.json', result)
    lines = ['# 立即清空MCF基线：六配置配对诊断', '',
             '## 方法与边界', '',
             '新增30次运行：六配置×五个既有配对验证种子。不使用正式测试种子、不重训、不调参。',
             '复用V7共同因果时钟、MCF代价、候选与完整任务链防护。仅将固定MCF等待窗口由0.050 min改为0。',
             '同一时刻已到达请求仍共同清空；不主动等待未来请求；批量上限20不变。',
             '底层调用fixed_0p050并明确携带batch_window_min=0，结果label为immediate_mcf；没有将0.050 min结果改名。',
             '这是看过筛选结果后的机制诊断，不是新增独立确认性比较。费用仅为统一情景示例。', '',
             f"完整审计通过：{sum(r['audit']['passed'] for r in rows)}/{len(rows)}；物理审计通过：{sum(r['physical_audit']['passed'] for r in rows)}/{len(rows)}。", '',
             '## 指标均值', '',
             '资源等待=装载+卸载+换电队列，每车整个1260 min班次累计；不含聚批等待。SOC为每运行最低到站值的五次平均。', '',
             '| 车/铲/站/电池名额每站 | 方法 | 运量t | 铲利用率% | 资源等待min/车 | 最低到站SOC% | 清空次数 | 示例费用/t |',
             '|---|---|---:|---:|---:|---:|---:|---:|']
    for g in groups:
        for name, m in g['methods'].items():
            lines.append('| ' + '/'.join(map(str, g['configuration'])) + f" | {name} | {m['total_tons']:,.0f} | {m['avg_shovel_utilization_pct']:.2f} | {m['resource_wait_min_per_truck']:.2f} | {m['swap_arrival_soc_min_pct']:.2f} | {m['batch_count']:.1f} | {m['unit_example_cost']:.4f} |")
    lines += ['', '## 相同种子配对运量变化', '', '| 配置 | 立即MCF相对 | 均值差t | 平均配对变化% | 胜/平/5 |', '|---|---|---:|---:|---|']
    for x in comparisons:
        lines.append('| ' + '/'.join(map(str, x['configuration'])) + f" | {x['reference']} | {x['mean_delta_tons']:,.0f} | {x['mean_paired_gain_pct']:.3f} | {x['wins']}/{x['ties']}/5 |")
    lines += ['', '## A与立即MCF的逐种子执行一致性', '',
              f"所列指标完全相同：{sum(x['same_reported_metrics'] for x in trace_equivalence)}/30。",
              f"完整执行回放相同：{sum(x['same_execution_log'] for x in trace_equivalence)}/30。", '',
              '如全数一致，则A的本批验证表现可由无学习立即清空基线复现，不能将其局部收益归因于增强D3QN或主动聚批。',
              '即使回放一致，也只说明已观测的这30种子运行，不证明所有未来工况下策略等价。', '']
    (W / '立即清空MCF对比分析.md').write_text('\n'.join(lines), encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=5)
    args = parser.parse_args()
    init()
    design = read(PARENT / 'inputs/design.json')
    tracked = [p for p in PARENT.rglob('*.py') if '__pycache__' not in p.parts]
    tracked += [PARENT / p for p in ['inputs/design.json', 'results/selection.json', 'results/analysis.json', 'results/validation/completed.json']]
    tracked += list((PARENT / 'configs').glob('*.json'))
    preserved = {str(p.relative_to(PARENT)): sha(p) for p in tracked}
    jobs = [dict(zip(['truck_count', 'shovel_count', 'station_count', 'battery_packs_per_station'], c), seed=s)
            for c in design['configurations'] for s in design['validation_seeds']]
    manifest = {'schema': 'immediate-mcf-diagnostic.v1', 'engine_sha256': ENGINE.table_hash,
                'runner_sha256': sha(__file__), 'jobs': jobs, 'config_override': {'batch_window_min': 0.0},
                'parent_preservation': preserved,
                'comparison': 'existing paired validation only; no confirmation seeds accessed'}
    target = W / 'inputs/manifest.json'
    if target.exists():
        assert read(target) == manifest
    else:
        write(target, manifest)
    reference = read(PARENT / 'results/validation/completed.json')['runs']
    assert all(r['model_sha256'] == ENGINE.table_hash for r in reference)
    start = time.time()
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers, initializer=init) as pool:
        for future in as_completed([pool.submit(worker, job) for job in jobs]):
            rows.append(future.result())
            progress = {'done': len(rows), 'total': len(jobs), 'audit_passed': sum(r['audit']['passed'] for r in rows), 'elapsed_sec': round(time.time() - start, 1)}
            write(W / 'results/progress.json', progress)
            print(json.dumps(progress), flush=True)
    rows.sort(key=key)
    write(W / 'results/completed.json', {'manifest': manifest, 'runs': rows})
    result = analyze(rows, reference)
    # One extra deterministic rerun, outside the thirty-row scientific mean.
    job = jobs[-1]
    repeated = ENGINE.run('fixed_0p050', **job, config_override={'batch_window_min': 0.0})
    prior = next(r for r in rows if key(r) == key(repeated))
    comparable = [k for k in prior['kpi'] if 'decision_time' not in k and k != 'run_id']
    assert all(prior['kpi'][k] == repeated['kpi'][k] for k in comparable)
    assert repeated['audit'] == prior['audit']
    assert preserved == {str(p.relative_to(PARENT)): sha(p) for p in tracked}
    write(W / 'results/verification.json', {'parent_unchanged': True, 'repeat_configuration': job,
          'non_timing_kpi_repeat_equal': True, 'repeat_audit_equal': True, 'scientific_runs': 30,
          'additional_repeat_runs': 1, 'all_full_audits_passed': result['all_full_audits_passed']})
    print(json.dumps({'finished': True, 'all_audits': result['all_full_audits_passed'],
                      'same_a_logs': sum(x['same_execution_log'] for x in result['a_equivalence'])}), flush=True)


if __name__ == '__main__':
    main()

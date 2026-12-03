"""Post-hoc return/assignment diagnostics; no additional simulation runs."""
from pathlib import Path
import argparse
import json
import statistics as st
import sys
import time
import extend as ex


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--wait',action='store_true')
    args = p.parse_args()
    while args.wait and not (ex.R.parent/'交付完成.json').exists():
        time.sleep(20)
    assert (ex.R.parent/'交付完成.json').exists()
    sys.path.insert(0,str(ex.V12/'mixed'))
    from replay_io import load
    old = ex.read(ex.V12/'results/completed.json')['runs']
    rows = []
    for case in ['mixed','spoil']:
        baseline = [r for r in old if r['case']==case and r['label']=='immediate_mcf'
                    and r['parameters']['seed'] in ex.TEST and r['parameters']['truck_count']==100]
        groups = [('立即MCF',baseline,ex.V12),
                  ('固定12班次权重',ex.read(ex.R/'reference12'/f'{case}.json')['runs'],ex.R),
                  ('延长训练所选模型',ex.read(ex.R/'test'/f'{case}.json')['runs'],ex.R)]
        for label,runs,root in groups:
            metrics = []
            for r in runs:
                log = load(root/r['replay_file'])
                events = log['return_events']
                jobs = sorted(r['kpi']['shovel_jobs'].values(),reverse=True)
                metrics.append({'seed':r['parameters']['seed'],
                    'returned_count':len(events),
                    'mean_return_clock_min':st.mean(e['time'] for e in events) if events else None,
                    'returned_before_half_shift':sum(e['time']<630 for e in events),
                    'returned_before_last90min':sum(e['time']<1170 for e in events),
                    'max_shovel_job_share_pct':100*max(jobs)/max(1,sum(jobs)),
                    'top2_shovel_job_share_pct':100*sum(jobs[:2])/max(1,sum(jobs)),
                    'total_tons':r['kpi']['total_tons'],'coal_tons':r['kpi']['coal_tons'],
                    'spoil_tons':r['kpi']['spoil_tons'],'audit_passed':r['audit']['passed']})
            rows.append({'case':case,'method':label,'runs':metrics,
                'mean_return_clock_min':st.mean(m['mean_return_clock_min'] for m in metrics if m['mean_return_clock_min'] is not None),
                'mean_returned_before_half_shift':st.mean(m['returned_before_half_shift'] for m in metrics),
                'mean_returned_before_last90min':st.mean(m['returned_before_last90min'] for m in metrics),
                'mean_max_shovel_job_share_pct':st.mean(m['max_shovel_job_share_pct'] for m in metrics),
                'mean_top2_shovel_job_share_pct':st.mean(m['top2_shovel_job_share_pct'] for m in metrics)})
    ex.write(ex.R/'behavior_diagnostics.json',{'no_new_simulations':True,'groups':rows})
    lines = ['# 延长训练后的行为诊断','',
      '本文件只读取已归档回放，没有增加仿真实验，也没有改变返场保护。返场时刻是实际完成返场的车辆记录均值；未返场车辆另由主报告审计统计，不伪装成已返场。半班为630min，最后90min从1170min开始。', '',
      '| 工况 | 模型 | 平均返场时刻 min | 半班前返场车辆数/次运行 | 最后90min之前返场车辆数 | 最大单铲任务占比 % | 前两铲任务占比 % |',
      '|---|---|---:|---:|---:|---:|---:|']
    for g in rows:
        lines.append(f"| {'煤剥混合' if g['case']=='mixed' else '全剥离'} | {g['method']} | {g['mean_return_clock_min']:.1f} | {g['mean_returned_before_half_shift']:.1f} | {g['mean_returned_before_last90min']:.1f} | {g['mean_max_shovel_job_share_pct']:.1f} | {g['mean_top2_shovel_job_share_pct']:.1f} |")
    lines += ['',
      '当前直接任务D3QN在没有可行运输候选时允许选择返场，同时仍可能存在可行换电动作。因此，提前返场可能是策略在返场、继续补能与后续生产之间的选择，不能把它直接解释为车辆物理上无法继续工作。模型原奖励包含累计等待和硬违规惩罚，若策略降低等待或规避风险但同时减少作业时间，运输量未必随训练单调增加。本轮按用户要求没有改动该规则或奖励。', '',
      '较早返场、任务集中与低运输量并存，可以帮助定位后续改进方向，但本轮没有受控消融来量化各原因的独立贡献。不能仅凭统计认定某一个因素解释了全部差距，也不能把当前D3QN的低产解释为整个系统已经达到运力上限——同物理配置下的立即MCF结果提供了更高可达运输量的直接对照。']
    path = ex.R.parent/'延长训练后的行为诊断.md'
    path.write_text('\n'.join(lines)+'\n',encoding='utf8')
    ex.write(ex.R.parent/'行为诊断完成.json',{'completed':True,'report_sha256':ex.sha(path)})
    print(json.dumps(rows,ensure_ascii=True),flush=True)


if __name__=='__main__':
    main()

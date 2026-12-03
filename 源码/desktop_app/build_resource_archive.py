"""Package the separate V12 full-noise archive for read-only resource comparison."""
from collections import defaultdict
from pathlib import Path
import math
import runpy
from statistics import mean

from core import ASSETS, read, sha, write


def main(output=ASSETS/'study_archive/resource_matrix.json'):
    source=Path(__file__).resolve().parent.parent/'mine_operations_v12_joint_20261021'
    runs_file=source/'results/completed.json'
    analysis_file=source/'results/analysis.json'
    source_methods=runpy.run_path(str(source/'analyze.py'))
    calculate_cost=source_methods['cost']
    configuration=source_methods['cfg']
    runs=read(runs_file)['runs']
    if any(r['joint_noise_spec']['joint_noise_version']!='joint-routine.v1' or
           r['parameters']['shift_min']!=1260 for r in runs):
        raise ValueError('扩容归档存在不一致的波动或班次配置')
    groups=defaultdict(list)
    for record in runs:
        groups[(record['case'],configuration(record),record['label'])].append(record)
    cells=[]
    for group in read(analysis_file)['groups']:
        case=group['case'];resources=group['configuration']
        for method,summary in group['methods'].items():
            selected=sorted(groups.pop((case,tuple(resources),method)),key=lambda r:r['parameters']['seed'])
            if [r['parameters']['seed'] for r in selected]!=list(range(20485001,20485021)):
                raise ValueError('扩容归档的配对种子不完整')
            entries=[]
            for row in selected:
                tonnes=row['kpi']['total_tons']
                entries.append(dict(seed=row['parameters']['seed'],tonnes=tonnes,
                                    cost=calculate_cost(row)/tonnes if tonnes else None,
                                    audit=row['audit']['passed'],physical=row['physical_audit']['passed'],
                                    violations=row['audit']['violation_count']))
            if (not math.isclose(mean(r['tonnes'] for r in entries),summary['total_tons']['mean']) or
                not math.isclose(mean(r['cost'] for r in entries if r['cost'] is not None),summary['unit_example_cost']['mean']) or
                sum(row['audit'] for row in entries)!=summary['full_passed'] or
                sum(row['physical'] for row in entries)!=summary['physical_passed']):
                raise ValueError('扩容逐次结果与汇总的数值不一致')
            cells.append(dict(case=case,configuration=resources,method=method,label=source_methods['NAMES'][method],
                              tonnes=summary['total_tons']['mean'],cost=summary['unit_example_cost']['mean'],
                              counts=[summary['full_passed'],summary['n']],entries=entries))
    if groups or sum(len(c['entries']) for c in cells)!=len(runs):
        raise ValueError('扩容归档分组不完整')
    write(output,
          dict(schema='resource-matrix.v1',label='联合扰动扩容归档（V12，2026-10-21）',
               basis='1260 min 班次，每个已测位置使用相同的 20 个归档种子。单位费用是各班次示例单位费用的均值，单位为费用单位/吨。',
               scope='使用 V12 归档中的策略和地图。B 指当时的 B 配置。电费、设备工时和换电费用按该研究的示例系数计入。',
               sources={str(p.relative_to(source)):sha(p) for p in (runs_file,analysis_file)},cells=cells))


if __name__=='__main__':main()

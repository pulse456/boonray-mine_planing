"""Add production split, billing quantities and facility inventory to the V12 UI copy."""
from pathlib import Path
from math import isclose

from core import ASSETS,read,sha,write
from operations import RESOURCE_KEYS
from resource_decision import actual_facilities


def main():
    source=Path(__file__).resolve().parents[1]/'mine_operations_v12_joint_20261021'
    target=ASSETS/'study_archive/resource_matrix.json'
    archive=read(target)
    files=('results/completed.json','results/matrix_extension_20261129/completed.json')
    originals={Path(key).as_posix():value for key,value in archive['sources'].items()}
    checks={files[0]:originals[files[0]],files[1]:archive['extension']['archive_sha256']}
    records={}
    for name in files:
        path=source/name
        if sha(path)!=checks[name]:raise ValueError('原始资源归档校验失败 '+name)
        for saved in read(path)['runs']:
            p=saved['parameters']
            key=(saved['case'],tuple(p[k] for k in RESOURCE_KEYS),saved['label'],p['seed'])
            if key in records:raise ValueError(f'重复资源结果 {key}')
            records[key]=saved
    for cell in archive['cells']:
        group=(cell['case'],tuple(cell['configuration']),cell['method'])
        for entry in cell['entries']:
            row=records.pop((*group,entry['seed']))
            p,k=row['parameters'],row['kpi']
            if (p['shift_min']!=1260 or row['joint_noise_spec']['joint_noise_version']!='joint-routine.v1'
                    or row['audit']['passed']!=entry['audit'] or entry['tonnes']!=k['total_tons']
                    or not isclose(k['coal_tons']+k['spoil_tons'],k['total_tons'])):
                raise ValueError(f'资源归档指标或工况不一致 {group}/{entry["seed"]}')
            entry.update(coal=k['coal_tons'], spoil=k['spoil_tons'], digest=row['replay_sha256'],
                         facilities=actual_facilities(row,group[1]),
                         usage={field:k[field] for field in ('swap_count','equivalent_energy_kwh_assumed','distance_km_by_type')})
    if records:raise ValueError('资源矩阵与完整归档的覆盖范围不一致')
    archive['decision_sources']=checks
    write(target,archive)
    print(sum(len(c['entries']) for c in archive['cells']))


if __name__=='__main__':main()

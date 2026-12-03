"""Run only the previously unobserved higher-resource cells with frozen V12 inputs."""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
from statistics import mean
import sys
import time
import traceback

from core import ASSETS, read, sha


SOURCE=Path(__file__).resolve().parent.parent/'mine_operations_v12_joint_20261021'
OUT=SOURCE/'results/matrix_extension_20261129'
ARCHIVE=ASSETS/'study_archive/resource_matrix.json'
KEYS=('truck_count','shovel_count','station_count','battery_packs_per_station')
METHODS={'basic':'Basic','ss_ambc':'SS-AMBC','d3qn_mcf':'D3QN-MCF'}


def save(path,document):
    path.parent.mkdir(parents=True,exist_ok=True)
    pending=path.with_suffix(path.suffix+'.tmp')
    pending.write_text(json.dumps(document,ensure_ascii=False,indent=2),encoding='utf8')
    pending.replace(path)


def configuration(row):
    return tuple(row['parameters'][key] for key in KEYS)


def key(row):
    return row['case'],configuration(row),row['label'],row['parameters']['seed']


def plan():
    design_file=SOURCE/'inputs/design.json'
    original_file=SOURCE/'results/completed.json'
    selection_file=SOURCE/'results/selection.json'
    design=read(design_file)
    for relative,digest in design['source_hashes'].items():
        if sha(SOURCE/relative)!=digest:raise ValueError('冻结 V12 源码校验不一致：'+relative)
    original=read(original_file)
    if original['design_sha256']!=sha(design_file):raise ValueError('原归档与冻结设计摘要不一致')
    rows=original['runs']
    if len(rows)!=320 or any(r['joint_noise_spec']!=design['noise'] for r in rows):
        raise ValueError('原始全扰动归档的范围不完整')
    selection=read(selection_file)
    observed={key(r) for r in rows}
    models={};policy_hash={}
    for row in rows:
        scope=(row['case'],row['label'])
        if row['label'] in METHODS:
            frozen=selection[row['case']].get(row['label'],{}).get('config')
            if row['job'].get('config')!=frozen:
                raise ValueError('原归档与冻结策略选择不一致：'+str(scope))
        same=policy_hash.setdefault(scope,row['parameters'].get('policy_config_sha256'))
        if same!=row['parameters'].get('policy_config_sha256'):raise ValueError('同工况的策略摘要不一致')
        model=models.setdefault(row['case'],row['model_sha256'])
        if model!=row['model_sha256']:raise ValueError('同工况的原始模型摘要不一致')
    commands=[]
    for case,configs in design['pressure_cases'].items():
        for config in configs:
            for method in METHODS:
                for seed in design['formal_seeds']:
                    if (case,tuple(config),method,seed) in observed:continue
                    commands.append(dict(case=case,policy=method,configuration=config,seed=seed,
                        group='matrix_extension_'+'/'.join(map(str,config)),config=selection[case].get(method,{}).get('config')))
    if len(commands)!=180:raise ValueError('预期只新增 9 个空白格，每格 20 个共同种子')
    digests={str(p.relative_to(SOURCE)):sha(p) for p in (design_file,selection_file,original_file)}
    state=dict(schema='resource-matrix-extension.v1',scope='higher-resource additions only',
               digests=digests,models=models,noise=design['noise'],methods=METHODS,jobs=commands)
    old=OUT/'plan.json'
    if old.exists() and read(old)!=state:raise ValueError('已有续跑计划与本次输入不一致')
    save(old,state)
    return state,policy_hash


def init_worker(case,model):
    sys.path.insert(0,str(SOURCE))
    import study
    study.init(case)
    if study.ENGINE.table_hash!=model:raise ValueError('引擎模型与原归档不一致')
    study.W=OUT


def run_job(job):
    import study
    return study.run_job({k:v for k,v in job.items() if k!='case'})


def compare_archive(row,job,state,policy_hash):
    if key(row)!=(job['case'],tuple(job['configuration']),job['policy'],job['seed']):
        raise ValueError('完成记录的工况、资源、策略或种子不一致')
    if (row['model_sha256']!=state['models'][job['case']] or row['joint_noise_spec']!=state['noise'] or
        row['parameters']['shift_min']!=1260 or
        row['parameters'].get('policy_config_sha256')!=policy_hash[job['case'],job['policy']] or
        not row['independent_rechecked'] or sha(OUT/row['replay_file'])!=row['replay_sha256']):
        raise ValueError('新结果与冻结口径或独立回放校验不一致')


def stamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=8)
    args=parser.parse_args()
    for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):os.environ[name]='1'
    state,policy_hash=plan()
    began=time.monotonic();completed={};failures={}
    progress_file=OUT/'progress.json'

    def progress():
        update=dict(updated=stamp(),planned=len(state['jobs']),completed=len(completed),
                    audit_passed=sum(row['audit']['passed'] for row in completed.values()),
                    completed_by_case={case:sum(x[0]==case for x in completed) for case in state['models']},
                    exceptions=list(failures.values()),elapsed_s=round(time.monotonic()-began,1))
        save(progress_file,update)
        print(json.dumps(update,ensure_ascii=False),flush=True)

    progress()
    for case,model in state['models'].items():
        jobs=[j for j in state['jobs'] if j['case']==case]
        with ProcessPoolExecutor(max_workers=args.workers,initializer=init_worker,initargs=(case,model)) as pool:
            futures={pool.submit(run_job,j):j for j in jobs}
            for future in as_completed(futures):
                job=futures[future]
                try:
                    row=future.result()
                    compare_archive(row,job,state,policy_hash)
                    completed[key(row)]=row
                except Exception:
                    failures[(case,tuple(job['configuration']),job['policy'],job['seed'])]=dict(
                        case=case,configuration=job['configuration'],policy=job['policy'],seed=job['seed'],
                        error=traceback.format_exc())
                if failures or len(completed)%5==0:progress()
                if len(failures)>=8 and not completed:
                    for waiting in futures:waiting.cancel()
                    raise RuntimeError('连续结果校验异常，见补测进度')
        progress()
    if failures or len(completed)!=len(state['jobs']):raise RuntimeError('补测尚未全部成功归档，见进度文件')
    for name,digest in state['digests'].items():
        if sha(SOURCE/name)!=digest:raise ValueError('补测期间原始归档发生变化：'+name)
    results=sorted(completed.values(),key=key)
    save(OUT/'completed.json',dict(source_digests=state['digests'],completed_at=stamp(),runs=results))
    from build_resource_archive import main as base_matrix
    base_matrix(output=OUT/'base_resource_matrix.json')
    matrix=read(OUT/'base_resource_matrix.json')
    matrix['label']='联合扰动扩容归档（V12 原归档与补测）'
    matrix['scope']+=' 初始 320 次保留；新增的高资源组合沿用 V12 冻结条件补测。'
    matrix['extension']=dict(completed_at=stamp(),count=len(results),archive_sha256=sha(OUT/'completed.json'))
    grouped=defaultdict(list)
    for row in results:grouped[key(row)[:3]].append(row)
    sys.path.insert(0,str(SOURCE))
    from study import cost
    for (case,config,method),group in grouped.items():
        entries=[]
        for row in group:
            tonnes=row['kpi']['total_tons']
            entries.append(dict(seed=row['parameters']['seed'],tonnes=tonnes,cost=cost(row)/tonnes if tonnes else None,
                                audit=row['audit']['passed'],physical=row['physical_audit']['passed'],
                                violations=row['audit']['violation_count']))
        if [r['seed'] for r in entries]!=list(range(20485001,20485021)):
            raise ValueError('补测单元未覆盖全部共同种子')
        valid=[r['cost'] for r in entries if r['cost'] is not None]
        matrix['cells'].append(dict(case=case,configuration=config,method=method,label=METHODS[method],
                                   tonnes=mean(r['tonnes'] for r in entries),cost=mean(valid) if valid else None,
                                   counts=[sum(r['audit'] for r in entries),len(entries)],entries=entries,source='matrix_extension_20261129'))
    if len(matrix['cells'])!=25:raise ValueError('矩阵未覆盖 5 组资源和 5 种策略')
    save(OUT/'resource_matrix.json',matrix)
    progress()


if __name__=='__main__':main()

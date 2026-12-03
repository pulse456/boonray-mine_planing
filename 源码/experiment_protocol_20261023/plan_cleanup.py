"""Inventory only. File moves are performed separately by native PowerShell."""
from pathlib import Path
from collections import Counter
import hashlib
import json
import os
import re
import stat
import zipfile

HERE=Path(__file__).resolve().parent
WORK=HERE.parent
MAIN=Path('D:/boonray')
THESIS=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文')
TRASH=Path('D:/实验回收区/非联合波动旧调度结果_20261023')
ROOTS={'worktree':WORK,'primary':MAIN,'thesis':THESIS}
OLD=[
    'mine_operations_v3_20261020','mine_operations_v4_spoil_20261020',
    'mine_operations_v5_shovels_20261020','mine_operations_v6_joint_20261020',
    'mine_operations_v7_ssambc_20261020','mine_operations_v8_immediate_20261020',
    'mine_operations_v9_spoil_causal_20261020','mine_operations_v10_arrival_20261021',
    'mine_operations_v10_confirm_20261021',
]
EXPORTS=[
    '线性充电与资源配置研究_20261020','纯剥离工况与Basic压力测试_20261020',
    '混合工况电铲扩容实验_20261020','联合扩容与RH-ALNS五策略实验_20261020',
    'SS-AMBC融合D3QN改进验证_20261020','立即清空MCF基线_20261020',
    '全剥离工况_MCF机制对比_20261020','到达感知前瞻MCF_全剥离工况_20261021',
    '返场保护修正后两工况正式比较_20261021',
]
MODEL_FILES={
    'complete_energy_model_table.json','data_schema_report.json','energy_speed_table.json',
    'energy_speed_table_full.json','full_match_summary.json','gps_observed_topology.json',
    'matched_gps_full_sample.json','matched_gps_sample.json','real_energy_model_table.json',
    'real_facilities.json','real_lanes.json','real_road_segments.json','resource_summary.json',
    'task_type_inference.json','model_30.json','model_50.json','predictions_30.json',
    'predictions_50.json','validation_report.json','calibration_checks.json',
    'map_transfer_audit.json','contract_test_report.json',
}
candidate={}; exceptions=[]; evidence=[]

def read(path): return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(8*1024*1024),b''):h.update(block)
    return h.hexdigest()

def files(path):
    """Do not follow junctions or symlinks, even inside an allowed root."""
    if not path.exists(): return
    for current,dirs,names in os.walk(path,followlinks=False):
        base=Path(current)
        dirs[:]=[d for d in dirs if not (base/d).is_symlink() and not (base/d).is_junction()]
        for name in names:
            p=base/name
            if p.is_symlink() or p.is_junction():
                exceptions.append({'path':str(p),'reason':'reparse point; not traversed'})
            else: yield p

def weight(path):
    return path.suffix.lower() in {'.pt','.pth','.onnx','.npz','.npy','.ckpt','.pkl','.joblib'} or (
        path.name in {'layer12_robust_trained_v2.json'} or path.name.endswith('_weights.json'))

def add(path,reason):
    if not path.is_file(): return
    if weight(path):
        exceptions.append({'path':str(path),'reason':'retained model/weight artifact'});return
    resolved=path.resolve(strict=True)
    for label,root in ROOTS.items():
        if resolved.is_relative_to(root.resolve()):
            assert resolved!=root.resolve()
            candidate[str(resolved)]={'source':str(resolved),'destination':str(TRASH/label/resolved.relative_to(root.resolve())),
                                      'category':label,'reason':reason}
            return
    raise ValueError(f'Outside exact allowed roots: {path}')

def tree(path,reason,keep=None):
    for p in files(path):
        if keep and keep(p): continue
        add(p,reason)

def scheduling_result(path):
    name=path.name
    if name in MODEL_FILES or name.startswith('query_') or weight(path): return False
    return (name.startswith(('layer','basic_rule','non_mcf','refactored_','small_scale_policy',
            'strategy_','road_congestion','loading_assignment','100_truck','robustness_',
            'noriega_','zhao_','health_aware','_smoke_','ss_ambc_','learned_seed_',
            'table8_','random_capacity_','full_run')))

def record_evidence(path,reason):
    if not path.exists(): return
    obj=read(path)
    scenario=None
    def visit(v):
        nonlocal scenario
        if scenario is not None:return
        if isinstance(v,dict):
            if isinstance(v.get('kpi'),dict) and isinstance(v['kpi'].get('scenario'),dict):
                scenario=v['kpi']['scenario'];return
            for child in v.values():visit(child)
        elif isinstance(v,list):
            for child in v[:2]:visit(child)
    visit(obj)
    assert scenario is None or scenario.get('joint_noise_version')!='joint-routine.v1', path
    keys=['joint_noise_version','execution_travel_fraction','forecast_travel_fraction',
          'energy_forecast_fraction','loading_time_variation_pct','unloading_time_variation_pct','swap_time_variation_pct']
    evidence.append(dict(source=str(path),sha256=sha(path),reason=reason,
        noise_fields={k:(scenario or {}).get(k) for k in keys}))

def gather():
    for name in OLD:
        folder=WORK/name
        tree(folder/'results','pre-full-joint-noise scheduling results/replays')
        tree(folder/'user_results','pre-full-joint-noise interactive scheduling results')
        for qa in folder.glob('qa*'):
            if qa.is_dir():tree(qa,'rendered old experiment-report QA derivatives')
        delivery=folder/'delivery'
        for p in files(delivery):
            rel=p.relative_to(delivery)
            if len(rel.parts)==1 and p.suffix.lower() in {'.docx','.md','.pdf','.zip'}:
                add(p,'old experiment report or mixed source/result delivery package (recoverable whole package)')
            elif any(part in {'results','user_results'} for part in rel.parts):
                if p.name not in MODEL_FILES:add(p,'embedded old software experiment result')
        for name2 in ['立即清空MCF对比分析.md','全剥离工况MCF对比分析.md',
                      '到达感知前瞻MCF全剥离实验报告.md','两工况正式比较结论.md','实验阶段结果说明.md']:
            add(folder/name2,'old scheduling numerical analysis')
        aggregate=next(iter((folder/'results').rglob('completed.json')),None)
        if name=='mine_operations_v3_20261020':aggregate=folder/'results/benchmark_latest.json'
        if aggregate:record_evidence(aggregate,'version predates full joint uncertainty')

    for version in ['operations_rebuild_20261014','mine_map_v2_20261019']:
        folder=WORK/version
        record_evidence(folder/'results/operating_experiments.json','older 820-run operation experiment')
        for p in files(folder/'results'):
            rel=p.relative_to(folder/'results')
            if (rel.parts[0] in {'runs','replays'} or p.name.startswith('operating_')
                or p.name in {'smoke_operating.json','cost_analysis.json','arrival_soc_postprocessing_20261020.json',
                              'fallback_diagnostic_analysis.json','new_old_diagnostic_analysis.json','experiment_manifest.json','replay_storage_audit.json'}):
                add(p,'pre-full-joint-noise simulation and derived analysis')
        tree(folder/'user_results','pre-full-joint-noise interactive results')
        for nested in [folder/'portable_case/results',
                       folder/'delivery/矿山运营决策支持/reproduction/operations_rebuild_20261014/results']:
            for p in files(nested):
                if p.name not in MODEL_FILES and not p.name.startswith('query_'):
                    add(p,'embedded duplicate of old scheduling results')
        for p in files(folder/'delivery'):
            if p.suffix.lower()=='.zip':
                with zipfile.ZipFile(p) as z:
                    embeds=[n for n in z.namelist() if any(t in n.lower() for t in ['operating_experiments','/runs/','/user_results/'])]
                if embeds:add(p,'software ZIP embedding old scheduling results; retained recoverably as whole package')
        for filename in ['fleet_capacity.png','fleet_capacity.svg','normal_results.png','normal_results.svg',
                         'software_results.png','software_results.jpg','figure_values.json','figure_data.json']:
            add(folder/'figures'/filename,'figure derived from removed operating experiments')

    for label,root in [('worktree',WORK),('primary',MAIN)]:
        for p in files(root/'real_mine_reconstruction/outputs'):
            if p.parent.name=='outputs' and scheduling_result(p):
                add(p,'legacy scheduling outputs without full joint noise (model/data outputs excluded)')
        for p in files(root/'paper/final/results'):
            if scheduling_result(p):add(p,'legacy paper scheduling result without full joint noise')
        # Original paper manuscripts and references are not touched.
        for name in ['AEI_reconstruction_20261017','AEI_framework_D3QN_20261018','AEI_SOC20_20261018']:
            base=root/'paper/final'/name
            if not base.exists():continue
            tree(base/'results','pre-joint-noise paper simulation results',
                 keep=lambda p:p.name in MODEL_FILES or p.name in {'calibration.json','calibration_diagnostics.json','demand_proxy_evaluation.json'})
            add(base/'archive/operating_experiments.json','archived duplicate of pre-joint-noise operation results')
            for nested in ['historical_operating_results','threshold18_development']:
                tree(base/'archive'/nested,'historical scheduling result archive',
                     keep=lambda p:p.suffix.lower() in {'.py','.docx'} or p.name in MODEL_FILES)

    for name in EXPORTS:
        folder=THESIS/name
        for p in files(folder):
            rel=p.relative_to(folder)
            if rel.parts[0]=='inputs' or p.suffix.lower() in {'.py','.exe','.dll','.geojson'}:continue
            if p.name in {'README.md','实验复现说明.md','环境与复现说明.md','使用说明.md','实施说明.md','接口适配说明.md','口径说明.md','进度表.md','MCF为何高效与贡献边界.md'}:continue
            add(p,'exported old scheduling result/report/plot or mixed result ZIP')
    folder=THESIS/'扩展矿区参数复用与论文更新_20261019'
    tree(folder/'实验结果复核_20261020','exported old operating-result analysis')
    for p in folder.glob('*.zip'):
        with zipfile.ZipFile(p) as z:
            embeds=[n for n in z.namelist() if any(t in n.lower() for t in ['operating_experiments','/runs/','/user_results/'])]
        if embeds:add(p,'old mixed source/result ZIP; preserved recoverably as whole package')

def main():
    assert not (HERE/'cleanup_manifest.json').exists(), 'Manifest already frozen; do not silently rebuild after cleanup.'
    gather()
    protected=read(HERE/'protected_files.json')
    # Explicit protection of extant source code, frozen configs and physical/calibration inputs.
    for version in OLD+['operations_rebuild_20261014','mine_map_v2_20261019']:
        folder=WORK/version
        for p in folder.glob('*.py'):protected[str(p.resolve())]=sha(p)
        for sub in ['configs','model','data']:
            for p in files(folder/sub):
                if p.suffix.lower() in {'.json','.geojson','.py','.npz','.pt','.pth'}:
                    protected[str(p.resolve())]=sha(p)
    assert not set(candidate).intersection(protected), 'Candidate overlaps protected artifacts'
    records=[]
    for index,(name,row) in enumerate(sorted(candidate.items())):
        path=Path(name)
        assert not path.is_symlink() and not path.is_junction()
        assert not Path(row['destination']).exists(), row['destination']
        row.update(bytes=path.stat().st_size,sha256=sha(path))
        if path.suffix.lower()=='.json' and row['bytes']<100_000_000:
            # Reject accidentally included full-joint archives; values, not filenames, govern classification.
            text=path.read_bytes()
            if re.search(rb'"joint_noise_version"\s*:\s*"joint-routine\.v1"',text):
                raise ValueError(f'Full-noise result encountered in cleanup set: {path}')
        records.append(row)
        if index%1000==0:print(f'inventory {index}/{len(candidate)}',flush=True)
    manifest=dict(schema='recoverable-cleanup.v1',date='2026-10-23',
        allowed_roots={k:str(v.resolve()) for k,v in ROOTS.items()},quarantine_root=str(TRASH),
        action='recoverable_move_files_only_no_permanent_delete',files=records,
        evidence=evidence,exceptions=exceptions,protected_files=protected,
        count=len(records),bytes=sum(x['bytes'] for x in records),categories=dict(Counter(x['category'] for x in records)))
    (HERE/'cleanup_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:manifest[k] for k in ['count','bytes','categories']},ensure_ascii=False))

if __name__=='__main__':main()

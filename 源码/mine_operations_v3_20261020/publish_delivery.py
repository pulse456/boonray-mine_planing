"""Create a new delivery directory without touching any earlier study."""
from pathlib import Path
import json,shutil,zipfile,hashlib
W=Path(__file__).resolve().parent
TARGET=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\线性充电与资源配置研究_20261020')

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def main():
    verified=json.loads((W/'results/release_verification.json').read_text(encoding='utf-8'))
    assert verified['all_passed']
    TARGET.mkdir(parents=True,exist_ok=True)
    files=['delivery/线性充电与资源配置实验分析报告.docx','delivery/线性充电与资源配置实验分析报告.md','delivery/线性充电与矿区运营决策支持V3_20261020.zip','使用说明.md','实施说明.md','接口增补说明.md','论文衔接与结果替换说明.md','results/analysis/study_analysis.json','results/analysis/benchmark_analysis.md','results/analysis/fleet_analysis.md','results/analysis/stopped_truck_diagnostics.json','results/release_verification.json','results/selected_configurations.json','results/contract_test_report.json','results/packaged_app_test.json']
    for name in files:shutil.copy2(W/name,TARGET/Path(name).name)
    shutil.copy2(W/'results/quality_suite.json',TARGET/'quality_suite.json')
    shutil.copytree(W/'results/analysis/figures',TARGET/'figures',dirs_exist_ok=True)
    source=TARGET/'研究源码与完整归档结果V3_20261020.zip'
    included=list(W.glob('*.py'))+list(W.glob('*.md'))+list(W.glob('requirements*.txt'))
    for folder in ['runtime','model','inputs','data','web','tests','results']:
        included += [p for p in (W/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.name!='engineering_full_shift_pilot.json']
    # The pre-final pilot is intentionally excluded: it used provisional parameters.
    with zipfile.ZipFile(source,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as archive:
        for p in sorted(set(included)):
            kind=zipfile.ZIP_STORED if p.suffix.lower() in {'.gz','.png','.jpg','.zip'} else zipfile.ZIP_DEFLATED
            archive.write(p,Path(W.name)/p.relative_to(W),compress_type=kind)
    manifest={p.name:{'bytes':p.stat().st_size,'sha256':digest(p)} for p in TARGET.iterdir() if p.is_file() and p.name!='交付校验清单.json'}
    (TARGET/'交付校验清单.json').write_text(json.dumps({'model_sha256':verified['model_sha256'],'unique_formal_runs':verified['unique_runs'],'files':manifest},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'delivery':str(TARGET),'files':list(manifest),'source_archive_bytes':source.stat().st_size},ensure_ascii=False),flush=True)

if __name__=='__main__':main()

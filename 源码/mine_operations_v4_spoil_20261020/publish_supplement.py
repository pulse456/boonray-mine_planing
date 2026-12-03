"""Publish a separate supplemental archive only after all-page visual review."""
from pathlib import Path
import hashlib,json,shutil,zipfile
W=Path(__file__).resolve().parent;OLD=W.parent/'mine_operations_v3_20261020'
TARGET=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\纯剥离工况与Basic压力测试_20261020')

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def main():
    checked=json.loads((W/'results/archive_verification.json').read_text(encoding='utf-8'));assert checked['all_archive_checks_passed'] and checked['unique_new_runs']==620
    report=W/'delivery/纯剥离工况与Basic压力测试补充报告.docx'
    qa=json.loads((W/'qa/visual_review.json').read_text(encoding='utf-8'));assert qa['all_pages_reviewed'] and qa['report_sha256']==sha(report)
    TARGET.mkdir(parents=True,exist_ok=True)
    for p in [report,W/'delivery/纯剥离工况与Basic压力测试补充报告.md',W/'results/analysis/supplement_analysis.json',W/'results/archive_verification.json',W/'results/engineering_checks.json',W/'results/facility_integration.json',W/'实验复现说明.md']:
        shutil.copy2(p,TARGET/p.name)
    shutil.copytree(W/'results/analysis/figures',TARGET/'figures',dirs_exist_ok=True)
    archive=TARGET/'纯剥离与Basic补充实验模型及完整结果.zip';included=[]
    for folder in ['model','runtime','inputs','results']:
        included.extend((p,Path(W.name)/p.relative_to(W)) for p in (W/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    included.extend((p,Path(W.name)/p.name) for p in list(W.glob('*.py'))+list(W.glob('*.md'))+list(W.glob('requirements*.txt')))
    for folder in ['model','runtime']:
        included.extend((p,Path(OLD.name)/p.relative_to(OLD)) for p in (OLD/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    for name in ['operations_engine.py','charging.py','charging_simulator.py','replay_io.py','build_report.py','render_report.py','inputs/task_type_summary.json']:
        included.append((OLD/name,Path(OLD.name)/name))
    for stage in ['benchmark','fleet']:
        pointer=OLD/f'results/{stage}_latest.json';target=json.loads(pointer.read_text(encoding='utf-8'))['path']
        included.extend([(pointer,Path(OLD.name)/pointer.relative_to(OLD)),(OLD/'results'/target,Path(OLD.name)/'results'/target)])
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for p,rel in sorted(included,key=lambda pair:str(pair[1])):
            z.write(p,rel,compress_type=zipfile.ZIP_STORED if p.suffix.lower() in ['.gz','.png','.jpg'] else zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    manifest={p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in TARGET.iterdir() if p.is_file() and p.name!='交付校验清单.json'}
    (TARGET/'交付校验清单.json').write_text(json.dumps({'unique_new_runs':620,'new_model_sha256':checked['new_model_sha256'],'files':manifest},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'directory':str(TARGET),'report':str(TARGET/report.name),'archive_bytes':archive.stat().st_size},ensure_ascii=False))

if __name__=='__main__':main()

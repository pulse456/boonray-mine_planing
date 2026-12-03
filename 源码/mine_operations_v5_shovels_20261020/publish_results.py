"""Preserve the report and reproducible experiment archive without overwriting releases."""
from pathlib import Path
import json,hashlib,shutil,zipfile
from provenance import source_path
W=Path(__file__).resolve().parent;OLD=W.parent/'mine_operations_v3_20261020'
DEST=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\混合工况电铲扩容实验_20261020')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    q=json.loads((W/'qa/visual_review.json').read_text());doc=W/'delivery/混合工况电铲扩容与调度策略分析报告.docx'
    assert q['source_sha256']==sha(doc) and q['all_pages_reviewed'] and q['passed']
    if DEST.exists():raise RuntimeError('Delivery folder exists; never overwrite a published release')
    DEST.mkdir(parents=True)
    for source in [doc,W/'results/analysis/analysis.json',W/'results/analysis/replay_diagnostics.json',W/'results/validation.json',W/'results/engineering.json',W/'实验复现说明.md']:
        shutil.copy2(source,DEST/source.name)
    files={}
    for folder in ['model','runtime','inputs','results']:
        for p in (W/folder).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:files[str(Path(W.name)/p.relative_to(W))]=p
    for p in W.iterdir():
        if p.is_file() and p.suffix in ['.py','.md','.txt']:files[str(Path(W.name)/p.name)]=p
    preservation=json.loads((W/'inputs/source_preservation.json').read_text())
    for original,h in preservation.items():
        p=source_path(original);assert sha(p)==h;files[str(Path(OLD.name)/p.relative_to(OLD))]=p
    for p in [OLD/'replay_io.py',OLD/'inputs/task_type_summary.json',OLD/'build_report.py']:
        files[str(Path(OLD.name)/p.relative_to(OLD))]=p
    for p in (OLD/'runtime').rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts:files[str(Path(OLD.name)/p.relative_to(OLD))]=p
    rows=json.loads((OLD/'results/benchmark_5eaa8f7bc05c.json').read_text(encoding='utf8'))['runs']
    for r in rows:
        if r['parameters']['energy_factor']==1.:
            p=OLD/r['replay_file'];assert sha(p)==r['replay_sha256'];files[str(Path(OLD.name)/p.relative_to(OLD))]=p
    archive=DEST/'电铲扩容实验模型及完整归档结果.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for name,p in sorted(files.items()):z.write(p,name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    manifest={p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in DEST.iterdir() if p.is_file()}
    (DEST/'交付文件校验.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'published':str(DEST),'archive_files':len(files),'word_sha256':sha(DEST/doc.name)},ensure_ascii=False))
if __name__=='__main__':main()

"""Publish a visually verified report and complete relocatable study archive."""
from pathlib import Path
import json,hashlib,shutil,zipfile
from provenance import source_path
W=Path(__file__).resolve().parent
DEST=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\联合扩容与RH-ALNS五策略实验_20261020')

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def main():
    doc=W/'delivery/平均电铲利用率目标下的联合扩容与五策略分析报告.docx'
    q=json.loads((W/'qa/visual_review.json').read_text(encoding='utf8'))
    assert q['source_sha256']==sha(doc) and q['all_pages_reviewed'] and q['passed']
    if DEST.exists():raise RuntimeError('Never overwrite a published release')
    DEST.mkdir(parents=True)
    for p in [doc,W/'results/analysis/analysis.json',W/'results/analysis/replay_diagnostics.json',W/'results/validation.json',W/'results/engineering.json',W/'results/selection.json',W/'方法与复现说明.md']:
        shutil.copy2(p,DEST/p.name)
    files={}
    for folder in ['model','runtime','inputs','results']:
        for p in (W/folder).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:files[str(Path(W.name)/p.relative_to(W))]=p
    for p in W.iterdir():
        if p.is_file() and p.suffix in ['.py','.md','.txt']:files[str(Path(W.name)/p.name)]=p
    files[str(Path(W.name)/'delivery'/doc.name)]=doc
    for name in ['visual_review.json','render_diagnostics.json']:
        p=W/'qa'/name
        if p.exists():files[str(Path(W.name)/'qa'/name)]=p
    for original,h in json.loads((W/'inputs/preservation.json').read_text()).items():
        p=source_path(original);assert sha(p)==h
        old=W.parent/'mine_operations_v5_shovels_20261020'
        files[str(Path(old.name)/p.relative_to(old))]=p
    old=W.parent/'mine_operations_v3_20261020'
    for relative in ['build_report.py','render_report.py','results/benchmark_5eaa8f7bc05c.json']:
        p=old/relative;files[str(Path(old.name)/relative)]=p
    archive=DEST/'车铲联合扩容五策略模型与完整结果.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for name,p in sorted(files.items()):z.write(p,name,compress_type=zipfile.ZIP_STORED if p.suffix in ['.gz','.npz'] else zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    manifest={p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in DEST.iterdir() if p.is_file()}
    (DEST/'交付文件校验.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'published':str(DEST),'archive_files':len(files),'word_sha256':sha(DEST/doc.name)},ensure_ascii=False))

if __name__=='__main__':main()

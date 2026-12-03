"""Publish only the independently verified, visually reviewed completed stage."""
from pathlib import Path
import hashlib,json,shutil,zipfile
W=Path(__file__).resolve().parent
DEST=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\SS-AMBC融合D3QN改进验证_20261020')
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as stream:
        for b in iter(lambda:stream.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def main():
    doc=W/'delivery/SS-AMBC融合D3QN与瓶颈感知机制实现验证报告.docx'
    review=json.loads((W/'qa_final/visual_review.json').read_text(encoding='utf8'))
    assert review['source_sha256']==sha(doc) and review['all_pages_reviewed'] and review['passed']
    verified=json.loads((W/'results/release_verification.json').read_text(encoding='utf8'))
    assert len(verified.get('frozen_model_repeats',[]))==2 and all(x['passed'] for x in verified['frozen_model_repeats'])
    if DEST.exists():raise RuntimeError('Never overwrite an existing published release')
    DEST.mkdir(parents=True)
    for p in [doc,W/'README.md',W/'实现与阶段结果报告.md',W/'results/analysis.json',W/'results/selection.json',W/'results/release_verification.json']:
        shutil.copy2(p,DEST/p.name)
    files={}
    for folder in ['model','runtime','inputs','configs','tests','results','delivery']:
        for p in (W/folder).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:files[str(Path(W.name)/p.relative_to(W))]=p
    for p in W.iterdir():
        if p.is_file() and p.suffix in ['.py','.md','.txt']:files[str(Path(W.name)/p.name)]=p
    for name in ['visual_review.json','render_diagnostics.json']:
        p=W/'qa_final'/name;files[str(Path(W.name)/'qa_final'/name)]=p
    old=W.parent/'mine_operations_v6_joint_20261020'
    preserved=json.loads((W/'inputs/parent_preservation.json').read_text(encoding='utf8'))
    for relative,h in preserved.items():
        p=old/relative;assert sha(p)==h
        files[str(Path(old.name)/relative)]=p
    # Include the 23 historical replay cases needed by engineering.py, rather
    # than shipping references to unavailable parent evidence.
    original=json.loads((old/'results/confirmation/completed.json').read_text(encoding='utf8'))['runs']
    for r in original:
        if any(v['kind']=='location_discontinuity' for v in r['physical_audit']['violations']):
            p=old/r['replay_file'];assert sha(p)==r['replay_sha256']
            files[str(Path(old.name)/r['replay_file'])]=p
    ref=old/'delivery/平均电铲利用率目标下的联合扩容与五策略分析报告.docx'
    files[str(Path(old.name)/'delivery'/ref.name)]=ref
    for name in ['build_report.py','render_report.py']:
        p=W.parent/'mine_operations_v3_20261020'/name
        files[str(Path(p.parent.name)/name)]=p
    archive=DEST/'SS-AMBC增强模型代码与完整阶段结果.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for name,p in sorted(files.items()):z.write(p,name,compress_type=zipfile.ZIP_STORED if p.suffix=='.gz' else zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    manifest={p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in DEST.iterdir() if p.is_file()}
    (DEST/'交付文件校验.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'destination':str(DEST),'archive_files':len(files),'word_sha256':sha(DEST/doc.name)},ensure_ascii=False))
if __name__=='__main__':main()

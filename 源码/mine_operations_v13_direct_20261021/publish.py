"""Publish pilot evidence without replacing older experiment deliveries."""
from pathlib import Path
import hashlib
import json
import shutil
import zipfile

W = Path(__file__).resolve().parent
DEST = Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/MCF实现与直接任务D3QN试验_20261021')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    verification = json.loads((W/'results/verification.json').read_text(encoding='utf8'))
    assert verification['test_runs']==10 and verification['verified_runs']==18
    assert verification['parent_unchanged'] and verification['frozen_sources_match']
    DEST.mkdir(parents=True,exist_ok=True)
    for source in [W/'MCF实现与直接任务D3QN实验报告.md', W/'README.md', W/'inputs/design.json',
                   W/'results/analysis.json', W/'results/verification.json', W/'results/validation_failure_diagnostic.json']:
        target = DEST/source.name
        if target.exists():
            assert sha(target)==sha(source), 'Refusing to replace a different artifact'
        else:
            shutil.copy2(source,target)
    archive = DEST/'直接任务D3QN源码模型与回放.zip'
    if not archive.exists():
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
            for p in W.rglob('*'):
                if not p.is_file() or '__pycache__' in p.parts:
                    continue
                z.write(p,str(Path(W.name)/p.relative_to(W)),
                        compress_type=zipfile.ZIP_STORED if p.suffix=='.gz' else zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
    manifest = {p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in DEST.iterdir()
                if p.is_file() and p.name!='交付文件校验.json'}
    (DEST/'交付文件校验.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'files':len(manifest),'archive_bytes':archive.stat().st_size,'test_runs':10,
                      'test_audit_passed':verification['test_audit_passed'],'destination':str(DEST)},ensure_ascii=True))


if __name__=='__main__':
    main()

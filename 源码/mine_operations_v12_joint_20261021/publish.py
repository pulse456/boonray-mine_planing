"""Publish verified report and a standalone archive without overwriting history."""
from pathlib import Path
import hashlib
import importlib.metadata
import json
import shutil
import sys
import zipfile

W=Path(__file__).resolve().parent
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/常态联合扰动调度比较_20261021')
def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def copy(source,target):
    if target.exists():
        if sha(source)!=sha(target):raise FileExistsError('Refusing to replace a different artifact: '+str(target))
    else:shutil.copy2(source,target)
def main():
    verified=read(W/'results/verification.json');assert verified['verified_runs']==320
    assert read(W/'results/scientific_completion.json')['runs']==320
    report=W/'delivery/常态联合扰动调度实验分析报告.docx'
    qa=read(W/'results/document_qa.json');assert qa['passed'] and qa['docx_sha256']==sha(report)
    DEST.mkdir(parents=True,exist_ok=True)
    sources=[report,W/'联合扰动实验分析报告.md',W/'README.md',W/'inputs/design.json',
             *[W/'results'/name for name in ['analysis.json','completed.json','selection.json','verification.json','scientific_completion.json','engineering.json','document_qa.json']]]
    for p in sources:copy(p,DEST/p.name)
    versions={}
    for package in ['numpy','scipy','ortools','torch']:
        try:versions[package]=importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:versions[package]=None
    env={'simulation_python':sys.version,'packages':versions,'report_runtime':'Codex bundled python-docx runtime'}
    (W/'results/environment.json').write_text(json.dumps(env,ensure_ascii=False,indent=2),encoding='utf8')
    copy(W/'results/environment.json',DEST/'environment.json')
    design=read(W/'inputs/design.json');parent=W.parent/'mine_operations_v10_confirm_20261021'
    archive=DEST/'联合扰动实验代码模型与回放归档.zip'
    if not archive.exists():
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4,allowZip64=True) as z:
            for p in W.rglob('*'):
                if not p.is_file() or '__pycache__' in p.parts or 'qa' in p.relative_to(W).parts or 'delivery' in p.relative_to(W).parts:continue
                z.write(p,str(Path(W.name)/p.relative_to(W)),compress_type=zipfile.ZIP_STORED if p.suffix=='.gz' else zipfile.ZIP_DEFLATED)
            for name,digest in design['parent_preservation'].items():
                assert sha(parent/name)==digest
                z.write(parent/name,str(Path(parent.name)/name))
    manifest={p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in DEST.iterdir() if p.is_file() and p.name!='交付文件校验.json'}
    (DEST/'交付文件校验.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'directory':str(DEST),'report':str(DEST/report.name),'archive_bytes':archive.stat().st_size},ensure_ascii=False),flush=True)
if __name__=='__main__':main()

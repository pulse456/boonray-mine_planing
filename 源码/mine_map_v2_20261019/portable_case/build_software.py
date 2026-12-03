"""Build a separate offline Windows application; no changes to the older executable."""
from pathlib import Path
import argparse,json,shutil,subprocess,sys,zipfile
W=Path(__file__).resolve().parent
def main():
    p=argparse.ArgumentParser();p.add_argument('--archive-only',action='store_true');a=p.parse_args()
    dist=W/'delivery';build=W/'software_build';dist.mkdir(exist_ok=True);build.mkdir(exist_ok=True)
    name='扩展矿区运营决策支持'
    if not a.archive_only:
        subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--onedir','--windowed','--name',name,'--paths',str(W/'runtime'),'--paths',str(W),'--distpath',str(dist),'--workpath',str(build/'work'),'--specpath',str(build),'--exclude-module','torch','--exclude-module','matplotlib','--exclude-module','pandas','--collect-binaries','ortools','--hidden-import','ortools.graph.python.min_cost_flow',str(W/'server.py')],check=True)
    app=dist/name
    for folder in ['model','web','inputs']:
        if folder=='inputs':
            (app/folder).mkdir(exist_ok=True);shutil.copy2(W/'inputs/task_type_summary.json',app/folder/'task_type_summary.json')
        else:shutil.copytree(W/folder,app/folder,dirs_exist_ok=True)
    shutil.copytree(W/'runtime/configs',app/'model_runtime/configs',dirs_exist_ok=True)
    (app/'results').mkdir(exist_ok=True);(app/'data').mkdir(exist_ok=True)
    for f in ['map_transfer_audit.json','validation_report.json','contract_test_report.json']:
        shutil.copy2(W/'results'/f,app/'results'/f)
    meta=json.loads((W/'data/extraction_summary.json').read_text(encoding='utf-8'))
    meta['raw_files']=[{'name':Path(x['path']).name,'bytes':x['bytes'],'tasks_unique':x['tasks_unique']} for x in meta['raw_files']]
    (app/'data/extraction_summary.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf-8')
    shutil.copy2(W/'接口增补说明.md',app/'接口增补说明.md')
    if (W/'使用说明.md').exists():shutil.copy2(W/'使用说明.md',app/'使用说明.md')
    target=dist/'扩展矿区运营决策支持软件_20261019.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for f in sorted(app.rglob('*')):
            if f.is_file() and not set(f.relative_to(app).parts)&{'user_results','imports','__pycache__'}:z.write(f,f.relative_to(dist))
    print(json.dumps({'entry':str(app/(name+'.exe')),'archive':str(target),'bytes':target.stat().st_size},ensure_ascii=False),flush=True)
if __name__=='__main__':main()

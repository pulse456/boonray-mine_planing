"""Build a separate local Windows V3 app with the identical research model hash."""
from pathlib import Path
import argparse,json,shutil,subprocess,sys,zipfile,hashlib
W=Path(__file__).resolve().parent
NAME='线性充电与矿区运营决策支持V3'

def main():
    p=argparse.ArgumentParser();p.add_argument('--archive-only',action='store_true');a=p.parse_args()
    dist=W/'delivery';build=W/'software_build';dist.mkdir(exist_ok=True);build.mkdir(exist_ok=True)
    if not a.archive_only:
        subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--onedir','--windowed','--name',NAME,'--paths',str(W/'runtime'),'--paths',str(W),'--distpath',str(dist),'--workpath',str(build/'work'),'--specpath',str(build),'--exclude-module','torch','--exclude-module','matplotlib','--exclude-module','pandas','--collect-binaries','ortools','--hidden-import','ortools.graph.python.min_cost_flow','--runtime-hook',str(W/'packaged_source_hook.py'),'--add-data',str(W/'operations_engine.py')+';.',str(W/'server.py')],check=True)
    app=dist/NAME
    for folder in ['model','web']:
        shutil.copytree(W/folder,app/folder,dirs_exist_ok=True)
    (app/'inputs').mkdir(exist_ok=True)
    shutil.copy2(W/'inputs/task_type_summary.json',app/'inputs/task_type_summary.json')
    shutil.copytree(W/'runtime/configs',app/'model_runtime/configs',dirs_exist_ok=True)
    shutil.copytree(W/'runtime/src',app/'model_runtime/src',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
    for filename in ['charging.py','charging_simulator.py']:
        shutil.copy2(W/filename,app/filename)
    # simulator.py resolves this source-relative path in the frozen import tree.
    # PyInstaller's __file__ is _internal/src/simulator.py, so ../../model is app/model.
    (app/'results').mkdir(exist_ok=True);(app/'data').mkdir(exist_ok=True)
    for f in ['map_transfer_audit.json','validation_report.json','contract_test_report.json']:
        shutil.copy2(W/'results'/f,app/'results'/f)
    meta=json.loads((W/'data/extraction_summary.json').read_text(encoding='utf-8'))
    meta['raw_files']=[{'name':Path(x['path']).name,'bytes':x['bytes'],'tasks_unique':x['tasks_unique']} for x in meta['raw_files']]
    (app/'data/extraction_summary.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf-8')
    for f in ['实施说明.md','使用说明.md','接口增补说明.md']:
        if (W/f).exists():shutil.copy2(W/f,app/f)
    from operations_engine import OperatingEngine
    expected=OperatingEngine().table_hash
    (app/'研究模型版本.json').write_text(json.dumps({'expected_model_sha256':expected,'auxiliary_task_summary_sha256':hashlib.sha256((W/'inputs/task_type_summary.json').read_bytes()).hexdigest(),'scenario_version':'operations-v3-20261020','vehicle':'DN145','capacity_kwh':800,'swap_min':6,'charging_reference_min_0_to_100':75,'independent_slot_charging_is_assumption':True},ensure_ascii=False,indent=2),encoding='utf-8')
    target=dist/'线性充电与矿区运营决策支持V3_20261020.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for f in sorted(app.rglob('*')):
            if f.is_file() and not set(f.relative_to(app).parts)&{'user_results','imports','__pycache__'}:z.write(f,f.relative_to(dist))
    print(json.dumps({'entry':str(app/(NAME+'.exe')),'archive':str(target),'bytes':target.stat().st_size,'model_sha256':expected,'sha256':hashlib.sha256(target.read_bytes()).hexdigest()},ensure_ascii=False),flush=True)

if __name__=='__main__':main()

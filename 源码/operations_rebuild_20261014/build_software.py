"""Build a self-contained local Windows application from already installed dependencies."""
from pathlib import Path
import sys,subprocess,shutil,json,zipfile,hashlib

W=Path(__file__).resolve().parent;TASK=W.parent/'real_mine_reconstruction'

def main():
    build=W/'software_build';dist=W/'delivery';build.mkdir(exist_ok=True);dist.mkdir(exist_ok=True)
    assert dist.resolve().is_relative_to(W.resolve()) and (dist/'矿山运营决策支持').resolve().is_relative_to(dist.resolve())
    if '--archive-only' not in sys.argv:subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--onedir','--windowed',
                    '--name','矿山运营决策支持','--paths',str(TASK),'--paths',str(W),
                    '--distpath',str(dist),'--workpath',str(build/'work'),'--specpath',str(build),
                    '--exclude-module','torch','--exclude-module','matplotlib','--exclude-module','pandas',
                    '--collect-binaries','ortools','--hidden-import','ortools.graph.python.min_cost_flow',str(W/'server.py')],check=True)
    app=dist/'矿山运营决策支持';shutil.copytree(W/'web',app/'web',dirs_exist_ok=True)
    (app/'results').mkdir(exist_ok=True);(app/'data').mkdir(exist_ok=True)
    for n in ['model_30.json','query_table_30.json','validation_report.json','calibration_checks.json']:
        shutil.copy2(W/'results'/n,app/'results'/n)
    meta=json.loads((W/'data/extraction_summary.json').read_text(encoding='utf8'))
    # Portable application does not retain user-specific original host paths.
    meta['raw_files']=[{'name':Path(r['path']).name,'bytes':r['bytes'],'tasks_unique':r['tasks_unique']} for r in meta['raw_files']]
    (app/'data/extraction_summary.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf8')
    runtime=app/'model_runtime'
    for rel in ['outputs/real_road_segments.json','outputs/real_lanes.json','outputs/gps_observed_topology.json',
                'outputs/task_type_inference.json','web/viewer_data.json','configs/layer11_refined_loading_objective.json','configs/layer12_learned_active.json']:
        dest=runtime/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(TASK/rel,dest)
    shutil.copy2(W/'使用说明.md',app/'使用说明.md')
    shutil.copy2(W/'复现说明.md',app/'复现说明.md')
    (app/'examples').mkdir(exist_ok=True);shutil.copy2(W/'example_scene.json',app/'examples/default_scene.json')
    repro=app/'reproduction';repro.mkdir(exist_ok=True)
    code=repro/'operations_rebuild_20261014';code.mkdir(exist_ok=True)
    for n in ['server.py','operations_engine.py','extract_data.py','calibrate.py','verify_calibration.py','run_experiments.py','summarize_operations.py','test_operations.py','test_api.py','test_edges.py']:
        shutil.copy2(W/n,code/n)
    shutil.copytree(W/'web',code/'web',dirs_exist_ok=True)
    for rel in ['results/model_30.json','results/model_50.json','results/query_table_30.json','results/query_table_50.json','results/validation_report.json','results/calibration_checks.json','results/operating_experiments.json','results/cost_analysis.json','results/software_edge_checks.json','results/api_checks_8766.json','data/extraction_summary.json','data/slices_30.json','data/slices_50.json']:
        target=repro/'operations_rebuild_20261014'/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(W/rel,target)
    source_runtime=repro/'real_mine_reconstruction';shutil.copytree(runtime,source_runtime,dirs_exist_ok=True)
    for n in ['__init__.py','simulator.py','centralized_dispatcher.py','real_route_network.py','independent_audit.py','energy_model.py','stream_json.py','dispatch_contract.py','event_pool.py']:
        src=TASK/'src'/n
        if src.exists():target=source_runtime/'src'/n;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,target)
    manifest={'schema':'software-package.v1','entry':'矿山运营决策支持.exe','offline':True,
              'model_sha256':hashlib.sha256((app/'results/query_table_30.json').read_bytes()).hexdigest(),
              'frozen_code_sha256':{n:hashlib.sha256((W/n).read_bytes()).hexdigest() for n in ['server.py','operations_engine.py']},
              'source':{'originals_unchanged':True,'raw_gps_files_not_included':True}}
    (app/'版本及模型说明.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    target=dist/'矿山运营决策支持软件_本地交付版_20261014.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(app.rglob('*')):
            if p.is_file() and not any(k in p.relative_to(app).parts for k in ['imports','user_results','__pycache__']):z.write(p,p.relative_to(dist))
    print(json.dumps({'package':str(target),'bytes':target.stat().st_size,'entry':str(app/'矿山运营决策支持.exe')},ensure_ascii=False),flush=True)

if __name__=='__main__':main()

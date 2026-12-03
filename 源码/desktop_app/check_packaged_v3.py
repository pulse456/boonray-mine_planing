"""Compatibility check on copied V2 projects; routes, replay audit and reports only."""
from pathlib import Path
import shutil,subprocess,os
from core import DEFAULT_PROJECTS,Project,read,write,sha
from locations import SOFTWARE_HOME


def main():
    exe=SOFTWARE_HOME/'程序/矿山运营决策工作台_三维版/矿山运营决策工作台_三维版.exe'
    src=DEFAULT_PROJECTS/'工程验收/打包编辑版本验收';target=DEFAULT_PROJECTS/'工程验收/三维版本兼容验收'
    if not target.exists():shutil.copytree(src,target,ignore=shutil.ignore_patterns('.desktop.lock'))
    p=Project(target/'project.json');result=p.results()[0];old_files={str(f):sha(f) for f in (p.root/'runs').rglob('*') if f.is_file() and f.name in {'result.json','replay.json.gz'}}
    p.select_revision(result.get('mine_revision',0))
    env=dict(os.environ)
    for k in ['PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH']:env.pop(k,None)
    env['PATH']=str(Path(os.environ['SystemRoot'])/'System32')+';'+os.environ['SystemRoot']
    def job(kind,payload):
        j=p.new_job(kind,payload);path=p.root/'jobs'/f'{j["id"]}.json'
        proc=subprocess.run([str(exe),'--worker',str(path)],cwd=p.root,env=env,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
        saved=read(path);assert proc.returncode==0 and saved['state']=='succeeded',saved
        return read(p.root/saved['output'])
    route=job('route',{'from_id':'EDIT_SHOVEL','to_id':'EDIT_STATION','payload_state':'empty'})
    assert route['mine_revision']==p.current_revision
    p.select_revision(0)
    audit=job('audit',{'result_file':f'runs/{result["run_id"]}/result.json'})
    assert audit['matches_saved']
    assert all(sha(f)==h for f,h in old_files.items())
    output=p.root/'reports/V3兼容导出'
    proc=subprocess.run([str(exe),'--project',str(p.file),'--export-report',str(output)],cwd=p.root,env=env,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
    assert proc.returncode==0 and list(output.glob('*.pdf'))
    image=Path(__file__).parent/'verification/packaged_old_revision_v3.png'
    proc=subprocess.run([str(exe),'--project',str(p.file),'--view-3d','--replay-minute','60','--ui-check',str(image)],cwd=p.root,env=env,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW)
    assert proc.returncode==0 and image.exists()
    write(Path(__file__).parent/'verification/packaged_compat_v3.json',{'passed':True,'packaged_route':True,'new_revision_route':route['mine_revision'],
        'current_revision_for_replay':0,'replayed_run_revision':result.get('mine_revision',0),'old_revision_reaudit_matches':True,
        'pdf_export':True,'existing_results_unchanged':True,'external_python_paths_removed':True,'simulation_reruns':0,'project':str(p.file)})
    print('Packaged V2 compatibility passed')


if __name__=='__main__':main()

from pathlib import Path
from copy import deepcopy
import os,subprocess,sys
from core import Project,DEFAULT_PROJECTS,read,write,sha
from locations import SOFTWARE_HOME


def main():
    exe=SOFTWARE_HOME/'程序/矿山运营决策工作台/矿山运营决策工作台.exe'
    source_project=read(Path(__file__).parent/'verification/editor_v2.json')['project']
    template=Project(source_project)
    source=read(template.model_dir(1)/'source.json');source['_base_revision']=0
    folder=DEFAULT_PROJECTS/'工程验收/打包编辑版本验收'
    p=Project(folder/'project.json') if (folder/'project.json').exists() else Project.create(folder.parent,folder.name,'spoil')
    if p.current_revision:p.select_revision(0)
    env=dict(os.environ)
    for key in ['PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH']:env.pop(key,None)
    env['PATH']=str(Path(os.environ['SystemRoot'])/'System32')+';'+os.environ['SystemRoot']
    def job(kind,payload,ok=True):
        j=p.new_job(kind,payload);path=p.root/'jobs'/f'{j["id"]}.json'
        process=subprocess.run([str(exe),'--worker',str(path)],cwd=p.root,env=env,timeout=180,creationflags=subprocess.CREATE_NO_WINDOW)
        saved=read(path)
        if ok:
            assert process.returncode==0 and saved['state']=='succeeded',saved
            return read(p.root/saved['output'])
        assert process.returncode!=0 and saved['state']=='failed',saved
    invalid=deepcopy(source);invalid['facilities'][0]['access_road_id']='MISSING'
    before=sha(p.file);job('map_publish',{'source':invalid,'note':'无效模型拒绝发布检查'},False);assert sha(p.file)==before
    published=job('map_publish',{'source':source,'note':'打包程序完整地图编辑工作流验收'})
    p.meta=read(p.file);revision=p.current_revision;assert revision==published['revision']
    route=job('route',{'from_id':'EDIT_SHOVEL','to_id':'EDIT_STATION','payload_state':'empty'})
    assert route['mine_revision']==revision
    p.meta['scenario'].update(truck_count=12,shovel_count=11,station_count=6,shift_min=180.,seed=20880073);p.save()
    result=job('run',{'scenario':p.meta['scenario']})
    assert result['audit']['passed'] and result['mine_revision']==revision
    import gzip
    with gzip.open(p.root/result['replay_file'],'rt',encoding='utf8') as f:compressed=__import__('json').load(f)
    log=compressed.get('log',compressed)
    assert len(log['scenario']['published_active_shovel_ids'])==11
    assert len(log['scenario']['published_active_station_ids'])==6
    result_sha=sha(p.root/f'runs/{result["run_id"]}/result.json');p.meta=read(p.file);p.select_revision(0)
    recheck=job('audit',{'result_file':f'runs/{result["run_id"]}/result.json'})
    assert recheck['matches_saved'] and sha(p.root/f'runs/{result["run_id"]}/result.json')==result_sha
    p.select_revision(revision)
    pdf=p.root/'reports';process=subprocess.run([str(exe),'--project',str(p.file),'--export-report',str(pdf)],cwd=p.root,env=env,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
    assert process.returncode==0 and list(pdf.glob('*.pdf'))
    image=Path(__file__).parent/'verification/packaged_editor_v2_window.png'
    process=subprocess.run([str(exe),'--project',str(p.file),'--ui-check',str(image)],cwd=p.root,env=env,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
    assert process.returncode==0 and image.exists()
    write(Path(__file__).parent/'verification/packaged_editor_v2.json',{'passed':True,'exe':str(exe),'project':str(p.file),
        'failed_publication_preserves_project':True,'published_revision':revision,'route_uses_revision':True,
        'actual_shovels':11,'actual_stations':6,'audit_passed':True,'independent_recheck_on_pinned_version':True,
        'pdf_export':True,'native_window':True,'external_python_paths_removed':True,'tons':result['kpi']['total_tons'],'new_baseline_runs':0})
    print('Packaged V2 edit-to-execution workflow passed')


if __name__=='__main__':main()

"""Publish only the verified product candidate; never rewrite user projects/maps."""
from pathlib import Path
import json,os,shutil,sys,uuid,zipfile
from core import read,write,sha,stamp,Project,DEFAULT_PROJECTS
from locations import SOFTWARE_HOME

HERE=Path(__file__).parent.resolve();WORK=HERE/'verification/product_20261116'

def inside(path,root):
    path=path.resolve();root=root.resolve()
    if path==root or not path.is_relative_to(root):raise ValueError('Path outside intended workspace: '+str(path))
    return path

def preserved():
    saved=read(WORK/'protected_before_publish.json')
    bad=[p for p,h in saved.items() if not Path(p).is_file() or sha(p)!=h]
    if bad:raise ValueError('受保护资料在验收期间发生变化，需要先核对：'+str(bad[:5]))
    return len(saved)

def evidence(stage):
    gui=read(WORK/'release_gui/report.json');runtime=read(WORK/'release_runtime/report.json')
    assert gui['passed'] and gui['packaged'] and runtime['passed'] and runtime['packaged']
    assert runtime['resource_configurations']==2 and runtime['stop_and_resume_verified']
    assert runtime['full_joint_noise'] and runtime['audit_passed'] and runtime['same_inputs_reused']
    assert read(WORK/'release_gestures/report.json')['passed']
    assert read(WORK/'visual_compatibility.json')['passed']
    assert read(WORK/'report_export_check.json')['passed']
    review=read(WORK/'manual_review.json');assert review['passed'] and review['pages']==18
    assert review['sha256']==sha(WORK/'软件使用说明书.docx')
    launch=read(WORK/'final_runtime_launch.json');assert sha(stage/'矿山运营决策工作台_当前版.exe')==launch['sha256']
    manifest=read(stage/'assets/native_code_manifest.json')
    assert all(sha(HERE/n)==h for n,h in manifest.items())
    return gui,runtime,manifest

def example_project():
    runtime=read(WORK/'release_runtime/report.json');source=Path(read(WORK/'release_gui/report.json')['isolated_project']).parent
    # Actual computed runs belong to the runtime fixture, not the GUI-only clone.
    source=WORK/'packaged/project_0962c813'
    target=DEFAULT_PROJECTS/'V4资源测算示例_费率为演示假设'
    marker=target/'V4_example.json'
    if target.exists():
        if not marker.exists():raise ValueError('示例目标目录已存在且非本次交付创建，未覆盖')
        return target/'project.json'
    shutil.copytree(source,target,ignore=shutil.ignore_patterns('.desktop.lock','*.writing'))
    meta=read(target/'project.json');meta.update(id=uuid.uuid4().hex,name=target.name,created=stamp())
    campaign_id=runtime['state']['reused_campaign_id'];campaign=read(target/'campaigns'/f'{campaign_id}.json')
    meta.update(costs=campaign['costs'],targets={})
    write(target/'project.json',meta)
    for file in (target/'jobs').glob('*.json'):
        job=read(file);job['project']=str(target/'project.json');write(file,job)
    note='本示例包含最终Windows版的100/120辆车、180 min工程验收运行，均采用常态联合波动和执行审计。费率全部为演示假设，不代表企业实际费用；不作为论文增产结论。历史研究运行和失败工程检查也保留，不用于挑选有利结果。选择最新已保存比较可查看两个候选，修改费用后可重算，无需重跑。'
    (target/'示例说明.txt').write_text(note,encoding='utf8')
    write(marker,dict(created=stamp(),scope=note,run_ids=runtime['state']['first_run_ids']))
    Project(target/'project.json',recover=False)
    return target/'project.json'

def main():
    home=SOFTWARE_HOME;stage=inside(home/'更新暂存/最终候选/矿山运营决策工作台_当前版',home)
    current=inside(home/'程序/矿山运营决策工作台_当前版',home)
    backup=inside(home/'更新暂存/升级前程序',home)
    gui,runtime,manifest=evidence(stage);count=preserved()
    if backup.exists():raise ValueError('升级回退目录已存在，请先核对前次更新状态')
    qa=home/'验收记录/产品化优化_20261116';qa.mkdir(parents=True,exist_ok=True)
    # Preserve former app source and potentially annotated manual in a compact archive.
    with zipfile.ZipFile(qa/'升级前代码与说明书.zip','w',zipfile.ZIP_DEFLATED) as z:
        for p in (home/'源码').rglob('*'):
            if p.is_file() and 'assets' not in p.relative_to(home/'源码').parts and '__pycache__' not in p.parts:z.write(p,Path('源码')/p.relative_to(home/'源码'))
        if (home/'软件使用说明书.docx').exists():z.write(home/'软件使用说明书.docx','软件使用说明书.docx')
    manual=WORK/'软件使用说明书.docx';shutil.copy2(manual,stage/manual.name)
    shutil.copytree(WORK/'依赖许可',stage/'依赖许可',dirs_exist_ok=True)
    shutil.copy2(HERE/'RELEASE_V4.md',stage/'使用说明.md')
    os.replace(current,backup)
    try:os.replace(stage,current)
    except Exception:os.replace(backup,current);raise
    manual_path=home/'软件使用说明书.docx'
    try:shutil.copy2(manual,manual_path)
    except PermissionError:
        manual_path=home/'软件使用说明书_V4.docx';shutil.copy2(manual,manual_path)
    for p in HERE.glob('*.py'):shutil.copy2(p,home/'源码'/p.name)
    for filename in ['PRODUCT_ACCEPTANCE.md','RELEASE_V4.md','requirements-desktop.txt','README.md']:
        shutil.copy2(HERE/filename,home/'源码'/filename)
    shutil.copytree(HERE/'qml',home/'源码/qml',dirs_exist_ok=True)
    shutil.copytree(HERE/'assets',home/'源码/assets',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copy2(HERE/'RELEASE_V4.md',home/'本次更新说明.md');shutil.copy2(HERE/'RELEASE_V4.md',home/'使用说明.md')
    shutil.copytree(WORK/'依赖许可',home/'依赖许可',dirs_exist_ok=True)
    reports=['release_gui/report.json','release_runtime/report.json','release_gestures/report.json','manual_review.json','visual_compatibility.json','final_runtime_launch.json','mixed_route_check.json','spoil_route_check.json','report_export_check.json']
    for path in reports:
        dest=qa/path;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(WORK/path,dest)
    shots=home/'截图/产品化优化_V4';shots.mkdir(parents=True,exist_ok=True)
    for folder in ['release_gui','release_runtime']:
        for p in (WORK/folder).glob('*.png'):shutil.copy2(p,shots/p.name)
    shutil.copytree(WORK/'release_runtime/exports',qa/'实际计算导出',dirs_exist_ok=True)
    shutil.copytree(WORK/'release_report',qa/'资源比较报告',dirs_exist_ok=True)
    shutil.copy2(WORK/'contracts.log',qa/'服务契约检查.log')
    example=example_project()
    # Startup opens the familiar user project at the guided home, without resetting its data.
    cmd='@echo off\nchcp 65001 >nul\nstart "" "%~dp0程序\\矿山运营决策工作台_当前版\\矿山运营决策工作台_当前版.exe" --project "%~dp0项目数据\\煤剥混合_定点填坑_20261106\\project.json"\n'
    (home/'启动软件.cmd').write_text(cmd,encoding='utf8')
    record=dict(version='4.0.0',passed=True,exe=str(current/'矿山运营决策工作台_当前版.exe'),exe_sha256=sha(current/'矿山运营决策工作台_当前版.exe'),
                native_code_manifest=manifest,gui=gui,runtime=runtime,protected_files_unchanged=count,
                manual=str(manual_path),manual_sha256=sha(manual),manual_pages=18,example_project=str(example),
                old_program_pending_removal=str(backup),new_formal_experiments=0,source_and_maps_preserved=True,
                commercial_license_status='发行授权路径待产品所有者确认，未声称具备闭源商用许可')
    assert preserved()==count
    write(home/'交付验收记录_当前版.json',record);write(WORK/'installed.json',record)
    print(json.dumps({'passed':True,'version':'4.0.0','protected_files_unchanged':count},ensure_ascii=False))

def cleanup():
    home=SOFTWARE_HOME;record=read(home/'交付验收记录_当前版.json')
    assert record['version']=='4.0.0' and record.get('actual_startup_verified')
    assert sha(record['exe'])==record['exe_sha256'];preserved()
    pending=inside(home/'更新暂存',home)
    # All candidate verification processes must have finished before this command.
    if pending.exists():shutil.rmtree(pending)
    build=inside(HERE/'build',HERE)
    if build.exists():shutil.rmtree(build)
    record.update(old_program_pending_removal=None,only_current_program_retained=True)
    write(home/'交付验收记录_当前版.json',record);print('Only current verified program retained; protected files unchanged.')

if __name__=='__main__':cleanup() if '--cleanup' in sys.argv else main()

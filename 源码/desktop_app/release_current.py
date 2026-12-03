"""Publish the repaired single-entry release and preserve scientific inputs."""
from pathlib import Path
import shutil,json,zipfile,sys,os
from core import read,write,sha,ASSETS,DEFAULT_PROJECTS
from locations import SOFTWARE_HOME

HERE=Path(__file__).resolve().parent
WORK=HERE/'verification/startup_fix_20261106'

def protected_files():
    paths={p for p in DEFAULT_PROJECTS.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
    paths.update(p for p in (SOFTWARE_HOME/'当前矿场模板').rglob('*') if p.is_file())
    paths.update(p for p in (SOFTWARE_HOME/'参考地图').rglob('*') if p.is_file())
    paths.update(p for p in Path('D:/boonray/矿区地图').rglob('*') if p.is_file())
    paths.update(Path(r['source']) for r in read(ASSETS/'manifest.json')['files'])
    paths.update(Path(r['path']) for r in read(HERE.parent/'experiment_protocol_20261023/protocol.json')['source_archives'])
    return {str(p):sha(p) for p in sorted(paths)}

def prepare():
    home=SOFTWARE_HOME;app=home/'程序/矿山运营决策工作台_当前版'
    check=read(WORK/'packaged.json');assert check['passed'] and check['packaged']
    manifest=read(app/'assets/native_code_manifest.json');assert all(sha(HERE/p)==h for p,h in manifest.items())
    qa=home/'验收记录/启动修复_20261106';shutil.copytree(WORK,qa,dirs_exist_ok=True)
    oldlog=home/'日志/desktop_crash.txt'
    if oldlog.exists():shutil.copy2(oldlog,qa/'原启动失败日志.txt')
    oldcheck=home/'交付验收记录_V3_4.json'
    if oldcheck.exists():shutil.copy2(oldcheck,qa/'地形修补交付验收.json')
    files=['core.py','worker.py','model_runtime.py','mine_editor.py','ui.py','editor_ui.py','main.py','locations.py','view3d.py','terrain_model.py','terrain_patch.py','desktop_instance.py','startup_acceptance.py','acceptance3d.py','build_windows.py','build_assets.py','requirements-desktop.txt','README.md','使用说明.md','test_core.py','test_editor.py']
    dest=home/'源码'
    for name in files:shutil.copy2(HERE/name,dest/name)
    shutil.copytree(HERE/'qml',dest/'qml',dirs_exist_ok=True)
    shutil.copytree(HERE/'assets',dest/'assets',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    cmd='@echo off\nchcp 65001 >nul\nstart "" "%~dp0程序\\矿山运营决策工作台_当前版\\矿山运营决策工作台_当前版.exe" --project "%~dp0项目数据\\煤剥混合_定点填坑_20261106\\project.json" --view-3d --replay-minute 600 --repair-view\n'
    (home/'启动软件.cmd').write_text(cmd,encoding='utf8')
    shutil.copy2(HERE/'使用说明.md',home/'使用说明.md');shutil.copy2(HERE/'使用说明.md',app/'使用说明.md')
    report={'version':'3.4.1','passed':True,'startup_check':check,'exe':str(app/'矿山运营决策工作台_当前版.exe'),
            'exe_sha256':sha(app/'矿山运营决策工作台_当前版.exe'),'native_code_manifest':manifest,
            'terrain_repair_unchanged':True,'new_experiments':0}
    write(home/'交付验收记录_当前版.json',report)
    write(home/'清理记录/保护数据核验_删除前.json',protected_files())
    print(json.dumps({'passed':True,'exe':report['exe'],'protected_files':len(protected_files())},ensure_ascii=False))

def verify(allow_pending=False):
    home=SOFTWARE_HOME;before=read(home/'清理记录/保护数据核验_删除前.json')
    assert all(Path(p).is_file() and sha(p)==h for p,h in before.items())
    apps=list((home/'程序').iterdir())
    deletion=read(home/'清理记录/旧版本删除记录.json')
    assert deletion['Status']=='deleted' or (allow_pending and deletion['Status']=='partial')
    pending=[r['Path'] for r in deletion.get('Pending',[])]
    assert {str(p) for p in apps}=={str(home/'程序/矿山运营决策工作台_当前版'),*pending}
    report={'passed':True,'protected_files_unchanged':len(before),'only_current_program_retained':not pending,
            'remaining_in_use_installations':pending,'removed_paths':len(deletion['Paths']),'removed_bytes':deletion['Bytes'],'map_and_results_unchanged':True}
    write(home/'清理记录/清理后核验.json',report);print(json.dumps(report))

def archive():
    home=SOFTWARE_HOME;assert read(home/'清理记录/清理后核验.json')['passed']
    target=home.parent/'矿山运营决策支持软件_当前完整包.zip'
    temporary=target.with_name(target.name+'.writing')
    assert temporary.resolve().parent==home.parent.resolve() and target.resolve().parent==home.parent.resolve()
    with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for p in sorted(home.rglob('*')):
            relative=p.relative_to(home)
            if relative.parts and relative.parts[0]=='更新暂存':continue
            if len(relative.parts)>1 and relative.parts[0]=='程序' and relative.parts[1]!='矿山运营决策工作台_当前版':continue
            if p.is_file() and p.name not in {'.desktop.lock','当前完整包校验.json'} and not p.name.endswith('.writing'):
                z.write(p,p.relative_to(home.parent))
    with zipfile.ZipFile(temporary) as z:assert z.testzip() is None
    os.replace(temporary,target)
    r={'passed':True,'path':str(target),'bytes':target.stat().st_size,'sha256':sha(target)}
    write(home/'验收记录/当前完整包校验.json',r);print(json.dumps(r,ensure_ascii=False))

if __name__=='__main__':
    if '--archive' in sys.argv:archive()
    elif '--verify' in sys.argv:verify('--allow-pending' in sys.argv)
    else:prepare()

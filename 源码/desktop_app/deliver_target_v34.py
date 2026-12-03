"""Finalize the registered local repair and package verified Windows artifacts."""
from pathlib import Path
import json,shutil,sys,zipfile
from core import read,write,sha
from locations import SOFTWARE_HOME

HERE=Path(__file__).resolve().parent
WORK=HERE/'verification/target_fill_20261106'

def prepare():
    home=SOFTWARE_HOME;app=home/'程序/矿山运营决策工作台_定点填坑版'
    checks={n:read(WORK/n) for n in ['published.json','contracts.json','packaged.json']}
    assert all(r['passed'] for r in checks.values())
    before=read(WORK/'projects_preserved_before.json');assert all(sha(p)==h for p,h in before.items())
    manifest=read(app/'assets/native_code_manifest.json');assert all(sha(HERE/n)==h for n,h in manifest.items())
    protected=read(HERE/'assets/manifest.json');assert all(sha(r['source'])==r['source_sha256'] for r in protected['files'])
    shutil.copytree(HERE,home/'源码',dirs_exist_ok=True,ignore=shutil.ignore_patterns('build','__pycache__','*.pyc','reference_3d'))
    qa=home/'验收记录/定点填坑_V3_4_20261106';shutil.copytree(WORK,qa,dirs_exist_ok=True)
    shots=home/'截图/定点填坑_V3_4_20261106';shots.mkdir(parents=True,exist_ok=True)
    for src,dst in [('packaged_target_before.png','同视角_填补前.png'),('packaged_target_after.png','同视角_填补后.png'),
                    ('packaged_follow.png','矿卡回放与SOC.png'),('packaged_corrected_window.png','定点填坑版_实际窗口.png'),
                    ('packaged_corrected_top.png','修补后_俯视.png'),('registration.png','红圈原图_车辆定位.png'),
                    ('target_native.png','红圈对应地图范围.png')]:shutil.copy2(WORK/src,shots/dst)
    shutil.copy2(home/'定点填坑说明_V3_4.md',app/'本版说明.md')
    shutil.copy2(HERE/'使用说明.md',app/'使用说明.md')
    report={'schema':'native-desktop-delivery.v3.4','version':'3.4.0','exe':str(app/'矿山运营决策工作台_定点填坑版.exe'),
          'exe_sha256':sha(app/'矿山运营决策工作台_定点填坑版.exe'),'checks':checks,'native_code_manifest':manifest,
          'old_project_files_unchanged':len(before),'research_source_files_unchanged':len(protected['files']),
          'road_display_alignment':True,'physical_inputs_changed':False,'new_experiments':0,'old_versions_retained':True}
    write(home/'交付验收记录_V3_4.json',report);shutil.copy2(home/'交付验收记录_V3_4.json',app/'交付验收记录.json')
    cmd='@echo off\r\nchcp 65001 >nul\r\nstart "" "%~dp0程序\\矿山运营决策工作台_定点填坑版\\矿山运营决策工作台_定点填坑版.exe" --project "%~dp0项目数据\\煤剥混合_定点填坑_20261106\\project.json" --view-3d --replay-minute 600 --repair-view\r\n'
    for name in ['启动定点填坑版.cmd','启动原图局部修补版.cmd','启动高程修正版.cmd','启动三维优化版.cmd']:
        p=home/name
        if p.exists():
            old=home/'版本归档'/('V3_3入口_'+name)
            if not old.exists():shutil.copy2(p,old)
        p.write_text(cmd,encoding='utf8')
    # Retain old notes, but do not leave the rejected repair as the current advice.
    oldnote=home/'原图局部填补说明_20261106.md'
    if oldnote.exists():
        s=oldnote.read_text(encoding='utf8')
        if not s.startswith('> 已被V3.4替代'):oldnote.write_text('> 已被V3.4替代：此版填补位置偏离用户实际红圈。请使用“定点填坑说明_V3_4.md”及启动定点填坑版.cmd。以下仅保留旧版记录。\n\n'+s,encoding='utf8')
    print(json.dumps({'passed':True,'exe':report['exe'],'screenshots':str(shots)},ensure_ascii=False))

def archive():
    home=SOFTWARE_HOME;target=home.parent/'矿山运营决策支持软件_V3_4_定点填坑完整项目_20261106.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for p in sorted(home.rglob('*')):
            if p.is_file() and p.name not in {'.desktop.lock','完整项目压缩包_V3_4.json'} and not p.name.endswith('.writing'):
                z.write(p,p.relative_to(home.parent))
    with zipfile.ZipFile(target) as z:assert z.testzip() is None
    report={'passed':True,'path':str(target),'bytes':target.stat().st_size,'sha256':sha(target),'testzip_passed':True}
    write(home/'验收记录/完整项目压缩包_V3_4.json',report);print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':archive() if '--archive' in sys.argv else prepare()

"""Publish the visually verified 4.1 build without editing any project inputs."""
from pathlib import Path
import os,sys,shutil,zipfile
from core import read,write,sha
from locations import SOFTWARE_HOME

HERE=Path(__file__).resolve().parent
WORK=HERE/'verification/visual_20261116'
NAME='矿山运营决策工作台_当前版'

def child(path,root):
    path=path.resolve();root=root.resolve()
    if path==root or not path.is_relative_to(root):raise ValueError('Outside update directory: '+str(path))
    return path

def check_protected():
    snapshot=read(WORK/'protected_before_publish.json')
    changed=[p for p,h in snapshot.items() if not Path(p).is_file() or sha(p)!=h]
    if changed:raise ValueError('Protected file changed: '+str(changed[:5]))
    return len(snapshot)

def main(*,work=None,stage_relative='更新暂存/三维精细版',backup_relative='更新暂存/三维更新前程序',version='4.1.0',release_note='RELEASE_V4_1.md',qa_folder='三维精细化_20261116',shots_folder='三维精细化_V4_1'):
    global WORK
    if work is not None:WORK=Path(work).resolve()
    home=SOFTWARE_HOME;stage=child(home/stage_relative/NAME,home)
    current=child(home/'程序'/NAME,home)
    backup=child(home/backup_relative,home)
    qa=home/'验收记录'/qa_folder;qa.mkdir(parents=True,exist_ok=True)
    base=read(WORK/'before/report.json');visual=read(WORK/'packaged/report.json')
    gestures=read(WORK/'gestures/report.json')
    assert visual['passed'] and visual['packaged'] and visual['quality_switch'] and visual['road_markings_switch']
    assert gestures['passed'] and gestures['packaged']
    for key in ['terrain_positions_sha256','road_positions_sha256','model_sha256','query_sha256','display_patch_sha256']:
        if key in base:assert visual[key]==base[key],key
        else:assert key not in ['terrain_positions_sha256','road_positions_sha256'],key
    manifest=read(stage/'assets/native_code_manifest.json')
    assert all(sha(HERE/p)==h for p,h in manifest.items())
    assert all(sha(stage/'_internal'/p)==h for p,h in manifest.items() if p.startswith('qml/'))
    n=check_protected()
    if backup.exists():raise ValueError('Existing rollback directory requires review')
    # Preserve former editable sources, including current user manual, compactly.
    archive=qa/'升级前源码与说明书.zip'
    if not archive.exists():
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
            for p in (home/'源码').rglob('*'):
                if p.is_file() and 'assets' not in p.relative_to(home/'源码').parts and '__pycache__' not in p.parts:
                    z.write(p,Path('源码')/p.relative_to(home/'源码'))
            z.write(home/'软件使用说明书.docx','软件使用说明书.docx')
    shutil.copy2(home/'软件使用说明书.docx',stage/'软件使用说明书.docx')
    shutil.copytree(home/'依赖许可',stage/'依赖许可',dirs_exist_ok=True)
    shutil.copy2(HERE/release_note,stage/'使用说明.md')
    os.replace(current,backup)
    try:os.replace(stage,current)
    except Exception:os.replace(backup,current);raise
    for p in HERE.glob('*.py'):shutil.copy2(p,home/'源码'/p.name)
    for name in ['README.md',release_note,'requirements-desktop.txt']:
        shutil.copy2(HERE/name,home/'源码'/name)
    shutil.copytree(HERE/'qml',home/'源码/qml',dirs_exist_ok=True)
    shutil.copy2(HERE/'assets/native_code_manifest.json',home/'源码/assets/native_code_manifest.json')
    shutil.copy2(HERE/release_note,home/'本次更新说明.md')
    shutil.copy2(HERE/release_note,home/'三维显示操作补充.md')
    # Keep the existing full business guide, adding a link to the new visual help.
    guide=home/'使用说明.md';text=guide.read_text(encoding='utf8')
    text+='\n\n## V'+version+' 三维显示更新\n\n精细/流畅画质、道路标线及近景细节见“三维显示操作补充.md”，软件帮助菜单也可打开“三维显示说明”。完整业务流程保持不变。\n'
    guide.write_text(text,encoding='utf8')
    shots=home/'截图'/shots_folder;shots.mkdir(parents=True,exist_ok=True)
    for p in (WORK/'packaged').glob('*.png'):shutil.copy2(p,shots/p.name)
    for rel in ['packaged/report.json','gestures/report.json','compatibility.json','protected_before_publish.json']:
        dst=qa/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(WORK/rel,dst)
    for p in (WORK/'before').glob('*.png'):
        dst=qa/'更新前截图'/p.name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dst)
    record=dict(passed=True,version=version,exe=str(current/(NAME+'.exe')),exe_sha256=sha(current/(NAME+'.exe')),
                native_code_manifest=manifest,visual=visual,gestures=gestures,
                protected_files_unchanged=check_protected(),new_experiments=0,
                previous_program_pending_cleanup=str(backup))
    assert record['protected_files_unchanged']==n
    write(home/'交付验收记录_当前版.json',record);write(qa/'交付记录.json',record)
    print(str(current/(NAME+'.exe')))

if __name__=='__main__':main()

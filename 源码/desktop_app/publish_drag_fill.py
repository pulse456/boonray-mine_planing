"""Publish the verified UI, UTF-8 fix, wall display adjustment and operator manual."""
from pathlib import Path
import json,os,re,shutil,sys
from core import ASSETS,read,write,sha,DEFAULT_PROJECTS
from locations import SOFTWARE_HOME

HERE=Path(__file__).resolve().parent
WORK=HERE/'verification/drag_fill_20261106'
WALL=WORK

def within(path,root):
    path=path.resolve();root=root.resolve()
    assert path!=root and path.is_relative_to(root),(path,root)
    return path

def main():
    home=SOFTWARE_HOME;stage=within(home/'更新暂存/矿山运营决策工作台_当前版',home)
    current=within(home/'程序/矿山运营决策工作台_当前版',home)
    backup=within(home/'更新暂存/已替换程序',home)
    assert read(WORK/'packaged/report.json')['passed'] and read(WALL/'contracts.json')['passed']
    manifest=read(stage/'assets/native_code_manifest.json')
    assert all(sha(HERE/n)==h for n,h in manifest.items())
    assert not backup.exists()
    protected={str(p):sha(p) for p in DEFAULT_PROJECTS.rglob('*') if p.is_file() and p.name!='.desktop.lock'}
    write(WORK/'projects_before_install.json',protected)
    research=read(ASSETS/'manifest.json')
    assert all(sha(r['source'])==r['source_sha256'] for r in research['files'])
    protocol=read(HERE.parent/'experiment_protocol_20261023/protocol.json')
    assert all(sha(r['path'])==r['sha256'] for r in protocol['source_archives'])
    manual=WORK/'软件使用说明书.docx';assert manual.exists()
    review=read(WORK/'manual_review.json');assert review['passed'] and review['pages']==14
    shutil.copy2(manual,stage/manual.name);shutil.copy2(HERE/'使用说明.md',stage/'使用说明.md')
    root_manual=home/manual.name;previous=read(home/'交付验收记录_当前版.json')
    root_manual_updated=False
    if not root_manual.exists() or sha(root_manual)==previous.get('manual_sha256'):
        try:shutil.copy2(manual,root_manual);root_manual_updated=True
        except PermissionError:pass
    # Same-volume directory replacement. The previous code is kept only until
    # the new window has opened successfully, then removed by --cleanup.
    os.replace(current,backup)
    try:os.replace(stage,current)
    except Exception:
        os.replace(backup,current);raise
    patch=read(ASSETS/'render/local_fill_20261106.json');version=patch['version']
    map_dir=Path('D:/boonray/矿区地图');map_changes=[]
    for name in ['Tianchi_full_routable_road_only (1).json','Tianchi_full_routable_road_only (2).json']:
        file=map_dir/name;old=read(file);physical={k:v for k,v in old.items() if k!='metadata'}
        old['metadata'].update(terrain_local_patch=patch,render_revision=version);write(file,old)
        after=read(file);assert all(after[k]==v for k,v in physical.items());map_changes.append(name)
    html_name='天池南矿_v10.2_采煤与剥离电铲分类_完整离线版.html'
    file=map_dir/html_name;html=file.read_text(encoding='utf8');marker='const LOCAL_TERRAIN_RENDER_PATCH='
    start=html.index(marker)+len(marker);_,length=json.JSONDecoder().raw_decode(html[start:])
    html=html[:start]+json.dumps(patch,ensure_ascii=False,separators=(',',':'))+html[start+length:]
    html=re.sub(r'd\.metadata\.render_revision="[^"]*";',lambda _: 'd.metadata.render_revision='+json.dumps(version)+';',html)
    file.write_text(html,encoding='utf8');map_changes.append(html_name)
    write(map_dir/'局部地表修补_20261106.json',patch);map_changes.append('局部地表修补_20261106.json')
    for case in ['mixed','spoil']:
        folder=home/'当前矿场模板'/case;declaration=read(folder/'template.json')
        for name in ['mine.json','source.json']:
            data=read(folder/name);data['metadata'].update(terrain_local_patch=patch,render_revision=version);write(folder/name,data)
        for name in declaration['files']:declaration['files'][name]=sha(folder/name)
        declaration.update(version=version,note='局部填补及箭头所示台阶显示推进，计算道路和参数保持不变');write(folder/'template.json',declaration)
    for name in map_changes:shutil.copy2(map_dir/name,home/'参考地图'/name)
    note='''# 当前软件更新 V3.4.3

补平红圈内残留低洼，保持圈外台阶、主坑底与之前台阶推进结果。仅调整显示地表，道路、设施和矿卡显示同步贴合；计算高程、道路拓扑、能耗时间查询与历史结果不变。

地图拖动已统一处理。三维默认左键平移，可在拖动下拉框选择旋转；中键、右键和Shift左键始终平移。车辆标签上也能开始拖动，跟随状态拖动会退出跟随。二维地图在全图状态下即可拖动。F1说明书已同步更新。

原项目和刚保存的草稿未覆盖。更新不训练策略、不重跑正式实验。只保留一个当前程序目录及一个桌面入口。
'''
    (home/'本次更新说明.md').write_text(note,encoding='utf8')
    (map_dir/'台阶局部推进说明_20261106.md').write_text(note,encoding='utf8');shutil.copy2(map_dir/'台阶局部推进说明_20261106.md',home/'参考地图/台阶局部推进说明_20261106.md')
    dest=home/'源码';names=['core.py','worker.py','worker_io.py','model_runtime.py','mine_editor.py','ui.py','editor_ui.py','main.py','locations.py','view3d.py','terrain_model.py','terrain_patch.py','desktop_instance.py','startup_acceptance.py','update_acceptance.py','interaction_acceptance.py','acceptance3d.py','build_windows.py','requirements-desktop.txt','README.md','使用说明.md']
    for name in names:shutil.copy2(HERE/name,dest/name)
    shutil.copytree(HERE/'qml',dest/'qml',dirs_exist_ok=True)
    shutil.copytree(HERE/'assets',dest/'assets',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    qa=home/'验收记录/地图拖动与小坑抬补_20261106';qa.mkdir(parents=True,exist_ok=True)
    for src,name in [(WORK/'packaged/report.json','程序检查.json'),(WALL/'contracts.json','地形检查.json'),(WORK/'manual_review.json','说明书检查.json'),(WALL/'camera.json','截图定位.json'),(WALL/'before_patch.json','调整前显示参数.json')]:shutil.copy2(src,qa/name)
    shots=home/'截图/地图拖动与小坑抬补';shots.mkdir(parents=True,exist_ok=True)
    for src,name in [(WALL/'before.png','同视角_抬补前.png'),(WALL/'after.png','同视角_抬补后.png'),(WORK/'packaged/editor_window.png','当前编辑器.png'),(WORK/'packaged/replay.png','三维回放.png')]:shutil.copy2(src,shots/name)
    assert all(sha(p)==h for p,h in protected.items())
    record={'passed':True,'version':'3.4.3','exe':str(current/'矿山运营决策工作台_当前版.exe'),'exe_sha256':sha(current/'矿山运营决策工作台_当前版.exe'),
            'native_code_manifest':manifest,'checks':read(WORK/'packaged/report.json'),'wall_check':read(WALL/'contracts.json'),
            'manual':str(root_manual if root_manual_updated else current/manual.name),'manual_sha256':sha(manual),'manual_pages':14,'root_manual_updated':root_manual_updated,'project_files_unchanged':len(protected),
            'research_source_files_unchanged':len(research['files']),'map_changes':'display metadata only; physical road fields unchanged',
            'new_experiments':0,'old_program_pending_removal':str(backup)}
    write(home/'交付验收记录_当前版.json',record);write(WORK/'installed.json',record)
    print(json.dumps({'passed':True,'version':'3.4.3','project_files_unchanged':len(protected),'manual_pages':14},ensure_ascii=False))

def cleanup():
    home=SOFTWARE_HOME;record=read(home/'交付验收记录_当前版.json');assert record['version']=='3.4.3'
    current=home/'程序/矿山运营决策工作台_当前版'
    assert sha(current/'矿山运营决策工作台_当前版.exe')==record['exe_sha256']
    assert all(sha(p)==h for p,h in read(WORK/'projects_before_install.json').items())
    backup=within(home/'更新暂存/已替换程序',home);assert backup.parent.name=='更新暂存'
    if backup.exists():shutil.rmtree(backup)
    if (home/'更新暂存').exists():
        assert not any((home/'更新暂存').iterdir());(home/'更新暂存').rmdir()
    build=within(HERE/'build',HERE)
    if build.exists():shutil.rmtree(build)
    record['old_program_pending_removal']=None;record['only_current_program_retained']=True
    write(home/'交付验收记录_当前版.json',record)
    print(json.dumps({'passed':True,'only_current_program_retained':True}))

if __name__=='__main__':cleanup() if '--cleanup' in sys.argv else main()

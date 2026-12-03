"""Deliver the minimal local display repair, retaining original physical inputs."""
from pathlib import Path
import json,shutil,zipfile,sys
from core import read,write,sha
from locations import SOFTWARE_HOME

HERE=Path(__file__).resolve().parent
WORK=HERE/'verification/local_fill_20261106'


def prepare():
    home=SOFTWARE_HOME;app=home/'程序/矿山运营决策工作台_局部修补版'
    checks={n:read(WORK/n) for n in ['rollback.json','contracts.json','published.json','packaged.json']};assert all(c['passed'] for c in checks.values())
    before=read(WORK/'projects_preserved_before.json');assert all(sha(p)==h for p,h in before.items())
    protected=read(HERE/'assets/manifest.json');assert all(sha(r['source'])==r['source_sha256'] for r in protected['files'])
    protocol=read(HERE.parent/'experiment_protocol_20261023/protocol.json');assert all(sha(r['path'])==r['sha256'] for r in protocol['source_archives'])
    manifest=read(app/'assets/native_code_manifest.json');assert all(sha(HERE/n)==h for n,h in manifest.items())
    backup=home/'版本归档/V3.2已撤回源码'
    if not backup.exists():
        backup.mkdir(parents=True)
        for p in (home/'源码').iterdir():
            if p.is_file() and p.suffix in ['.py','.md','.txt']:shutil.copy2(p,backup/p.name)
        shutil.copytree(home/'源码/qml',backup/'qml')
    shutil.copytree(HERE,home/'源码',dirs_exist_ok=True,ignore=shutil.ignore_patterns('build','__pycache__','*.pyc','reference_3d'))
    qa=home/'验收记录/原图局部修补_20261106';shutil.copytree(WORK,qa,dirs_exist_ok=True)
    shots=home/'截图/原图局部修补_20261106';shots.mkdir(parents=True,exist_ok=True)
    for src,dst in [('packaged_corrected_pit.png','局部填补后_矿坑.png'),('packaged_corrected_top.png','局部填补后_俯视.png'),('packaged_pit.png','原回放_局部填补.png'),('packaged_follow.png','原回放_矿卡与SOC.png'),('packaged_corrected_window.png','局部修补版_实际窗口.png'),('local_tin_candidate.png','局部范围与填补差值.png')]:shutil.copy2(WORK/src,shots/dst)
    original_shot=home/'截图/三维显示优化_20261106/优化后_台阶近景.png'
    if original_shot.exists():shutil.copy2(original_shot,shots/'原图_填补前.png')
    pub=checks['published.json'];stats=checks['packaged.json']['terrain_display']['local_fill']
    report={'schema':'native-desktop-delivery.v3.3','version':'3.3.0','date':'2026-11-06','exe':str(app/'矿山运营决策工作台_局部修补版.exe'),
        'exe_sha256':sha(app/'矿山运营决策工作台_局部修补版.exe'),'checks':checks,'native_code_manifest':manifest,
        'physical_model_changed':False,'road_and_facility_elevations_changed':False,'query_tables_byte_identical':True,
        'old_project_files_unchanged':len(before),'research_source_files_unchanged':len(protected['files']),'frozen_baselines_unchanged':True,
        'display_changed_grid_nodes':stats['changed_cells'],'display_grid_nodes_total':115*115,'display_changed_fraction':stats['changed_cells']/(115*115),
        'global_round_pit_withdrawn':True,'new_training_runs':0,'new_simulation_runs':0,'old_versions_retained':True}
    write(home/'交付验收记录_V3_3.json',report);shutil.copy2(home/'交付验收记录_V3_3.json',app/'交付验收记录.json');shutil.copy2(HERE/'使用说明.md',app/'使用说明.md')
    note=f'''# 原图恢复与局部地表填补（V3.3，2026-11-06）

## 当前入口

请双击“启动原图局部修补版.cmd”，或桌面的“矿山运营决策工作台（原图局部修补版）”。独立exe位于“程序/矿山运营决策工作台_局部修补版”。默认打开煤剥混合原图局部修补项目的历史100车回放，显示第600分钟，可点击矿卡查看SOC和任务。

## 与原生成过程保持一致

已查看用户提供的原生成对话：https://chatgpt.com/share/6aecb47b-5410-83ea-b96d-0ace0c8e2660 。原v10—v10.2按东侧0—17级台阶锚点设置高程，南侧、西侧平行道路优先沿连接关系继承高程，普通连接道线性过渡，并生成65条随道路走向的模拟参考线。本轮保留这些基础，不再用一个圆形/椭圆形盆地统一重建全矿。

## 本轮只修改什么

撤回V3.2全矿圆坑方案，恢复原地图和物理输入。在此前圈出的局部区域内，使用原道路高程的分片线性插值，只抬补偏低的三维地表，并在边缘120 m带衔接。补丁在115×115显示网格中改变{stats['changed_cells']}个采样点，约{100*stats['changed_cells']/(115*115):.2f}%。圈外地表采样值不变，真实坑底区域不在本轮填补多边形内。

这是显示地表修补，不修改道路、节点、切片、设施的高程，不改变道路平面位置或连接，也不修改能耗/时间查询表。两类软件项目的物理模型字段逐项一致，查询表与原版逐字节相同。显示补丁可以用于道路摘要匹配的旧回放，车辆仍按原执行记录与原道路高程移动，不伪造新结果。

## 地图文件

工作目录仍是D:/boonray/矿区地图，C盘旧路径为同一兼容入口。两份道路JSON恢复原数据，仅附加terrain_local_patch显示元数据。两份设施JSON、原PNG和卫星底图与修正前原版逐字节一致。离线HTML的BASE_NODES、BASE_ROADS及CONTOURS数组保持原样，只在导出中附带局部显示补丁。

原版8个文件保存在“历史版本/高程修正前_20261106”，被撤回的圆坑文件保存在“历史版本/已撤回_全矿圆坑_20261106”。软件“参考地图”也保留对应副本。局部边界和方法记录在“局部地表修补_20261106.json”。

## 软件操作与验收

保留全景、台阶近景、设施近景、俯视、跟随车辆、展开视图、二维编辑和原时间轴。新建项目使用原图及局部显示补丁；历史运行不改写。当前地图预览与历史回放仍可切换，两者在物理输入一致时都可使用这项显示修补。

打包exe已经验证车辆选择、SOC一致性、100车回放、播放暂停、时间前后跳转、旋转缩放、跟随、二维编辑及布局恢复。未重新训练，未运行新的调度实验，也未修改任何既有实验结果或冻结研究文件。原软件二进制、源码备份和既有压缩包保留。

## 截图与交付

“截图/原图局部修补_20261106”提供原图、局部填补、俯视、矿卡SOC及差值范围图。“验收记录/原图局部修补_20261106”提供机器检查，交付验收记录_V3_3.json列出摘要。完整压缩包包含软件、源码、项目、地图及原版/撤回版备份、说明、截图和验收。
'''
    (home/'原图局部填补说明_20261106.md').write_text(note,encoding='utf8');shutil.copy2(home/'原图局部填补说明_20261106.md',app/'本版说明.md')
    obsolete=home/'高程修正与版本说明_20261106.md'
    if obsolete.exists():
        s=obsolete.read_text(encoding='utf8')
        if not s.startswith('> 已撤回'):obsolete.write_text('> 已撤回：全矿圆坑方案不再使用。当前以“原图局部填补说明_20261106.md”为准。以下仅作历史记录。\n\n'+s,encoding='utf8')
    cmd='@echo off\r\nchcp 65001 >nul\r\nstart "" "%~dp0程序\\矿山运营决策工作台_局部修补版\\矿山运营决策工作台_局部修补版.exe" --project "%~dp0项目数据\\煤剥混合_原图局部修补_20261106\\project.json" --view-3d --replay-minute 600\r\n'
    (home/'启动原图局部修补版.cmd').write_text(cmd,encoding='utf8')
    for name in ['启动高程修正版.cmd','启动三维优化版.cmd']:
        p=home/name
        if p.exists():
            previous=home/'版本归档'/('原入口_'+name)
            if not previous.exists():shutil.copy2(p,previous)
            p.write_text(cmd,encoding='utf8')
    print(json.dumps({'passed':True,'exe':report['exe'],'render_only':True},ensure_ascii=False))


def archive():
    home=SOFTWARE_HOME;archive=home.parent/'矿山运营决策支持软件_V3_3_原图局部修补完整项目_20261106.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for p in sorted(home.rglob('*')):
            if p.is_file() and p.name not in {'.desktop.lock','完整项目压缩包_V3_3.json'} and not p.name.endswith('.writing'):z.write(p,p.relative_to(home.parent))
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    record={'path':str(archive),'sha256':sha(archive),'bytes':archive.stat().st_size,'testzip_passed':True}
    write(home/'验收记录/完整项目压缩包_V3_3.json',record);print(json.dumps(record,ensure_ascii=False))


if __name__=='__main__':archive() if '--archive' in sys.argv else prepare()

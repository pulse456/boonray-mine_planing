"""Finalize the corrected desktop release and a checked complete project archive."""
from pathlib import Path
import json,shutil,zipfile,sys
from core import read,write,sha
from locations import SOFTWARE_HOME

HERE=Path(__file__).resolve().parent
WORK=HERE/'verification/terrain_20261106'


def prepare():
    home=SOFTWARE_HOME;app=home/'程序/矿山运营决策工作台_高程修正版';pub=read(WORK/'published.json')
    checks={n:read(WORK/n) for n in ['repair_report.json','contracts.json','offline_map_check.json','packaged.json']};assert all(c['passed'] for c in checks.values())
    assert checks['packaged.json']['corrected_preview'] and checks['packaged.json']['old_run_map_stays_pinned']
    before=read(WORK/'projects_preserved_before.json');assert all(sha(p)==h for p,h in before.items())
    research=read(HERE/'assets/manifest.json');assert all(sha(r['source'])==r['source_sha256'] for r in research['files'])
    protocol=read(HERE.parent/'experiment_protocol_20261023/protocol.json');assert all(sha(r['path'])==r['sha256'] for r in protocol['source_archives'])
    manifest=read(app/'assets/native_code_manifest.json');assert all(sha(HERE/name)==h for name,h in manifest.items())
    shutil.copytree(HERE,home/'源码',dirs_exist_ok=True,ignore=shutil.ignore_patterns('build','__pycache__','*.pyc','reference_3d'))
    shutil.copytree(WORK,home/'验收记录/高程修正_20261106',dirs_exist_ok=True)
    shots=home/'截图/高程修正_20261106';shots.mkdir(parents=True,exist_ok=True)
    for src,dst in [('packaged_corrected_pit.png','修正后台阶.png'),('packaged_corrected_top.png','修正后俯视.png'),('packaged_corrected_window.png','修正版软件窗口.png'),('packaged_follow.png','历史运行矿卡回放.png'),('packaged_facility.png','历史运行设施近景.png'),('east_west_sections.png','东西向高程剖面核查.png')]:shutil.copy2(WORK/src,shots/dst)
    record={'schema':'native-desktop-delivery.v3.2','version':'3.2.0','date':'2026-11-06','exe':str(app/'矿山运营决策工作台_高程修正版.exe'),
        'exe_sha256':sha(app/'矿山运营决策工作台_高程修正版.exe'),'checks':checks,'map_publication':pub,
        'preserved_prior_project_files':len(before),'protected_research_sources':len(research['files']),'frozen_baselines_unchanged':True,
        'new_simulation_runs':0,'old_versions_retained':True,'native_code_manifest':manifest}
    write(home/'交付验收记录_V3_2.json',record);shutil.copy2(home/'交付验收记录_V3_2.json',app/'交付验收记录.json');shutil.copy2(HERE/'使用说明.md',app/'使用说明.md')
    rr=checks['repair_report.json'];mixed=pub['projects']['mixed']['project']
    guide=f'''# 高程修正与完整项目说明（2026-11-06）

## 启动

双击“启动高程修正版.cmd”或桌面“矿山运营决策工作台（高程修正版）”。程序位于“程序/矿山运营决策工作台_高程修正版/矿山运营决策工作台_高程修正版.exe”。无需Python、浏览器或网络。程序依赖目录、assets及项目数据需整体保留。

默认打开“煤剥混合_高程修正版_20261106”的r0001当前地图预览。请选择“台阶近景”或“俯视”检查地形。当前预览不叠加历史矿卡和旧运量。切换“历史运行回放”可查看保留的100车、1260 min旧地图记录，点击矿卡查看SOC和任务，或用车辆表选择，再点击跟随。播放、倍速和时间轴沿用原功能。“展开三维”与“恢复布局”切换展示布局。

## 本次修正

依据用户确认的“同一坑底向东西两侧逐渐升高”，以坑内原煤受料点区域定义情景坑底，拟合单调径向高程剖面，并约束沿路坡度。不是仅修改地形颜色：道路节点、沿路高程剖面、切片坡度、设施接入高程、离线地图和情景等高线均已同步。

检查了160条东西向半剖面，向外高程未下降；相对高程范围0—260 m，沿道路采样最大坡度{rr['max_sampled_road_grade_pct']:.2f}%。此次属于情景高程重建，节点修正RMS为{rr['node_correction_rms_m']:.2f} m，最大绝对修正{rr['node_correction_max_abs_m']:.2f} m。不能将它描述为实测高程校准或很小的视觉调整。

平面道路坐标、连接关系、方向、设施平面位置与类型没有变。地图中的5个换电资源仍集中在原位置，没有为了显示效果平移。高程仍为用户约束下的模拟假设，不是新增测绘成果。

## 地图位置与备份

工作地图已替换：`{pub['map_working_folder']}`。C盘旧兼容路径指向同一目录，也已核对。两份道路JSON、两份设施JSON、完整离线编辑地图和PNG均已更新。卫星底图工具本身不含高程字段，保留原样。

原8个文件完整保存在`{pub['backup']}`，并附SHA-256备份清单。软件根目录“参考地图”也有修正版和原版备份。离线地图支持导出修正沿路高程剖面，默认显示煤剥混合设施，导入另一份设施JSON可切换全剥离配置。

## 模型与历史结果

新增煤剥混合、全剥离两个修正版项目；r0000保持原始冻结模型，r0001为修正版本。新建项目采用“当前矿场模板”中的修正版r0001，同时保留r0000。既有项目不会自动改版，历史结果不会更换高程。

坡度改变后，原工况参数不总是兼容。新版本优先按长度迁移旧参数，不满足坡度兼容条件时使用旧库工况回退，来源和覆盖随查询表保存。没有重新标定能耗，没有重训练，也没有新增调度实验。旧地图运量、最低SOC、费用等数字只能解释旧场景，不能作为修正后地图的实验结论。若后续正式比较新地图，应单独确定兼容的实验协议。

## 验收

已检查东西向单调性、沿路坡度、剖面与切片参数一致性、设施高程、平面坐标及拓扑保留、旧项目文件摘要、新建模板版本、离线地图脚本、独立exe启动、三维旋转缩放、车辆点击、SOC一致性、时间轴、二维编辑、当前地图预览与旧回放的切换。原研究文件、冻结基线、V2/V3/V3.1程序及已有压缩包保留。

截图位于“截图/高程修正_20261106”，详细机器验收位于“验收记录/高程修正_20261106”与“交付验收记录_V3_2.json”。本次完整包包含程序、源码、项目数据、当前模板、地图及备份、说明和验收记录。
'''
    (home/'高程修正与版本说明_20261106.md').write_text(guide,encoding='utf8');shutil.copy2(home/'高程修正与版本说明_20261106.md',app/'高程修正说明.md')
    cmd='@echo off\r\nchcp 65001 >nul\r\nstart "" "%~dp0程序\\矿山运营决策工作台_高程修正版\\矿山运营决策工作台_高程修正版.exe" --project "%~dp0项目数据\\煤剥混合_高程修正版_20261106\\project.json" --view-3d --current-mine\r\n'
    (home/'启动高程修正版.cmd').write_text(cmd,encoding='utf8')
    print(json.dumps({'passed':True,'exe':record['exe'],'project':mixed},ensure_ascii=False))


def archive():
    home=SOFTWARE_HOME
    shutil.copytree(WORK,home/'验收记录/高程修正_20261106',dirs_exist_ok=True)
    for file in WORK.glob('actual_*.png'):shutil.copy2(file,home/'截图/高程修正_20261106'/file.name)
    archive=home.parent/'矿山运营决策支持软件_V3_2_高程修正完整项目_20261106.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for p in sorted(home.rglob('*')):
            if p.is_file() and p.name not in {'.desktop.lock','完整项目压缩包_V3_2.json'} and not p.name.endswith('.writing'):z.write(p,p.relative_to(home.parent))
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    write(home/'验收记录/完整项目压缩包_V3_2.json',{'path':str(archive),'sha256':sha(archive),'bytes':archive.stat().st_size,'testzip_passed':True})
    print(json.dumps({'passed':True,'archive':str(archive),'bytes':archive.stat().st_size},ensure_ascii=False))


if __name__=='__main__':archive() if '--archive' in sys.argv else prepare()

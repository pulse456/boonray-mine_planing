"""Deliver the visual revision without replacing the V2 or V3.0 applications."""
from pathlib import Path
import json,shutil,zipfile,sys
from core import read,write,sha
from locations import SOFTWARE_HOME,PROJECTS_HOME


def prepare():
    here=Path(__file__).resolve().parent;home=SOFTWARE_HOME;qa=here/'verification/visual_v31'
    checks={n:read(qa/n) for n in ['geometry.json','packaged.json']};assert all(r['passed'] for r in checks.values())
    before=read(qa/'preserved_before.json');assert all(sha(p)==h for p,h in before.items())
    protected=read(here/'assets/manifest.json');assert all(sha(r['source'])==r['source_sha256'] for r in protected['files'])
    protocol=read(here.parent/'experiment_protocol_20261023/protocol.json');assert all(sha(r['path'])==r['sha256'] for r in protocol['source_archives'])
    app=home/'程序/矿山运营决策工作台_三维优化版';manifest=read(app/'assets/native_code_manifest.json')
    assert all(sha(here/n)==h for n,h in manifest.items())
    shutil.copytree(here,home/'源码',dirs_exist_ok=True,ignore=shutil.ignore_patterns('build','__pycache__','*.pyc','reference_3d'))
    shots=home/'截图/三维显示优化_20261106';shots.mkdir(parents=True,exist_ok=True)
    shutil.copytree(qa,home/'验收记录/三维显示优化_20261106',dirs_exist_ok=True)
    for src,dst in [('actual_before.png','优化前_实际窗口.png'),('packaged_pit.png','优化后_台阶近景.png'),('packaged_facility.png','优化后_换电设施.png'),('packaged_follow.png','优化后_矿卡道路.png'),('packaged_expanded.png','优化后_全景.png')]:shutil.copy2(qa/src,shots/dst)
    shutil.copy2(here/'reference_3d/haul-sim-poster.webp',shots/'参考网页_官方视频封面.webp')
    demo=PROJECTS_HOME/'煤剥混合_三维优化演示_1106'
    if not demo.exists():
        shutil.copytree(PROJECTS_HOME/'煤剥混合_最终方法全班次验收_1105',demo,ignore=shutil.ignore_patterns('.desktop.lock'))
        meta=read(demo/'project.json');meta['name']='煤剥混合_三维优化演示_1106';write(demo/'project.json',meta)
    report={'schema':'native-desktop-delivery.v3.1','version':'3.1.0','date':'2026-11-06','exe':str(app/'矿山运营决策工作台_三维优化版.exe'),
        'exe_sha256':sha(app/'矿山运营决策工作台_三维优化版.exe'),'demo_project':str(demo/'project.json'),'checks':checks,
        'protected_project_files':len(before),'research_sources_unchanged':True,'baseline_archives_unchanged':True,
        'simulation_reruns':0,'physics_changes':False,'terrain_surveyed':False,'display_only_lane_offsets_m':6,
        'road_width_display_m':24,'shoulder_width_display_m':30,'native_code_manifest':manifest}
    write(home/'交付验收记录_V3_1.json',report)
    md='''# 三维软件截图检查与显示优化

本轮对照的是参考网页顶部的矿卡三维动画，而不是其下方的二维稳态流量示意。参考：https://transport-systems.imperial.ac.uk/resources/bev-haulage/ 。本目录中的参考图为网页官方视频封面，仅用于对照并保留来源。其余图片来自本地Windows软件或其实际渲染窗口。

| 对象 | V3.0截图中可见的问题 | V3.1改动 | 尚存边界 |
|---|---|---|---|
| 矿坑台阶 | 深色低多边形表面，台阶轮廓不够清楚 | 将情景高程分层裁切为平整台面和独立侧壁，改善分层配色，提供台阶近景 | 基于道路情景高程插值，缺少实测地表和岩层纹理；局部轮廓仍有折线感 |
| 道路 | 细白带，与地形和车辆比例不协调 | 路肩、深色铺面、连续虚线相位和转角补面，按行驶方向显示左右偏移 | 路宽、标线和车道偏移均为显示约定，不增加车道容量、道路冲突或避碰模型 |
| 设施 | 多种设施共用方块，备用扩容点与启用点叠加 | 区分履带电铲、换电棚与电池架、原煤受料设施、排土点和停车区；默认显示该运行启用的设施，备用点可单独查看 | 设备采用简化模型；5个换电资源的原始位置集中，未人为调整其位置来制造分散布局 |
| 矿卡 | 车型轮廓粗糙、比例过大，车斗像实心块 | 减小符号比例，加入驾驶室玻璃、开放车斗、煤/土装载、轮胎轮毂及灯具，保持SOC与任务联动 | 缺少精细品牌模型和机械动作；同一设施排队记录可能共享位置，不生成虚构的实测排队几何 |

## 实际画面

优化前：
![优化前实际窗口](截图/三维显示优化_20261106/优化前_实际窗口.png)

优化后台阶：
![台阶近景](截图/三维显示优化_20261106/优化后_台阶近景.png)

优化后矿卡和道路：
![矿卡道路](截图/三维显示优化_20261106/优化后_矿卡道路.png)

优化后换电设施：
![换电设施](截图/三维显示优化_20261106/优化后_换电设施.png)

## 使用

双击“启动三维优化版.cmd”，或桌面的“矿山运营决策工作台（三维优化版）”。进入执行回放，可切换全景、台阶近景、设施近景、俯视或跟随车辆。左键旋转，右键平移，滚轮缩放。“展开三维”隐藏辅助面板，“恢复布局”返回原布局。车辆表也支持点击选择。备用设施默认隐藏，需查看时勾选“备用设施”。

## 与参考效果的差距

参考动画的低角度镜头、道路轮廓和车辆队列具有较好的连续观感。本版已改善台阶、道路层次和设备辨识度，但地形精细程度仍受原始高程约束，车辆排队也受现有事件记录的空间粒度限制。后续若要进一步提高真实性，应优先增加可靠地形及设备外形资料，而不是只加贴图或随意移动设施。未进行稳定帧率基准测试，不宣称达到参考的流畅度。

## 保留与验收

显示优化不重新运行调度实验，不修改既有时间、能耗、SOC、费用或审计结果。道路和车辆的显示偏移不参与物理计算。旧V2和V3.0程序、原项目与压缩包均保留，新程序单独打包。验收已检查100车完整班次回放、实际点击选择、SOC一致性、旋转缩放、跟随、时间跳转、二维编辑和展开布局恢复，以及去掉外部Python路径后的运行。详细记录见交付验收记录_V3_1.json。
'''
    (home/'三维显示优化与截图对照_20261106.md').write_text(md,encoding='utf8')
    shutil.copy2(here/'使用说明.md',app/'使用说明.md');shutil.copy2(home/'三维显示优化与截图对照_20261106.md',app/'显示优化说明.md');shutil.copy2(home/'交付验收记录_V3_1.json',app/'交付验收记录.json')
    cmd='@echo off\r\nchcp 65001 >nul\r\nstart "" "%~dp0程序\\矿山运营决策工作台_三维优化版\\矿山运营决策工作台_三维优化版.exe" --project "%~dp0项目数据\\煤剥混合_三维优化演示_1106\\project.json" --view-3d --replay-minute 600\r\n'
    (home/'启动三维优化版.cmd').write_text(cmd,encoding='utf8')
    print(json.dumps(report,ensure_ascii=False)[:700])


def archive():
    home=SOFTWARE_HOME
    archive=home.parent/'矿山运营决策支持软件_V3_1_三维优化完整项目_20261106.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for p in sorted(home.rglob('*')):
            if p.is_file() and p.name not in {'.desktop.lock','完整项目压缩包_V3_1.json'} and not p.name.endswith('.writing'):z.write(p,p.relative_to(home.parent))
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    write(home/'验收记录/完整项目压缩包_V3_1.json',{'path':str(archive),'sha256':sha(archive),'bytes':archive.stat().st_size,'testzip_passed':True})
    print(str(archive),archive.stat().st_size)


if __name__=='__main__':archive() if '--archive' in sys.argv else prepare()

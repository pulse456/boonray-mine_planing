"""Assemble and preserve the native 3D release in the thesis software directory."""
from pathlib import Path
import json,shutil,zipfile
from core import read,write,sha
from locations import SOFTWARE_HOME,PROJECTS_HOME


def main():
    here=Path(__file__).resolve().parent;home=SOFTWARE_HOME;app=home/'程序/矿山运营决策工作台_三维版'
    checks={n:read(here/'verification'/n) for n in ['native_3d_v3.json','packaged_3d_v3.json','geometry_3d_v3.json','packaged_compat_v3.json']}
    assert all(c['passed'] for c in checks.values())
    assert 'OK' in (here/'verification/contracts_v3_log.txt').read_text(encoding='utf8')
    before=read(here/'verification/v3_preservation_before.json');assert all(sha(p)==h for p,h in before.items())
    research=read(here/'assets/manifest.json');assert all(sha(r['source'])==r['source_sha256'] for r in research['files'])
    protocol=read(here.parent/'experiment_protocol_20261023/protocol.json');assert all(sha(r['path'])==r['sha256'] for r in protocol['source_archives'])
    manifest=read(app/'assets/native_code_manifest.json');assert all(sha(here/n)==h for n,h in manifest.items())
    source=home/'源码';shutil.copytree(here,source,dirs_exist_ok=True,ignore=shutil.ignore_patterns('build','__pycache__','*.pyc','reference_3d'))
    qa=home/'验收记录'
    for p in (here/'verification').iterdir():
        if p.is_file() and ('v3' in p.name or p.name=='v3_preservation_before.json'):shutil.copy2(p,qa/p.name)
    demo=PROJECTS_HOME/'煤剥混合_三维演示_1105'
    if not demo.exists():
        shutil.copytree(PROJECTS_HOME/'煤剥混合_最终方法全班次验收_1105',demo,ignore=shutil.ignore_patterns('.desktop.lock'))
        meta=read(demo/'project.json');meta['name']='煤剥混合_三维演示_1105';write(demo/'project.json',meta)
    record={'schema':'native-desktop-delivery.v3','version':'3.0.0','date':'2026-11-05','exe':str(app/'矿山运营决策工作台_三维版.exe'),
        'exe_sha256':sha(app/'矿山运营决策工作台_三维版.exe'),'checks':checks,'source':str(source),'demo_project':str(demo/'project.json'),
        'old_v2_executable_retained':(home/'程序/矿山运营决策工作台/矿山运营决策工作台.exe').exists(),
        'prior_project_files_verified_unchanged':len(before),'protected_research_files':len(research['files']),
        'frozen_comparison_archives_unchanged':True,'new_simulation_runs':0,'new_baseline_runs':0,
        'terrain':'display-only road-elevation interpolation, simulated not surveyed',
        'visual_scale':{'horizontal':.1,'vertical':.22,'vertical_exaggeration':2.2,'symbols':'simplified, enlarged for legibility'},
        'timeline_resolution_min':.1,'native_code_manifest':manifest}
    write(home/'交付验收记录_V3.json',record)
    instructions='''# 矿山运营决策工作台 V3 三维版

## 直接运行

双击本目录“启动三维版.cmd”，或桌面的“矿山运营决策工作台（三维版）”。独立程序位于“程序/矿山运营决策工作台_三维版/矿山运营决策工作台_三维版.exe”。无需Python、浏览器或联网。程序依赖与assets目录必须整体保留。支持Windows 10/11，三维渲染使用本机图形能力。

启动入口打开“项目数据/煤剥混合_三维演示_1105”，并显示既有100辆车、1260 min班次回放的第600分钟。此项目复制已有完整验收结果，没有重跑实验。原项目、V2程序及V2完整压缩包保留。

## 三维操作

进入“执行回放—三维矿区”。左键拖动旋转，右键拖动平移，滚轮缩放。点击车辆模型或编号，右侧与场景信息卡显示SOC、任务和状态，随时间更新。点击“跟随选中车辆”跟随，“全景”恢复矿场，“俯视”查看平面关系。车辆编号可隐藏，远景标签自动避让。

点击播放、暂停，选择1×至600×倍速，或直接拖动时间轴。二维与三维共用同一时间轴、执行记录和SOC，不各自运行仿真。可以在“二维回放”对照查看。道路、节点及设施仍在“道路与设施编辑”页修改，检查后另存新模型版本。

## 数据解释

地形使用现有情景道路高程插值生成台阶示意，并非实测地形。高程视觉放大2.2倍，车辆与设施采用便于观察的简化符号。显示地形不修改路线、高程工况、能耗参数或任何计算结果。矿卡沿已有执行路线移动，SOC按执行段消耗插值重建，精确安全判断仍以独立审计为准。

历史运行绑定运行时地图版本，当前地图的修改不会改写旧回放。没有已完成运行的项目也可查看静态三维矿场。切换项目时，先保存当前编辑草稿；同一项目不允许同时由两个窗口打开。

## 验收与交付内容

程序、源码、项目数据、参考地图和验收记录均在本目录。验收涵盖100车全班次回放、旋转缩放、实际点击选择、跟随、播放暂停与前后跳转、SOC表一致性、旧地图版本回放，以及移除外部Python路径后的exe启动和交互。查看三维不新增实验；既有模型、运行和冻结研究归档已核对摘要不变。详细结果见“交付验收记录_V3.json”和“验收记录”。

路线查询、SS-AMBC计算、回放审计、费用重算、报告导出及二维编辑功能继续保留。V3未更改调度方法、扰动设置和安全约束。更详细的功能说明位于程序目录的“使用说明.md”。
'''
    (home/'开始使用_V3.md').write_text(instructions,encoding='utf8')
    shutil.copy2(here/'使用说明.md',app/'使用说明.md');shutil.copy2(home/'开始使用_V3.md',app/'交付与验收说明.md')
    shutil.copy2(home/'交付验收记录_V3.json',app/'交付验收记录.json')
    cmd='@echo off\r\nstart "" "%~dp0程序\\矿山运营决策工作台_三维版\\矿山运营决策工作台_三维版.exe" --project "%~dp0项目数据\\煤剥混合_三维演示_1105\\project.json" --view-3d --replay-minute 600\r\n'
    (home/'启动三维版.cmd').write_text(cmd,encoding='gbk')
    log=home/'日志/desktop_crash.txt'
    if log.exists():log.rename(log.with_name('三维打包修复前诊断_'+sha(log)[:10]+'.txt'))
    archive=home.parent/'矿山运营决策支持软件_V3_三维完整项目_20261105.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for p in sorted(home.rglob('*')):
            if p.is_file() and p.name not in {'.desktop.lock','完整项目压缩包_V3.json'} and not p.name.endswith('.writing'):z.write(p,p.relative_to(home.parent))
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    write(qa/'完整项目压缩包_V3.json',{'path':str(archive),'bytes':archive.stat().st_size,'sha256':sha(archive),'testzip_passed':True})
    print(json.dumps({'passed':True,'exe':record['exe'],'archive':str(archive),'bytes':archive.stat().st_size},ensure_ascii=False))


if __name__=='__main__':main()

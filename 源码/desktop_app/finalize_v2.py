"""Deliver the complete software project under the user-requested thesis directory."""
from pathlib import Path
import json,shutil,zipfile
from core import read,write,sha
from locations import SOFTWARE_HOME,PROJECTS_HOME


def main():
    here=Path(__file__).resolve().parent;home=SOFTWARE_HOME;app=home/'程序/矿山运营决策工作台'
    expected=['editor_v2.json','directed_v2.json','editor_ui_v2.json','packaged_editor_v2.json','mixed_compat_v2.json','packaged_mixed_compat_v2.json']
    checks={f:read(here/'verification'/f) for f in expected};assert all(r['passed'] for r in checks.values())
    assert 'OK' in (here/'verification/contracts_v2_log.txt').read_text(encoding='utf8')
    protected=read(here/'assets/manifest.json')
    assert all(sha(Path(r['source']))==r['source_sha256'] for r in protected['files'])
    protocol=read(here.parent/'experiment_protocol_20261023/protocol.json')
    assert all(sha(Path(r['path']))==r['sha256'] for r in protocol['source_archives'])
    native=read(app/'assets/native_code_manifest.json')
    assert all(sha(here/name)==digest for name,digest in native.items())
    source=home/'源码'
    # Deliberately copy into a dedicated tree; never move or clean the research workspace.
    shutil.copytree(here,source,dirs_exist_ok=True,ignore=shutil.ignore_patterns('build','__pycache__','*.pyc'))
    qa=home/'验收记录';qa.mkdir(exist_ok=True)
    for file in (here/'verification').iterdir():
        if file.is_file() and ('v2' in file.name or file.name in {'preservation.json','full_regression.json'}):shutil.copy2(file,qa/file.name)
    manifest={'schema':'native-desktop-delivery.v2','version':'2.0.0','date':'2026-11-05','root':str(home),
        'exe':str(app/'矿山运营决策工作台.exe'),'exe_sha256':sha(app/'矿山运营决策工作台.exe'),
        'source':str(source),'projects':str(PROJECTS_HOME),'references':str(home/'参考地图'),
        'checks':checks,'native_code_manifest':native,'research_sources_unchanged':True,'frozen_baselines_unchanged':True,
        'original_project_locations_retained':True,'new_baseline_runs':0,
        'scope':['road CRUD','explicit node connection and merge','direction and closure','facility CRUD and access',
                 'draft undo redo','topology and reachability checks','length-conserving parameter reuse',
                 'immutable model revision publication','revision-pinned routing simulation replay audit','D thesis directory delivery'],
        'engineering_only':True,'new_map_strategy_results_not_claimed_as_validated_cross_mine_performance':True}
    write(home/'交付验收记录_V2.json',manifest)
    log=home/'日志/desktop_crash.txt'
    if log.exists():
        target=log.parent/'启动问题修复前诊断_20261105.txt'
        if target.exists():target=log.parent/('启动问题修复前诊断_'+sha(log)[:12]+'.txt')
        if log.resolve().parent!=(home/'日志').resolve() or target.resolve().parent!=(home/'日志').resolve():raise ValueError('日志归档目录不一致')
        if not target.exists():log.rename(target)
    instructions='''# 矿山运营决策支持软件 V2

软件整体已放入本目录。程序、源码、项目数据、参考地图、验收记录分别管理。桌面快捷方式指向程序目录中的原生Windows客户端。

## 使用入口

进入“程序/矿山运营决策工作台”，双击“矿山运营决策工作台.exe”。详细操作见同目录“使用说明.md”。原版程序和D盘原项目未删除，已有项目已复制到“项目数据”，也可直接打开旧位置的project.json。

## 本次新增

“道路与设施编辑”提供节点增删与合并、道路新增修改删除、明确的双向和单行规则、关闭道路、设施新增移动删除及接入设置。可在地图取坐标，表单应用后保存草稿，支持撤销重做。修改说明、检查、发布均在同一界面完成。

发布前检查节点身份、端点几何、重复道路、零长边、设施接入、业务资源和有向可达性。几何交叉不自动连接，孤立道路不会被静默补边。设施必须位于可往返的生产区域。错误模型保留诊断，不替换当前运行版本。

既有道路按实际长度积分复用原切片SOC和通行时间强度。新增道路可指定旧道路与方向关系，否则按车型、载荷和坡度使用工况回退。新旧坡度明显不一致时转入回退。来源、覆盖与回退原因随新版本保存，未进行新参数标定或新增论文对比实验。

模型版本位于项目models/revisions。原模板为r0000，后续发布另建版本。每次查询、运行和回放绑定具体版本，即使切换当前模型，旧结果仍按原模型显示和审计。修改费用不重新仿真。

## 已验收

旧切片累计SOC和时间守恒、有向三角网络禁止逆行、关闭通路与孤立设施拒绝、原生编辑界面撤销重做及版本发布、11台电铲与6座换电站的新模型执行、独立审计、切换版本后的旧运行复核，以及打包exe在移除外部Python路径后的运行与PDF导出，均已通过。工程算例不作为方法优越性的新统计结论。

## 原始地图资料

“参考地图”完整保留你指定目录的8个文件。原扩展模型使用Tianchi_full_routable_road_only (1).json和Tianchi_facilities_only.json，已与历史构建摘要核对一致；全剥离场景的构建入口使用Tianchi_facilities_only (1).json。两份道路JSON内容相同，未当作两套不同路网。来源核对.json保存摘要和路径。

## 范围

本版是离线运营决策支持。新场景复用冻结SS-AMBC，不自动继承原矿区效果结论。设施显示位置和道路接入点分开，若需计算离路支路，应显式新增道路。原始遥测重新清洗标定、自动重建全矿及现场车辆控制不在本次范围。
'''
    (home/'开始使用_V2.md').write_text(instructions,encoding='utf8')
    shutil.copy2(home/'开始使用_V2.md',app/'交付与验收说明.md')
    shutil.copy2(home/'交付验收记录_V2.json',app/'交付验收记录.json')
    archive=home.parent/'矿山运营决策支持软件_V2_完整项目_20261105.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for file in sorted(home.rglob('*')):
            if file.is_file() and file.name not in {'.desktop.lock','完整项目压缩包.json'} and not file.name.endswith('.writing'):
                z.write(file,file.relative_to(home.parent))
    write(qa/'完整项目压缩包.json',{'path':str(archive),'sha256':sha(archive),'bytes':archive.stat().st_size})
    print(json.dumps({'root':str(home),'exe':manifest['exe'],'archive':str(archive),'bytes':archive.stat().st_size,'passed':True},ensure_ascii=False))


if __name__=='__main__':main()

from pathlib import Path
import hashlib
import json
import shutil
import zipfile
from core import read,write,sha


def main():
    here=Path(__file__).resolve().parent;app=Path('D:/boonray_desktop/矿山运营决策工作台')
    checks={name:read(here/'verification'/file) for name,file in {
        'mixed_workflow':'mixed_workflow.json','spoil_workflow':'spoil_workflow.json',
        'native_ui':'native_ui.json','packaged':'packaged.json','full_regression':'full_regression.json',
        'preservation':'preservation.json'}.items()}
    assert checks['packaged']['passed'] and checks['native_ui']['passed'] and checks['full_regression']['passed']
    assert checks['mixed_workflow']['audit_passed'] and checks['spoil_workflow']['audit_passed']
    assert checks['preservation']['research_sources_unchanged'] and checks['preservation']['frozen_baseline_archives_unchanged']
    assert 'OK' in (here/'verification/contracts_log.txt').read_text(encoding='utf-8-sig')
    snapshot=read(here/'assets/manifest.json')
    assert all(sha(Path(r['source']))==r['source_sha256'] and sha(app/'assets'/r['relative'])==r['snapshot_sha256'] for r in snapshot['files'])
    assert not (app/'_internal/icuuc.dll').exists()
    exe=app/'矿山运营决策工作台.exe'
    manifest={'schema':'native-desktop-delivery.v1','version':'1.0.0','date':'2026-11-05',
        'native_ui':'PySide6 Qt Widgets; no browser or webview','exe':str(exe),'exe_sha256':sha(exe),
        'project_root':'D:/矿山运营项目','bundle_id':snapshot['bundle_id'],
        'dependencies':{'python':'3.12','PySide6':'6.10.3','numpy':'2.2.6','scipy':'1.14.1','ortools':'9.15.6755'},
        'checks':checks,'workflow_complete':True,'new_formal_comparison_runs':0,'new_baseline_runs':0,
        'scope':'frozen mine templates, route query, scenario resources, final SS-AMBC, replay, independent audit, repricing, PDF/HTML/CSV/JSON',
        'not_in_this_release':['raw data recalibration UI','road topology and facility location editor','generic new-mine model construction'],
        'known_limits':['Windows 10/11 system ICU required','event-level checkpoint resume not implemented; completed runs preserved','illustrative partial costs, not enterprise full costs']}
    write(app/'交付验收记录.json',manifest);write(here/'verification/final_delivery.json',manifest)
    note=f'''# 桌面版交付与验收

双击“矿山运营决策工作台.exe”，或使用桌面的同名快捷方式。快捷方式打开已完成完整班次验收的煤剥混合项目，可直接查看结果和回放。新建项目默认保存到D盘。

已打通：打开项目、路线查询与高亮、车铲站电池和班次配置、最终SS-AMBC、执行回放、独立审计、费用重算与PDF/HTML/CSV/JSON导出。两种工况分别加载冻结L2和S1配置，保留常态联合波动与现有安全约束。

工程核验结果：

- 煤剥混合20车、240 min：{checks['mixed_workflow']['tons']:,.0f} t，审计通过。
- 全剥离20车、240 min：{checks['spoil_workflow']['tons']:,.0f} t，审计通过。
- 原生窗口、后台进程、回放、独立复核、费用重算、PDF导出及取消操作通过。
- 移除外部Python路径后，exe仍可完成计算和报告导出，生产指标与源码工程算例一致。
- 煤剥混合100/10/5/5、1260 min、种子20885001：205,800 t；核查的11项生产指标及独立审计与已有最终方法归档一致。
- 92个快照源文件及两类工况的冻结基线归档摘要保持一致。正式比较和基线均未重跑。

以上属于软件工程验收，不是新增方法统计结论。详细记录见交付验收记录.json。

程序文件与项目数据分别保存。搬运程序时复制整个程序文件夹，保留_internal和assets；搬运项目时复制整个项目文件夹。使用说明.md解释日常操作与参数。

本版使用只读矿场模板，原始数据标定界面与道路设施编辑属于后续阶段。费用为空时不输出零费用推荐。长班次煤剥混合场景包含前瞻协调，计算时间明显长于全剥离，请查看仿真时刻进度。
'''
    (app/'交付与验收说明.md').write_text(note,encoding='utf8')
    target=app.parent/'矿山运营决策工作台_Windows_v1_20261105.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        for f in sorted(app.rglob('*')):
            if f.is_file():z.write(f,f.relative_to(app.parent))
    write(here/'verification/portable_archive.json',{'path':str(target),'bytes':target.stat().st_size,'sha256':sha(target)})
    print(json.dumps({'exe':str(exe),'portable_archive':str(target),'bytes':target.stat().st_size,'passed':True},ensure_ascii=False))


if __name__=='__main__':main()

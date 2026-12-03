"""Record actual development package versions and their bundled license notices."""
from importlib import metadata
from pathlib import Path
import json,sys

out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
records=[]
for name in ['PySide6','PySide6_Essentials','PySide6_Addons','shiboken6','numpy','scipy','ortools','protobuf','PyInstaller']:
    dist=metadata.distribution(name);meta=dist.metadata
    notice=meta.get('License','')
    for f in dist.files or []:
        if '.dist-info/' in str(f).replace('\\','/') and ('license' in str(f).lower() or 'copying' in str(f).lower()):
            p=Path(dist.locate_file(f))
            if p.is_file():notice+='\n\n'+str(f)+'\n'+p.read_text(encoding='utf8',errors='replace')
    (out/(name+'_LICENSE.txt')).write_text(notice or 'See upstream distribution license files.',encoding='utf8')
    records.append(dict(package=name,version=dist.version,declared_license=meta.get('License-Expression') or meta.get('License','').split('\n')[0],notice=name+'_LICENSE.txt'))
summary=dict(scope='所用主要包的开发版本与许可材料，非完整供应链认证；实际发行模块以原生构建清单为准。',packages=records,
             qt_quick_3d='Qt Quick 3D开源许可包含GPLv3，不应根据PySide6顶层LGPL字样判定全部模块均可按LGPL闭源发行。',
             commercial_distribution_status='尚未核实Qt商业授权、代码签名及最终产品发行许可。当前包用于本地工程验收与内部评估。',
             options=['由产品所有者确认满足相应开源发行义务的方案','核实并取得适用商业许可后，按商业发行环境重新构建'],
             sources=['https://doc.qt.io/qt-6/licensing.html','https://doc.qt.io/qt-6/qtquick3d-index.html','https://doc.qt.io/qtforpython-6/commercial/index.html'])
(out/'依赖与发行说明.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({'packages':len(records),'path':str(out)},ensure_ascii=False))

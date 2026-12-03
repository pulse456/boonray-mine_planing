from pathlib import Path
import json
import pefile

base=Path('D:/boonray_desktop/矿山运营决策工作台/_internal')
lookup={p.name.lower():p for p in base.rglob('*.dll')}
exports={};issues=[]
for p in [*list((base/'PySide6').glob('*.pyd')),*list((base/'PySide6').glob('*.dll')),*list((base/'shiboken6').glob('*.dll'))]:
    pe=pefile.PE(str(p))
    for desc in getattr(pe,'DIRECTORY_ENTRY_IMPORT',[]):
        name=desc.dll.decode().lower()
        if name not in lookup:continue
        if name not in exports:
            e=pefile.PE(str(lookup[name]));exports[name]={s.name for s in e.DIRECTORY_ENTRY_EXPORT.symbols} if hasattr(e,'DIRECTORY_ENTRY_EXPORT') else set()
        absent=[s.name.decode() for s in desc.imports if s.name and s.name not in exports[name]]
        if absent:issues.append({'importer':p.name,'dll':name,'actual':str(lookup[name]),'missing':absent})
Path(__file__).with_suffix('.json').write_text(json.dumps(issues,indent=2),encoding='utf8')
print(json.dumps(issues,indent=2),flush=True)

"""Check Release attachment hashes for the material downloaded in this checkout."""
from pathlib import Path
from hashlib import file_digest
import json

root=Path(__file__).resolve().parent
cache=root/'.release-cache'
manifest=json.loads((root/'release-assets.json').read_text(encoding='utf8'))
verified=[]
for asset in manifest['assets']:
    path=cache/asset['name']
    if path.is_file():
        with path.open('rb') as f:
            if path.stat().st_size!=asset['bytes'] or file_digest(f,'sha256').hexdigest()!=asset['sha256']:
                raise SystemExit(f'摘要不一致：{asset["name"]}')
        verified.append(asset['name'])
if not verified:
    raise SystemExit('本地尚未取得版本附件。请先参照 README 获取数据。')
print(f'校验通过：{len(verified)}/{len(manifest["assets"])} 个版本附件')

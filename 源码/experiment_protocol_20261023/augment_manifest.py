"""Add the explicitly identified relocated pre-joint replay cache to cleanup.

Uses historical relocation hashes where present; execute_cleanup.ps1 independently
checks each actual source hash immediately before its same-volume recoverable move.
"""
from collections import Counter
from pathlib import Path
import json
from freeze_registry import HERE, read, sha

def main():
    path=HERE/'cleanup_manifest.json';manifest=read(path)
    assert not (HERE/'cleanup_execution.json').exists()
    assert not manifest.get('relocated_cache_added')
    cache=Path('D:/AEI_training_cache_20261018')
    old=read(cache/'soc20_replay_relocation_20261019.json')
    previous={r['name']:r for r in old['records']}
    destinations={r['source'] for r in manifest['files']}
    for sub in ['soc20_replay','soc20_storage_incident_20261019']:
        root=cache/sub
        assert root.is_dir() and not root.is_symlink() and not root.is_junction()
        manifest['allowed_roots'][sub]=str(root)
        for p in root.iterdir():
            assert p.is_file() and not p.is_symlink() and not p.is_junction(),p
            assert p.name.endswith(('.json.gz','.json','.md','.log')),p
            assert str(p) not in destinations,p
            historical=previous.get(p.name) if sub=='soc20_replay' else None
            if historical and historical['bytes']==p.stat().st_size:
                digest=historical['sha256'].lower()
            else:digest=sha(p)
            manifest['files'].append(dict(source=str(p),destination=str(Path(manifest['quarantine_root'])/'relocated_cache'/sub/p.name),
                category='relocated_cache',reason='pre-joint-noise SOC20 replay cache; weights and resume states retained',
                bytes=p.stat().st_size,sha256=digest))
    manifest['relocated_cache_added']=True
    manifest['count']=len(manifest['files']);manifest['bytes']=sum(x['bytes'] for x in manifest['files'])
    manifest['categories']=dict(Counter(x['category'] for x in manifest['files']))
    manifest['files'].sort(key=lambda r:r['source'])
    path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:manifest[k] for k in ['count','bytes','categories']}))

if __name__=='__main__':main()

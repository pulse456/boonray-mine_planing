"""Refresh stale historical replay hashes, preserving both old and actual values."""
from pathlib import Path
import json
from freeze_registry import HERE,read,sha

manifest=read(HERE/'cleanup_manifest.json')
backup=HERE/'cleanup_manifest_before_cache_reconciliation.json'
assert not backup.exists(), 'Reconciliation already performed; do not rewrite audit history.'
backup.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
rows=[r for r in manifest['files'] if r['category']=='relocated_cache']
changes=[]
for i,row in enumerate(rows):
    src=Path(row['source']);dst=Path(row['destination'])
    assert src.is_file()!=dst.is_file(), (src,dst)
    actual=src if src.is_file() else dst
    assert actual.stat().st_size==row['bytes']
    value=sha(actual)
    if value!=row['sha256']:
        changes.append(dict(source=str(src),historical_sha256=row['sha256'],actual_sha256=value,
                            actual_location=str(actual),last_modified_ns=actual.stat().st_mtime_ns))
        row['historical_relocation_sha256']=row['sha256'];row['sha256']=value
    row['hash_basis']='actual_file_rechecked_20261023'
    if i%500==0:print(f'cache rechecked {i}/{len(rows)}',flush=True)
manifest['historical_cache_hash_reconciliation_count']=len(changes)
(HERE/'cache_hash_reconciliation.json').write_text(json.dumps(dict(changes=changes,
    explanation='Historical relocation hashes were stale for these pre-joint cache files. Actual current files are preserved exactly; not used as scientific evidence.'),ensure_ascii=False,indent=2),encoding='utf-8')
(HERE/'cleanup_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(cache_files_rechecked=len(rows),stale_historical_hashes=len(changes))))

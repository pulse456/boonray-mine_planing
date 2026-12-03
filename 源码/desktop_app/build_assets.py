"""Copy a minimal, portable, read-only research snapshot. Originals stay untouched."""
from pathlib import Path
import hashlib
import json
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / 'assets'
FOLDERS = [
    'mine_operations_v16_six_20261021', 'mine_operations_v17_mixed_chain_20261021',
    'mine_operations_v18_fair_chain_20261021', 'mine_operations_v19_intent_20261021',
    'mine_operations_v20_consistent_20261021', 'mine_operations_v21_production_20261022',
    'mine_operations_v25_case_refine_20261023', 'mine_operations_v26_cached_refine_20261023',
    'mine_operations_v27_memo_refine_20261023',
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    snapshot = OUT / 'research'
    snapshot.mkdir(parents=True, exist_ok=True)
    records = []

    def copy(source, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        data = source.read_bytes()
        changes = []
        if source.suffix == '.py':
            txt = data.decode('utf-8-sig')
            old = "W = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent"
            if source.name == 'frozen_engine.py' and old in txt:
                txt = txt.replace(old, 'W = Path(__file__).resolve().parent')
                txt = txt.replace("TASK = W / 'model_runtime' if getattr(sys, 'frozen', False) else W / 'runtime'", "TASK = W / 'runtime'")
                changes.append('source-relative assets instead of executable-relative assets')
            for version in ['26_cached_refine', '25_case_refine']:
                oldpath = f"Path('D:/boonray_codex_worktrees/5931/boonray/mine_operations_v{version}_20261023/tuned_dispatch.py')"
                if oldpath in txt:
                    txt = txt.replace(oldpath, f"(Path(__file__).resolve().parents[1]/'mine_operations_v{version}_20261023/tuned_dispatch.py')")
                    changes.append('relocatable parent-module lookup')
            data = txt.encode('utf-8')
        target.write_bytes(data)
        records.append({'source': str(source), 'relative': target.relative_to(OUT).as_posix(),
                        'source_sha256': sha(source), 'snapshot_sha256': sha(target), 'adaptations': changes})

    parent = ROOT / 'mine_operations_v12_joint_20261021'
    for name in ['joint_engine.py', 'joint_simulator.py', 'joint_fields.py']:
        copy(parent/name, snapshot/parent.name/name)
    for case in ['mixed', 'spoil']:
        src = parent/case
        for file in src.rglob('*'):
            rel = file.relative_to(src)
            if file.is_file() and '__pycache__' not in rel.parts and file.suffix in {'.py', '.json'}:
                copy(file, snapshot/parent.name/case/rel)
        selection = Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\SSAMBCB固定种子分工况优化_20261023\实验归档_精确记忆实现')/case/'selection.json'
        selected = json.loads(selection.read_text(encoding='utf8'))
        (OUT/f'{case}_policy.json').write_text(json.dumps({'candidate': selected['candidate'],
            'source_sha256': sha(selection), 'source': str(selection)}, ensure_ascii=False, indent=2), encoding='utf-8')
    for folder in FOLDERS:
        for file in (ROOT/folder).glob('*.py'):
            if file.name.endswith('dispatch.py') or file.name == 'meta_search.py':
                copy(file, snapshot/folder/file.name)
    protocol = ROOT/'experiment_protocol_20261023/protocol.json'
    copy(protocol, OUT/'protocol.json')
    manifest = {'schema': 'desktop-research-snapshot.v1', 'files': records,
                'adaptations_change_policy_math': False, 'source_preserved': True}
    identity = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()
    manifest['bundle_id'] = identity
    (OUT/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'bundle_id': identity, 'files': len(records), 'source_hashes_verified': all(sha(Path(r['source'])) == r['source_sha256'] for r in records)}))


if __name__ == '__main__':
    main()

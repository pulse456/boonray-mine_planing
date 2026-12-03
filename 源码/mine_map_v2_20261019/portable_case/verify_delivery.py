"""Verify a portable release without requiring the original research folders."""
from pathlib import Path
import argparse, hashlib, json, sys

W = Path(__file__).resolve().parent

def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''): h.update(b)
    return h.hexdigest()

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--replay-count', type=int, default=1)
    a = p.parse_args()
    manifest = json.loads((W / 'release_manifest.json').read_text(encoding='utf-8'))
    for rel, expected in manifest['files'].items():
        assert sha(W / rel) == expected, ('file_hash', rel)
    op = json.loads((W / 'results/operating_experiments.json').read_text(encoding='utf-8'))
    assert op['run_count'] == len(op['runs']) == 820
    assert len({(r['scenario_id'], r['parameters']['policy'], r['parameters']['seed']) for r in op['runs']}) == 820
    for r in op['runs']:
        assert r['independent_replay_rechecked']
        assert sha(W / r['replay_file']) == r['replay_sha256']
    from replay_io import load
    from operations_engine import OperatingEngine
    from src.independent_audit import audit_serialized_log
    engines = {}
    for r in op['runs'][:max(0, a.replay_count)]:
        v = r['scenario_id'].removeprefix('energy_input_') if r['scenario_id'].startswith('energy_input_') else 'joint_shrinkage_100'
        if v not in engines: engines[v] = OperatingEngine(W / f'model/query_{v}.json')
        e = engines[v]
        assert e.table_hash == r['model_sha256']
        audit = audit_serialized_log(load(W / r['replay_file']), e.network, transport_reserve_soc_pct=21.5808, swap_arrival_soc_pct=19.)
        assert audit == r['audit']
    print(json.dumps({'manifest_files_verified': len(manifest['files']), 'formal_results_verified': 820, 'replay_hashes_verified': 820, 'fresh_replays_checked': max(0, a.replay_count), 'passed': True}, ensure_ascii=False))

if __name__ == '__main__': main()

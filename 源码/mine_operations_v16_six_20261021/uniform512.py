"""User-approved formal-budget amendment; original scientific files stay frozen."""
from datetime import datetime, timezone
import argparse
import copy
import study as s


def amendment():
    path = s.R / 'budget_amendment.json'
    payload = {
        'schema': 'six-independent-meta.formal512.v1',
        'authorization': 'User: 三种元启发式正式统一512次预算，大预算验证结果保留为补充',
        'formal_evaluations_per_batch': 512,
        'parameter_selection': 'Best audit/production/cost-ranked stage=validate group at budget512, per algorithm and case',
        'supplementary_only': ['budget2048', 'budget4096'],
        'original_design_sha256': s.sha(s.R / 'design.json'),
        'driver_sha256': s.sha(s.W / 'uniform512.py'),
        'test_seeds': s.TEST,
    }
    if path.exists():
        saved = s.read(path)
        assert {k: saved[k] for k in payload} == payload
        return saved
    assert not any((s.R / 'formal').glob('*.json')), 'Amendment must precede formal testing'
    # Check completed-run cache too, not just the final case summary.
    for record in (s.R / 'runs').glob('*.json'):
        row = s.read(record)
        assert row.get('job', {}).get('stage') != 'formal', 'Formal test had already opened'
    payload['recorded_at_utc'] = datetime.now(timezone.utc).isoformat()
    payload['formal_tests_opened_at_amendment'] = False
    s.write(path, payload)
    return payload


def select(case):
    original_path = s.R / 'selection' / f'{case}.json'
    original = s.read(original_path)
    chosen = {}
    for algorithm in s.ALGORITHMS:
        candidates = [g for g in original['history']
                      if g['algorithm'] == algorithm and g['stage'] == 'validate'
                      and g['config']['evaluation_budget'] == 512]
        assert len(candidates) == 3
        chosen[algorithm] = copy.deepcopy(max(candidates, key=lambda g: s.rank(g['summary'])))
    out = copy.deepcopy(original)
    out.update({
        'selected': chosen,
        'original_selection_sha256': s.sha(original_path),
        'budget_amendment_sha256': s.sha(s.R / 'budget_amendment.json'),
        'selection': 'Uniform512 formal protocol: stage=validate only; higher-budget results supplementary',
        'validated_above_basic': {a: g['summary']['mean_tons'] > original['basic_validation']['mean_tons']
                                  for a, g in chosen.items()},
        'all_validation_audits_passed': {a: g['summary']['audit_passed'] == len(s.VALID)
                                        for a, g in chosen.items()},
    })
    destination = s.R / 'formal_selection' / f'{case}.json'
    if destination.exists():
        assert s.read(destination) == out, 'Formal selection changed'
    else:
        s.write(destination, out)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('stage', choices=['tune', 'formal', 'all'], default='all', nargs='?')
    parser.add_argument('--workers', type=int, default=6)
    args = parser.parse_args()
    assert s.read(s.R / 'engineering.json')['passed']
    s.freeze()
    amendment()
    if args.stage in ['tune', 'all']:
        for case in ['mixed', 'spoil']:
            s.tune(case, args.workers)
            select(case)
    if args.stage in ['formal', 'all']:
        for case in ['mixed', 'spoil']:
            select(case)
        hashes = {c: s.sha(s.R / 'formal_selection' / f'{c}.json') for c in ['mixed', 'spoil']}
        target = s.R / 'formal_freeze.json'
        if target.exists():
            assert s.read(target) == hashes
        else:
            s.write(target, hashes)
        for case in ['mixed', 'spoil']:
            chosen = s.read(s.R / 'formal_selection' / f'{case}.json')['selected']
            jobs = [{'policy': a, 'seed': seed,
                     'config': chosen[a]['config'] if a in s.ALGORITHMS else None,
                     'stage': 'formal'} for a in s.POLICIES for seed in s.TEST]
            s.case_jobs(case, jobs, 'formal', args.workers)
    print({'completed': args.stage, 'formal_budget': 512}, flush=True)


if __name__ == '__main__':
    main()

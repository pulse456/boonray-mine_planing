"""Read-only baseline access with compatibility checks. No simulation fallback."""
from pathlib import Path
import argparse
import json
from freeze_registry import HERE, SPEC, RESOURCES, SEEDS, read, sha

from portable_archive import frozen_path


def baseline(case, method):
    registry=read(HERE/'baseline_registry.json')['entries']
    rows=[r for r in registry if r['case']==case and r['method']==method]
    if len(rows)!=20: raise ValueError('Missing fixed-seed baseline: do not rerun automatically.')
    for path, expected in {(r['source'],r['source_sha256']) for r in rows}:
        if sha(frozen_path(path))!=expected: raise ValueError('Frozen baseline archive has changed.')
    return sorted(rows,key=lambda r:r['seed'])

def validate_new(rows, case):
    """Pre-comparison metadata gate; deeper physical compatibility remains necessary."""
    if sorted(r['parameters']['seed'] for r in rows)!=SEEDS:
        raise ValueError('New method must use exactly the frozen 20 seeds once each.')
    for r in rows:
        if r.get('case')!=case or r.get('joint_noise_spec')!=SPEC:
            raise ValueError('Case or routine noise differs from frozen protocol.')
        if any(r['parameters'].get(k)!=v for k,v in RESOURCES.items()):
            raise ValueError('Resources or shift differ: existing baseline cannot be reused directly.')
        if any(r['kpi']['scenario'].get(k)!=v for k,v in SPEC.items()):
            raise ValueError('Actual scenario noise differs from declared protocol.')
    return True

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',choices=['mixed','spoil'],required=True)
    p.add_argument('--method',default='alns',choices=['alns','ga','fixed_1min','basic','ss_ambc_b','vns'])
    p.add_argument('--new-results',type=Path);a=p.parse_args()
    rows=baseline(a.case,a.method)
    if a.new_results: validate_new(read(a.new_results)['runs'],a.case)
    print(json.dumps(dict(case=a.case,method=a.method,rows=len(rows),
        total_tons_mean=sum(r['kpi']['total_tons'] for r in rows)/len(rows),
        simulation_runs=0,source=rows[0]['source']),ensure_ascii=False))

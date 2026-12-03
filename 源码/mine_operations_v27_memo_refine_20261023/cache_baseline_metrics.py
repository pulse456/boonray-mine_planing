"""Read archived replays after selection freeze; no policy execution."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import importlib.util,sys,time,json
import study as s
file=Path('D:/boonray_codex_worktrees/5931/boonray/mine_operations_v25_case_refine_20261023/analyze.py')
spec=importlib.util.spec_from_file_location('baseline_analysis_source',file)
a=importlib.util.module_from_spec(spec);sys.modules[spec.name]=a;spec.loader.exec_module(a)

def cache(case):
    s.init(case);p=s.R/f'baseline_metrics_{case}.json'
    protocol=s.read(s.PROTO/'protocol.json');source=next(x for x in protocol['source_archives'] if x['case']==case)
    assert s.sha(source['path'])==source['sha256']
    if p.exists():
        old=s.read(p);assert old['source_sha256']==source['sha256'] and old['metric_keys']==a.METRICS
        return dict(case=case,archived_rows=80,simulations=0,reused_cache=True)
    raw=s.read(source['path'])['runs'];root=Path(source['path']).parent.parent;groups={}
    for method in a.METHODS[1:]:
        rows=[r for r in raw if r['label']==method]
        assert len(rows)==20 and {r['parent_model_sha256'] for r in rows}=={s.ENGINE.table_hash}
        groups[method]=[a.enrich(r,root/r['replay_file'],method) for r in rows]
    s.write(p,dict(source_sha256=source['sha256'],physical_model_sha256=s.ENGINE.table_hash,
      metric_keys=a.METRICS,groups=groups,policy_executions=0))
    return dict(case=case,archived_rows=80,simulations=0)

if __name__=='__main__':
    while not all((s.R/case/'selection.json').exists() for case in ['mixed','spoil']):time.sleep(1)
    with ProcessPoolExecutor(max_workers=2) as pool:
        for f in as_completed([pool.submit(cache,case) for case in ['mixed','spoil']]):print(json.dumps(f.result()),flush=True)

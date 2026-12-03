"""Same frozen six configurations, exact score memoization, no baseline runs."""
from pathlib import Path
import importlib.util,sys,copy,time
ROOT=Path('D:/boonray_codex_worktrees/5931/boonray')
V25=ROOT/'mine_operations_v25_case_refine_20261023';V26=ROOT/'mine_operations_v26_cached_refine_20261023'
spec=importlib.util.spec_from_file_location('v26_driver',V26/'study.py')
previous=importlib.util.module_from_spec(spec);sys.modules[spec.name]=previous;spec.loader.exec_module(previous)
base=previous.base
W=ROOT/'mine_operations_v27_memo_refine_20261023';R=base.DEST/'实验归档_精确记忆实现'
base.W=W;base.R=R;previous.W=W;previous.R=R
_previous_cache=base.archived_candidate;_previous_run_case=base.run_case

def __getattr__(name):return getattr(previous,name)

def freeze():
    from joint_fields import SPEC
    protocol=base.read(base.PROTO/'protocol.json')
    sources={}
    for folder in ['mine_operations_v21_production_20261022','mine_operations_v20_consistent_20261021',
        'mine_operations_v19_intent_20261021','mine_operations_v18_fair_chain_20261021','mine_operations_v17_mixed_chain_20261021']:
        sources.update({str(p):base.sha(p) for p in (ROOT/folder).glob('*dispatch.py')})
    sources.update({str(folder/name):base.sha(folder/name) for folder in [V25,V26,W] for name in ['study.py','tuned_dispatch.py']})
    d=dict(schema='ssambcb-case-refine-exact-memo.v1',case=base.CASE,resources=protocol['resources'],
      physical_model_sha256=base.ENGINE.table_hash,noise=SPEC,candidates=base.candidates(),sources=sources,
      explore_seeds=base.EXPLORE,validation_seeds=base.VALID,test_seeds=base.TEST,baseline_new_runs=0,
      parameter_search='same original six settings x3 exploration; top two x5 validation; no extension',
      no_neural_training=True,no_test_guided_tuning=True,all_outcomes_retained=True,
      implementation_change='exact memoization of identical task-chain score inputs; no rounding pruning or objective changes',
      inference='previously viewed fixed20 paired comparison, not fresh independent confirmation')
    p=R/base.CASE/'design.json'
    if p.exists():assert base.read(p)==d,'Frozen source changed'
    else:base.write(p,d)
    return d

def archived_candidate(j):
    p=base.DEST/'实验归档_等价缓存实现'/base.CASE/j['stage']/f"{j['candidate_id']}_{j['seed']}.json"
    if p.exists() and j['stage']!='engineering':
        r=base.read(p)
        if r['config']==j['config'] and r['job']['method']==j['method']:
            replay=r.get('original_replay_file') or str(base.DEST/'实验归档_等价缓存实现'/r['replay_file'])
            assert base.sha(replay)==r['replay_sha256']
            z=copy.deepcopy(r);z.update(job=j,reused_existing_newmethod_candidate=True,
              original_replay_file=replay,source_archive=str(p));return z
    return _previous_cache(j)

def run_case(case,workers):
    if case=='spoil':
        # The independent prefill worker owns these already-declared jobs.
        # Wait for its complete record rather than creating duplicate runs.
        ready=base.DEST/'实验归档_等价缓存实现/spoil/prefill.json'
        while not ready.exists():time.sleep(1)
    return _previous_run_case(case,workers)

base.freeze=freeze;base.archived_candidate=archived_candidate;base.run_case=run_case
if __name__=='__main__':base.main()

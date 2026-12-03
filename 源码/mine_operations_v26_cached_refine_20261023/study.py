"""Resume V25's frozen candidates using a semantically identical score cache."""
from pathlib import Path
import importlib.util,sys,copy

ROOT=Path('D:/boonray_codex_worktrees/5931/boonray')
V25=ROOT/'mine_operations_v25_case_refine_20261023'
file=V25/'study.py';spec=importlib.util.spec_from_file_location('v25_driver',file)
base=importlib.util.module_from_spec(spec);sys.modules[spec.name]=base;spec.loader.exec_module(base)
base.W=ROOT/'mine_operations_v26_cached_refine_20261023'
base.R=base.DEST/'实验归档_等价缓存实现'
for name in dir(base):
    if not name.startswith('__'):globals()[name]=getattr(base,name)
_original_init=base.init
_original_cache=base.archived_candidate

def init(case):
    _original_init(case)
    globals().update(ENGINE=base.ENGINE,CASE=base.CASE,BASE=base.BASE)

def freeze():
    from joint_fields import SPEC
    protocol=read(PROTO/'protocol.json');assert TEST==protocol['paired_seeds'] and SPEC==protocol['joint_noise_spec']
    previous=read(V25.parent/'mine_operations_v25_case_refine_20261023'/'README.md') if False else None
    parents=['mine_operations_v21_production_20261022','mine_operations_v20_consistent_20261021',
             'mine_operations_v19_intent_20261021','mine_operations_v18_fair_chain_20261021','mine_operations_v17_mixed_chain_20261021']
    sources={str(p):sha(p) for folder in parents for p in (ROOT/folder).glob('*dispatch.py')}
    sources.update({str(folder/name):sha(folder/name) for folder in [V25,W] for name in ['study.py','tuned_dispatch.py']})
    d=dict(schema='ssambcb-fixed-case-refine-cache.v1',case=base.CASE,resources=protocol['resources'],
      physical_model_sha256=base.ENGINE.table_hash,noise=SPEC,candidates=base.candidates(),sources=sources,
      explore_seeds=EXPLORE,validation_seeds=VALID,test_seeds=TEST,baseline_new_runs=0,
      parameter_search='same six V25 settings x3 exploration; best two x5 validation; no extension',
      selection='audit pass fraction then mean total tons then coal tons then lower illustrative unit cost then candidate id',
      no_neural_training=True,no_test_guided_tuning=True,all_outcomes_retained=True,
      change_from_v25='memoize repeated current public-state prices; arithmetic formulas and candidates unchanged',
      inference='previously viewed fixed20 paired comparison, not a fresh independent confirmation')
    p=R/base.CASE/'design.json'
    if p.exists():assert read(p)==d,'Frozen source changed'
    else:write(p,d)
    return d

def archived_candidate(j):
    p=DEST/'实验归档'/base.CASE/j['stage']/f"{j['candidate_id']}_{j['seed']}.json"
    if p.exists() and j['stage']!='engineering':
        r=read(p)
        if r['config']==j['config'] and r['job']['method']==j['method']:
            replay=r.get('original_replay_file') or str(DEST/'实验归档'/r['replay_file'])
            assert sha(replay)==r['replay_sha256']
            z=copy.deepcopy(r);z.update(job=j,reused_existing_newmethod_candidate=True,
              original_replay_file=replay,source_archive=str(p));return z
    return _original_cache(j)

base.init=init;base.freeze=freeze;base.archived_candidate=archived_candidate
if __name__=='__main__':base.main()

"""Create an isolated paired shovel-capacity study from the frozen mixed case."""
from pathlib import Path
import hashlib,json,shutil
W=Path(__file__).resolve().parent
OLD=W.parent/'mine_operations_v3_20261020'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    if (W/'model/mine.json').exists():raise RuntimeError('Prepared model exists; do not overwrite')
    for name in ['model','inputs','results','qa','delivery']:(W/name).mkdir(exist_ok=True)
    shutil.copytree(OLD/'runtime',W/'runtime',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name in ['operations_engine.py','charging.py','charging_simulator.py','replay_io.py']:
        shutil.copy2(OLD/name,W/name)
    for name in ['query_joint_shrinkage_100.json','scenario_defaults.json','roads.geojson']:
        shutil.copy2(OLD/'model'/name,W/'model'/name)
    shutil.copy2(OLD/'inputs/task_type_summary.json',W/'inputs/task_type_summary.json')
    mine=json.loads((OLD/'model/mine.json').read_text(encoding='utf8'))
    originals=[f for f in mine['facilities'] if f['type'] in ['coal_shovel','overburden_shovel']]
    assert len(originals)==10
    profiles={};factors=[.82,.88,.95,1,1.05,1.1,1.16,1.22,1.3,1.38]
    for idx,f in enumerate(originals):
        profiles[f['id']]={'parent_id':f['id'],'material':'coal' if f['type']=='coal_shovel' else 'spoil','loading_min':4.2+idx%4*.35+(.25 if f['type']=='overburden_shovel' else 0),'empty_factor':factors[idx],'loaded_factor':.92+factors[idx]*.12}
        c=json.loads(json.dumps(f));c.update(id=f['id']+'_P2',name=f['name']+' parallel 2',label=f['label']+' parallel 2',parent_shovel_id=f['id'],parameter_source='co-located parallel loading capacity scenario')
        mine['facilities'].append(c);profiles[c['id']]={**profiles[f['id']],'parent_id':f['id']}
    ids=[f['id'] for f in originals]
    half=[ids[i] for i in [0,2,4,6,8]]
    plans={'schema':'parallel-shovel-study.v1','original_ids':ids,'active_ids':{'10':ids,'15':ids+[x+'_P2' for x in half],'20':ids+[x+'_P2' for x in ids]},'profiles':profiles,'half_selection_rule':'predeclared alternating original IDs within material groups; coal 001 003 and spoil 005 007 009','placement':'exact same existing road node as parent; independent loading server; no road or energy changes','basic_assignment':'retain original truck index modulo ten workface; alternate its ten assigned trucks between parent and child if present; material share remains 40 coal and 60 spoil trucks','seeds':list(range(20271441,20271461)),'frozen_before_results':True}
    mine['metadata']['parallel_capacity_study']='10 15 20 shovels at the same ten workfaces'
    (W/'model/mine.json').write_text(json.dumps(mine,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    (W/'model/shovel_plans.json').write_text(json.dumps(plans,ensure_ascii=False,indent=2),encoding='utf8')
    paths=[OLD/'operations_engine.py',OLD/'charging.py',OLD/'charging_simulator.py',OLD/'model/mine.json',OLD/'model/query_joint_shrinkage_100.json',OLD/'model/scenario_defaults.json',OLD/'results/benchmark_5eaa8f7bc05c.json',*sorted((OLD/'runtime/src').glob('*.py')),*sorted((OLD/'runtime/configs').glob('*.json'))]
    (W/'inputs/source_preservation.json').write_text(json.dumps({str(p):digest(p) for p in paths},indent=2),encoding='utf8')
    print(json.dumps({'created':str(W),'clones':10,'half':half,'road_segments_unchanged':len(mine['segments'])}))
if __name__=='__main__':main()

from concurrent.futures import ProcessPoolExecutor
import copy,json
import study as s

def check():
    d=s.freeze();c=d['candidates'][3]
    r=s.run_job(dict(c,candidate_id='engineering',seed=20880071,shift=120,stage='engineering'))
    from replay_io import load
    path=s.DEST/'实验归档_等价缓存实现/mixed/engineering/engineering_20880071.json'
    old=s.read(path);a=load(s.R/r['replay_file']);b=load(s.DEST/'实验归档_等价缓存实现'/old['replay_file'])
    keys=['initial_trucks','trace_segments','production_events','swap_events','return_events','reservations']
    for key in keys:assert a[key]==b[key],key
    assert r['audit']==old['audit']
    c=copy.deepcopy(d['candidates'][4]);c['method']['verify_equivalent_score']=True
    second=s.run_job(dict(c,candidate_id='engineering',seed=20880073,shift=120,stage='cache_equivalence'))
    assert second['audit']['passed']
    result=dict(passed=True,trajectory_equal_keys=keys,arithmetic_equality_probed=True,baseline_simulations=0,
      score_cache_counters=r['kpi']['tuned_counters'],fixed_test_outcomes_used=False,
      score_key='exact score inputs plus current public-state context; cache reset at every soft-calendar rebuild')
    s.write(s.R/'equivalence_verification.json',result);print(json.dumps(result),flush=True)

if __name__=='__main__':
    with ProcessPoolExecutor(max_workers=1,initializer=s.init,initargs=('mixed',)) as p:p.submit(check).result()

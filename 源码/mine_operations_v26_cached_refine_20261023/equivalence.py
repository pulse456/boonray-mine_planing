"""Engineering checks only: unchanged trajectories and pointwise score equality."""
from concurrent.futures import ProcessPoolExecutor
import copy,json
import study as s

def check():
    d=s.freeze();c=d['candidates'][3]
    j=dict(c,candidate_id='engineering',seed=20880071,shift=120,stage='engineering')
    new=s.run_job(j)
    from replay_io import load
    before=s.read(s.DEST/'实验归档/mixed/engineering/engineering_20880071.json')
    a=load(s.R/new['replay_file']);b=load(s.DEST/'实验归档'/before['replay_file'])
    keys=['initial_trucks','trace_segments','production_events','swap_events','return_events','reservations']
    available=[k for k in keys if k in a and k in b]
    for key in available:assert a[key]==b[key],key
    assert new['audit']==before['audit']
    c=copy.deepcopy(d['candidates'][4]);c['method']['verify_equivalent_score']=True
    test=s.run_job(dict(c,candidate_id='engineering',seed=20880072,shift=120,stage='cache_equivalence'))
    assert test['audit']['passed']
    result=dict(passed=True,trajectory_equal_keys=available,arithmetic_equality_probed=True,
      baseline_simulations=0,new_engineering_runs=2,source='same V25 formulas; current public-state memoization',
      v25_full_completed_new_runs=6,v25_short_completed_runs=1,v25_incomplete_long_jobs_stopped=6,
      stop_reason='repeated identical public resource scans identified by read-only py-spy stack samples',
      fixed_test_outcomes_used=False)
    s.write(s.R/'equivalence_verification.json',result)
    print(json.dumps(result),flush=True)

if __name__=='__main__':
    with ProcessPoolExecutor(max_workers=1,initializer=s.init,initargs=('mixed',)) as p:p.submit(check).result()

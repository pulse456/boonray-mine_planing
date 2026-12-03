"""Use idle CPU for a fixed subset of the already-declared spoil screen.

The main driver later reads these exact per-job files instead of running them
again. No new candidates, seeds, selection decisions or baseline runs are added.
"""
import study as s

if __name__=='__main__':
    d=s.definitions('spoil');c=d['candidates'][3]
    e=dict(c,candidate_id='engineering',seed=20880071,shift=120,stage='engineering')
    checks=s.jobs('spoil',[e],'engineering',1);assert checks[0]['audit']['passed']
    subset=[c for c in d['candidates'] if c['id'] in ['S0','S1','S2','L0']]
    items=[dict(c,candidate_id=c['id'],seed=seed,stage='screen') for c in subset for seed in s.EXPLORE]
    s.jobs('spoil',items,'prefill',3)

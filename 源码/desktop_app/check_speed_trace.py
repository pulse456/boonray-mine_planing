"""Standalone display-only regression checks. No mine data required."""
from speed_trace import prepare
import numpy as np
def step(stage,g,v=45,d=30):
    return dict(d=d,stage=stage,stop=(v==0),g=g,dt=.06*d/v if v else 5,v=v)
def test(rows):
    prepare(rows)
    a=[]
    for r in rows:
        f,v=np.array(r['v_trace']).T
        assert v.min()>=0 and v.max()<=45.00001
        if r['stop']:assert max(v)==0
        if a:assert abs(a[-1]-v[0])<1e-6
        a.extend(v)
        if not r['stop']:
            dt=np.diff(f)*r['dt']*60
            ok=dt>1e-7
            acc=np.diff(v)[ok]/3.6/dt[ok]
            if len(acc): assert acc.max()<=.65001 and acc.min()>=-.90001,(acc.max(),acc.min())
    return max(a)
for g in (-8,0,8):
    speeds=[round(float(test([step(stage,g) for i in range(32)])),2) for stage in ('空驶','重运')]
    print(g,speeds)
    if g==8:assert speeds[0]>speeds[1]
test([step('空驶',2),step('装载',0,0,0),step('重运',3)])
for seed in range(50):
    rng=np.random.default_rng(seed)
    test([step('重运',rng.uniform(-10,10),rng.uniform(5,45),rng.uniform(5,40)) for i in range(80)])
print('Passed')

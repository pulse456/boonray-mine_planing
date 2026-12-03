"""Compare route query outputs, not scheduling baselines or formal experiments."""
import os
for key in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[key]='1'
import sys,math
from pathlib import Path
from core import Project,read,write
from worker import setup

project=Project(Path(sys.argv[1]),recover=False);target=Path(sys.argv[2]);case=project.meta['case']
old=setup(case);new=setup(case,project,project.current_revision,project.meta['scenario'])
ids=sorted(set(old.network.facilities)&set(new.network.facilities));checks=0;maximum=0.
for i,a in enumerate(ids):
    for b in [ids[(i+1)%len(ids)],ids[(i+7)%len(ids)]]:
        for payload in ['empty','loaded']:
            left=old.network.shortest_route(a,b,'dn145',payload)
            right=new.network.shortest_route(a,b,'dn145',payload)
            for key in ['distance_m','travel_time_min','soc_delta_pct']:
                delta=abs(getattr(left,key)-getattr(right,key));maximum=max(maximum,delta)
                assert math.isclose(getattr(left,key),getattr(right,key),rel_tol=1e-9,abs_tol=1e-7),(a,b,payload,key,delta)
            checks+=1
write(target,dict(passed=True,case=case,route_queries_checked=checks,maximum_absolute_difference=maximum,
                  frozen_queries_and_published_model_consistent=True,new_simulations=0,new_baseline_runs=0))
print(case,checks,maximum)

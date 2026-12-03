"""Run a selected joint-noise policy, not the historical default weights."""
import argparse
import os
from pathlib import Path
import json

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--case',choices=['mixed','spoil'],required=True)
    p.add_argument('--policy',choices=['basic','immediate_mcf','ss_ambc','d3qn_mcf','ss_d3qn_b'],default='ss_d3qn_b')
    p.add_argument('--trucks',type=int,default=100)
    p.add_argument('--shovels',type=int,default=10)
    p.add_argument('--stations',type=int,default=5)
    p.add_argument('--packs',type=int,default=5)
    p.add_argument('--seed',type=int,default=20485001)
    a=p.parse_args()
    for name in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[name]='1'
    import study
    from resume import frozen_design
    frozen_design();study.init(a.case)
    selected=study.read(study.W/'results/selection.json')[a.case]
    job={'policy':a.policy,'seed':a.seed,'configuration':[a.trucks,a.shovels,a.stations,a.packs],
         'group':'reproduction','config':selected[a.policy]['config'] if a.policy in selected else None}
    r=study.run_job(job)
    print(json.dumps({'case':a.case,'policy':a.policy,'total_tons':r['kpi']['total_tons'],
        'minimum_arrival_soc_pct':r['kpi']['swap_arrival_soc_min_pct'],'audit':r['audit'],
        'replay_file':str(study.W/r['replay_file']),'model_sha256':r['model_sha256'],
        'policy_config_sha256':r['parameters']['policy_config_sha256']},ensure_ascii=False,indent=2))

if __name__=='__main__':main()

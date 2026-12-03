"""New revision with explicit source identity and no old-policy execution."""
import run_revision2 as base
e=base.e
import continuity_dispatch as common
from revision6_dispatch import ProductionContinuityMCF,SPEC
common.ProductionContinuityMCF=ProductionContinuityMCF;common.SPEC=SPEC
e.R=e.DEST/'实验归档'/'r6'
FILES=['continuity_dispatch.py','revision2_dispatch.py','revision3_dispatch.py','revision4_dispatch.py',
       'revision5_dispatch.py','revision6_dispatch.py','run_revision2.py','run_revision6.py','experiment.py']
def freeze():
    p=e.R/'design.json'
    data=dict(schema='production-continuity.v6',resources=[100,10,5,5],seeds=e.TEST,spec=SPEC,
      parent_design_sha256=e.parent.sha(e.parent.R/'design.json'),new_sources={n:e.parent.sha(e.W/n) for n in FILES},
      baseline_new_runs=0,exploratory_reused_seeds=True,
      comparison_gate='20 audits; coal, spoil, total means each >= ALNS; no runtime baseline access')
    if p.exists():assert e.parent.read(p)==data
    else:e.parent.write(p,data)
def job(seed,shift=1260,stage='formal'):
    r=base.original_job(seed,shift,stage)
    r['model_sha256']=e.parent.digest(dict(parent=r['parent_model_sha256'],implementation={n:e.parent.sha(e.W/n) for n in FILES}))
    e.parent.write(e.R/stage/f'{seed}.json',r);return r
e.freeze=freeze;e.job=job
if __name__=='__main__':e.main()

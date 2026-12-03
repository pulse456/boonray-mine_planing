"""Separate immutable experiment directory; never overwrite revision1."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
# experiment is loaded under an unambiguous name: its historical parent import
# still resolves V20 via resume_v20's path shim.
import importlib.util
spec=importlib.util.spec_from_file_location('new_experiment',Path(__file__).with_name('experiment.py'))
e=importlib.util.module_from_spec(spec);sys.modules['new_experiment']=e;spec.loader.exec_module(e)
e.R=e.DEST/'实验归档'/'r2'
e.W=Path(__file__).parent
e.initialize();sys.path.insert(0,str(e.W))
import continuity_dispatch as r1
from revision2_dispatch import ProductionContinuityMCF,SPEC
# API replacement only for this version's process. Frozen source files stay intact.
r1.ProductionContinuityMCF=ProductionContinuityMCF
# Non-score constants are identical. R2 overrides the scoring function, so
# this process-local binding also makes parameter records report the R2 spec.
r1.SPEC=SPEC
def freeze():
    p=e.R/'design.json'
    data=dict(schema='production-continuity.v2',resources=[100,10,5,5],seeds=e.TEST,spec=SPEC,
        parent_design_sha256=e.parent.sha(e.parent.R/'design.json'),
        new_sources={n:e.parent.sha(e.W/n) for n in ['continuity_dispatch.py','revision2_dispatch.py','run_revision2.py','experiment.py']},
        baseline_new_runs=0,exploratory_reused_seeds=True,
        comparison_gate='20 audits; coal, spoil, total means each >= ALNS; gate not read by policy')
    if p.exists():assert e.parent.read(p)==data
    else:e.parent.write(p,data)
e.freeze=freeze
original_job=e.job
def job(seed,shift=1260,stage='formal'):
    r=original_job(seed,shift,stage)
    r['model_sha256']=e.parent.digest(dict(parent=r['parent_model_sha256'],
        implementation={n:e.parent.sha(e.W/n) for n in ['continuity_dispatch.py','revision2_dispatch.py']}))
    e.parent.write(e.R/stage/f'{seed}.json',r)
    return r
e.job=job
if __name__=='__main__':e.main()

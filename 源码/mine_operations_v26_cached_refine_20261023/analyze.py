from pathlib import Path
import importlib.util,sys
file=Path('D:/boonray_codex_worktrees/5931/boonray/mine_operations_v25_case_refine_20261023/analyze.py')
spec=importlib.util.spec_from_file_location('v25_analysis_source',file)
module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
if __name__=='__main__':
    module.main()
    s=module.s
    result=s.read(s.R/'analysis.json');equivalence=s.read(s.R/'equivalence_verification.json')
    # V25's six completed short-preview runs were reused, not run twice.
    result['new_full_shift_runs']+=equivalence['v25_full_completed_new_runs']
    result['new_short_engineering_runs']+=equivalence['v25_short_completed_runs']+1
    result['reused_candidate_runs']-=equivalence['v25_full_completed_new_runs']
    result['equivalence_verification']=equivalence
    result['incomplete_diagnostic_jobs']=equivalence['v25_incomplete_long_jobs_stopped']
    result['counts_include_completed_v25_diagnostic_runs']=True
    s.write(s.R/'analysis.json',result)

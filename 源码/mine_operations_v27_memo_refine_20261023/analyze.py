from pathlib import Path
import importlib.util,sys
import study as s
file=Path('D:/boonray_codex_worktrees/5931/boonray/mine_operations_v25_case_refine_20261023/analyze.py')
spec=importlib.util.spec_from_file_location('v25_analysis_source',file)
module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)

if __name__=='__main__':
    module.main();result=s.read(s.R/'analysis.json')
    earlier=[]
    for name in ['实验归档','实验归档_等价缓存实现']:
        for case in ['mixed','spoil']:
            for stage in ['engineering','cache_equivalence','screen','validation','formal']:
                for p in (s.DEST/name/case/stage).glob('*.json'):
                    row=s.read(p)
                    if not row.get('reused_existing_newmethod_candidate',False):earlier.append(row)
    full=sum(r['parameters']['shift_min']==1260 for r in earlier)
    short=sum(r['parameters']['shift_min']!=1260 for r in earlier)
    extra=[s.read(p) for p in (s.R/'mixed/cache_equivalence').glob('*.json')]
    extra_short=sum(not r.get('reused_existing_newmethod_candidate',False) for r in extra)
    result['new_full_shift_runs']+=full;result['new_short_engineering_runs']+=short+extra_short
    result['reused_candidate_runs']-=full
    result['equivalence_verification']=s.read(s.R/'equivalence_verification.json')
    result['incomplete_diagnostic_jobs']=6
    result['counts_include_completed_earlier_implementation_runs']=True
    result['earlier_completed_full_runs']=full;result['earlier_completed_short_runs']=short
    result['all_new_audits_passed']&=all(r['audit']['passed'] for r in earlier+extra)
    for folder in [s.ROOT/'mine_operations_v25_case_refine_20261023',s.W]:
        for name in ['analyze.py','build_report.py']:
            result['source_hashes'][str(folder/name)]=s.sha(folder/name)
    s.write(s.R/'analysis.json',result)

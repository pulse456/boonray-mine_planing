"""Validate all frozen inputs, fixed20 outputs and source-only baseline use."""
import json
from pathlib import Path
import study as s

def main():
    analysis=s.read(s.R/'analysis.json')
    assert analysis['baseline_new_runs']==0 and analysis['new_formal_runs']==40 and analysis['neural_training_runs']==0
    protocol=s.read(s.PROTO/'protocol.json')
    rows=[]
    for case in ['mixed','spoil']:
        design=s.read(s.R/case/'design.json');selected=s.read(s.R/case/'selection.json')
        assert not selected['test_results_used']
        assert not set(design['validation_seeds'])&set(design['test_seeds'])
        assert not set(design['explore_seeds'])&set(design['test_seeds'])
        assert design['test_seeds']==protocol['paired_seeds']
        for path,value in design['sources'].items():assert s.sha(path)==value,path
        formal=s.read(s.R/case/'formal.json')['runs']
        assert sorted(r['parameters']['seed'] for r in formal)==protocol['paired_seeds']
        assert s.read(s.R/case/'formal_freeze.json')['selection_sha256']==s.sha(s.R/case/'selection.json')
        for r in formal:
            assert r['config']==selected['candidate']['config']
            assert r['job']['method']==selected['candidate']['method']
            assert r['parent_model_sha256']==design['physical_model_sha256']
            assert r['joint_noise_spec']==protocol['joint_noise_spec']
            assert all(r['parameters'][k]==v for k,v in protocol['resources'].items())
        for stage in ['engineering','screen','validation','formal']:
            for r in s.read(s.R/case/f'{stage}.json')['runs']:
                assert r['job']['candidate_id'] in ['engineering']+[c['id'] for c in design['candidates']]
                replay=r.get('original_replay_file') or str(s.R/r['replay_file'])
                assert s.sha(replay)==r['replay_sha256']
                assert r['design_sha256']==s.sha(s.R/case/'design.json')
                rows.append(r)
        source=next(x for x in protocol['source_archives'] if x['case']==case)
        assert s.sha(source['path'])==source['sha256']
    assert len({(r['case'],r['job']['stage'],r['job']['candidate_id'],r['parameters']['seed']) for r in rows})==len(rows)
    report=s.DEST/'SS-AMBC-B分工况优化与固定种子比较分析报告.docx'
    assert report.is_file()
    result=dict(passed=True,new_formal_runs=40,baseline_runs=0,training_runs=0,formal_seeds=s.TEST,
      all_recorded_runs=len(rows),all_audits_passed=all(r['audit']['passed'] for r in rows),
      baseline_archives_unchanged=True,all_replay_hashes_passed=True,all_method_sources_frozen=True,
      word_sha256=s.sha(report),report_path=str(report),permanent_old_payload_deletion=s.read(s.PROTO/'permanent_cleanup.json')['status'])
    s.write(s.R/'verification.json',result);print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()

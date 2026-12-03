"""Verify completed bounded tuning, protected parameters and reviewed report."""
from zipfile import ZipFile
import study as s


def main():
    a=s.read(s.R/'analysis.json');assert a['new_full_shift_runs']==192 and a['engineering_short_runs']==2
    assert a['reused_validation_runs']==20 and a['neural_training_runs']==0
    assert a['new_test_seeds_unopened'] and a['all_new_audits_passed']
    assert not (s.R/'formal_freeze.json').exists()
    allrows=[s.read(p) for p in (s.R/'runs').glob('*.json')];assert len(allrows)==194
    counts={}
    for case in ['mixed','spoil']:
        d=s.read(s.R/case/'design.json');selection=s.read(s.R/case/'selection.json')
        assert all(s.sha(p)==h for p,h in d['sources'].items())
        assert s.sha(s.PARENT/'results/selection.json')==d['parent_selection_sha256']
        assert s.sha(s.HIST/f'formal_selection/{case}.json')==d['historical_selection_sha256']
        assert s.sha(s.HIST/f'validate/{case}.json')==d['historical_validation_sha256']
        assert selection['design_sha256']==s.sha(s.R/case/'design.json')
        rows=[r for r in allrows if r['case']==case];assert len(rows)==97
        for row in rows:
            assert row['design_sha256']==s.sha(s.R/case/'design.json') and row['audit']['passed']
            assert s.sha(s.R/row['replay_file'])==row['replay_sha256']
            if row['label']=='case_b':
                cfg=row['config'];base=d['base_config']
                assert not {k for k in cfg if cfg[k]!=base.get(k)}-set(s.KNOBS)
                for field in d['protected_fields']:assert cfg[field]==base[field]
                assert cfg['d3qn_state_size']==18
            assert row['parameters']['seed'] not in s.TEST
        counts[case]=len(rows)
    doc=s.DEST/'SS-AMBC-B分工况参数筛选与验证分析报告.docx'
    with ZipFile(doc) as z:
        xml=z.read('word/document.xml').decode()
        assert '187,580' in xml and '192次' in xml
        assert 'pBdr' not in xml and 'pBdr' not in z.read('word/styles.xml').decode()
    review=s.read(s.W/'report_qa/visual_review.json')
    assert review['passed'] and review['report_sha256']==s.sha(doc)
    gate=dict(complete=True,stage='bounded parameter screening and validation',new_full_shift_runs=192,
      short_engineering_runs=2,reused_validation_runs=20,new_formal_test_runs=0,neural_retraining=False,
      common_formal_gate_passed=False,old_inputs_unchanged=True,protected_safety_parameters_unchanged=True,
      selected_validation_tons={case:a['cases'][case]['selection']['mean_tons'] for case in ['mixed','spoil']},
      counts=counts,report=str(doc),report_sha256=s.sha(doc),report_pages=len(review['reviewed_pages']),
      report_visual_review_passed=True,analysis_sha256=s.sha(s.R/'analysis.json'))
    s.write(s.DEST/'完成验收清单.json',gate);print(gate)


if __name__=='__main__':main()

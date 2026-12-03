"""Integrity gate for the finished 80-new-run ablation and reviewed Word report."""
from pathlib import Path
from zipfile import ZipFile
import json
import study as s


def main():
    a=s.read(s.R/'analysis.json')
    assert (a['new_runs'],a['reused_runs'],a['total'],a['training_runs'])==(80,80,160,0)
    count=0;old=0
    for case,g in a['cases'].items():
        d=s.read(s.R/case/'design.json')
        assert s.sha(s.PARENT/f'results/confirmation/{case}/completed.json')==d['baseline_sha256']
        assert s.sha(s.PARENT/'results/selection.json')==d['selection_sha256']
        for p,h in d['sources'].items():assert s.sha(p)==h
        assert g['baseline_unchanged'] and g['all_80_audited']
        assert len(list((s.R/case/'formal').glob('*.json')))==40
        assert all(len(x)==20 for x in g['identical_trajectories'].values())
        for method,rows in g['rows'].items():
            assert [row['seed'] for row in rows]==s.SEEDS
            for row in rows:
                assert row['passed']
                assert s.sha(row['source_replay'])==row['replay_sha256']
                if method in ['M10','M01']:count+=1
                else:old+=1
        for method in ['M10','M01']:
            for seed in s.SEEDS:
                row=s.read(s.R/case/'formal'/f'{method}_{seed}.json')
                assert row['design_sha256']==g['design_sha256']
                expected=dict(d['config'])
                if method=='M10':expected.update(alpha=0.,beta=0.)
                assert row['effective_ablation_config']==expected
    assert (count,old)==(80,80)
    doc=s.DEST/'SS-AMBC-B双因素消融与跨工况改进分析报告.docx'
    with ZipFile(doc) as z:
        xml=z.read('word/document.xml').decode()
        assert all(v in xml for v in ['172,735','170,405','208,595','207,735','80份新增单次结果'])
        assert 'pBdr' not in xml and 'pBdr' not in z.read('word/styles.xml').decode()
    qa=s.W/'report_qa_delivery'
    pages=sorted(qa.glob('page-*.png'));assert len(pages)==11
    review=s.read(qa/'visual_review.json')
    assert review['report_sha256']==s.sha(doc)
    assert review['reviewed_pages']==list(range(1,12)) and review['passed']
    gate=dict(complete=True,new_formal_runs=80,reused_formal_runs=80,audit_passed=160,retrained=False,
      engineering_short_runs=4,old_results_unchanged=True,frozen_sources_unchanged=True,
      full_trajectory_equality_pairs=80,report=str(doc),report_sha256=s.sha(doc),pages=11,
      report_visual_review_passed=True,analysis_sha256=s.sha(s.R/'analysis.json'))
    s.write(s.DEST/'完成验收清单.json',gate)
    print(json.dumps(gate,ensure_ascii=False))


if __name__=='__main__':main()

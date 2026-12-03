"""Completion means a faithful frozen validation, not a forced winning rank."""
import importlib.metadata as metadata
import platform,sys
import study as s

def main():
    s.init();d=s.freeze();a=s.read(s.R/'analysis.json')
    assert a['complete_20'] and a['baseline_archive_unchanged']
    assert a['baseline_new_runs']==0 and a['no_retraining'] and a['no_parameter_selection']
    assert s.sha(s.W/'study.py')==d['driver_sha256']
    assert s.sha(s.W/'analyze.py')==a['analysis_sha256']
    assert a['design_sha256']==s.sha(s.R/'design.json')
    for name,rows in a['rows'].items():
        assert len(rows)==20 and sorted(r['seed'] for r in rows)==s.TEST
        for r in rows:
            assert r['kpi']['coal_tons']==0 and r['kpi']['total_tons']==r['kpi']['spoil_tons']
            assert s.sha(r['source_replay'])==r['replay_sha256']
    assert s.read(s.R/'policy_contracts.json')['passed']
    doc=s.DEST/'全剥离直接验证分析.md';body=doc.read_text(encoding='utf8')
    for name,v in a['summary'].items():assert f"{v['means']['total_tons']:,.0f}" in body
    for word in ['TODO','TBD','待填']:assert word not in body
    versions={}
    for name in ['ortools','numpy','scipy']:
        try:versions[name]=metadata.version(name)
        except metadata.PackageNotFoundError:versions[name]=None
    result=dict(status='completed_validation',new_full_shift_runs=20,baseline_new_runs=0,
      archived_reference_runs_verified=120,frozen_r14_sources_and_mixed_configuration_preserved=True,
      independent_replay_audits={name:v['audit_passed'] for name,v in a['summary'].items()},
      no_rank_requirement=True,no_retraining=True,no_parameter_selection=True,
      report=str(doc),report_sha256=s.sha(doc),analysis_sha256=s.sha(s.R/'analysis.json'),
      runtime=dict(python=sys.version,executable=sys.executable,platform=platform.platform(),packages=versions))
    s.write(s.DEST/'验证完成清单.json',result);print(s.json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()

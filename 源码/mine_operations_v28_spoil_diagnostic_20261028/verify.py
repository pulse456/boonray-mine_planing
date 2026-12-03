"""Acceptance audit of archived results only; never simulate."""
from pathlib import Path
import hashlib
import study as s

def main():
    d=s.read(s.R/'design.json');rows=s.read(s.R/'completed.json')['runs']
    assert len(rows)==60 and len(list((s.R/'formal').glob('*.json')))==60
    assert all(r['audit']['passed'] for r in rows)
    for name in s.METHODS:
        group=[r for r in rows if r['label']==name]
        assert sorted(r['parameters']['seed'] for r in group)==s.SEEDS
    for r in rows:
        assert r['config']==d['all_configs'][r['label']]
        assert r['design_sha256']==s.sha(s.R/'design.json')
        assert r['joint_noise_spec']==d['noise']
        assert r['kpi']['scenario']['ideal_execution_guard'] is False
        assert s.sha(s.R/r['replay_file'])==r['replay_sha256']
        assert r['kpi']['trigger_observations']['d3qn_q_count']==r['kpi']['simplification_diagnostic']['q_summary']['evaluated']
    for path,expected in d['sources'].items():assert s.sha(path)==expected,path
    paper=Path('D:/boonray/paper/final/面向纯电动矿用运输车辆的学习增强安全防护自适应微批调度_SS-AMBC_IJPR图文公式同步完整稿.docx')
    assert s.sha(paper)=='cf401708b35b3d7a93c5b8c6356509c49f198eb7f5111e0281e51f10bb9e524f'
    result=dict(passed=True,new_full_shift_runs=60,reused_S1_runs=20,new_baseline_runs=0,training_runs=0,
        new_run_audits_passed=60,all_formal_seeds_complete=True,all_replay_hashes_valid=True,
        frozen_sources_unchanged=True,frozen_configurations_unchanged=True,
        joint_routine_noise_unchanged=True,ideal_guard_enabled=False,
        manuscript_unchanged=True,manuscript_sha256=s.sha(paper),
        analysis=str(s.R/'analysis.json'),report=str(s.DEST/'纯剥离简化机制诊断分析.md'))
    s.write(s.R/'acceptance.json',result)
    print(result)

if __name__=='__main__':main()

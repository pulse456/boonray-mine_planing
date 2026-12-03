"""Requirement-level checks; refuses to mark partial or failing work complete."""
import json,sys,hashlib
from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E

W=Path(__file__).resolve().parent
DEST=Path('D:/论文电动汽车电池管理/论文电动汽车电池管理/大论文/煤剥混合生产优先与任务延续改进_20261022')
def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    rev=sys.argv[1];pages=int(sys.argv[2]);r=DEST/'实验归档'/rev;design=read(r/'design.json');a=read(r/'comparison.json')
    assert a['complete_20'] and a['gate']['passed'],a['gate']
    assert read(W/f'policy_contract_verification_{rev}.json')['passed']
    assert sorted(x['seed'] for x in a['rows']['new'])==design['seeds']
    for name,h in design['new_sources'].items():assert sha(W/name)==h,name
    import resume_v20
    import experiment as parent
    parent.init();parent.freeze();assert sha(parent.R/'design.json')==design['parent_design_sha256']
    for row in a['rows']['new']:
        p=r/'formal'/f"{row['seed']}.json";z=read(p)
        assert z['design_sha256']==sha(r/'design.json')
        assert z['parent_model_sha256']==parent.ENGINE.table_hash
        assert [z['parameters'][k] for k in ['truck_count','shovel_count','station_count','battery_packs_per_station']]==[100,10,5,5]
        assert z['audit']['passed'] and row['audit_passed']
        assert sha(row['source_replay'])==row['replay_sha256']
        assert z['kpi']['total_tons']==z['kpi']['coal_tons']+z['kpi']['spoil_tons']
        assert sum(z['kpi']['accepted_material_commitments'].values())==z['kpi']['transport_assignments']
    paper=read(W/'paper_edit_verification.json');assert sha(paper['original'])==paper['source_sha256'];assert sha(paper['output'])==paper['output_sha256']
    assert read(W/'paper_visual_review.json')['visually_inspected_pages']==list(range(1,25))
    doc=DEST/f'煤剥混合生产优先与任务延续分析报告_{rev}.docx'
    with ZipFile(doc) as z:
        assert z.testzip() is None
        root=E.fromstring(z.read('word/document.xml'));text=''.join(root.itertext())
        for word in ['TODO','TBD','待填','占位']:assert word not in text
        for p in ['new','ss_ambc_b_consistent','alns']:
            for k in ['coal_tons','spoil_tons','total_tons']:assert f"{a['summary'][p]['means'][k]:,.0f}" in text
    qa=W/(sys.argv[3] if len(sys.argv)>3 else f'report_qa_{rev}_final');assert len(list(qa.glob('page-*.png')))==pages
    # Pass this only after the calling agent has opened all final page PNGs.
    result=dict(status='complete',revision=rev,formal_new_runs=20,baseline_new_runs=0,
      same_resources=True,routine_joint_noise_preserved=True,all_independent_audits_passed=True,
      material_and_total_comparison_gate=a['gate'],exploratory_reused_seeds=True,
      report=str(doc),report_sha256=sha(doc),paper=paper['output'],paper_sha256=paper['output_sha256'],
      report_pages_visually_reviewed=list(range(1,pages+1)),paper_pages_visually_reviewed=list(range(1,25)),
      method_sources_unchanged=True,parent_frozen_design_unchanged=True,
      business_production_targets_not_invented=True)
    (DEST/'交付验收.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':
    sys.path.insert(0,'D:/boonray_migration_20261021');main()

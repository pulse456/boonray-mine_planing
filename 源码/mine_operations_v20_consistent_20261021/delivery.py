"""Final archive and report checks after every rendered page is inspected."""
import argparse,zipfile,xml.etree.ElementTree as ET
import experiment as e

def main():
    p=argparse.ArgumentParser();p.add_argument('--reviewed-pages',required=True,type=int);a=p.parse_args()
    e.init();e.freeze()
    data=e.read(e.R/'analysis.json');runs=e.read(e.R/'completed.json')['runs']
    assert len(runs)==20 and [r['parameters']['seed'] for r in runs]==e.TEST
    assert data['new_formal_runs']==20 and data['old_method_runs']==0
    assert e.read(e.R/'contracts.json')['passed'] and e.read(e.R/'engineering.json')['passed']
    report=e.DEST/'煤剥混合到达感知与持续意向修正版分析报告.docx'
    with zipfile.ZipFile(report) as z:
        assert z.testzip() is None
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        tree=ET.fromstring(z.read('word/document.xml'));text=''.join(t.text or '' for t in tree.findall('.//w:t',ns))
        for g in data['groups'].values():assert f"{g['total_tons']:,.0f}" in text
        assert not any(t in text for t in ['TODO','TBD','待填','占位'])
        for name in ['word/document.xml','word/styles.xml']:assert not ET.fromstring(z.read(name)).findall('.//w:pBdr',ns)
    pages=sorted((e.W/'qa_final').glob('page-*.png'))
    assert len(pages)==a.reviewed_pages and len(pages)>=10
    archive=e.DEST/'新版本实现与冻结协议.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for file in e.W.glob('*'):
            if file.is_file() and file.suffix in ['.py','.md','.zip']:z.write(file,e.W.name+'/'+file.name)
        for name in ['design.json','engineering.json','contracts.json']:z.write(e.R/name,'protocol/'+name)
        for f in [e.INITIAL/'intent_dispatch.py',e.V2/'fair_dispatch.py',e.PREVIOUS/'mixed_dispatch.py',e.SIX/'meta_search.py']:
            z.write(f,'frozen_dependencies/'+f.parent.name+'/'+f.name)
        migration=e.Path('D:/boonray_migration_20261021')
        for name in ['resume_v20.py','completed.json','existing_12_results.json','check_existing_results.ps1']:
            z.write(migration/name,'migration/'+name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    e.write(e.DEST/'交付验收.json',dict(status='complete',resources=[100,10,5,5],
      new_method_formal_runs=20,initial_diagnostic_runs=20,total_new_method_runs=40,
      old_method_runs=0,new_audits_passed=sum(r['audit']['passed'] for r in runs),
      routine_joint_noise_preserved=True,physical_guards_unchanged=True,
      neural_retraining=False,public_coordination_trigger=True,paired_baselines=['V2','ALNS'],
      reused_seed_exploratory=True,report_sha256=e.sha(report),analysis_sha256=e.sha(e.R/'analysis.json'),
      source_zip_sha256=e.sha(archive),pages_visually_reviewed=list(range(1,len(pages)+1)),
      page_sha256={p.name:e.sha(p) for p in pages}))
    record=e.read(e.DEST/'报告构建记录.json');record.update(qa='passed',pages_visually_reviewed=len(pages));e.write(e.DEST/'报告构建记录.json',record)
    print(dict(status='complete',formal_new_runs=20,old_runs=0,pages=len(pages)))

if __name__=='__main__':main()



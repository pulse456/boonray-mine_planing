"""Archive and acknowledge only a completely reviewed final report."""
import argparse
import zipfile
import xml.etree.ElementTree as ET
import experiment as e

def main():
    p=argparse.ArgumentParser();p.add_argument('--reviewed-pages',type=int,required=True);a=p.parse_args()
    e.init();e.freeze()
    data=e.read(e.R/'analysis.json');rows=e.read(e.R/'completed.json')['runs']
    assert len(rows)==20 and [r['parameters']['seed'] for r in rows]==e.TEST
    assert data['new_formal_runs']==20 and data['old_method_runs']==0 and data['all_sources_unchanged']
    report=e.DEST/'煤剥混合公平前瞻与共同日历改进分析报告.docx'
    with zipfile.ZipFile(report) as z:
        assert z.testzip() is None
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        tree=ET.fromstring(z.read('word/document.xml'))
        text=''.join(x.text or '' for x in tree.findall('.//w:t',ns))
        assert all(f"{g['total_tons']:,.0f}" in text for g in data['groups'].values())
        assert not any(token in text for token in ['TODO','TBD','待填','占位'])
        assert not tree.findall('.//w:pBdr',ns)
        # python-docx's stock template includes an unused IntenseQuote border.
        # Check active paragraph styles (including inherited styles), not unused defaults.
        styles=ET.fromstring(z.read('word/styles.xml'))
        key='{'+ns['w']+'}'
        by_id={s.get(key+'styleId'):s for s in styles.findall('w:style',ns)}
        active={'Normal'}|{s.get(key+'val') for s in tree.findall('.//w:pStyle',ns)}
        pending=list(active)
        while pending:
            style=by_id.get(pending.pop())
            if style is None:continue
            assert not style.findall('.//w:pBdr',ns)
            parent=style.find('w:basedOn',ns)
            if parent is not None and parent.get(key+'val') not in active:
                active.add(parent.get(key+'val'));pending.append(parent.get(key+'val'))
    pages=list((e.W/'qa_v2').glob('page-*.png'))
    assert len(pages)==a.reviewed_pages and len(pages)>=11
    archive=e.DEST/'新版本实现与冻结协议.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for f in e.W.glob('*'):
            if f.is_file() and f.suffix in ['.py','.md']:z.write(f,e.W.name+'/'+f.name)
        for name in ['design.json','engineering.json']:z.write(e.R/name,'protocol/'+name)
        for f in [e.PREVIOUS/'mixed_dispatch.py',e.SIX/'meta_search.py']:
            z.write(f,'frozen_dependencies/'+f.parent.name+'/'+f.name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    e.write(e.DEST/'交付验收.json',dict(status='complete',new_method_formal_runs=20,old_method_runs=0,
       new_audits_passed=sum(r['audit']['passed'] for r in rows),resources=[100,10,5,5],
       routine_joint_noise_preserved=True,physical_guards_unchanged=True,neural_retraining=False,
       paired_baselines=['V1','original B','ALNS'],immediate_mcf_unpaired=True,
       reused_seed_exploratory=True,report_sha256=e.sha(report),analysis_sha256=e.sha(e.R/'analysis.json'),
       source_zip_sha256=e.sha(archive),pages_visually_reviewed=list(range(1,len(pages)+1)),
       page_sha256={f.name:e.sha(f) for f in pages}))
    record=e.read(e.DEST/'报告构建记录.json');record.update(qa='passed',pages_visually_reviewed=len(pages))
    e.write(e.DEST/'报告构建记录.json',record)
    print(dict(status='complete',formal_new_runs=20,old_runs=0,pages=len(pages),report=str(report)))

if __name__=='__main__':main()

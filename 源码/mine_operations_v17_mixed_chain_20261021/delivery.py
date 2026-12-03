"""Record delivery after complete visual review; never launch simulations."""
import argparse
import zipfile
import xml.etree.ElementTree as ET
import experiment as e

def main():
    p=argparse.ArgumentParser();p.add_argument('--reviewed-pages',type=int,required=True);a=p.parse_args()
    e.init();e.freeze()
    d=e.read(e.R/'analysis.json');rows=e.read(e.R/'completed.json')['runs']
    assert len(rows)==20 and [r['parameters']['seed'] for r in rows]==e.TEST
    assert all(r['audit']['passed'] for r in rows)
    assert d['baseline_sources_unchanged'] and d['wait_followup_actions']=={'return':2000}
    report=e.DEST/'煤剥混合任务链感知调度改进分析报告.docx'
    with zipfile.ZipFile(report) as z:
        assert z.testzip() is None
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        root=ET.fromstring(z.read('word/document.xml'))
        text=''.join(t.text or '' for t in root.findall('.//w:t',ns))
        for g in d['groups'].values():assert format(g['total_tons'],',.0f') in text
        assert all(token not in text for token in ['TODO','TBD','待填','占位'])
    archive=e.DEST/'新方法实现与冻结说明.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for file in e.W.glob('*'):
            if file.is_file() and file.suffix in ['.py','.md']:z.write(file,e.W.name+'/'+file.name)
        for name in ['design.json','engineering.json']:
            z.write(e.R/name,'protocol/'+name)
    pages=sorted((e.W/'qa_final').glob('page-*.png'))
    assert len(pages)==a.reviewed_pages==9
    assert all(f.stat().st_size>10000 for f in pages)
    e.write(e.DEST/'交付验收.json',dict(status='complete',formal_new_runs=20,old_method_runs=0,
       new_audits_passed=20,resources=[100,10,5,5],all_routine_noise_retained=True,
       safety_guards_unchanged=True,neural_weights_retrained=False,
       paired_baselines=['original SS-AMBC-B','ALNS'],historical_unpaired_baseline='immediate MCF',
       analysis_sha256=e.sha(e.R/'analysis.json'),report_sha256=e.sha(report),
       source_zip_sha256=e.sha(archive),pages_visually_reviewed=list(range(1,10)),
       page_sha256={f.name:e.sha(f) for f in pages}))
    record=e.read(e.DEST/'报告构建记录.json');record.update(qa='passed',pages_visually_reviewed=9)
    e.write(e.DEST/'报告构建记录.json',record)
    print({'status':'complete','new_runs':20,'old_runs':0,'report':str(report),'pages':9})

if __name__=='__main__':main()

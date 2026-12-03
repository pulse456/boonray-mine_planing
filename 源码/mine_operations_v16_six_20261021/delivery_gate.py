"""Record delivery only after an operator has reviewed every rendered page."""
import argparse
import hashlib
import xml.etree.ElementTree as ET
import zipfile
import study as s


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--reviewed-pages',type=int,required=True)
    args=parser.parse_args()
    dest=s.R.parent
    report=dest/'常态联合波动下六策略比较分析报告.docx'
    archive=dest/'六策略实现与冻结协议.zip'
    data=s.read(s.R/'analysis.json')
    assert data['test_runs']==240 and data['verification']['audit_passed']==240
    with zipfile.ZipFile(report) as z:
        assert z.testzip() is None
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        root=ET.fromstring(z.read('word/document.xml'))
        texts=''.join(t.text or '' for t in root.findall('.//w:t',ns))
        for case in data['cases'].values():
            for g in case['groups'].values():
                assert format(g['total_tons'],',.0f') in texts
        assert not any(x in texts for x in ['TODO','TBD','待填','占位'])
        for member in ['word/document.xml','word/styles.xml']:
            assert not ET.fromstring(z.read(member)).findall('.//w:pBdr',ns)
    pages=list((s.W/'qa_v3').glob('page-*.png'))
    assert args.reviewed_pages==len(pages)==15
    assert all(p.stat().st_size>10000 for p in pages)
    # This delivery helper was added after authoring, without changing the DOCX.
    name=s.W.name+'/delivery_gate.py'
    with zipfile.ZipFile(archive,'a',compression=zipfile.ZIP_DEFLATED) as z:
        if name not in z.namelist():z.write(s.W/'delivery_gate.py',name)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert all(hashlib.sha256(z.read(s.W.name+'/'+p.name)).hexdigest()==s.sha(p)
                   for p in s.W.glob('*.py'))
    record={'status':'complete','formal_runs':240,'independent_audit_passed':240,
        'formal_meta_budget':512,'report':str(report),'report_sha256':s.sha(report),
        'pages_rendered':15,'pages_visually_inspected':list(range(1,16)),
        'render_directory':str(s.W/'qa_v3'),
        'page_sha256':{p.name:s.sha(p) for p in pages},
        'source_archive':str(archive),'source_archive_sha256':s.sha(archive),
        'analysis_sha256':s.sha(s.R/'analysis.json'),'verification':data['verification']}
    s.write(dest/'报告交付验收.json',record)
    previous=s.read(dest/'报告已生成待渲染.json')
    previous.update(qa_status='passed',inspected_pages=15,sha256=s.sha(report))
    s.write(dest/'报告已生成待渲染.json',previous)
    print({'status':'complete','runs':240,'audits':240,'reviewed_pages':15,
           'report_sha256':s.sha(report)},flush=True)


if __name__=='__main__':main()

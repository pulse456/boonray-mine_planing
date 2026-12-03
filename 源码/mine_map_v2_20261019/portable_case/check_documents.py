"""Structural and rendered-document gates; visual signoff is explicit."""
from pathlib import Path
from collections import Counter
import argparse, hashlib, json, re
from docx import Document
from docx.oxml.ns import qn
from pypdf import PdfReader
W=Path(__file__).resolve().parent

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def inspect(path,qa):
    d=Document(path);root=d.element
    names=[e.get(qn('w:name')) for e in root.xpath('.//w:bookmarkStart')]
    duplicates=[n for n,c in Counter(names).items() if c>1]
    instructions=[e.get(qn('w:instr'),'') for e in root.xpath('.//w:fldSimple')]+[e.text or '' for e in root.xpath('.//w:instrText')]
    targets=[m.group(1) for s in instructions for m in re.finditer(r'(?<!PAGE)\b(?:REF|PAGEREF)\s+([^\s\\]+)',s)]
    missing=sorted(set(targets)-set(names))
    assert not duplicates,('duplicate_bookmarks',duplicates)
    assert not missing,('missing_field_targets',missing)
    starts=Counter(e.get(qn('w:id')) for e in root.xpath('.//w:bookmarkStart'))
    ends=Counter(e.get(qn('w:id')) for e in root.xpath('.//w:bookmarkEnd'))
    assert starts==ends,('bookmark_pairs',starts-ends,ends-starts)
    pdf=next(qa.glob('*.pdf'));pages=PdfReader(pdf).pages
    pngs=list(qa.glob('page-*.png'));assert len(pngs)==len(pages)
    errors=['错误!未找到引用源','错误！未找到引用源','Error! Reference source not found','Error! Bookmark not defined','MERGEFORMAT','�']
    rendered='\n'.join(p.extract_text() for p in pages)
    assert not [x for x in errors if x in rendered],('rendered_field_error',[x for x in errors if x in rendered])
    return {'path':str(path),'sha256':sha(path),'pages':len(pages),'native_equations':len(root.xpath('.//m:oMath')),'tables':len(d.tables),'pictures':len(d.inline_shapes),'reference_fields':len(targets),'missing_targets':missing,'duplicate_bookmarks':duplicates,'all_pages_rendered':True}

def main():
    p=argparse.ArgumentParser();p.add_argument('--visual-reviewed',action='store_true');a=p.parse_args()
    outputs=sorted((W/'delivery').glob('*.docx'));assert len(outputs)==2
    reports=[]
    for f in outputs:
        qa=W/('qa_thesis' if '修订稿' in f.name else 'qa_report_v4')
        reports.append(inspect(f,qa))
    audit=json.loads((W/'results/thesis_revision_audit.json').read_text(encoding='utf-8'))
    thesis=next(f for f in outputs if '修订稿' in f.name)
    source=Document(W/'inputs/thesis_source.docx');final=Document(thesis)
    def chapter1(d):
        out=[];active=False
        for p in d.paragraphs:
            if p.style.name=='Heading 1' and '第一章' in p.text:active=True
            elif active and p.style.name=='Heading 1':break
            if active:out.append(p.text)
        return out
    assert chapter1(source)==chapter1(final),'chapter_1_changed'
    audit['output_sha256']=sha(thesis)
    (W/'results/thesis_revision_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    report={'passed':bool(a.visual_reviewed),'visual_review_of_every_rendered_page':bool(a.visual_reviewed),'chapter_1_preserved':True,'documents':reports}
    (W/'results/document_quality_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()

"""Refresh native PAGEREF caches from the packaged-renderer PDF."""
from pathlib import Path
import json,re
from docx import Document
from docx.oxml.ns import qn
from pypdf import PdfReader
from docx.shared import Cm
from docx.enum.text import WD_TAB_ALIGNMENT,WD_TAB_LEADER
W=Path(__file__).resolve().parent
def norm(s):return re.sub(r'\s+','',s).replace('．','.').replace('−','-')
def main():
    path=next((W/'delivery').glob('*修订稿*.docx'));d=Document(path)
    pdf=PdfReader(next((W/'qa_thesis').glob('*.pdf'))).pages
    page_text=[norm(p.extract_text()) for p in pdf]
    # Ignore all contents pages and search only after the actual first chapter begins.
    candidates=[i for i,p in enumerate(pdf) if '1.1研究背景与意义' in norm(p.extract_text()) and len(p.extract_text())>500]
    assert candidates,'first chapter page not identified'
    start=candidates[-1]
    lookup={};last=start
    for p in d.paragraphs:
        names=[b.get(qn('w:name')) for b in p._p.xpath('.//w:bookmarkStart') if b.get(qn('w:name'),'').startswith('MigrationHeading')]
        if not names:continue
        text=norm(p.text)
        hits=[i for i in range(last,len(pdf)) if text in page_text[i]]
        if not hits:raise ValueError(('heading_not_in_pdf',p.text,last+1))
        last=hits[0];lookup[names[0]]=last+1
    changed=0
    for p in d.paragraphs:
        if p._p.xpath('.//w:fldSimple[contains(@w:instr,"PAGEREF MigrationHeading")]'):
            p.paragraph_format.tab_stops.clear_all()
            p.paragraph_format.tab_stops.add_tab_stop(Cm(15.5),WD_TAB_ALIGNMENT.RIGHT,WD_TAB_LEADER.DOTS)
    for f in d.element.xpath('.//w:fldSimple'):
        m=re.search(r'PAGEREF\s+(MigrationHeading\d+)',f.get(qn('w:instr'),''))
        if m:
            val=str(lookup[m.group(1)])
            for t in f.iter(qn('w:t')):
                if t.text!=val:changed+=1;t.text=val
    d.save(path)
    (W/'results/toc_page_map.json').write_text(json.dumps({'pages':len(pdf),'entries':lookup,'cache_updates':changed},indent=2),encoding='utf-8')
    print(json.dumps({'entries':len(lookup),'cache_updates':changed,'pages':len(pdf)}))
if __name__=='__main__':main()

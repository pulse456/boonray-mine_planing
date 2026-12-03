"""Repair accent bases in editable math and clarify one historical timing reference."""
from pathlib import Path
import hashlib,json,re
from docx import Document
from docx.oxml.ns import qn
from sync_thesis import NATIVE
from sync_thesis import replace_figure
W=Path(__file__).resolve().parent
def main():
    path=next((W/'delivery').glob('*修订稿*.docx'));d=Document(path);ps=d.paragraphs;fixed=[]
    for i,p in enumerate(ps[:-1]):
        maths=p._p.xpath('.//m:oMath')
        if not maths or not ps[i+1].text.startswith('LaTeX：'):continue
        text=ps[i+1].text
        m=re.search(r'\$(.*)\$',text)
        if not m:continue
        tex=m.group(1)
        normalized=re.sub(r'\\(hat|bar|tilde)\s+([A-Za-z])',lambda m:'\\'+m.group(1)+'{'+m.group(2)+'}',tex)
        if normalized!=tex:
            maths[0].getparent().replace(maths[0],NATIVE(normalized));fixed.append(i)
    current_results=False
    for p in ps:
        if p.style.name.startswith('Heading') and p.text.startswith('5.5 '):current_results=True
        if not current_results and '正常确认中' in p.text and '原场景正常确认中' not in p.text:
            for r in p.runs:
                value=r.text.replace('正常确认中','原场景中')
                if value!=r.text:r.text=value
        if any(b.get(qn('w:name')) in ['Table5_6','Figure5_3'] for b in p._p.xpath('.//w:bookmarkStart')):
            for r in p.runs:
                value=r.text.replace('B1','扩展矿区').replace('配对产量','配对运输量').replace('班次产量','班次总运输量')
                if value!=r.text:r.text=value
        for r in p.runs:
            value=r.text.replace('完成量、物料构成及审计情况见','运输完成量及审计情况见')
            if value!=r.text:r.text=value
        for b in p._p.xpath('.//w:bookmarkStart'):
            name=b.get(qn('w:name'),'')
            if re.fullmatch(r'Eq\d+_\d+',name):
                label='（'+name[2:].replace('_','-')+'）'
                for t in p._p.iter(qn('w:t')):
                    if re.search(r'（\d+-\d+）',t.text or ''):t.text=re.sub(r'（\d+-\d+）',label,t.text)
                    elif re.fullmatch(r'\d+-\d+',t.text or ''):t.text=name[2:].replace('_','-')
    def label(instr):
        m=re.search(r'\bREF\s+Eq(\d+_\d+)\b',instr)
        return '（'+m.group(1).replace('_','-')+'）' if m else None
    for f in d.element.xpath('.//w:fldSimple'):
        value=label(f.get(qn('w:instr'),''))
        if value:
            for t in f.iter(qn('w:t')):t.text=value
    for p in ps:
        instr='';cache=False;value=None
        for x in p._p.iter():
            if x.tag==qn('w:fldChar'):
                typ=x.get(qn('w:fldCharType'))
                if typ=='begin':instr='';cache=False;value=None
                elif typ=='separate':value=label(instr);cache=True
                elif typ=='end':cache=False;value=None
            elif x.tag==qn('w:instrText'):instr+=x.text or ''
            elif x.tag==qn('w:t') and cache and value:x.text=value
    for i,p in enumerate(ps):
        if any(b.get(qn('w:name'))=='Figure6_3' for b in p._p.xpath('.//w:bookmarkStart')):
            replace_figure(ps[i-1],W/'figures/software_map.jpg')
    d.save(path)
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (W/'qa_thesis').glob('page-*.png')}
    (W/'results/math_polish_audit.json').write_text(json.dumps({'accent_formula_paragraphs':fixed,'prior_page_png_sha256':hashes},indent=2),encoding='utf-8')
    print(json.dumps({'accent_formula_count':len(fixed)}))
if __name__=='__main__':main()

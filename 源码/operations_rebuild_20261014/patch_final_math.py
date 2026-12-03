from pathlib import Path
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import json,re
W=Path(__file__).resolve().parent
source=(W/'build_thesis.py').read_text(encoding='utf8')
part='def texrun'+source.split('def texrun',1)[1].split('def equation',1)[0]
exec(part,globals())
path=next((W/'delivery').glob('*七章重构稿*.docx'));d=Document(path)
bank=json.loads((W/'results/thesis_build_audit.json').read_text(encoding='utf8'))['equations']
for p in d.paragraphs:
    if re.match(r'^\[\d+\]',p.text):
        for t in p._p.xpath('.//w:t'):
            if t.text:t.text=t.text.replace('11(6},','11(6).').replace('\\&','&')
    for key in ['3-1','3-2','3-5','3-10','3-11']:
        if p._p.xpath('.//m:oMath') and f'（{key}）' in p.text:
            old=p._p.xpath('.//m:oMath')[0];old.getparent().replace(old,native(bank[key]))
    if '清空机制的训练、选择与确认协议在第四章介绍' in p.text:
        for t in p._p.xpath('.//w:t'):
            if t.text:t.text=t.text.replace('协议在第四章介绍','协议在第五章介绍')
for i,p in enumerate(d.paragraphs):
    if p.text.startswith('图5-1 ') or p.text.startswith('图 5-1 '):
        picture=d.paragraphs[i-1]
        rid,_=d.part.get_or_add_image(str(W/'figures/dispatch_flow.png'))
        for z in picture._p.xpath('.//a:blip'):z.set(qn('r:embed'),rid)
    if p.text.startswith('图6-2 ') or p.text.startswith('图 6-2 '):
        picture=d.paragraphs[i-1]
        rid,_=d.part.get_or_add_image(str(W/'figures/software_overview.png'))
        for z in picture._p.xpath('.//a:blip'):z.set(qn('r:embed'),rid)
d.save(path)
print('Five native formulas corrected; chapter transition corrected; existing fields retained.')

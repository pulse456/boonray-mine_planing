from pathlib import Path
from docx import Document
from docx.oxml.ns import qn
import json,re

W=Path(__file__).resolve().parent;ROOT=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文')
materials={}
for name,key in [('第五章 纯电矿用运输系统建模与健康感知能量约束_109修订稿.docx','old5'),
                 ('第六章 安全防护自适应微批调度及系统验证_重构稿.docx','old6'),
                 ('第二章 相关理论与总体研究框架_109修订稿.docx','old2'),
                 ('面向纯电动矿用运输系统的电池健康评估与安全调度优化研究109.docx','full')]:
    d=Document(ROOT/name)
    materials[key]={'path':str(ROOT/name),'paragraphs':[{'index':i,'text':p.text,'style':p.style.name,
                      'math':bool(p._p.xpath('.//m:oMath')),'picture':bool(p._p.xpath('.//a:blip'))} for i,p in enumerate(d.paragraphs)],
                    'tables':[[[c.text for c in r.cells] for r in t.rows] for t in d.tables]}
refs={}
for p in materials['full']['paragraphs']:
    m=re.match(r'\s*\[(\d+)\]\s*(.*)',p['text'],re.S)
    if m and len(m.group(2))>70 and any(k in m.group(2) for k in ['[J]','[D]','[C]','[Z]']):refs[m.group(1)]=m.group(2).replace('\t',' ').strip()
materials['references']=refs
(W/'document_material.json').write_text(json.dumps(materials,ensure_ascii=False,indent=2),encoding='utf8')
# Plain source-reading material, not final text.
for key in ['old5','old6','old2']:
    (W/(key+'_reading.txt')).write_text('\n'.join(f"{p['index']} [{p['style']}] {p['text']}" for p in materials[key]['paragraphs']),encoding='utf8')
print(json.dumps({'references':len(refs),'source_chapters':3},ensure_ascii=False))

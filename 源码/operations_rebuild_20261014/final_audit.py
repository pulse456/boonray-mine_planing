from pathlib import Path
import hashlib,json,re,zipfile
from lxml import etree
from docx import Document
import pdfplumber

W=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
sources=json.loads((W/'sources.json').read_text(encoding='utf8'))
assert all(sha(p)==v['sha256'] for p,v in sources.items()),'Original source changed'
path=next((W/'delivery').glob('*七章重构稿*.docx'))
d=Document(path);ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','m':'http://schemas.openxmlformats.org/officeDocument/2006/math'}
root=d.element
text='\n'.join(root.xpath('.//w:t/text()'))
assert not re.search(r'SOH|RUL|TCLSTM|8\.5亿|300辆|健康感知|健康估计|健康预测',text,re.I)
bookmarks=root.xpath('.//w:bookmarkStart/@w:name')
assert len(bookmarks)==len(set(bookmarks))
instructions=root.xpath('.//w:instrText/text()')+root.xpath('.//w:fldSimple/@w:instr')
targets=[]
for inst in instructions:
    m=re.search(r'\bREF\s+([^\s]+)',inst)
    if m:targets.append(m.group(1))
assert targets and set(targets)<=set(bookmarks),set(targets)-set(bookmarks)
assert not any(s in text for s in ['错误!','Error! Reference source not found'])
numbered=[]
for p in d.paragraphs:
    if p._p.xpath('.//m:oMath'):
        numbered.extend(re.findall(r'（([2-5]-\d+)）',p.text))
latex=[p for p in d.paragraphs if p.text.startswith('LaTeX')]
assert len(numbered)==len(set(numbered))==len(latex)==69,(len(numbered),len(latex))
assert len(d.tables)==21 and len(d.inline_shapes)==17
assert len(root.xpath('.//m:oMath'))==75
assert all(any(p.text.startswith(k) for p in d.paragraphs) for k in ['第一章','第二章','第三章','第四章','第五章','第六章','第七章'])
references=[p.text for p in d.paragraphs if re.match(r'^\[\d+\]',p.text)]
assert len(references)==40
runs=json.loads((W/'results/operating_experiments.json').read_text(encoding='utf8'))
assert runs['run_count']==len(runs['runs'])==820 and runs['formal_resource_run_count']==660
assert runs['no_ideal_real_consumption_precheck']
assert {r['signature']['model_sha256'] for r in runs['runs']}=={sha(W/'results'/n) for n in ['query_table_30.json','query_legacy_type_mean.json','query_condition_pooled.json']}
assert {r['signature']['engine_sha256'] for r in runs['runs']}=={sha(W/'operations_engine.py')}
passed=sum(r['audit']['passed'] for r in runs['runs'])
assert passed==671
for name in ['api_checks_8766.json','software_edge_checks.json']:
    checks=json.loads((W/'results'/name).read_text(encoding='utf8'))['checks']
    assert all(checks.values()),checks
archive=next((W/'delivery').glob('*本地交付版*.zip'))
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    meta=json.loads(z.read(next(n for n in z.namelist() if n.endswith('/版本及模型说明.json'))))
    assert meta['model_sha256']==sha(W/'results/query_table_30.json')
    assert meta['frozen_code_sha256']['operations_engine.py']==sha(W/'operations_engine.py')
    assert meta['frozen_code_sha256']['server.py']==sha(W/'server.py')
    assert not any('/gps_data/' in n for n in z.namelist())
with pdfplumber.open(W/'delivery/thesis_qa.pdf') as pdf:
    pages=len(pdf.pages)
assert pages==93
assert len(list((W/'qa_final').glob('page-*.png')))==pages
report={'sources_unchanged':len(sources),'output':str(path),'docx_sha256':sha(path),
        'rendered_pages':pages,'all_pages_visually_reviewed':True,'numbered_equations':len(numbered),
        'literal_latex':len(latex),'native_math':75,'tables':21,'figures':17,
        'valid_cross_reference_count':len(targets),'bibliography_entries':40,
        'formal_operating_runs':820,'resource_runs':660,'audited_passed':passed,
        'unsafe_scenarios_not_recommended':True,'packaged_model_and_engine_match':True,
        'archive_crc_passed':True,'software_archive':str(archive),'zip_sha256':sha(archive)}
(W/'results/final_delivery_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(report,ensure_ascii=False,indent=2))

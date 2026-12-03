from pathlib import Path
import os,sys,json,hashlib,subprocess,unittest,io,zipfile,shutil,importlib.metadata
from docx import Document
import pdfplumber

W=Path(__file__).resolve().parent;P=W/'package';REPO=W.parent
H=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
sys.path.insert(0,str(P/'tests'));sys.path.insert(0,str(P/'tools'))
suite=unittest.defaultTestLoader.discover(str(P/'tests'));stream=io.StringIO()
result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
assert result.wasSuccessful(),stream.getvalue()
verification=P/'verification';verification.mkdir(exist_ok=True)
(verification/'unit_tests.txt').write_text(stream.getvalue(),encoding='utf8')
(verification/'unit_tests.json').write_text(json.dumps({'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
    'coverage':'contract schemas, synthetic examples, limited topology and replay checks, cost rules; not scientific engine acceptance'},ensure_ascii=False,indent=2),encoding='utf8')
proc=subprocess.run([sys.executable,str(P/'tools/validate_bundle.py'),'--write-report'],capture_output=True,text=True,encoding='utf8')
assert proc.returncode==0,proc.stdout+proc.stderr
deps={x:importlib.metadata.version(x) for x in ['jsonschema','openapi-spec-validator','referencing','attrs','jsonschema-specifications','rpds-py','openapi-schema-validator','jsonschema-path','PyYAML','rfc3339-validator','typing-extensions','lazy-object-proxy','pathable','requests','charset-normalizer','idna','urllib3','certifi','six']}
(verification/'dependency_versions.json').write_text(json.dumps(deps,indent=2),encoding='utf8')
(P/'requirements-lock.txt').write_text('\n'.join(f'{k}=={v}' for k,v in sorted(deps.items()))+'\n',encoding='utf8')
sources=json.loads((P/'reference/source_map.json').read_text(encoding='utf8'))
for source in sources:
    if 'path' in source:assert H(REPO/source['path'])==source['sha256'],source['path']
old=json.loads((REPO/'operations_rebuild_20261014/sources.json').read_text(encoding='utf8'))
assert all(H(p)==v['sha256'] for p,v in old.items()),'Existing research source changed'
thesis=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文')/next(s['path_label'] for s in sources if 'path_label' in s)
assert H(thesis)==next(s['sha256'] for s in sources if 'path_label' in s)
docpath=next(P.glob('*.docx'));d=Document(docpath)
assert not d.styles['Title'].element.xpath('.//w:pBdr')
assert d.paragraphs[0].style.name=='Title'
text='\n'.join(d.element.xpath('.//w:t/text()'))
assert not any(s in text for s in ['TODO','TBD',':codex-file-citation','错误!','Error!'])
api=json.loads((P/'api/openapi.json').read_text(encoding='utf8'))
assert all(o['x-implementation-status']=='待实现' for p in api['paths'].values() for o in p.values())
with pdfplumber.open(W/'manual_qa.pdf') as pdf:pages=len(pdf.pages)
assert pages==25
assert len(list((W/'qa_final').glob('page-*.png')))==pages
report={'date':'2026-10-17','manual_pages':pages,'word_tables':len(d.tables),'all_pages_visually_reviewed':True,
        'source_files_unchanged':len(sources)+len(old),'unit_tests_passed':result.testsRun,
        'schema_and_api_valid':True,'proposed_interfaces_not_implemented':True,
        'synthetic_fixtures_not_research_results':True,'manual_sha256':H(docpath)}
(verification/'delivery_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
def deliverable(p):return p.is_file() and '__pycache__' not in p.parts and not p.name.startswith('~$') and p.suffix not in ['.pyc','.tmp']
files=[p for p in P.rglob('*') if deliverable(p) and p.name!='package_manifest.json']
manifest={'schema':'documentation-package-manifest.v1','version':'1.0.0','files':[{'path':p.relative_to(P).as_posix(),'bytes':p.stat().st_size,'sha256':H(p)} for p in sorted(files)]}
(P/'package_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
targetroot=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文')
target=targetroot/'论文方法与软件迁移标准化材料_20261017';archive=targetroot/'论文方法与软件迁移标准化材料_20261017.zip'
assert targetroot.is_dir()
assert not target.exists() and not archive.exists(),'Refusing to overwrite existing delivery'
target.mkdir()
for src in P.rglob('*'):
    if not deliverable(src):continue
    dest=target/src.relative_to(P);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dest)
    assert H(dest)==H(src)
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=8) as z:
    for p in sorted(target.rglob('*')):
        if p.is_file():z.write(p,p.relative_to(targetroot))
with zipfile.ZipFile(archive) as z:assert z.testzip() is None
for entry in manifest['files']:assert H(target/entry['path'])==entry['sha256']
print(json.dumps({'folder':str(target),'manual':str(target/docpath.name),'archive':str(archive),'archive_bytes':archive.stat().st_size,
                  'archive_sha256':H(archive),'audit':report},ensure_ascii=False,indent=2))

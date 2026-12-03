from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import urllib.request,json,hashlib
from pypdf import PdfReader
P=Path(__file__).resolve().parent/'sources'
urls={
 'WEVJ_2025_profiles.pdf':'https://publications.rwth-aachen.de/record/1008719/files/1008719.pdf',
 'MiningTechnology_2026_fuel.pdf':'https://sage.cnpereading.com/storage/sage/journal/article/MTG/2026/MTG_2026_10.1177_25726668261449728/unzip/10.1177_25726668261449728.pdf',
 'Mistra_2026_forward_machine_size.pdf':'https://www.mistradigitalforest.se/wp-content/uploads/2026/03/d134.pdf'}
def get(item):
 name,url=item;file=P/name
 try:
  if not file.exists():
   req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'})
   with urllib.request.urlopen(req,timeout=40) as r:raw=r.read()
   assert raw.startswith(b'%PDF');file.write_bytes(raw)
  r=PdfReader(str(file));texts=[p.extract_text() or '' for p in r.pages]
  (P/(file.stem+'.txt')).write_text('\n\n'.join(f'PAGE {i+1}\n{t}' for i,t in enumerate(texts)),encoding='utf8')
  report={'name':name,'url':url,'pages':len(r.pages),'bytes':file.stat().st_size,'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'figure_pages':[i+1 for i,t in enumerate(texts) if 'Figure' in t or 'Fig.' in t],'status':'downloaded_and_text_extracted'}
 except Exception as e:report={'name':name,'url':url,'status':'failed','error':str(e)}
 print(json.dumps(report),flush=True);return report
with ThreadPoolExecutor(max_workers=3) as pool:reports=list(pool.map(get,urls.items()))
(P/'additional_reference_audit.json').write_text(json.dumps(reports,indent=2),encoding='utf8')

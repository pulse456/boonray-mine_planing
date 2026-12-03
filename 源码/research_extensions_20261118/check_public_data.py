from pathlib import Path
import urllib.request,json,hashlib
from concurrent.futures import ThreadPoolExecutor
from openpyxl import load_workbook

P=Path(__file__).resolve().parent;S=P/'sources';D=P/'public_data';D.mkdir(exist_ok=True)
files=json.loads((S/'mendeley_files.json').read_text(encoding='utf8'))
def fetch(f):
 path=D/f['filename'];info=f['content_details']
 if not path.exists():
  req=urllib.request.Request(info['download_url'],headers={'User-Agent':'Mozilla/5.0'})
  path.write_bytes(urllib.request.urlopen(req,timeout=60).read())
 assert hashlib.sha256(path.read_bytes()).hexdigest()==info['sha256_hash'],path
 return path
paths=list(ThreadPoolExecutor(3).map(fetch,files))
report={'doi':'10.17632/v3pv2ys3rz.1','license':'CC BY 4.0','files':[]}
for path in paths:
 entry={'filename':path.name,'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
 if path.suffix=='.xlsx':
  wb=load_workbook(path,read_only=True,data_only=True);sheets=[]
  for ws in wb:
   sample=[]
   for i,row in enumerate(ws.iter_rows(values_only=True)):
    if i>=8:break
    sample.append([v.isoformat() if hasattr(v,'isoformat') else v for v in row])
   sheets.append({'name':ws.title,'max_row':ws.max_row,'max_column':ws.max_column,'first_rows':sample})
  entry['sheets']=sheets;wb.close()
 report['files'].append(entry)
(P/'public_payload_dataset_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf8')
print(json.dumps(report,ensure_ascii=False,indent=2,default=str))

u='https://acris.aalto.fi/ws/portalfiles/portal/187842710/Feasibility_and_Benefits_of_Off-Highway_Mining_Trucks_Electrification_for_Different_Mine_Profiles.pdf'
pdf=S/'IEEE_Access_2025_mining_profiles.pdf'
if not pdf.exists():pdf.write_bytes(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=60).read())
print('REFERENCE_PDF',pdf.stat().st_size)

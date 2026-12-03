"""Resume a verified terminal short transfer using public HTTP byte ranges."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
import json,urllib.request,hashlib,time
P=Path(__file__).resolve().parent
rows=json.loads((P/'sources/FORWARD_file_index.json').read_text(encoding='utf8'))
item=next(r for r in rows if '/2023_Marrviken/Machine_signal_data/' in r['name'])
out=P/'public_data/FORWARD_marrviken_machine_signals.csv';partial=out.with_suffix('.csv.partial')
expected=int(item['contentSize'])
if out.exists():
 assert hashlib.sha256(out.read_bytes()).hexdigest()==item['sha256'];print('already complete');raise SystemExit
prefix=partial.stat().st_size;size=8*2**20;folder=P/'public_data/FORWARD_marrviken_chunks';folder.mkdir(exist_ok=True)
jobs=[(a,min(expected,a+size)) for a in range(prefix,expected,size)]
def get(job):
 a,b=job;dest=folder/f'{a}_{b}.part'
 if dest.exists() and dest.stat().st_size==b-a:return dest
 for attempt in range(3):
  try:
   req=urllib.request.Request(item['contentUrl'],headers={'User-Agent':'Mozilla/5.0','Range':f'bytes={a}-{b-1}'})
   with urllib.request.urlopen(req,timeout=55) as response:
    assert response.status==206 and response.headers['Content-Range'].startswith(f'bytes {a}-{b-1}/')
    data=response.read()
   assert len(data)==b-a,(a,len(data),b-a)
   dest.write_bytes(data);return dest
  except Exception:
   if attempt==2:raise
   time.sleep(1+attempt)
total=prefix
with ThreadPoolExecutor(4) as pool:
 for fut in as_completed([pool.submit(get,j) for j in jobs]):
  dest=fut.result();total+=dest.stat().st_size
  print(f'verified ranges {total/1e6:.1f}/{expected/1e6:.1f} MB',flush=True)
assert partial.stat().st_size==prefix
with partial.open('ab') as f:
 for a,b in jobs:f.write((folder/f'{a}_{b}.part').read_bytes())
assert partial.stat().st_size==expected
digest=hashlib.sha256(partial.read_bytes()).hexdigest();assert digest==item['sha256']
partial.replace(out)
(P/'forward_download_marrviken_audit.json').write_text(json.dumps({'source_url':item['contentUrl'],'file':str(out),
 'bytes':expected,'sha256':digest,'checksum_verified':True,'resumed_after_verified_short_transfer_bytes':prefix,
 'range_chunks':len(jobs),'scope':'machine signals only, no video or point clouds','license':'CC BY 4.0'},indent=2),encoding='utf8')
print('marrviken complete and publisher SHA256 verified',flush=True)

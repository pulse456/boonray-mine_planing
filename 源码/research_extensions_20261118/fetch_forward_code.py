from pathlib import Path
import urllib.request,json,hashlib,zipfile
P=Path(__file__).resolve().parent;rows=json.loads((P/'sources/FORWARD_file_index.json').read_text(encoding='utf8'))
r=next(r for r in rows if r['name']=='data/analysis_code.zip');out=P/'sources/FORWARD_analysis_code.zip'
if not out.exists():
 b=urllib.request.urlopen(urllib.request.Request(r['contentUrl'],headers={'User-Agent':'Mozilla/5.0'}),timeout=60).read();out.write_bytes(b)
assert hashlib.sha256(out.read_bytes()).hexdigest()==r['sha256']
with zipfile.ZipFile(out) as z:
 for name in z.namelist():
  if name.endswith(('.py','.md','.txt')):
   t=z.read(name).decode('utf8',errors='replace')
   hits=[line for line in t.splitlines() if any(w in line for w in ['FuelConsumptionCurrent','FuelConsumptionCumulative','GNSSGroundSpeed','Europe/Stockholm','tz_localize','tz_convert','utc=True','timedelta(hours=2)'])]
   if hits:print(name,'\n','\n'.join(hits)[:2500])
print('download and checksum verified; no external code executed')

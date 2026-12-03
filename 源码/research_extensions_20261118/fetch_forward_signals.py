from pathlib import Path
import urllib.request,json,hashlib,time,sys
P=Path(__file__).resolve().parent
rows=json.loads((P/'sources/FORWARD_file_index.json').read_text(encoding='utf8'))
site='marrviken' if '--marrviken' in sys.argv else 'bjorsjo'
directory='/2023_Marrviken/Machine_signal_data/' if site=='marrviken' else '/2024_Bjorsjo/Machine_signal_data/'
item=next(r for r in rows if directory in r['name'])
out=P/f'public_data/FORWARD_{site}_machine_signals.csv';part=out.with_suffix('.csv.partial')
expected=int(item['contentSize'])
if not out.exists():
 req=urllib.request.Request(item['contentUrl'],headers={'User-Agent':'Mozilla/5.0'})
 began=time.time();total=0;next_log=50_000_000
 with urllib.request.urlopen(req,timeout=60) as response,part.open('wb') as f:
  while True:
   b=response.read(2**20)
   if not b:break
   f.write(b);total+=len(b)
   if total>=next_log:print(f'downloaded {total/1e6:.1f}/{expected/1e6:.1f} MB',flush=True);next_log+=50_000_000
 assert total==expected,(total,expected)
 part.replace(out)
actual=hashlib.sha256(out.read_bytes()).hexdigest();assert actual==item['sha256']
report={'file':str(out),'source_url':item['contentUrl'],'bytes':expected,'sha256':actual,'checksum_verified':True,'scope':site+' machine signals only; not full 1.07 TiB dataset','license':'CC BY 4.0'}
(P/f'forward_download_{site}_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
with out.open('r',encoding='utf-8-sig',errors='replace') as f:
 print('HEADER',f.readline()[:6000]);print('FIRST_ROW',f.readline()[:1300])
print('complete',flush=True)

from pathlib import Path
import json,hashlib
from network_research import Network
P=Path(__file__).resolve().parent;out=P/'network_model_manifests';out.mkdir(exist_ok=True)
for mode,length in [('free',300),('ordinary',300),('narrow',100),('narrow',300)]:
 n=Network(mode,length);data={'mode':mode,'narrow_m':length,'edges':[e for e in n.edges.values()],'traffic_roads':[r.__dict__ for r in n.roads],'facilities':list(n.fac.values()),'junctions':sorted(n.junctions),'source_sha256':n.source_sha,'model_source':'new research graph preserves facility nodes embedded in segment graph'}
 f=out/f'{mode}_{length}.json';raw=json.dumps(data,ensure_ascii=False,sort_keys=True).encode()
 if f.exists():assert f.read_bytes()==raw
 else:f.write_bytes(raw)
 print(f.name,hashlib.sha256(raw).hexdigest())

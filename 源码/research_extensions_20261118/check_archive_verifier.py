"""Negative controls for independent archive audit, not production runs."""
from pathlib import Path
from collections import defaultdict
import json,gzip,copy
from verify_network_archive import audit
P=Path(__file__).resolve().parent
source=P/'network_runs/v3/mixed_narrow_300m_q1_n100_s20883001_T1260.json.gz'
with gzip.open(source,'rt',encoding='utf8') as f:original=json.load(f)
checks={'original_archive_passes':audit(source)['passed']};folder=P/'audit_negative_controls';folder.mkdir(exist_ok=True)
def test(name,mutate,wanted):
 d=copy.deepcopy(original);mutate(d);d['fixture_status']='synthetic corruption for audit negative control, not an experimental run';file=folder/(name+'.json.gz')
 with gzip.open(file,'wt',encoding='utf8') as f:json.dump(d,f)
 r=audit(file);assert not r['passed'] and wanted in r['error_counts'],r['error_counts'];checks[name]=True
 (folder/(name+'.audit.json')).write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8')
test('corrupted_soc_rejected',lambda d:d['soc_events'][0].__setitem__('after_soc',d['soc_events'][0]['after_soc']-1),'soc_after')
test('premature_charge_ready_rejected',lambda d:next(z for z in d['pack_events'] if z['delta']==1).__setitem__('time_s',next(z['time_s'] for z in d['pack_events'] if z['delta']==1)-60),'pack_charge_timeline')
test('overweight_vehicle_rejected',lambda d:next(iter(d['vehicles'].values())).__setitem__('q',100),'payload_bound')
def overlap(d):
 manifest=json.loads((P/'network_model_manifests/narrow_300.json').read_text(encoding='utf8'));narrow={r['id'] for r in manifest['traffic_roads'] if r['narrow']};groups=defaultdict(list)
 for z in d['road_events']:
  if z['road'] in narrow:groups[z['road']].append(z)
 for rid,rr in groups.items():
  a=next((z for z in rr if z['direction']=='ab'),None);b=next((z for z in rr if z['direction']=='ba'),None)
  if a and b:b['reserved_s']=a['reserved_s'];b['entry_s']=a['entry_s'];b['exit_s']=max(a['exit_s'],a['entry_s']+1);return
 raise RuntimeError('no opposing narrow movements to corrupt')
test('opposed_narrow_overlap_rejected',overlap,'opposed_narrow_overlap')
report={'scope':'synthetic malformed copies outside the experimental run directory','passed':sum(checks.values()),'checks':checks};(P/'archive_verifier_negative_controls.json').write_text(json.dumps(report,indent=2),encoding='utf8');print(json.dumps(report,indent=2))

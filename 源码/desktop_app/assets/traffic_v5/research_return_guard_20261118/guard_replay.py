"""Standalone serialized-event audit. Does not call the simulator or its audit.

Validates a completed research archive, including intentionally unsuccessful
runs. A failed physical audit remains a recorded result, not an omitted sample.
"""
from pathlib import Path
from collections import defaultdict,Counter
import json,gzip,math,sys,hashlib,bisect
P=Path(__file__).resolve().parent
def audit(file, manifest_file=None):
 with gzip.open(file,'rt',encoding='utf8') as f:d=json.load(f)
 mode=d['traffic_mode'];length=int(d['run_config']['narrow_m']);raw=P/'network_model_manifests'/f'{mode}_{length}.json';m=json.loads((manifest_file or raw).read_text(encoding='utf8'));edges={(e['road'],e['direction']):e for e in m['edges']};roads={r['id']:r for r in m['traffic_roads']};fac={f['id']:f for f in m['facilities']};p=d['parameters'];errors=[];expected=defaultdict(list);traffic=defaultdict(list);pervehicle=defaultdict(list);cross=defaultdict(list)
 def err(kind,**data):errors.append({'kind':kind,**data})
 for z in d['road_events']:
  if z['exit_s'] is None:err('unfinished_road',trip=z['vehicle']);continue
  e=edges[(z['road'],z['direction'])];t=z['free_exit_s']-z['entry_s'];speed=e['length_m']/t;mass=(58+z['payload_t'])*1000;theta=math.atan(e['grade_pct']/100);force=mass*9.81*(p['rolling']*math.cos(theta)+math.sin(theta))+.5*p['air_kg_m3']*p['CdA_m2']*speed*speed;work=force*e['length_m']/3600000
  en=work/p['traction_efficiency'] if work>=0 else -min(-work*p['regen_efficiency'],p['regen_battery_power_kw']*t/3600);delay=z['exit_s']-z['request_s']-t;en+=p['aux_kw']*(t+max(0,delay))/3600
  if delay>=15:en+=.5*mass*speed*speed/3600000/p['traction_efficiency']
  if abs(en-z['applied_energy_kwh'])>1e-6:err('energy_physics',trip=z['vehicle'])
  if force*speed>p['power_kw']*1000*(1+1e-6):err('traction_power',trip=z['vehicle'])
  expected[(z['physical_vehicle'],z['exit_s'],'road:'+z['road'])].append(en)
  traffic[z['road']].append(z);pervehicle[z['physical_vehicle']].append(z)
  if z['conflict_group']:cross[z['conflict_group']].append((z['reserved_s'],z['entry_s']))
 for rid,rows in traffic.items():
  r=roads[rid]
  for direction in ['ab','ba']:
   rr=sorted([z for z in rows if z['direction']==direction],key=lambda z:z['entry_s'])
   for a,b in zip(rr,rr[1:]):
    if b['entry_s']-a['entry_s']<r['headway_s']-1e-6:err('entry_headway',road=rid)
    if b['exit_s']-a['exit_s']<r['headway_s']-1e-6:err('overtaking_or_exit_headway',road=rid)
  for di in (['shared'] if r['narrow'] else ['ab','ba']):
   rr=rows if di=='shared' else [z for z in rows if z['direction']==di];events=[]
   for z in rr:events.extend([(z['reserved_s'],1,z['direction']),(z['exit_s'],-1,z['direction'])])
   count=0;opposed=Counter()
   for _,delta,dir in sorted(events):
    count+=delta;opposed[dir]+=delta
    if count>r['capacity_per_direction'] or count<0:err('road_capacity',road=rid)
    if r['narrow'] and opposed['ab'] and opposed['ba']:err('opposed_narrow_overlap',road=rid)
 for group,rows in cross.items():
  rr=sorted(rows)
  for a,b in zip(rr,rr[1:]):
   if b[0]<a[1]-1e-6:err('intersection_overlap',group=group)
 service=defaultdict(list);pack_expected=Counter();arrival_soc=[]
 for z in d['services']:
  if z['end_s'] is None:err('unfinished_service',resource=z['resource']);continue
  vid=z['vehicle'];fid=z['resource'];service[fid].append(z)
  expected[(vid,z['start_s'],'queue:'+fid)].append(p['aux_kw']*(z['start_s']-z['queue_enter_s'])/3600)
  if not .9*z['base_s']-1e-6<=z['end_s']-z['start_s']<=1.1*z['base_s']+1e-6:err('service_noise_bound',resource=fid)
  if z['kind']!='swapping':expected[(vid,z['end_s'],'service:'+fid)].append(p['aux_kw']*(z['end_s']-z['start_s'])/3600)
  else:
   soc_arrival=z['returned_soc']+p['aux_kw']*(z['start_s']-z['queue_enter_s'])/3600/(p['battery_kwh']/100);arrival_soc.append(soc_arrival)
   if soc_arrival<19-1e-6:err('swap_arrival_soc_reserve',vehicle=vid)
   ready=z['end_s']+4500*(1-z['returned_soc']/100);pack_expected[(fid,round(z['start_s'],6),-1)]+=1;pack_expected[(fid,round(ready,6),1)]+=1
 if arrival_soc and abs(min(arrival_soc)-d['kpi']['min_swap_arrival_soc'])>1e-6:err('arrival_soc_kpi')
 for fid,rows in service.items():
  rr=sorted(rows,key=lambda z:z['start_s'])
  for a,b in zip(rr,rr[1:]):
   if b['start_s']<a['end_s']-1e-6:err('service_overlap',resource=fid)
 supplied=Counter((z['station'],round(z['time_s'],6),z['delta']) for z in d['pack_events'])
 if supplied!=pack_expected:err('pack_charge_timeline')
 inv={fid:p['packs_per_station'] for fid,f in fac.items() if f['type']=='swap_station'}
 for z in d['pack_events']:
  inv[z['station']]+=z['delta']
  if not 0<=inv[z['station']]<=5:err('pack_inventory',station=z['station'])
 for q in d.get('canceled_loading',[]):
  k=(q['vehicle'],q['end_s'],'canceled_queue:'+q['resource'])
  expected[k].append(p['aux_kw']*(q['end_s']-q['enter_s'])/3600)
  if q['end_s']<q['enter_s']:err('canceled_queue_order',vehicle=q['vehicle'])
  history=[z for z in pervehicle[q['vehicle']] if z['exit_s']<=q['enter_s']+1e-7]
  position=edges[(history[-1]['road'],history[-1]['direction'])]['to'] if history else d['vehicles'][q['vehicle']]['home']
  if position!=fac[q['resource']]['node_id']:err('canceled_queue_location',vehicle=q['vehicle'])
 soc={vid:100. for vid in d['vehicles']};energy=0
 for z in d['soc_events']:
  vid=z['vehicle'];before=soc[vid]
  if abs(before-z['before_soc'])>1e-6:err('soc_before',vehicle=vid)
  if z['reason']=='new_full_pack':after=100.
  else:
   key=(vid,z['time_s'],z['reason'])
   if not expected[key]:err('unexplained_energy_event',vehicle=vid);en=z['energy_kwh']
   else:en=expected[key].pop(0)
   if abs(en-z['energy_kwh'])>1e-6:err('energy_ledger',vehicle=vid)
   after=min(100,before-en/8);energy+=(before-after)*8
  if abs(after-z['after_soc'])>1e-6:err('soc_after',vehicle=vid)
  if not -1e-6<=after<=100+1e-6:err('soc_range',vehicle=vid)
  soc[vid]=after
 if any(vals for vals in expected.values()):err('unrecorded_energy_event')
 if abs(energy-d['kpi']['battery_equivalent_kwh'])>1e-4:err('energy_kpi')
 for vid,v in d['vehicles'].items():
  rr=sorted(pervehicle[vid],key=lambda z:z['request_s'])
  position=v['home']
  for z in rr:
   edge=edges[(z['road'],z['direction'])]
   if edge['from']!=position:err('physical_path_continuity',vehicle=vid)
   position=edge['to']
  if v['returned'] and position!=v['home']:err('physical_fixed_home',vehicle=vid)
  exit_times=[z['exit_s'] for z in rr]
  for service_record in (z for z in d['services'] if z['vehicle']==vid):
   i=bisect.bisect_right(exit_times,service_record['queue_enter_s']+1e-7)-1;node=edges[(rr[i]['road'],rr[i]['direction'])]['to'] if i>=0 else v['home']
   if node!=fac[service_record['resource']]['node_id']:err('service_not_at_facility',vehicle=vid)
  for a,b in zip(rr,rr[1:]):
   if b['request_s']<a['exit_s']-1e-6:err('vehicle_travel_overlap',vehicle=vid)
  if not v['returned'] or v['return_time']>d['shift_min']*60:err('return_deadline',vehicle=vid)
  if v['node']!=v['home']:err('wrong_home_position',vehicle=vid)
  if v['returned'] and v['soc']<19-1e-6:err('home_soc_reserve',vehicle=vid)
  if abs(v['soc']-soc[vid])>1e-6:err('final_soc',vehicle=vid)
  if v['q']>87+1e-6 or v['q']>55*p['bulk_density_t_m3'][v['material']]+1e-6:err('payload_bound',vehicle=vid)
 for z in d['completed']:
  if z['material']!=d['vehicles'][z['vehicle']]['material'] or abs(z['tons']-d['vehicles'][z['vehicle']]['q'])>1e-6:err('material_or_payload_accounting')
 tons=sum(z['tons'] for z in d['completed'] if z['time_s']<=d['shift_min']*60)
 if abs(tons-d['kpi']['total_tons'])>1e-6:err('production_kpi')
 for name,h in d['source_sha256'].items():
  if hashlib.sha256((P.parent/'mine_map_v2_20261019/model'/name).read_bytes()).hexdigest()!=h:err('frozen_source_changed',name=name)
 return {'file':str(file),'passed':not errors,'error_counts':dict(Counter(z['kind'] for z in errors)),'errors':errors,'checks_scope':['physical road energy from archived durations','SOC event replay and energy total','station arrival SOC reconstructed from queue and removed pack','lane capacity and opposing exclusion','headway and intersection clearance','physical vehicle travel overlap and path continuity','service location noise and exclusive resources','deterministic charging timeline and pack stock','payload weight and volume','material and production totals','physical fixed-home position deadline and reserve','frozen source SHA256'],'source_result_audit':d['audit']['passed']}
if __name__=='__main__':
 file=Path(sys.argv[1]);r=audit(file);out=P/'network_archive_verification';out.mkdir(exist_ok=True);(out/(file.stem+'.audit.json')).write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps({k:v for k,v in r.items() if k!='errors'},ensure_ascii=False,indent=2))

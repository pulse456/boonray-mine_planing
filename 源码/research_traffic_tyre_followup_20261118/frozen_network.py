"""Exploratory production/traffic coupling in a separate research model.

This is NOT the frozen paper simulator, Basic, ALNS, GA, MCF or SS-AMBC.
The reference controller is fixed before exploration. It does not access
execution event times or service draws. No legacy method is rerun.
"""
from pathlib import Path
from collections import defaultdict,deque,Counter
import json,math,hashlib,heapq,random,gzip,time,argparse,shutil,bisect
from original_traffic import Road,Traffic

P=Path(__file__).resolve().parent;ROOT=P.parent
MODEL=ROOT/'mine_map_v2_20261019/model'
PARAM={'version':'network-research.v3','shift_min':1260,'battery_kwh':800,'curb_t':58,'payload_ceiling_t':87,'box_m3':55,
 'bulk_density_t_m3':{'coal':.9,'spoil':1.8},'rolling':.02,'power_kw':600,'regen_battery_power_kw':400,'traction_efficiency':.9,'regen_efficiency':.6,'aux_kw':8,'CdA_m2':12,'air_kg_m3':1.2,
 'vehicle_length_m':10.535,'standing_gap_m':15,'headway_s':3,'intersection_clear_s':5,'exit_margin_min':60,'forecast_queue_s_per_occupant':10,
 'transport_soc_floor':21.5808,'swap_arrival_soc_floor':19,'home_soc_floor':19,'swap_min':6,'charge_empty_to_full_min':75,'packs_per_station':5,
 'uncertainty':{'contract':'joint-routine.v1 amplitudes; research-road-key.v1 extension','road_execution_uniform':.1,'road_forecast_uniform':.05,'energy_forecast_uniform':.1,'service_triangular':.1,'bucket_min':5,'soc_observation_error':0,'charge_noise':0,'risk_events':[]},
 'cost_cny':{'electricity_per_kwh':.8,'vehicle_per_h':180,'swap_service_excluding_energy':60,'tyre_count_assumed':10,'tyre_price':8000,'tyre_life_h':4000,'other_wear_per_reference_h':20,'wear_mass_exponent':2,'wear_speed_exponent':1,'station_per_h':120,'shovel_per_h':150},
 'source_boundary':['Road grades are expanded-map scenario elevations, not surveyed truth.','Continuous payload response is physics-based scenario, not calibrated DN145 response.','Transferred query supplies target free speeds; no claim of per-road observed speed throughout new map.','87 t is a temporary mass ceiling; box-volume ceiling also applies.','Prices, tyre count, damage exponents, junction rules and narrow zones are scenario parameters.','Five independently charging turnover slots per station; station total power not constrained.','No field profit or new strategy superiority claim.']}

def uniform(seed,*key):
 b=hashlib.sha256(json.dumps([seed,*key],ensure_ascii=False,separators=(',',':')).encode()).digest();return (int.from_bytes(b[:8],'big')+.5)/2**64

class Network:
 def __init__(self,mode='ordinary',narrow_m=300,paired_geometry=False):
  self.mine=json.loads((MODEL/'mine.json').read_text(encoding='utf8'));query=json.loads((MODEL/'query_joint_shrinkage_100.json').read_text(encoding='utf8'))['rows']
  self.fac={f['id']:f for f in self.mine['facilities']};self.node_fac={f['node_id']:f for f in self.mine['facilities']}
  sr={s['segment_id']:s for s in self.mine['segments']};agg=defaultdict(float)
  for r in query:
   if r['truck_type']=='dn145':agg[(sr[r['segment_id']]['road_id'],r['direction'],r['payload_state'])]+=r['travel_time_min']*60
  degrees=Counter();road_segments=defaultdict(list)
  for s in self.mine['segments']:
   degrees[s['from_node']]+=1;degrees[s['to_node']]+=1;road_segments[s['road_id']].append(s)
  self.junctions=set(k for k,v in sorted(degrees.items(),key=lambda kv:(-kv[1],kv[0]))[:5] if v>=3)
  # Explicit sensitivity zones on shared corridors; not inferred real widths.
  chosen={'S00071@96','S00077@102','S00110@99'} if mode=='narrow' else set()
  self.edges={};self.adj=defaultdict(list);self.roads=[];self.mode=mode;self.path_cache={};self.motion_cache={}
  for r in self.mine['roads']:
   if r.get('blocked') or r['length_m']<=.01:continue
   length=r['length_m'];cut_nodes={0.:r['from'],length:r['to']}
   # The map inserts facility access nodes into the 30 m segment graph without
   # necessarily splitting the parent-road metadata. Preserve these real joins.
   for seg in road_segments[r['id']]:
    for frac,node in [(seg['fraction_start'],seg['from_node']),(seg['fraction_end'],seg['to_node'])]:
     if node in self.node_fac or degrees[node]>=3:cut_nodes[float(frac)*length]=node
   if r['id'] in chosen:
    span=min(narrow_m,length*.8);nlo,nhi=(length-span)/2,(length+span)/2
    for j,x in enumerate([nlo,nhi]+([(nlo+nhi)/2-15,(nlo+nhi)/2+15] if paired_geometry else [])):
     if not any(abs(x-old)<1e-6 for old in cut_nodes):cut_nodes[x]=r['id']+f':NARROW{j}'
   bounds=sorted(cut_nodes);nodes=[cut_nodes[x] for x in bounds]
   for i,(lo,hi) in enumerate(zip(bounds,bounds[1:])):
    rid=r['id']+f':T{i}';narrow=r['id'] in chosen and nlo-1e-6<=lo and hi<=nhi+1e-6
    cap=max(1,int((hi-lo)/(PARAM['vehicle_length_m']+PARAM['standing_gap_m'])))
    self.roads.append(Road(rid,hi-lo,10**8 if mode=='free' else cap,narrow,0 if mode=='free' else PARAM['headway_s']))
    for direction,u,v in [('ab',nodes[i],nodes[i+1]),('ba',nodes[i+1],nodes[i])]:
     speeds={load:length/max(agg[(r['id'],direction,load)],1e-6) for load in ['empty','loaded']}
     edge={'road':rid,'direction':direction,'from':u,'to':v,'parent':r['id'],'length_m':hi-lo,'grade_pct':r['grade_pct']*(1 if direction=='ab' else -1),'target_speed':speeds}
     if u in self.junctions and mode!='free':edge['conflict_group']='J:'+u
     self.edges[(rid,direction)]=edge;self.adj[u].append(edge)
  # Source identity is carried into every run; compatibility with old records
  # is deliberately rejected before any production experiment is scheduled.
  self.source_sha={name:hashlib.sha256((MODEL/name).read_bytes()).hexdigest() for name in ['mine.json','query_joint_shrinkage_100.json']}
 def motion(self,e,q,duration=None):
  key=(e['road'],e['direction'],round(q,4));mass=(58+q)*1000;theta=math.atan(e['grade_pct']/100);vtarget=min(45/3.6,e['target_speed']['loaded' if q else 'empty'])
  def force(v):return mass*9.81*(PARAM['rolling']*math.cos(theta)+math.sin(theta))+.5*PARAM['air_kg_m3']*PARAM['CdA_m2']*v*v
  if key not in self.motion_cache:
   lo,hi=0.,max(vtarget/.9,1)
   if force(hi)*hi>PARAM['power_kw']*1000:
    for _ in range(35):
     mid=(lo+hi)/2
     if force(mid)*mid>PARAM['power_kw']*1000:hi=mid
     else:lo=mid
    # Headroom ensures a -10% time draw cannot exceed the power ceiling.
    speed=min(vtarget,.9*(lo+hi)/2)
   else:speed=vtarget
   self.motion_cache[key]=max(speed,.2)
  speed=self.motion_cache[key] if duration is None else e['length_m']/duration
  seconds=e['length_m']/speed;work=force(speed)*e['length_m']/3600000
  energy=work/PARAM['traction_efficiency'] if work>=0 else -min(-work*PARAM['regen_efficiency'],PARAM['regen_battery_power_kw']*seconds/3600)
  energy+=PARAM['aux_kw']*seconds/3600
  return seconds,energy,speed
 def route(self,a,b,q=0):
  key=(a,b,round(q,4))
  if key in self.path_cache:return self.path_cache[key]
  dist={a:0.};prev={};heap=[(0.,a)]
  while heap:
   d,u=heapq.heappop(heap)
   if d!=dist[u]:continue
   if u==b:break
   for e in self.adj[u]:
    dt,_,_=self.motion(e,q);cost=d+dt
    if cost<dist.get(e['to'],math.inf):dist[e['to']]=cost;prev[e['to']]=(u,e);heapq.heappush(heap,(cost,e['to']))
  if b not in dist:raise ValueError('unreachable '+str((a,b)))
  edges=[];u=b
  while u!=a:u,e=prev[u];edges.append(e)
  edges.reverse();t=energy=0.
  for e in edges:
   dt,de,_=self.motion(e,q);t+=dt;energy+=max(0,de) # planning does not count downhill credits
  ans={'edges':edges,'time_s':t,'energy_kwh_conservative':energy,'distance_m':sum(e['length_m'] for e in edges)};self.path_cache[key]=ans;return ans

class ResearchRun:
 def __init__(self,network,seed=20883001,trucks=100,payload_fraction=1.,case='mixed',shift_min=None):
  self.net=network;self.seed=seed;self.n=trucks;self.fraction=payload_fraction;self.case=case;self.T=(shift_min or PARAM['shift_min'])*60;self.serial=0;self.trips={};self.callbacks={};self.v={};self.services={};self.svc_log=[];self.soc_log=[];self.pack_log=[];self.decisions=[];self.violations=[];self.completed=[];self.waits=Counter();self.travel_distance=Counter();self.energy=0.;self.swap_count=0;self.arrival_soc=[];self.recent_delay=defaultdict(list);self.calendar_cache=None;self.plan_cache={}
  profile=json.loads((ROOT/'desktop_app/assets/research/mine_operations_v12_joint_20261021/mixed/model/shovel_plans.json').read_text(encoding='utf8'))['profiles']
  self.loaders={};self.unloads={};self.stations={}
  for fid,f in self.net.fac.items():
   typ=f['type'];mat='coal' if typ=='coal_shovel' and case!='spoil' else 'spoil'
   if typ in ['coal_shovel','overburden_shovel']:
    self.loaders[fid]={'fid':fid,'kind':'loading','material':mat,'base_s':float(profile[fid]['loading_min'])*60,'queue':deque(),'active':None,'expected_end':0.,'jobs':0}
   elif typ in ['coal_unload','spoil_dump']:
    self.unloads[fid]={'fid':fid,'kind':'unloading','material':'coal' if typ=='coal_unload' else 'spoil','base_s':180 if typ=='coal_unload' else 138,'queue':deque(),'active':None,'expected_end':0.,'jobs':0}
   elif typ=='swap_station':
    self.stations[fid]={'fid':fid,'kind':'swapping','base_s':360,'queue':deque(),'active':None,'expected_end':0.,'jobs':0,'full':5,'charging_public':[]}
  self.services={**self.loaders,**self.unloads,**self.stations}
  self.engine=Traffic(network.roads,{f'J:{u}':PARAM['intersection_clear_s'] for u in network.junctions},noise=0,seed=seed,on_finish=self.arrive,on_road_exit=self.road_exit,on_external=self.external,execution_model=self.execution)
  park=[f for f in network.fac.values() if f['type']=='parking'];coal_share=sum(s['material']=='coal' for s in self.loaders.values())/len(self.loaders)
  for i in range(trucks):
   home=park[i%len(park)];mat='spoil' if case=='spoil' else ('coal' if i<int(round(trucks*coal_share)) else 'spoil');qmax=min(87,55*PARAM['bulk_density_t_m3'][mat]);vid=f'V{i:03d}'
   self.v[vid]={'id':vid,'home':home['node_id'],'node':home['node_id'],'material':mat,'q':qmax*payload_fraction,'soc':100.,'returned':False,'return_time':None,'jobs':0,'trips':0,'swap':0,'status':'ready'}
   self.schedule(0,('decide',vid))
 def schedule(self,t,action):
  self.serial+=1;key=f'C{self.serial}';self.callbacks[key]=action;self.engine.event(t,'external',key)
 def external(self,t,kind,key):
  action=self.callbacks.pop(key);name=action[0]
  if name=='decide':self.decide(action[1],t)
  elif name=='service_done':self.service_done(action[1],action[2],t)
  elif name=='pack_ready':
   s=self.stations[action[1]];s['full']+=1;s['charging_public'].remove(action[2]);self.pack_log.append({'time_s':t,'station':s['fid'],'delta':1,'reason':'charge_complete'});self.start_service(s,t)
  elif name=='arrive':self.arrive(action[1],t)
 def consume(self,vid,e,t,reason):
  v=self.v[vid];before=v['soc'];after=min(100.,before-e/8);v['soc']=after;actual=(before-after)*8;self.energy+=actual
  self.soc_log.append({'vehicle':vid,'time_s':t,'reason':reason,'energy_kwh':e,'before_soc':before,'after_soc':after,'curtailed_regen_kwh':max(0,-e-((100-before)*8))})
  if after<0:self.violations.append({'kind':'battery_exhaustion','vehicle':vid,'time_s':t,'soc':after})
 def field(self,field,key,t,amp):return 1+amp*(2*uniform(self.seed,field,key,math.floor(t/300))-1)
 def estimate_route(self,route,t,q):
  time_s=energy=0.
  for e in route['edges']:
   dt,en,_=self.net.motion(e,q);key=e['parent']+'|'+e['direction'];pred=self.field('forecast_travel',key,t,.05)
   pool=self.engine.pool(e);observed=len(self.engine.occupancy[pool]);delay=0 if self.net.mode=='free' else observed*PARAM['forecast_queue_s_per_occupant']
   # Uses current occupancy only, never any scheduled actual exit time.
   time_s+=dt*pred+delay;energy+=max(0,en)+PARAM['aux_kw']*delay/3600
  factor=self.field('forecast_energy',str((route['edges'][0]['from'],route['edges'][-1]['to'])) if route['edges'] else 'zero',t,.1)
  return time_s,energy*factor
 def planned(self,a,b,q,t):
  key=(a,b,round(q,4),math.floor(t/300))
  if key in self.plan_cache:return self.plan_cache[key]
  r=self.net.route(a,b,q);dt,en=self.estimate_route(r,t,q)
  # Known uncertainty bounds; no execution draw consulted.
  ans=r,dt*1.1/.95,en/.9;self.plan_cache[key]=ans;return ans
 def prepare_public_calendars(self):
  self.calendar_cache={};now=self.engine.now;jobs={fid:[(ready,vid) for vid,ready in s['queue']] for fid,s in self.services.items()}
  for vid,v in self.v.items():
   p=v.get('public_intent',{})
   if v['status']=='loader' and p.get('loader') in jobs:jobs[p['loader']].append((max(now,p['loader_eta_s']),vid))
   if v['status'] in ['loader','queue_loading','unload'] and p.get('unload') in jobs:jobs[p['unload']].append((max(now,p['unload_eta_s']),vid))
   if v['status']=='swap' and p.get('station') in jobs:jobs[p['station']].append((max(now,p['station_eta_s']),vid))
  for fid,s in self.services.items():
   cursor=max(now,s['expected_end']) if s['active'] else now;etas=[];finishes=[];tokens=[];token_min_prefix=[];initial_token_min=now
   if s['kind']=='swapping':
    tokens=[now]*s['full']+list(s['charging_public'])
    if s['active']:tokens.append(cursor+4500*(1-s['active']['returned_soc']/100))
    assert len(tokens)==5
    heapq.heapify(tokens)
    initial_token_min=min(tokens)
   for eta,vid in sorted(jobs[fid]):
    duration=s['base_s']
    if s['kind']=='loading':duration=30+(duration-30)*self.v[vid]['q']/min(87,55*PARAM['bulk_density_t_m3'][self.v[vid]['material']])
    start=max(cursor,eta)
    if s['kind']=='swapping':start=max(start,heapq.heappop(tokens))
    cursor=start+duration;etas.append(eta);finishes.append(cursor)
    if s['kind']=='swapping':
     predicted_soc=self.v[vid].get('public_intent',{}).get('station_arrival_soc_pred',self.v[vid]['soc']);heapq.heappush(tokens,cursor+4500*(1-max(0,min(100,predicted_soc))/100))
     token_min_prefix.append(min(tokens))
   self.calendar_cache[fid]={'etas':etas,'finishes':finishes,'initial_cursor':max(now,s['expected_end']) if s['active'] else now,'initial_token_min':initial_token_min,'token_min_prefix':token_min_prefix}
 def service_wait(self,s,t):
  if self.calendar_cache is None:self.prepare_public_calendars()
  c=self.calendar_cache[s['fid']];i=bisect.bisect_right(c['etas'],t)-1;cursor=c['finishes'][i] if i>=0 else c['initial_cursor'];wait=max(0,cursor-t)
  # Token-prefix states use each public predicted returned SOC, not an assumed
  # identical 20% SOC for every future battery.
  if s['kind']=='swapping':
   earliest=c['token_min_prefix'][i] if i>=0 else c['initial_token_min'];wait=max(wait,max(0,earliest-t))
  return wait
 def exit_certificate(self,node,soc,t,v,margin=True):
  r,dt,e=self.planned(node,v['home'],0,t);pad=PARAM['exit_margin_min']*60 if margin else 0
  choices=[]
  if soc-e/8>=19 and t+dt+pad<=self.T:choices.append({'kind':'return','target':v['home'],'time_s':dt})
  for fid,s in self.stations.items():
   sn=self.net.fac[fid]['node_id'];r,ds,es=self.planned(node,sn,0,t)
   if soc-es/8<19:continue
   rh,dh,eh=self.planned(sn,v['home'],0,t+ds);wait=self.service_wait(s,t+ds)
   if 100-eh/8>=19 and t+ds+wait+396+dh+pad<=self.T:choices.append({'kind':'swap','target':fid,'time_s':ds+wait+396+dh})
  return min(choices,key=lambda x:x['time_s']) if choices else None
 def decide(self,vid,t):
  v=self.v[vid]
  if v['returned']:return
  self.plan_cache={};self.prepare_public_calendars()
  candidate=[]
  for fid,s in self.loaders.items():
   if self.case!='spoil' and s['material']!=v['material']:continue
   if self.case=='spoil' and s['material']!='spoil':continue
   node=self.net.fac[fid]['node_id'];empty,et,ee=self.planned(v['node'],node,0,t)
   q=v['q'];loadtime=30+(s['base_s']-30)*q/min(87,55*PARAM['bulk_density_t_m3'][v['material']]);wait=self.service_wait(s,t+et)
   for did,u in self.unloads.items():
    if u['material']!=v['material']:continue
    dest=self.net.fac[did]['node_id'];haul,ht,he=self.planned(node,dest,q,t+et+wait+loadtime);uw=self.service_wait(u,t+et+wait+loadtime+ht)
    after=v['soc']-(ee+he+PARAM['aux_kw']*(wait+loadtime*1.1+uw+u['base_s']*1.1)/3600)/8
    finish=t+et+wait+loadtime*1.1+ht+uw+u['base_s']*1.1
    if after<21.5808:continue
    cert=self.exit_certificate(dest,after,finish,v)
    if cert:candidate.append((finish-t,fid,did,t+et,t+et+wait+loadtime+ht))
  if candidate:
   _,fid,did,leta,ueta=min(candidate);v['intent']=(fid,did);v['public_intent']={'loader':fid,'unload':did,'loader_eta_s':leta,'unload_eta_s':ueta};self.decisions.append({'time_s':t,'vehicle':vid,'action':'transport','loader':fid,'unload':did,'soc':v['soc']});self.dispatch(vid,self.net.fac[fid]['node_id'],'loader',0,t);return
  # Swap only if it can plausibly enable another cycle, not simply because a
  # threshold is reached. No archive production targets enter this controller.
  swaps=[]
  if t+PARAM['exit_margin_min']*60<self.T:
   for fid,s in self.stations.items():
    sn=self.net.fac[fid]['node_id'];r,dt,en=self.planned(v['node'],sn,0,t)
    if v['soc']-en/8>=19 and v['soc']<80 and t+dt+self.service_wait(s,t+dt)+396+90*60<self.T:swaps.append((dt+self.service_wait(s,t+dt),fid))
  if swaps:
   _,fid=min(swaps);v['after_swap']='work';self.dispatch(vid,self.net.fac[fid]['node_id'],'swap',0,t,station=fid);return
  cert=self.exit_certificate(v['node'],v['soc'],t,v,margin=False)
  if cert:
   if cert['kind']=='return':self.dispatch(vid,v['home'],'home',0,t)
   else:v['after_swap']='home';self.dispatch(vid,self.net.fac[cert['target']]['node_id'],'swap',0,t,station=cert['target'])
  else:self.violations.append({'kind':'no_exit_certificate','vehicle':vid,'time_s':t,'soc':v['soc']});v['status']='stranded'
 def dispatch(self,vid,target,kind,q,t,**extra):
  v=self.v[vid];route=self.net.route(v['node'],target,q);v['trips']+=1;trip=f'{vid}:{v["trips"]}'
  if kind in ['swap','unload']:
   dt,_=self.estimate_route(route,t,q)
   if kind=='swap':
    _,en=self.estimate_route(route,t,q);v['public_intent']={'station':extra['station'],'station_eta_s':t+dt,'station_arrival_soc_pred':v['soc']-en/8}
   else:v['public_intent']['unload_eta_s']=t+dt
  self.trips[trip]={'vehicle':vid,'target':target,'kind':kind,'q':q,'depart_s':t,'route':route,**extra};v['status']=kind
  if route['edges']:self.engine.add(trip,route['edges'],start=t)
  else:self.schedule(t,('arrive',trip))
 def execution(self,trip,e,t):
  info=self.trips[trip];dt,_,_=self.net.motion(e,info['q']);factor=self.field('execution_travel',e['parent']+'|'+e['direction'],t,.1);actual=dt*factor;_,en,speed=self.net.motion(e,info['q'],actual)
  return {'free_duration_s':actual,'base_energy_kwh':en,'realized_speed_mps':speed,'payload_t':info['q'],'physical_vehicle':info['vehicle'],'base_duration_s':dt,'execution_factor':factor}
 def road_exit(self,trip,e,rec,t):
  info=self.trips[trip];extra=max(0,t-rec['request_s']-(rec['free_exit_s']-rec['entry_s']));en=rec['base_energy_kwh']+PARAM['aux_kw']*extra/3600
  # One full-stop restart proxy only if queuing lasts at least 15 seconds.
  restart=0.
  if extra>=15:restart=.5*(58+info['q'])*1000*rec['realized_speed_mps']**2/3600000/PARAM['traction_efficiency'];en+=restart
  rec['extra_delay_s']=extra;rec['restart_energy_kwh']=restart;rec['applied_energy_kwh']=en
  self.consume(info['vehicle'],en,t,'road:'+e['road']);self.travel_distance['loaded_m' if info['q'] else 'empty_m']+=e['length_m'];self.waits['traffic_s']+=extra
  self.recent_delay[e['road']].append((t,extra))
 def arrive(self,trip,t):
  info=self.trips[trip];vid=info['vehicle'];v=self.v[vid];v['node']=info['target'];kind=info['kind']
  info['arrival_s']=t;info['arrival_soc']=v['soc']
  if kind=='loader':self.enqueue(self.loaders[v['intent'][0]],vid,t)
  elif kind=='unload':self.enqueue(self.unloads[v['intent'][1]],vid,t)
  elif kind=='swap':
   self.arrival_soc.append({'vehicle':vid,'time_s':t,'soc':v['soc'],'station':info['station']})
   if v['soc']<19:self.violations.append({'kind':'swap_arrival_reserve','vehicle':vid,'time_s':t,'soc':v['soc']})
   self.enqueue(self.stations[info['station']],vid,t)
  elif kind=='home':
   v['returned']=True;v['return_time']=t;v['status']='home'
   if v['soc']<19:self.violations.append({'kind':'home_reserve','vehicle':vid,'time_s':t,'soc':v['soc']})
 def enqueue(self,s,vid,t):s['queue'].append((vid,t));self.v[vid]['status']='queue_'+s['kind'];self.start_service(s,t)
 def start_service(self,s,t):
  if s['active'] is not None or not s['queue'] or (s['kind']=='swapping' and s['full']<=0):return
  vid,ready=s['queue'].popleft();v=self.v[vid];self.consume(vid,PARAM['aux_kw']*(t-ready)/3600,t,'queue:'+s['fid']);self.waits[s['kind']+'_s']+=t-ready;s['jobs']+=1
  base=s['base_s']
  if s['kind']=='loading':base=30+(base-30)*v['q']/min(87,55*PARAM['bulk_density_t_m3'][v['material']])
  u=uniform(self.seed,s['kind'],s['fid'],s['jobs']);duration=base*(.9+math.sqrt(.02*u) if u<.5 else 1.1-math.sqrt(.02*(1-u)))
  # The exact stochastic completion is private. Public planning uses base only.
  record={'resource':s['fid'],'kind':s['kind'],'vehicle':vid,'queue_enter_s':ready,'start_s':t,'end_s':None,'base_s':base,'drawn_duration_s':duration,'returned_soc':v['soc'] if s['kind']=='swapping' else None}
  self.svc_log.append(record);s['active']=record;s['expected_end']=t+base
  if s['kind']=='loading':
   route=self.net.route(v['node'],self.net.fac[v['intent'][1]]['node_id'],v['q']);dt,_=self.estimate_route(route,t+base,v['q']);v['public_intent']['unload_eta_s']=t+base+dt
  if s['kind']=='swapping':s['full']-=1;self.pack_log.append({'time_s':t,'station':s['fid'],'delta':-1,'reason':'full_pack_reserved'})
  self.schedule(t+duration,('service_done',s['fid'],vid))
 def service_done(self,fid,vid,t):
  s=self.services[fid];v=self.v[vid];record=s['active'];record['end_s']=t;s['active']=None;s['expected_end']=t
  if s['kind']=='swapping':
   v['soc']=100.;self.soc_log.append({'vehicle':vid,'time_s':t,'reason':'new_full_pack','before_soc':record['returned_soc'],'after_soc':100.})
   self.swap_count+=1;v['swap']+=1;ready=t+75*60*(1-record['returned_soc']/100);s['charging_public'].append(ready);self.schedule(ready,('pack_ready',fid,ready))
   if v['after_swap']=='home':self.dispatch(vid,v['home'],'home',0,t)
   else:self.schedule(t,('decide',vid))
  else:
   self.consume(vid,PARAM['aux_kw']*(t-record['start_s'])/3600,t,'service:'+fid)
   if s['kind']=='loading':self.dispatch(vid,self.net.fac[v['intent'][1]]['node_id'],'unload',v['q'],t)
   else:
    self.completed.append({'vehicle':vid,'time_s':t,'material':v['material'],'tons':v['q'],'loader':v['intent'][0],'unload':fid});v['jobs']+=1;self.schedule(t,('decide',vid))
  self.start_service(s,t)
 def independent_audit(self):
  errors=list(self.violations);soc={vid:100. for vid in self.v}
  for z in self.soc_log:
   vid=z['vehicle']
   if z['reason']=='new_full_pack':after=100.
   else:
    if abs(soc[vid]-z['before_soc'])>1e-6:errors.append({'kind':'soc_replay_before','vehicle':vid})
    after=min(100,soc[vid]-z['energy_kwh']/8)
   if abs(after-z['after_soc'])>1e-6:errors.append({'kind':'soc_replay_after','vehicle':vid})
   if after<0 or after>100+1e-6:errors.append({'kind':'soc_range','vehicle':vid})
   soc[vid]=after
  for fid in self.services:
   rr=sorted([z for z in self.svc_log if z['resource']==fid],key=lambda z:z['start_s'])
   for a,b in zip(rr,rr[1:]):
    if a['end_s'] is None or b['start_s']<a['end_s']-1e-6:errors.append({'kind':'service_overlap','resource':fid})
  inventory={fid:5 for fid in self.stations}
  for z in self.pack_log:
   inventory[z['station']]+=z['delta']
   if not 0<=inventory[z['station']]<=5:errors.append({'kind':'pack_inventory','station':z['station']})
  for vid,v in self.v.items():
   if not v['returned'] or v['return_time']>self.T:errors.append({'kind':'return_deadline','vehicle':vid,'return_time':v['return_time']})
   if abs(v['soc']-soc[vid])>1e-6:errors.append({'kind':'soc_final','vehicle':vid})
  # Recalculate physics from the archived traversal durations and road input,
  # rather than accepting a self-consistent but incorrect SOC ledger alone.
  for z in self.engine.history:
   if z['exit_s'] is None:continue
   e=self.net.edges[(z['road'],z['direction'])];seconds=z['free_exit_s']-z['entry_s'];speed=e['length_m']/seconds;mass=(58+z['payload_t'])*1000;theta=math.atan(e['grade_pct']/100)
   force=mass*9.81*(PARAM['rolling']*math.cos(theta)+math.sin(theta))+.5*PARAM['air_kg_m3']*PARAM['CdA_m2']*speed*speed;work=force*e['length_m']/3600000
   base=work/.9 if work>=0 else -min(-work*.6,400*seconds/3600);base+=8*seconds/3600
   delay=max(0,z['exit_s']-z['request_s']-seconds);restart=.5*mass*speed*speed/3600000/.9 if delay>=15 else 0;expected=base+8*delay/3600+restart
   if abs(expected-z['applied_energy_kwh'])>1e-7:errors.append({'kind':'road_energy_replay','road':z['road']})
   if force*speed>600000*(1+1e-6):errors.append({'kind':'traction_power_limit','road':z['road']})
  for vid,v in self.v.items():
   if v['q']>87+1e-6 or v['q']>55*PARAM['bulk_density_t_m3'][v['material']]+1e-6:errors.append({'kind':'payload_mass_or_volume','vehicle':vid})
   tr=sorted([z for z in self.trips.values() if z['vehicle']==vid],key=lambda z:z['depart_s'])
   for a,b in zip(tr,tr[1:]):
    if a.get('arrival_s',math.inf)>b['depart_s']+1e-6:errors.append({'kind':'truck_trip_overlap','vehicle':vid})
  for fid in self.stations:
   ev=[]
   for z in self.svc_log:
    if z['resource']==fid and z['end_s'] is not None:
     end=z['end_s']+4500*(1-z['returned_soc']/100);ev.extend([(z['end_s'],1),(end,-1)])
   active=0
   for time_s,delta in sorted(ev):
    active+=delta
    if active>5:errors.append({'kind':'parallel_charging_slots','station':fid})
  traffic=self.engine.audit()
  errors.extend({'kind':'traffic_'+z} for z in traffic['violations'])
  return {'passed':not errors,'errors':errors,'traffic_passed':traffic['passed'],'rules':['SOC sequential replay','SOC physical range','swap arrival and home reserve 19%','service capacity','station pack inventory','fixed-home return by shift end','road direction capacity/headway/conflict intervals']}
 def run(self):
  started=time.time();r=self.engine.run(max_time_s=self.T+12*3600);audit=self.independent_audit();done=[z for z in self.completed if z['time_s']<=self.T];tons=Counter()
  for z in done:tons[z['material']]+=z['tons']
  nroad=len(self.engine.history);c=PARAM['cost_cny'];hours=self.n*self.T/3600;fixed=hours*c['vehicle_per_h']+len(self.stations)*self.T/3600*c['station_per_h']+len(self.loaders)*self.T/3600*c['shovel_per_h']
  wear=0.
  for z in self.engine.history:
   if z['exit_s'] is None:continue
   ref=(58+z['payload_t'])/145;speed=z['realized_speed_mps']*3.6;h=(z['free_exit_s']-z['entry_s'])/3600;wear+=(10*8000/4000+20)*h*ref**2*speed/20
  conditional=fixed+self.energy*.8+self.swap_count*60+wear
  kpi={'total_tons':sum(tons.values()),'coal_tons':tons['coal'],'spoil_tons':tons['spoil'],'completed_trips':len(done),'swaps':self.swap_count,'min_swap_arrival_soc':min((z['soc'] for z in self.arrival_soc),default=None),'min_all_soc':min((z['after_soc'] for z in self.soc_log),default=100),'returned':sum(v['returned'] and v['return_time']<=self.T for v in self.v.values()),'early_return_before_last_hour':sum(v['returned'] and v['return_time']<self.T-3600 for v in self.v.values()),'traffic_wait_truck_min':self.waits['traffic_s']/60,'loading_wait_truck_min':self.waits['loading_s']/60,'unloading_wait_truck_min':self.waits['unloading_s']/60,'swap_wait_truck_min':self.waits['swapping_s']/60,'empty_km':self.travel_distance['empty_m']/1000,'loaded_km':self.travel_distance['loaded_m']/1000,'battery_equivalent_kwh':self.energy,'wear_scenario_cny':wear,'fixed_scenario_cny':fixed,'conditional_cost_cny':conditional,'conditional_cny_per_t':conditional/sum(tons.values()) if tons else None,'road_traversals':nroad,'wall_seconds':time.time()-started}
  return {'schema':'network-research-result.v1','reference_controller':'fixed observable cycle-time heuristic, not any archived baseline','case':self.case,'case_definition':'four coal plus six spoil shovels; fixed 40/60 truck assignment' if self.case=='mixed' else 'all ten existing shovel positions converted to spoil; not a reproduction of archived case II','traffic_mode':self.net.mode,'seed':self.seed,'trucks':self.n,'payload_fraction':self.fraction,'shift_min':self.T/60,'parameters':PARAM,'source_sha256':self.net.source_sha,'kpi':kpi,'audit':audit,'engine_complete':r['complete'],'pending_traffic':len(r['unfinished']),'completed':done,'vehicles':self.v,'services':self.svc_log,'pack_events':self.pack_log,'soc_events':self.soc_log,'road_events':self.engine.history,'decisions':self.decisions}

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--mode',choices=['free','ordinary','narrow'],default='ordinary');parser.add_argument('--narrow-m',type=float,default=300);parser.add_argument('--trucks',type=int,default=100);parser.add_argument('--fraction',type=float,default=1);parser.add_argument('--case',choices=['mixed','spoil'],default='mixed');parser.add_argument('--seed',type=int,default=20883001);parser.add_argument('--shift-min',type=float,default=1260);parser.add_argument('--output',default=None);args=parser.parse_args()
 if not 0<args.fraction<=1:raise ValueError('main network research stays within temporary mass/volume ceilings')
 if 20885001<=args.seed<=20885020:raise ValueError('frozen comparison seeds are not used for this new-environment engineering exploration')
 out=Path(args.output) if args.output else P/'network_runs'/'v3'/f'{args.case}_{args.mode}_{args.narrow_m:g}m_q{args.fraction:g}_n{args.trucks}_s{args.seed}_T{args.shift_min:g}.json.gz';out.parent.mkdir(exist_ok=True,parents=True)
 if out.exists():raise FileExistsError('do not overwrite an existing research record: '+str(out))
 files=[P/'network_research.py',P/'meso_traffic_prototype.py'];code_sha={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files};identity=hashlib.sha256(json.dumps(code_sha,sort_keys=True).encode()).hexdigest();archive=P/'network_code_versions'/identity;archive.mkdir(parents=True,exist_ok=True)
 for f in files:
  if not (archive/f.name).exists():shutil.copyfile(f,archive/f.name)
 net=Network(args.mode,args.narrow_m);run=ResearchRun(net,args.seed,args.trucks,args.fraction,args.case,args.shift_min);result=run.run();result['implementation_sha256']=code_sha;result['implementation_snapshot']=str(archive);result['run_config']=vars(args)
 partial=Path(str(out)+'.partial')
 with gzip.open(partial,'wt',encoding='utf8') as f:json.dump(result,f,ensure_ascii=False)
 partial.rename(out)
 print(json.dumps({'file':str(out),'kpi':result['kpi'],'audit_passed':result['audit']['passed'],'error_counts':dict(Counter(z['kind'] for z in result['audit']['errors'])),'pending_traffic':result['pending_traffic']},ensure_ascii=False,indent=2))
if __name__=='__main__':main()

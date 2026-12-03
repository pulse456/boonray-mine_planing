"""Isolated mesoscopic traffic research prototype, seconds and metres.

Not integrated with the production simulator. No archived baseline is rerun.
Vehicles retain an upstream slot while blocked. Opposed exclusion is applied
only to explicitly configured narrow corridors. Future execution draws are
sampled upon admission and never exposed by public_snapshot().
"""
from dataclasses import dataclass
from collections import defaultdict
import heapq,random,math,json
from pathlib import Path

@dataclass(frozen=True)
class Road:
 id:str
 length_m:float
 capacity_per_direction:int=4
 narrow:bool=False
 headway_s:float=3.

class Traffic:
 def __init__(self,roads,crossing_s=None,noise=.1,seed=1,on_finish=None,on_road_exit=None,on_external=None,execution_model=None):
  self.roads={r.id:r for r in roads}
  if not 0<=noise<1:raise ValueError('noise must be in [0,1)')
  for r in roads:
   if r.length_m<=0 or r.capacity_per_direction<1 or r.headway_s<0:raise ValueError('invalid road')
  self.crossing_s=crossing_s or {};self.noise=noise;self.rng=random.Random(seed)
  self.events=[];self.seq=0;self.order=0;self.vehicles={};self.pending=[];self.occupancy=defaultdict(dict)
  self.last_entry=defaultdict(lambda:-math.inf);self.last_exit=defaultdict(lambda:-math.inf);self.last_free_exit=defaultdict(lambda:-math.inf)
  self.cross_busy=defaultdict(float);self.history=[];self.now=0.;self.max_occupancy=defaultdict(int)
  self.on_finish=on_finish;self.on_road_exit=on_road_exit;self.on_external=on_external;self.execution_model=execution_model
 def event(self,t,kind,vid):
  self.seq+=1;heapq.heappush(self.events,(float(t),self.seq,kind,vid))
 def pool(self,step):
  r=self.roads[step['road']];return (r.id,'shared' if r.narrow else step['direction'])
 def add(self,vid,route,start=0,speed_mps=5):
  if vid in self.vehicles or speed_mps<=0:raise ValueError('duplicate vehicle or invalid speed')
  if any(s['road'] not in self.roads or s['direction'] not in ['ab','ba'] for s in route):raise ValueError('invalid route')
  self.vehicles[vid]={'route':route,'i':0,'current':None,'speed':speed_mps,'start':start,'finish':None}
  self.event(start,'request',vid)
 def public_snapshot(self):
  # No scheduled stochastic exit or event-heap fields are returned.
  return {'time_s':self.now,'occupancy':{str(k):[{'vehicle':v,'direction':z['direction']} for v,z in q.items()] for k,q in self.occupancy.items()},'waiting':[{'vehicle':p['vid'],'ready_s':p['ready']} for p in self.pending]}
 def front_and_time(self,vid):
  v=self.vehicles[vid];cur=v['current']
  if cur is None:return True,self.now
  pool=self.pool(cur);o=self.occupancy[pool][vid]
  before=[z for u,z in self.occupancy[pool].items() if u!=vid and z['direction']==cur['direction'] and z['order']<o['order']]
  return not before,max(self.now,self.last_exit[(cur['road'],cur['direction'])]+self.roads[cur['road']].headway_s)
 def run(self,max_time_s=100000):
  while self.events:
   t,_,kind,vid=heapq.heappop(self.events)
   if t>max_time_s:
    heapq.heappush(self.events,(t,_,kind,vid));break
   self.now=t
   if kind in ['request','ready']:
    self.pending.append({'vid':vid,'ready':t,'ticket':self.seq})
   elif kind!='wake' and self.on_external:
    self.on_external(t,kind,vid)
   changed=True;next_wake=math.inf
   while changed:
    changed=False
    for p in sorted(self.pending,key=lambda x:(x['ready'],x['ticket'])):
     u=p['vid'];v=self.vehicles[u];front,earliest=self.front_and_time(u)
     if not front:continue
     if v['i']>=len(v['route']):
      if earliest>t+1e-9:next_wake=min(next_wake,earliest);continue
      self.release(u,t);v['finish']=t;self.pending.remove(p)
      if self.on_finish:self.on_finish(u,t)
      changed=True;continue
     step=v['route'][v['i']];r=self.roads[step['road']];pool=self.pool(step);occ=self.occupancy[pool]
     others={u2:z for u2,z in occ.items() if u2!=u}
     if len(others)>=r.capacity_per_direction:continue
     if r.narrow and any(z['direction']!=step['direction'] for z in others.values()):continue
     if r.narrow:
      # A younger same-direction arrival cannot indefinitely starve an older
      # opposite-direction request. This is a scenario control rule, not data.
      older_opposite=False
      for p2 in self.pending:
       v2=self.vehicles[p2['vid']]
       if v2['i']>=len(v2['route']):continue
       s2=v2['route'][v2['i']]
       if s2['road']==r.id and s2['direction']!=step['direction'] and (p2['ready'],p2['ticket'])<(p['ready'],p['ticket']):older_opposite=True
      if older_opposite:continue
     cross=step.get('conflict_group');cross_time=float(self.crossing_s.get(cross,0)) if cross else 0
     # Reserve downstream storage while crossing, so no vehicle blocks a box.
     earliest=max(earliest,self.last_entry[(r.id,step['direction'])]+r.headway_s-cross_time,self.cross_busy[cross] if cross else 0)
     if earliest>t+1e-9:next_wake=min(next_wake,earliest);continue
     # Waiting for the downstream slot is charged to the still-occupied
     # upstream road. It must not also become an entrance wait on this road.
     request_for_record=t if v['current'] is not None else p['ready']
     self.release(u,t);self.order+=1
     if cross:self.cross_busy[cross]=t+cross_time
     entry=t+cross_time;details={}
     if self.execution_model:
      details=self.execution_model(u,step,entry);free=float(details['free_duration_s'])
      if not free>0:raise ValueError('nonpositive execution duration')
     else:free=r.length_m/v['speed']*self.rng.uniform(1-self.noise,1+self.noise)
     exit_time=max(entry+free,self.last_free_exit[(r.id,step['direction'])]+r.headway_s)
     self.last_entry[(r.id,step['direction'])]=entry;self.last_free_exit[(r.id,step['direction'])]=exit_time
     rec={'vehicle':u,'road':r.id,'direction':step['direction'],'request_s':request_for_record,'node_ready_s':p['ready'],'reserved_s':t,'entry_s':entry,'free_exit_s':entry+free,'ready_exit_s':exit_time,'exit_s':None,'conflict_group':cross,'crossing_end_s':entry,'order':self.order,**{k:z for k,z in details.items() if k!='free_duration_s'}}
     self.history.append(rec);occ[u]={'direction':step['direction'],'order':self.order,'record':rec}
     self.max_occupancy[pool]=max(self.max_occupancy[pool],len(occ));v['current']=step;v['i']+=1
     self.pending.remove(p);self.event(exit_time,'ready',u);changed=True
   if math.isfinite(next_wake) and next_wake>t+1e-9:self.event(next_wake,'wake','')
  unfinished=[u for u,v in self.vehicles.items() if v['finish'] is None]
  return {'complete':not unfinished,'unfinished':unfinished,'deadlock_or_horizon':bool(unfinished),'vehicles':{u:{'start_s':v['start'],'finish_s':v['finish']} for u,v in self.vehicles.items()},'traversals':self.history,'max_occupancy':{str(k):v for k,v in self.max_occupancy.items()},'clock_s':self.now,'audit':self.audit()}
 def release(self,u,t):
  v=self.vehicles[u];cur=v['current']
  if cur is not None:
   q=self.occupancy[self.pool(cur)];rec=q[u]['record'];rec['exit_s']=t;del q[u]
   self.last_exit[(cur['road'],cur['direction'])]=t;v['current']=None
   if self.on_road_exit:self.on_road_exit(u,cur,rec,t)
 def audit(self):
  errors=[]
  for r in self.roads.values():
   rows=[z for z in self.history if z['road']==r.id]
   for direction in ['ab','ba']:
    zz=sorted([z for z in rows if z['direction']==direction],key=lambda z:z['entry_s'])
    for a,b in zip(zz,zz[1:]):
     if b['entry_s']-a['entry_s']<r.headway_s-1e-7:errors.append('entry_headway')
     if a['exit_s'] is not None and b['exit_s'] is not None and b['exit_s']-a['exit_s']<r.headway_s-1e-7:errors.append('exit_headway_or_overtaking')
   for a in rows:
    if a['exit_s'] is None:continue
    if a['exit_s']<a['ready_exit_s']-1e-7:errors.append('travel_time')
   if r.narrow:
    ev=[]
    for a in rows:
     ev.append((a['reserved_s'],1,a['direction']))
     if a['exit_s'] is not None:ev.append((a['exit_s'],-1,a['direction']))
    active={'ab':0,'ba':0}
    for time,delta,direction in sorted(ev):
     active[direction]+=delta
     if active['ab'] and active['ba']:errors.append('opposed_narrow_overlap')
   # Independently reconstruct capacity from recorded half-open intervals,
   # rather than trusting the engine's reported peak occupancy.
   for direction in (['shared'] if r.narrow else ['ab','ba']):
    zz=rows if r.narrow else [z for z in rows if z['direction']==direction]
    ev=[]
    for a in zz:
     ev.append((a['reserved_s'],1))
     if a['exit_s'] is not None:ev.append((a['exit_s'],-1))
    used=0
    for time,delta in sorted(ev):
     used+=delta
     if used>r.capacity_per_direction:errors.append('storage_capacity')
  groups=defaultdict(list)
  for a in self.history:
   if a['conflict_group']:groups[a['conflict_group']].append(a)
  for group,zz in groups.items():
   zz=sorted(zz,key=lambda a:(a['reserved_s'],a['crossing_end_s']))
   for a,b in zip(zz,zz[1:]):
    if b['reserved_s']<a['crossing_end_s']-1e-7:errors.append('intersection_overlap')
  return {'passed':not errors,'violations':errors}

def step(road,direction='ab',conflict=None):return {'road':road,'direction':direction,**({'conflict_group':conflict} if conflict else {})}

def run_checks():
 tests={}
 t=Traffic([Road('R',100)],noise=0);t.add('one',[step('R')]);r=t.run();assert r['vehicles']['one']['finish_s']==20 and r['audit']['passed'];tests['single_vehicle_exact_time']=True
 t=Traffic([Road('R',100)],noise=0);t.add('slow',[step('R')],speed_mps=2);t.add('fast',[step('R')],speed_mps=10);r=t.run();assert r['vehicles']['fast']['finish_s']>=53 and r['audit']['passed'];tests['following_no_overtaking']=True
 t=Traffic([Road('R',100)],noise=0);t.add('a',[step('R')]);t.add('b',[step('R','ba')]);r=t.run();assert r['vehicles']['a']['finish_s']==r['vehicles']['b']['finish_s']==20;tests['ordinary_bidirectional_not_mutex']=True
 t=Traffic([Road('R',100,narrow=True)],noise=0);t.add('a',[step('R')]);t.add('b',[step('R','ba')]);r=t.run();assert r['vehicles']['b']['finish_s']==40 and r['audit']['passed'];tests['narrow_opposed_exclusion']=True
 t=Traffic([Road('A',20),Road('B',20)],{'J':5},noise=0);t.add('a',[step('A',conflict='J')]);t.add('b',[step('B',conflict='J')]);r=t.run();assert r['traversals'][1]['reserved_s']==5 and r['audit']['passed'];tests['crossing_clearance']=True
 t=Traffic([Road('A',20,capacity_per_direction=1),Road('B',100,capacity_per_direction=1)],noise=0);t.add('a',[step('B')],speed_mps=1);t.add('b',[step('A'),step('B')]);t.add('c',[step('A')],start=1);r=t.run();b=next(x for x in r['traversals'] if x['vehicle']=='b' and x['road']=='A');c=next(x for x in r['traversals'] if x['vehicle']=='c');assert b['exit_s']>=100 and c['entry_s']>=100 and r['audit']['passed'];tests['finite_storage_upstream_blocking']=True
 t=Traffic([Road('A',20,capacity_per_direction=1),Road('B',20,capacity_per_direction=1)],noise=0);t.add('a',[step('A'),step('B')]);t.add('b',[step('B'),step('A')]);r=t.run();assert not r['complete'] and len(r['unfinished'])==2;tests['deadlock_reported_not_silently_released']=True
 def seeded():
  t=Traffic([Road('R',100)],seed=123);[t.add(str(i),[step('R')],start=i*2) for i in range(10)];return t,t.run()
 t,a=seeded();_,b=seeded();assert a==b and a['audit']['passed'];tests['seed_reproducibility']=True
 t=Traffic([Road('R',100)],seed=9);t.add('a',[step('R')]);partial=t.run(max_time_s=1)
 snap=t.public_snapshot();assert snap['occupancy'] and 'events' not in snap and 'ready_exit_s' not in json.dumps(snap);tests['public_state_has_no_future_draws']=True
 resumed=t.run();assert resumed['complete'] and resumed['audit']['passed'];tests['horizon_resume_preserves_future_events']=True
 t=Traffic([Road('A',20,capacity_per_direction=1),Road('B',100,capacity_per_direction=1)],noise=0);t.add('lead',[step('B')],speed_mps=1);t.add('follow',[step('A'),step('B')]);r=t.run();rr=[z for z in r['traversals'] if z['vehicle']=='follow'];assert abs(sum(z['exit_s']-z['request_s'] for z in rr)-r['vehicles']['follow']['finish_s'])<1e-7;tests['upstream_blocking_wait_counted_once']=True
 # These are unit scenarios, not production throughput experiments.
 return {'status':'isolated_engineering_prototype','tests':tests,'n_pass':sum(tests.values()),'production_runs':0,'baseline_reruns':0,'limitations':['No production integration or return/SOC verification yet.','Scenario capacities and crossing times are not surveyed mine parameters.','No automatic deadlock recovery; blocked cycles reported.','One effective lane per direction; no passing within a lane.','Downstream storage is conservatively reserved during intersection clearance.']}
if __name__=='__main__':
 report=run_checks();p=Path(__file__).resolve().parent/'meso_traffic_prototype_checks.json';p.write_text(json.dumps(report,indent=2),encoding='utf8');print(json.dumps(report,indent=2))

"""Bounded rolling-horizon ALNS engineering adaptation of Xin et al. (2026).

Not a reproduction: this environment maximizes shift throughput, whereas the
source sequences a given job set for makespan. Only observed/committed state is
decoded; loading uses its configured upper bound, never a future random draw.
"""
from dataclasses import replace
from pathlib import Path
from collections import Counter
import json,math,random
from src.centralized_dispatcher import CentralizedMinCostFlowDispatcher

class RHALNSDispatcher(CentralizedMinCostFlowDispatcher):
    name='rh_alns_adapted'
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.rh=json.loads((Path(__file__).resolve().parents[1]/'configs/rh_alns.json').read_text())
        self.rng=random.Random(self.base.seed ^ 0xA17A5)
        self.dw=[1.]*3;self.rw=[1.]*2;self.ds=[0.]*3;self.rs=[0.]*2;self.du=[0]*3;self.ru=[0]*2
        self.rh_counts=Counter();self.total_evaluations=0
    def state(self):
        b=self.base
        state={'shovel':{s.shovel_id:s.available_at for s in b.shovels},'dump':{s.resource_id:s.available_at for ss in b.dump_servers.values() for s in ss},'station':{s.station_id:[s.service_available_at,list(s.full_battery_ready)] for s in b.stations}}
        # The same pending-arrival forecast information available to the MCFs.
        for tid,x in sorted(b.pending_swap_arrivals.items(),key=lambda item:(item[1]['arrival'],item[0])):
            sid=x['station'].station_id;entry=state['station'][sid];slot=min(range(len(entry[1])),key=lambda i:(entry[1][i],i))
            begin=max(x['arrival'],entry[0],entry[1][slot]);finish=begin+b.swap_service_time
            predicted_soc=b.trucks[tid].soc-x['planned_route_soc_pct']
            entry[0]=finish;entry[1][slot]=finish+b.charge_minutes(max(0,min(100,predicted_soc)))
        return state
    @staticmethod
    def clone(state):
        return {'shovel':dict(state['shovel']),'dump':dict(state['dump']),'station':{sid:[x[0],list(x[1])] for sid,x in state['station'].items()}}
    def route(self,a,b,typ,payload):return self.base.route(a,b,typ,payload)
    def exit_feasible(self,loc,soc,when,home,typ,state):
        b=self.base;r=self.route(loc,home,typ,'empty')
        if soc-r.soc_delta_pct>=19-1e-9 and when+r.travel_time_min<=b.shift_min+1e-9:return True
        if b.shift_min-when<=float(b.scenario.get('endgame_direct_return_horizon_min',90)):return False
        for sid,(available,ready) in state['station'].items():
            r=self.route(loc,sid,typ,'empty');home_route=self.route(sid,home,typ,'empty')
            if soc-r.soc_delta_pct<19-1e-9:continue
            finish=max(when+r.travel_time_min,available,min(ready))+b.swap_service_time+home_route.travel_time_min
            if finish<=b.shift_min+1e-9 and 100-home_route.soc_delta_pct>=19-1e-9:return True
        return False
    def action(self,option,loc,soc,when,home,typ,state,commit=True):
        b=self.base;kind=option['kind']
        if kind=='transport':
            s=option['shovel'];sid=s.shovel_id;did=option['dump_id'];empty=self.route(loc,sid,typ,'empty');loaded=self.route(sid,did,typ,'loaded')
            arrival=when+empty.travel_time_min;start=max(arrival,state['shovel'][sid]);endload=start+s.loading_min*(1+max(0,float(b.scenario['loading_time_variation_pct'])))
            arrivaldump=endload+loaded.travel_time_min;startdump=max(arrivaldump,state['dump'][did]);finish=startdump+b.unload_time(s.material)
            remain=soc-empty.soc_delta_pct-loaded.soc_delta_pct
            if remain<self.config.safety_soc-1e-9 or not self.exit_feasible(did,remain,finish,home,typ,state):return None
            if commit:state['shovel'][sid]=endload;state['dump'][did]=finish
            return (did,remain,finish,(start-arrival)+(startdump-arrivaldump),soc-remain,self.policy_mod.TRUCK_TYPES[typ]['payload_t'])
        if kind=='swap':
            sid=option['station'].station_id;r=self.route(loc,sid,typ,'empty');arrival=when+r.travel_time_min;arrival_soc=soc-r.soc_delta_pct
            entry=state['station'][sid];slot=min(range(len(entry[1])),key=lambda i:(entry[1][i],i));start=max(arrival,entry[0],entry[1][slot]);finish=start+b.swap_service_time
            if arrival_soc<19-1e-9 or not self.exit_feasible(sid,100,finish,home,typ,state):return None
            if commit:entry[0]=finish;entry[1][slot]=finish+b.charge_minutes(arrival_soc)
            return (sid,100.,finish,start-arrival,r.soc_delta_pct,0.)
        if kind=='return':
            r=self.route(loc,home,typ,'empty');finish=when+r.travel_time_min
            if soc-r.soc_delta_pct<19-1e-9 or finish>b.shift_min+1e-9:return None
            return (home,soc-r.soc_delta_pct,finish,0.,r.soc_delta_pct,0.)
        return None
    def next_options(self,truck,loc,soc,when,state,first_options):
        options=[];seen=set()
        if soc>=self.config.force_swap_soc:
            ranked=[]
            for shovel in self.base.shovels:
                empty=self.route(loc,shovel.shovel_id,truck.truck_type,'empty')
                finishload=max(when+empty.travel_time_min,state['shovel'][shovel.shovel_id])+shovel.loading_min*1.1
                choices=[]
                for dump in self.base.dump_servers[shovel.material]:
                    route=self.route(shovel.shovel_id,dump.resource_id,truck.truck_type,'loaded')
                    choices.append((max(finishload+route.travel_time_min,state['dump'][dump.resource_id]),dump.resource_id))
                at,did=min(choices)
                ranked.append((at,shovel.shovel_id,{'kind':'transport','shovel':shovel,'dump_id':did}))
            options.extend(x[2] for x in sorted(ranked,key=lambda x:(x[0],x[1]))[:2])
        if soc<self.config.preventive_swap_soc:
            options += [{'kind':'swap','station':s} for s in self.base.stations]
        return options
    def decode(self,trucks,choices,order,options,now,initial):
        state=self.clone(initial);value=0.;costs={};first=[];following=[]
        for i in order:
            truck=trucks[i];o=options[i][choices[i]];x=self.action(o,truck.loc_id,truck.soc,now,truck.home_parking_id,truck.truck_type,state)
            if x is None:return 1e9,{},[]
            loc,soc,finish,queue,energy,tons=x
            credit=tons*min(1.,self.rh['horizon_min']/max(self.rh['horizon_min'],finish-now))
            c=self.rh['duration_weight']*(finish-now)+self.rh['queue_weight']*queue+self.rh['soc_weight']*energy-credit
            if o['kind']=='return':c+=25.
            value+=c;costs[i]=c;first.append((truck,o))
            if o['kind']!='return' and finish<min(self.base.shift_min,now+self.rh['horizon_min']):following.append((finish,i,loc,soc))
        # Roll out one additional predicted action after all current commitments.
        for when,i,loc,soc in sorted(following):
            truck=trucks[i];best=None
            for o in self.next_options(truck,loc,soc,when,state,options[i]):
                x=self.action(o,loc,soc,when,truck.home_parking_id,truck.truck_type,state,commit=False)
                if x is None or x[2]>min(self.base.shift_min,now+self.rh['horizon_min']):continue
                score=self.rh['duration_weight']*(x[2]-when)+self.rh['queue_weight']*x[3]+self.rh['soc_weight']*x[4]-self.rh['second_ton_reward']*x[5]
                if best is None or score<best[0]:best=(score,o,x)
            if best is not None:
                value+=best[0];self.action(best[1],loc,soc,when,truck.home_parking_id,truck.truck_type,state)
        return value,costs,first
    def clear_batch(self,trucks,now):
        options=[]
        for truck in trucks:
            raw=self.bids_for_truck(truck,now,len(trucks));seen=set();unique=[]
            for o in raw:
                key=(o['kind'],o['shovel'].shovel_id,o.get('dump_id')) if o['kind']=='transport' else (o['kind'],o['station'].station_id) if o['kind']=='swap' else (o['kind'],truck.truck_id)
                if key not in seen:seen.add(key);unique.append(o)
            options.append(unique or [self.fallback_option(truck,now)])
        state=self.state();order=list(range(len(trucks)));choices=[0]*len(trucks);cache={}
        def evaluate(c,o):
            key=(tuple(c),tuple(o))
            if key not in cache:cache[key]=self.decode(trucks,c,o,options,now,state);self.total_evaluations+=1
            return cache[key]
        current=evaluate(choices,order);best=current;bestc=list(choices);besto=list(order)
        temperature=self.rh['initial_temperature']
        for iteration in range(self.rh['iterations_per_batch']):
            di=self.rng.choices(range(3),weights=self.dw)[0];ri=self.rng.choices(range(2),weights=self.rw)[0]
            count=min(len(trucks),self.rh['destroy_max'],max(1,math.ceil(len(trucks)*self.rh['destroy_fraction'])))
            if di==0:selected=self.rng.sample(order,count)
            elif di==1:selected=sorted(order,key=lambda i:current[1].get(i,1e9),reverse=True)[:count]
            else:
                anchor=self.rng.choice(order);o=options[anchor][choices[anchor]];sid=o['shovel'].shovel_id.split('_P2')[0] if o['kind']=='transport' else None
                selected=[i for i in order if options[i][choices[i]]['kind']=='transport' and options[i][choices[i]]['shovel'].shovel_id.split('_P2')[0]==sid][:count]
                selected=selected or [anchor]
            candidate=list(choices);neworder=[i for i in order if i not in selected]
            if ri==1:selected.sort(key=lambda i: options[i][1]['cost']-options[i][0]['cost'] if len(options[i])>1 else 1e6,reverse=True)
            used=Counter()
            for i in neworder:
                o=options[i][candidate[i]];used[o.get('task_id','')]+=1
            for i in selected:
                ranked=sorted(range(len(options[i])),key=lambda j:options[i][j]['cost']+5*used[options[i][j].get('task_id','')])
                # A bounded randomized restricted candidate list enables escape.
                j=ranked[self.rng.randrange(min(3,len(ranked)))] if iteration%3==0 else ranked[0]
                candidate[i]=j;used[options[i][j].get('task_id','')]+=1
                position=self.rng.randrange(len(neworder)+1) if di==0 else len(neworder)
                neworder.insert(position,i)
            result=evaluate(candidate,neworder);reward=0.
            if result[0]<best[0]-1e-9:best=result;bestc=list(candidate);besto=list(neworder);reward=5.;self.rh_counts['new_best']+=1
            delta=result[0]-current[0]
            if delta<0 or (result[0]<1e8 and self.rng.random()<math.exp(-min(700,max(0,delta)/max(.01,temperature)))):
                choices=candidate;order=neworder;current=result;reward=max(reward,2. if delta<0 else 1.);self.rh_counts['accepted']+=1
            self.du[di]+=1;self.ru[ri]+=1;self.ds[di]+=reward;self.rs[ri]+=reward;self.rh_counts['iterations']+=1
            temperature*=self.rh['cooling']
        if (self.batch_count+1)%self.rh['segment_batches']==0:
            rho=self.rh['reaction']
            for weights,scores,uses in [(self.dw,self.ds,self.du),(self.rw,self.rs,self.ru)]:
                for i in range(len(weights)):
                    if uses[i]:weights[i]=max(.05,(1-rho)*weights[i]+rho*scores[i]/uses[i])
                    scores[i]=0.;uses[i]=0
        if best[0]>=1e8:
            self.rh_counts['decode_infeasible_fallback']+=1
            # Actual inherited rechecks still govern all committed actions.
            return [(trucks[i],options[i][0]) for i in range(len(trucks))]
        self.rh_counts['rollout_batches']+=1
        return best[2]
    def run(self):
        k=super().run();k.update(rh_alns_counts=dict(self.rh_counts),rh_alns_evaluations=self.total_evaluations,rh_alns_config=self.rh,rh_alns_destroy_weights=list(self.dw),rh_alns_repair_weights=list(self.rw))
        return k

"""Independent ALNS, GA and VNS; no MCF bids, prices or matching calls."""
from dataclasses import dataclass
from collections import Counter
import hashlib
import heapq
import math
import random
import time

ACTIVE_CONFIG = {}


@dataclass
class PublicSnapshot:
    now: float
    end: float
    shift_end: float
    resources: dict
    stations: dict
    trucks: list
    catalog: list
    route: object
    load_minutes: dict
    unload_minutes: dict
    homes: dict
    force_swap_soc: float
    preventive_swap_soc: float
    reserve_soc: float
    swap_minutes: float
    charge: object


class Decoder:
    def __init__(self,snapshot):
        self.s = snapshot
        self.cache = {}
        self.evaluations = 0
        self.feasible = 0
        self.repairs = 0
        self.fallback_cache = {}
        self.ranks = []
        for truck in snapshot.trucks:
            values = []
            for j,action in enumerate(snapshot.catalog):
                state = self.clone()
                value = self.action(action,truck['loc'],truck['soc'],snapshot.now,truck['home'],state)
                if value is not None:
                    # Independent constructive order: productive work, then service.
                    key = (0 if value['tons'] else 1 if action[0]=='swap' else 2,
                           value['finish'],value['queue'],j)
                    values.append((key,j))
            self.ranks.append([j for _,j in sorted(values)])

    def clone(self):
        return [dict(self.s.resources),{k:[list(v[0]),v[1]] for k,v in self.s.stations.items()}]

    def exit(self,loc,soc,at,home,state):
        s = self.s
        t,e = s.route(loc,home,'empty')
        if soc-e>=19-1e-9 and at+t<=s.shift_end+1e-9:
            return True
        if s.shift_end-at<=90:
            return False
        for sid,(ready,bay) in state[1].items():
            t,e = s.route(loc,sid,'empty')
            ht,he = s.route(sid,home,'empty')
            finish = max(at+t,bay,min(ready))+s.swap_minutes
            if soc-e>=19-1e-9 and 100-he>=19-1e-9 and finish+ht<=s.shift_end+1e-9:
                return True
        return False

    def action(self,action,loc,soc,at,home,state,commit=False):
        s = self.s
        kind = action[0]
        resource_change = None
        if kind=='transport':
            if soc<s.force_swap_soc:
                return None
            _,loader,dump = action
            t,e = s.route(loc,loader,'empty')
            lt,le = s.route(loader,dump,'loaded')
            arrival = at+t
            start = max(arrival,state[0][loader])
            loaded = start+s.load_minutes[loader]
            da = loaded+lt
            ds = max(da,state[0][dump])
            finish = ds+s.unload_minutes[dump]
            remaining = soc-e-le
            if remaining<s.reserve_soc-1e-9 or not self.exit(dump,remaining,finish,home,state):
                return None
            resource_change = [(loader,loaded),(dump,finish)]
            result = dict(loc=dump,soc=remaining,finish=finish,queue=start-arrival+ds-da,
                          energy=e+le,tons=100.,kind=kind)
        elif kind=='swap':
            if soc>=s.preventive_swap_soc:
                return None
            sid = action[1]
            t,e = s.route(loc,sid,'empty')
            remaining = soc-e
            ready,bay = state[1][sid]
            slot = min(range(len(ready)),key=lambda i:(ready[i],i))
            arrival = at+t
            begin = max(arrival,ready[slot],bay)
            finish = begin+s.swap_minutes
            if remaining<19-1e-9 or not self.exit(sid,100.,finish,home,state):
                return None
            if commit:
                ready[slot] = finish+s.charge(max(0,min(100,remaining)))
                state[1][sid][1] = finish
            result = dict(loc=sid,soc=100.,finish=finish,queue=begin-arrival,energy=e,tons=0.,kind=kind)
        elif kind=='return':
            # Production stops only at the common endgame or as an exit fallback.
            if s.shift_end-at>90:
                return None
            t,e = s.route(loc,home,'empty')
            if soc-e<19-1e-9 or at+t>s.shift_end+1e-9:
                return None
            result = dict(loc=home,soc=soc-e,finish=at+t,queue=0.,energy=e,tons=0.,kind=kind)
        elif kind=='wait':
            if not self.exit(loc,soc,at+1,home,state):
                return None
            result = dict(loc=loc,soc=soc,finish=at+1,queue=0.,energy=0.,tons=0.,kind=kind)
        else:
            raise ValueError(kind)
        if result['finish']>s.shift_end+1e-9:
            return None
        if commit and resource_change:
            for rid,end in resource_change:
                state[0][rid] = end
        return result

    def choose(self,preferred,truck,loc,soc,at,state,allow_wait=True):
        action = self.s.catalog[preferred] if preferred>=0 else None
        value = self.action(action,loc,soc,at,truck['home'],state) if action else None
        if value is not None and (allow_wait or action[0]!='wait'):
            return preferred,value,False
        signature=(loc,soc,at,truck['home'],allow_wait,tuple(state[0].values()),
                   tuple((tuple(v[0]),v[1]) for v in state[1].values()))
        if signature in self.fallback_cache:
            return self.fallback_cache[signature]
        # Feasibility repair is independent greedy, never MCF or Basic dispatch.
        best = None
        for j,action in enumerate(self.s.catalog):
            if action[0]=='wait' and not allow_wait:
                continue
            value = self.action(action,loc,soc,at,truck['home'],state)
            if value is None:
                continue
            key = (0 if value['tons'] else 1 if action[0]=='swap' else 2 if action[0]=='return' else 3,
                   value['finish'],value['queue'],j)
            if best is None or key<best[0]:
                best=(key,j,value)
        answer=(best[1],best[2],True) if best else (None,None,True)
        self.fallback_cache[signature]=answer
        return answer

    def evaluate(self,genome):
        if genome in self.cache:
            return self.cache[genome]
        self.evaluations += 1
        order,first,second = genome
        s = self.s
        state = self.clone()
        selected = []
        future = []
        tons = queue = energy = early = 0.
        completed = repaired = 0
        local_costs = {}
        for i in order:
            truck = s.trucks[i]
            j,value,fix = self.choose(first[i],truck,truck['loc'],truck['soc'],s.now,state)
            if value is None:
                result=(-1e6-i,[],{},repaired+1)
                self.cache[genome]=result
                return result
            self.action(s.catalog[j],truck['loc'],truck['soc'],s.now,truck['home'],state,commit=True)
            repaired += fix
            selected.append((i,j))
            local_costs[i] = value['finish']-s.now+value['queue']
            queue += value['queue'];energy += value['energy']
            count = int(value['tons']>0)
            if value['finish']<=s.end and count:
                tons += value['tons'];completed += 1;early += (s.end-value['finish'])/120
            if value['kind']!='return' and value['finish']<s.end:
                heapq.heappush(future,(value['finish'],i,value['loc'],value['soc'],count,1))
        while future:
            at,i,loc,soc,produced,steps = heapq.heappop(future)
            if produced>=2 or steps>=4:
                continue
            truck = s.trucks[i]
            j,value,fix = self.choose(second[i],truck,loc,soc,at,state,allow_wait=False)
            if value is None or value['finish']>s.end or value['kind']=='return':
                continue
            self.action(s.catalog[j],loc,soc,at,truck['home'],state,commit=True)
            repaired += fix;queue += value['queue'];energy += value['energy']
            n = int(value['tons']>0)
            if n:
                tons += value['tons'];completed += 1;early += (s.end-value['finish'])/120
            heapq.heappush(future,(value['finish'],i,value['loc'],value['soc'],produced+n,steps+1))
        n = max(1,len(s.trucks))
        # A whole 100-t job dominates every bounded secondary term combined.
        score = tons/100 + .1*early/max(1,completed) - .01*min(1,queue/(120*n*4)) - .001*min(1,energy/(400*n))
        result=(score,selected,local_costs,repaired)
        self.cache[genome]=result
        self.feasible += 1
        self.repairs += repaired
        return result


def solve(public_snapshot,requests,config,search_seed):
    """Stable local interface; requests are the same observed trucks as snapshot."""
    assert [r['id'] for r in requests]==[r['id'] for r in public_snapshot.trucks]
    d=Decoder(public_snapshot)
    n=len(requests);m=len(public_snapshot.catalog)
    rng=random.Random(search_seed)
    limit=int(config['evaluation_budget'])
    attempts=0;attempt_limit=max(1000,limit*12)
    greedy=(tuple(range(n)),tuple(rank[0] if rank else m-1 for rank in d.ranks),tuple(rank[0] if rank else m-1 for rank in d.ranks))
    best=greedy;best_value=d.evaluate(best)[0]
    trajectory=[(d.evaluations,best_value)]
    def evaluate(g):
        nonlocal best,best_value,attempts
        attempts+=1
        if g not in d.cache and d.evaluations>=limit:
            return (-math.inf,[],{},0)
        value=d.evaluate(g)
        if value[0]>best_value+1e-12:
            best,best_value=g,value[0];trajectory.append((d.evaluations,best_value))
        return value
    def random_genome():
        order=list(range(n));rng.shuffle(order)
        return (tuple(order),tuple(rng.choice(rank) if rank else m-1 for rank in d.ranks),
                tuple(rng.randrange(m) for _ in range(n)))
    def change(g,k=1,mode=0):
        order=list(g[0]);x=list(g[1]);y=list(g[2])
        for _ in range(k):
            i=rng.randrange(n)
            if mode%4==0:x[i]=rng.choice(d.ranks[i]) if d.ranks[i] else m-1
            elif mode%4==1:
                order.remove(i);order.insert(rng.randrange(n),i)
            elif mode%4==2:
                j=rng.randrange(n);a0,a1=order.index(i),order.index(j);order[a0],order[a1]=order[a1],order[a0]
            else:y[i]=rng.randrange(m)
        return tuple(order),tuple(x),tuple(y)
    algorithm=config['algorithm'];counts=Counter()
    if algorithm=='alns':
        current=greedy;value=evaluate(current)
        weights=[1.,1.,1.];scores=[0.,0.,0.];uses=[0,0,0]
        temp=float(config['temperature']);reaction=float(config['reaction'])
        while d.evaluations<limit and attempts<attempt_limit:
            op=rng.choices(range(3),weights=weights)[0]
            k=max(1,min(n,math.ceil(n*config['destroy_fraction'])))
            if op==0:removed=rng.sample(range(n),k)
            elif op==1:removed=sorted(range(n),key=lambda i:value[2].get(i,1e9),reverse=True)[:k]
            else:
                anchor=rng.randrange(n);target=public_snapshot.catalog[current[1][anchor]][1:2]
                related=[i for i in range(n) if public_snapshot.catalog[current[1][i]][1:2]==target]
                removed=(related+[i for i in range(n) if i not in related])[:k]
            x=list(current[1]);y=list(current[2])
            for i in removed:x[i]=y[i]=-1
            candidate=(current[0],tuple(x),tuple(y))
            regret=rng.random()<.5
            counts['repair_regret2' if regret else 'repair_greedy']+=1
            counts[f'destroy_{op}']+=1
            pending=list(removed)
            while pending and d.evaluations<limit:
                repairs=[]
                for i in pending if regret else pending[:1]:
                    alternatives=[]
                    candidates=list(dict.fromkeys(d.ranks[i][:4]+[rng.randrange(m) for _ in range(3)]))
                    for j in candidates:
                        x=list(candidate[1]);y=list(candidate[2]);x[i]=j
                        if rng.random()<.5:y[i]=rng.randrange(m)
                        g=(candidate[0],tuple(x),tuple(y))
                        alternatives.append((evaluate(g)[0],g))
                        if d.evaluations>=limit:break
                    alternatives.sort(key=lambda z:z[0],reverse=True)
                    if alternatives:
                        gap=alternatives[0][0]-alternatives[1][0] if len(alternatives)>1 else 1e6
                        repairs.append((gap,i,alternatives[0][1]))
                    if d.evaluations>=limit:break
                if not repairs:break
                _,i,candidate=max(repairs,key=lambda z:z[0]) if regret else repairs[0]
                pending.remove(i)
            if n>1:candidate=change(candidate,1,1)
            cv=evaluate(candidate);delta=cv[0]-value[0]
            reward=0
            if cv[0]>=best_value-1e-12:reward=5
            if delta>0 or rng.random()<math.exp(max(-700,min(0,delta/max(1e-9,temp)))):
                current,value=candidate,cv;reward=max(reward,2 if delta>0 else 1);counts['accepted']+=1
            scores[op]+=reward;uses[op]+=1;counts['iterations']+=1
            if counts['iterations']%20==0:
                for i in range(3):
                    if uses[i]:weights[i]=max(.05,(1-reaction)*weights[i]+reaction*scores[i]/uses[i])
                    scores[i]=uses[i]=0
            temp*=config['cooling']
    elif algorithm=='ga':
        size=int(config['population'])
        population=[greedy]+[random_genome() for _ in range(size-1)]
        values=[evaluate(g)[0] for g in population]
        def tournament():
            ids=[rng.randrange(len(population)) for _ in range(3)]
            return population[max(ids,key=lambda j:values[j])]
        while d.evaluations<limit and attempts<attempt_limit:
            elite=max(1,round(size*config['elite_fraction']))
            ids=sorted(range(len(population)),key=lambda i:values[i],reverse=True)[:elite]
            new=[population[i] for i in ids]
            while len(new)<size and d.evaluations<limit and attempts<attempt_limit:
                p,q=tournament(),tournament();child=p
                if rng.random()<config['crossover']:
                    left,right=sorted([rng.randrange(n+1),rng.randrange(n+1)])
                    segment=p[0][left:right];rest=[i for i in q[0] if i not in segment]
                    order=tuple(rest[:left]+list(segment)+rest[left:])
                    child=(order,tuple(p[1][i] if rng.random()<.5 else q[1][i] for i in range(n)),
                           tuple(p[2][i] if rng.random()<.5 else q[2][i] for i in range(n)))
                for i in range(n):
                    if rng.random()<config['mutation']:child=change(child,1,rng.randrange(4))
                evaluate(child);new.append(child)
            population=new;values=[evaluate(g)[0] for g in population];counts['generations']+=1
    elif algorithm=='vns':
        current=greedy;value=evaluate(current);stale=0;k=0
        neighborhoods=config['neighborhoods']
        while d.evaluations<limit and attempts<attempt_limit:
            candidate=change(current,max(1,int(config['shake_strength'])),neighborhoods[k])
            cv=evaluate(candidate)
            # Variable-neighborhood descent using the same independent decoder.
            for mode in neighborhoods:
                for _ in range(max(1,n)):
                    neighbor=change(candidate,1,mode);nv=evaluate(neighbor)
                    if nv[0]>cv[0]:candidate,cv=neighbor,nv
                    if d.evaluations>=limit or attempts>=attempt_limit:break
                if d.evaluations>=limit or attempts>=attempt_limit:break
            if cv[0]>value[0]:current,value=candidate,cv;k=0;stale=0
            else:k=(k+1)%len(neighborhoods);stale+=1
            if stale>=config['restart_after']:
                current=random_genome();value=evaluate(current);stale=0;counts['restarts']+=1
            counts['iterations']+=1
    else:raise ValueError(algorithm)
    result=d.evaluate(best)
    actions=[(requests[i]['id'],public_snapshot.catalog[j]) for i,j in result[1]]
    diagnostics={'algorithm':algorithm,'evaluations':d.evaluations,'feasible_evaluations':d.feasible,
        'repair_operations':d.repairs,'selected_repairs':result[3],'attempts':attempts,
        'budget_exhausted':d.evaluations>=limit,'attempt_guard_reached':attempts>=attempt_limit,
        'initial_score':trajectory[0][1],'best_score':best_value,'improvements':len(trajectory)-1,
        'trajectory':trajectory,'counts':dict(counts),'mcf_solver_calls':0}
    return actions,diagnostics


class MetaDispatcher:
    """Common execution only; independent task search and option generation."""
    def __init__(self,policy_mod,task_summary,route_network,seed=None,scenario=None,truck_count=100,config=None):
        from causal_dispatch import CausalClock
        self.policy_mod=policy_mod;self.config=config
        self.base=policy_mod.SmallScaleSimulator('auction',task_summary,route_network,seed=seed,scenario=dict(scenario),truck_count=truck_count)
        self.base.policy='independent_metaheuristic'
        self.meta=dict(ACTIVE_CONFIG);self.name=self.meta['algorithm']
        for name in ['batch_count','assignment_count','forced_swap_assignments','transport_assignments',
            'post_assignment_rechecks','post_assignment_repairs','health_guard_rechecks','health_guard_repairs']:
            setattr(self,name,0)
        self.post_assignment_repair_breakdown={};self.health_guard_repair_breakdown={}
        self.batch_window_observations=[];self.batch_size_observations=[]
        self.shovel_by_id={s.shovel_id:s for s in self.base.shovels}
        self.station_by_id={s.station_id:s for s in self.base.stations}
        self.route_cache={};self.search_diagnostics=[]

    def __getattr__(self,name):return getattr(self.base,name)

    def plan_route(self,a,b,payload):
        key=(a,b,payload)
        if key not in self.route_cache:
            route=self.base.route(a,b,'dn145',payload)
            upper=self.base.road_congestion_upper_bound(route)
            self.route_cache[key]=(upper.travel_time_min,upper.soc_delta_pct)
        return self.route_cache[key]

    def snapshot(self,trucks,now):
        b=self.base
        resources={s.shovel_id:b.forecast_finish(s.shovel_id,now) for s in b.shovels}
        resources.update({d.resource_id:b.forecast_finish(d.resource_id,now) for ds in b.dump_servers.values() for d in ds})
        stations={s.station_id:list(b.public_station_state(s)) for s in b.stations}
        # Only declared arrival upper bounds and departure SOC; never p['arrival']
        # or the private executed_route_soc_pct field.
        pending=[]
        for tid,p in b.pending_swap_arrivals.items():
            t=b.trucks[tid];sid=p['station'].station_id
            travel,_=self.plan_route(t.loc_id,sid,'empty')
            pending.append((p['depart']+travel,p.get('order',0),tid,sid,p['planned_route_soc_pct']))
        for at,_,tid,sid,need in sorted(pending):
            ready,bay=stations[sid];slot=min(range(len(ready)),key=lambda i:(ready[i],i))
            finish=max(at,bay,ready[slot])+b.swap_service_time
            ready[slot]=finish+b.charge_minutes(max(0,min(100,b.trucks[tid].soc-need)))
            stations[sid][1]=finish
        catalog=[('transport',s.shovel_id,d.resource_id) for s in b.shovels for d in b.dump_servers[s.material]]
        catalog += [('swap',s.station_id) for s in b.stations]+[('return',),('wait',)]
        requests=[{'id':t.truck_id,'loc':t.loc_id,'soc':t.soc,'home':t.home_parking_id} for t in trucks]
        return PublicSnapshot(now,min(b.shift_min,now+120),b.shift_min,resources,stations,requests,catalog,
            self.plan_route,{s.shovel_id:s.loading_min*1.1 for s in b.shovels},
            {d.resource_id:b.unload_time(d.material if hasattr(d,'material') else material)
             for material,ds in b.dump_servers.items() for d in ds},{},self.config.force_swap_soc,
            self.config.preventive_swap_soc,self.config.safety_soc,b.swap_service_time,b.charge_minutes)

    def clear_batch(self,trucks,now):
        s=self.snapshot(trucks,now)
        token=f'{self.base.seed}|{self.meta["algorithm"]}|{self.batch_count}'
        search_seed=int.from_bytes(hashlib.sha256(token.encode()).digest()[:8],'big')
        started=time.perf_counter()
        actions,diagnostics=solve(s,s.trucks,self.meta,search_seed)
        diagnostics.update(batch=self.batch_count,time_min=now,requests=len(trucks),elapsed_seconds=time.perf_counter()-started)
        self.search_diagnostics.append(diagnostics)
        byid={t.truck_id:t for t in trucks}
        result=[]
        for tid,a in actions:
            option={'kind':a[0],'task_id':'meta:'+repr(a),'cost':0.}
            if a[0]=='transport':option.update(shovel=self.shovel_by_id[a[1]],dump_id=a[2])
            if a[0]=='swap':option['station']=self.station_by_id[a[1]]
            result.append((byid[tid],option))
        return result

    def swap_bid(self,truck,station,now,slot_idx=0):
        if not self.base.swap_action_feasible(truck,station,now,19.):return None
        travel,_=self.base.route_to_station(truck,station,now)
        return {'kind':'swap','station':station,'task_id':f'meta-swap:{station.station_id}',
                'cost':travel+self.base.predicted_station_wait(station,now+travel)}

    def fallback_option(self,truck,now):
        swaps=[a for s in self.base.stations if (a:=self.swap_bid(truck,s,now)) is not None]
        if swaps:return min(swaps,key=lambda a:(a['cost'],a['station'].station_id))
        plan=self.base.direct_return_feasible(truck.loc_id,truck.truck_type,truck.soc,now,19.,home_parking_id=truck.home_parking_id)
        if plan:return {'kind':'return','task_id':'meta-return:'+truck.truck_id,'cost':plan['finish']-now}
        return {'kind':'hold','task_id':'meta-hold:'+truck.truck_id,'cost':1e6,'reason':'no_safe_action'}

    def can_include_batch_candidate(self,batch,candidate_time,candidate_truck_id,batch_start):
        return candidate_time<=batch_start+1+1e-9,'fixed_one_minute'

    def execute_assignment(self,truck,assignment,now):
        if assignment['kind']=='wait':
            if self.base.direct_return_feasible(truck.loc_id,truck.truck_type,truck.soc,now+1,19.,home_parking_id=truck.home_parking_id):
                self.assignment_count+=1
                self.base.add_trace(truck,now,now+1,truck.loc_id,truck.loc_id,'dispatch_hold',None,truck.loc_id)
                self.base.push(now+1,truck.truck_id)
                return
            assignment=self.fallback_option(truck,now)
        # Borrow only the unchanged physical execution/recheck routine, not bids,
        # candidate ranking, improvement, matching or any solver.
        from src.centralized_dispatcher import CentralizedMinCostFlowDispatcher
        CentralizedMinCostFlowDispatcher.execute_assignment(self,truck,assignment,now)

    def run(self):
        from causal_dispatch import CausalClock
        kpi=CausalClock.run(self)
        kpi.update(mcf_solver_calls=0,meta_algorithm=self.meta['algorithm'],
                   meta_evaluations=sum(d['evaluations'] for d in self.search_diagnostics),
                   meta_improvements=sum(d['improvements'] for d in self.search_diagnostics),
                   meta_repair_operations=sum(d['repair_operations'] for d in self.search_diagnostics),
                   meta_budget_exhausted_batches=sum(d['budget_exhausted'] for d in self.search_diagnostics),
                   meta_search_diagnostics=self.search_diagnostics)
        return kpi

    def waiting_preserves_return(self,*args):
        from causal_dispatch import CausalClock
        return CausalClock.waiting_preserves_return(self,*args)

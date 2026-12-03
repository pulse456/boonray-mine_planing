"""Public arrival calendars, persistent soft intentions and bounded MCF exchange.

Only the decision layer is changed. Physical admission, execution and replay
remain the frozen V12 environment. Future actual clocks are never consulted.
"""
import math
import heapq
from collections import Counter
from bisect import bisect_right
from types import SimpleNamespace
from fair_dispatch import FairChainD3QN, clone
from meta_search import Decoder
from src.centralized_dispatcher import CentralizedMinCostFlowDispatcher

SPEC=dict(version='arrival-intent-v3',horizon_min=120.,max_productions=2,max_actions=4,
 beam_width=2,first_dump_representatives=4,future_action_limit=8,
 batch_max_wait_min=1.,batch_endgame_min_wait_min=.15,intent_horizon_min=120.,
 intent_max_age_min=150.,intent_overlap_weight=.15,exchange_evaluations=24,
 slot_window_min=120.,production_credit_min=120.,
 early_completion_weight=12.,elapsed_weight=.15,empty_weight=.10,queue_weight=.05,
 illustrative_electricity_per_kwh=1.,illustrative_swap_fee=20.,
 objective_currency_per_min=10.,battery_turnover_weight=.05,
 neural_retraining=False,safety_guard_changes=False)


def gap(intervals,arrival,duration):
    start=arrival
    for a,b in sorted(intervals):
        if start+duration<=a+1e-9:break
        if b>start:start=b
    return start


class ArrivalDecoder(Decoder):
    """Insert predictions by arrival into immutable public service intervals."""
    def __init__(self,snapshot,intervals):
        self.s=snapshot
        self.intervals=intervals
        self.forced_first=None

    def clone(self):
        state=super().clone()
        for rid,values in self.intervals.items():state[0][('intervals',rid)]=tuple(values)
        return state

    def action(self,action,loc,soc,at,home,state,commit=False):
        s=self.s;kind=action[0]
        if kind not in ['transport','swap']:return super().action(action,loc,soc,at,home,state,commit)
        if kind=='transport':
            if soc<s.force_swap_soc:return None
            _,loader,dump=action;t,e=s.route(loc,loader,'empty');lt,le=s.route(loader,dump,'loaded')
            arrival=at+t;duration=s.load_minutes[loader]
            earliest=arrival
            if self.forced_first and self.forced_first[0]==action:
                earliest=max(earliest,self.forced_first[1])
            start=gap(state[0].get(('intervals',loader),()),earliest,duration)
            loaded=start+duration;da=loaded+lt
            ds=gap(state[0].get(('intervals',dump),()),da,s.unload_minutes[dump])
            finish=ds+s.unload_minutes[dump];remaining=soc-e-le
            if remaining<s.reserve_soc-1e-9 or not self.exit(dump,remaining,finish,home,state):return None
            resources=[(loader,start,loaded),(dump,ds,finish)]
            value=dict(loc=dump,soc=remaining,finish=finish,queue=start-arrival+ds-da,
              energy=e+le,tons=100.,kind=kind,empty_min=t,empty_energy=e,
              service_intervals=resources,arrival=arrival,service_start=start,charge_minutes=0.)
        else:
            if soc>=s.preventive_swap_soc:return None
            sid=action[1];t,e=s.route(loc,sid,'empty');remaining=soc-e
            ready,bay=state[1][sid];slot=min(range(len(ready)),key=lambda i:(ready[i],i))
            arrival=at+t
            start=gap(state[0].get(('intervals',sid),()),max(arrival,ready[slot]),s.swap_minutes)
            finish=start+s.swap_minutes
            if remaining<19-1e-9 or not self.exit(sid,100.,finish,home,state):return None
            resources=[(sid,start,finish)]
            value=dict(loc=sid,soc=100.,finish=finish,queue=start-arrival,energy=e,tons=0.,kind=kind,
              empty_min=t,empty_energy=e,service_intervals=resources,arrival=arrival,
              service_start=start,charge_minutes=s.charge(max(0,min(100,remaining))))
            if commit:
                ready[slot]=finish+value['charge_minutes'];state[1][sid][1]=max(bay,finish)
        if finish>s.shift_end+1e-9:return None
        if commit:
            for rid,a,b in resources:
                state[0][('intervals',rid)]=tuple(sorted(state[0].get(('intervals',rid),())+((a,b),)))
                if rid in state[0]:state[0][rid]=max(state[0][rid],b)
        return value


class IntentMCF(FairChainD3QN):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.intents={};self.intent_trace=[];self._active=set();self._soft=[]
        self._selected_chains={};self._score_calls=0;self._trigger_counts=Counter()
        self._slot_starts={};self._pressure={}

    def planner(self,trucks,now):
        s=self.snapshot(trucks,now);s.end=self.base.shift_min
        intervals={rid:[] for rid in s.resources}
        for task in self.base.public_commitments.values():
            for rid,a,b in task['resources']:
                if b>now:intervals.setdefault(rid,[]).append((max(now,a),b))
        for sid,(ready,bay) in s.stations.items():
            intervals[sid]=[(now,bay)] if bay>now else []
        return ArrivalDecoder(s,{k:tuple(sorted(v)) for k,v in intervals.items()})

    def effective_window(self,start):
        remain=self.base.shift_min-start
        return SPEC['batch_endgame_min_wait_min']+(SPEC['batch_max_wait_min']-SPEC['batch_endgame_min_wait_min'])*min(1,max(0,remain/120))

    def can_include_batch_candidate(self,batch,candidate_time,candidate_truck_id,batch_start):
        # Preserve the existing admission/return check; the public clock applies
        # waiting_preserves_return independently before any actual holding.
        ok,reason=CentralizedMinCostFlowDispatcher.can_include_batch_candidate(
            self,batch,candidate_time,candidate_truck_id,batch_start)
        if not ok:self._trigger_counts[reason]+=1;return False,reason
        elapsed=candidate_time-batch_start
        if elapsed>self.effective_window(batch_start)+1e-9:
            self._trigger_counts['window_limit']+=1;return False,'window_limit'
        now=self.current_time
        if any(self.base.trucks[tid].soc<=self.config.force_swap_soc+1 for _,tid in batch):
            self._trigger_counts['energy_urgent']+=1;return False,'energy_urgent'
        ids={tid for _,tid in batch};limit=batch_start+self.effective_window(batch_start)
        releases=[v['release'] for tid,v in self.intents.items() if tid not in ids
          and now-.25<=v['release']<=limit+.25]
        # Actual pending requests are known. Public releases are merely forecasts,
        # not admissions; a missed forecast never creates a fictitious vehicle.
        overlaps=len(batch)>1 or bool(releases)
        if overlaps:
            self._trigger_counts['public_coordination_hold']+=1
            return True,'public_coordination_hold'
        self._trigger_counts['no_near_public_opportunity']+=1
        return False,'no_near_public_opportunity'

    def prepare_soft(self,trucks,now,decoder):
        self._active={t.truck_id for t in trucks};self._soft=[]
        for tid in list(self.intents):
            v=self.intents[tid]
            if tid in self._active or now-v['created']>SPEC['intent_max_age_min']:
                self.intents.pop(tid);continue
            at=max(now,v['release'])
            if at>now+SPEC['intent_horizon_min']:continue
            state=decoder.clone()
            value=decoder.action(v['next_action'],v['loc'],v['soc'],at,v['home'],state)
            if value:
                self._soft.extend((rid,a,b,tid) for rid,a,b in value['service_intervals'])
        if self._soft:
            self.chain_counts['batches_with_other_vehicle_intents']+=1
            self.chain_counts['soft_intent_intervals_seen']+=len(self._soft)
        # Exact interval-overlap integral, replacing repeated scans of all
        # intentions inside beam scoring. No weights or candidate rules change.
        events={}
        for rid,a,b,tid in self._soft:
            ev=events.setdefault(rid,Counter());ev[a]+=1;ev[b]-=1
        self._pressure={}
        for rid,ev in events.items():
            times=sorted(ev);areas=[];rates=[];area=rate=0.;last=times[0]
            for at in times:
                area+=(at-last)*rate;areas.append(area);rate+=ev[at];rates.append(rate);last=at
            self._pressure[rid]=(times,areas,rates)

    def overlap_integral(self,rid,a,b):
        values=self._pressure.get(rid)
        if not values:return 0.
        times,areas,rates=values
        def primitive(at):
            i=bisect_right(times,at)-1
            return 0. if i<0 else areas[i]+(at-times[i])*rates[i]
        return max(0.,primitive(b)-primitive(a))

    def chain_value(self,chain,now):
        if not chain:return -1e6
        H=min(120.,self.base.shift_min-now)
        if H<=1e-9:return -1e6
        equivalent=early=0.;last=now
        for v in chain:
            if v['tons']:
                equivalent+=max(0,min(1,(now+H-last)/max(1e-9,v['finish']-last)))
                early+=max(0,now+H-v['finish'])/H
            last=v['finish']
        energy=sum(v['energy'] for v in chain)
        swaps=sum(v['kind']=='swap' for v in chain)
        money=energy*8*SPEC['illustrative_electricity_per_kwh']+swaps*SPEC['illustrative_swap_fee']
        overlap=sum(self.overlap_integral(rid,a,b) for v in chain for rid,a,b in v.get('service_intervals',[]))
        turnover=sum(v.get('charge_minutes',0)/max(1,len(self.base.stations[0].full_battery_ready))
                     for v in chain if v['kind']=='swap')
        return (SPEC['production_credit_min']*equivalent+SPEC['early_completion_weight']*early
          -SPEC['elapsed_weight']*min(H,max(0,chain[-1]['finish']-now))
          -SPEC['empty_weight']*sum(v.get('empty_min',0) for v in chain)
          -SPEC['queue_weight']*sum(v['queue'] for v in chain)
          -money/SPEC['objective_currency_per_min']-SPEC['battery_turnover_weight']*turnover
          -SPEC['intent_overlap_weight']*overlap)

    def evaluate(self,decoder,truck,action,now,duplicate=0,state_override=None,slot_start=None):
        self._evaluations+=1
        state=clone(state_override) if state_override is not None else decoder.clone()
        decoder.forced_first=(action,slot_start) if slot_start is not None else None
        first=decoder.action(action,truck.loc_id,truck.soc,now,truck.home_parking_id,state,commit=True)
        decoder.forced_first=None
        if first is None:return None
        first=dict(first,action=action)
        chain,_=self.extend(decoder,[first],state,truck.home_parking_id)
        return dict(cost=-self.chain_value(chain,now),first=first,first_action=action,
          predicted_productions=sum(v['tons']>0 for v in chain),projected_finish=chain[-1]['finish'],
          planned_chain=chain,slot_start=slot_start)

    def options(self,truck,now,batch_size,decoder,full_exit=False):
        # Reuse V2 masks, complete task chain guards and opportunity-swap rules.
        self._variants.pop(truck.truck_id,None)
        initial=super().options(truck,now,1,decoder,full_exit)
        raw=self._variants.get(truck.truck_id,initial)
        unique={}
        for a in raw:
            key=a.get('first_action',(a['kind'],a['task_id']))
            if key not in unique or a['cost']<unique[key]['cost']:unique[key]=a
        pool=[]
        for a in unique.values():
            if a['kind']!='transport':
                if a['kind']=='swap':
                    for j in range(batch_size):pool.append(dict(a,task_id=f"swap:{a['station'].station_id}#{j}"))
                else:pool.append(a)
                continue
            rid=a['shovel'].shovel_id;arrival=a['first']['arrival'];duration=decoder.s.load_minutes[rid]
            slots=self._slot_starts[rid]
            viable=[(j,t) for j,t in enumerate(slots) if t+1e-8>=arrival][:min(4,batch_size)]
            for j,start in viable:
                value=self.evaluate(decoder,truck,a['first_action'],now,slot_start=start)
                if value:pool.append(dict(a,**value,task_id=f'{rid}#{j}',reason='arrival_service_opportunity'))
        if not pool:return initial
        self._variants[truck.truck_id]=pool
        grouped={}
        for a in pool:
            key=(a['kind'],a['task_id'])
            if key not in grouped or a['cost']<grouped[key]['cost']:grouped[key]=a
        return list(grouped.values())

    def fallback_option(self,truck,now):
        """Refresh candidates after real preceding commitments, never stale slots."""
        self.chain_counts['execution_candidate_refreshes']+=1
        decoder=self.planner([truck],now);pool=[]
        if truck.soc>=self.config.force_swap_soc:
            for s in self.base.shovels:
                for d in self.base.dump_servers[s.material]:
                    if self.base.estimate_cycle(truck.loc_id,truck.truck_type,truck.soc,s,now,
                       safety_soc=self.config.safety_soc,home_parking_id=truck.home_parking_id,
                       dump_id_override=d.resource_id) is None:continue
                    value=self.evaluate(decoder,truck,('transport',s.shovel_id,d.resource_id),now)
                    if value:pool.append(dict(kind='transport',task_id=s.shovel_id+'#0',
                       shovel=s,dump_id=d.resource_id,reason='refreshed_public_candidate',**value))
        if truck.soc<self.config.preventive_swap_soc:
            for s in self.base.stations:
                if super().swap_bid(truck,s,now,0) is None:continue
                value=self.evaluate(decoder,truck,('swap',s.station_id),now)
                if value:pool.append(dict(kind='swap',task_id='swap:'+s.station_id+'#0',
                   station=s,reason='refreshed_public_swap',**value))
        if pool:return min(pool,key=lambda a:(a['cost'],a['task_id']))
        direct=self.return_bid(truck,now)
        if direct:return dict(direct,reason='refreshed_safe_exit')
        return dict(kind='hold',task_id='hold:'+truck.truck_id,cost=self.config.big_m,reason='no_safe_action')

    def common_evaluation(self,assignments,decoder):
        self._score_calls+=1
        state=decoder.clone();chains={};pending=[];byid={t.truck_id:t for t,a in assignments}
        # Physical service insertion is ordered by forecast arrival, not SOC.
        ordered=sorted(assignments,key=lambda x:(x[1].get('first',{}).get('arrival',decoder.s.now),x[0].truck_id))
        total_other=0.
        for t,a in ordered:
            if a['kind'] not in ['transport','swap']:
                total_other-=1e5 if a['kind'] in ['return','hold'] else a['cost'];continue
            action=a['first_action'];decoder.forced_first=(action,a['slot_start']) if a.get('slot_start') is not None else None
            v=decoder.action(action,t.loc_id,t.soc,decoder.s.now,t.home_parking_id,state,commit=True);decoder.forced_first=None
            if v is None:return -1e9,{},state
            chains[t.truck_id]=[dict(v,action=action)]
            heapq.heappush(pending,(v['finish'],t.truck_id))
        while pending:
            at,tid=heapq.heappop(pending);chain=chains[tid];t=byid[tid]
            if len(chain)>=4 or sum(v['tons']>0 for v in chain)>=2 or at>=min(decoder.s.now+120,self.base.shift_min):continue
            extended,_=self.extend(decoder,chain,state,t.home_parking_id)
            if len(extended)<=len(chain):continue
            action=extended[len(chain)]['action'];last=chain[-1]
            v=decoder.action(action,last['loc'],last['soc'],at,t.home_parking_id,state,commit=True)
            if v:
                chain.append(dict(v,action=action));heapq.heappush(pending,(v['finish'],tid))
        return total_other+sum(self.chain_value(c,decoder.s.now) for c in chains.values()),chains,state

    def clear_batch(self,trucks,now):
        self._variants={};decoder=self.planner(trucks,now);self.prepare_soft(trucks,now,decoder)
        self._slot_starts={}
        for shovel in self.base.shovels:
            rid=shovel.shovel_id;duration=decoder.s.load_minutes[rid]
            arrivals=[now+decoder.s.route(t.loc_id,rid,'empty')[0] for t in trucks]
            cursor=min(arrivals);slots=[]
            while cursor<=max(arrivals)+SPEC['slot_window_min']:
                start=gap(decoder.intervals.get(rid,()),cursor,duration);slots.append(start);cursor=start+duration
            self._slot_starts[rid]=slots
        options={t.truck_id:self.options(t,now,len(trucks),decoder) for t in trucks}
        self.chain_counts['candidate_options']+=sum(map(len,options.values()))
        incumbent=self.clear_batch_ortools_min_cost_flow(trucks,options,now)
        best,chains,_=self.common_evaluation(incumbent,decoder)
        if len(trucks)>1:self.chain_counts['arrival_multi_vehicle_batches']+=1
        # Finite coordinate and pair exchange, evaluated against the SAME score.
        candidates=[]
        for i,(t,a) in enumerate(incumbent):
            alternatives=sorted(self._variants.get(t.truck_id,options[t.truck_id]),key=lambda a:a['cost'])
            distinct=[];seen=set()
            for alt in alternatives:
                sig=(alt.get('first_action'),alt.get('slot_start'),alt['kind'])
                if sig in seen:continue
                seen.add(sig);distinct.append(alt)
                if len(distinct)>=3:break
            for alt in distinct:
                if alt==a:continue
                proposal=list(incumbent);proposal[i]=(t,alt)
                keys=[(x['kind'],x['task_id']) for _,x in proposal]
                if len(set(keys))==len(keys):candidates.append(proposal)
        for i,(ta,aa) in enumerate(incumbent):
            for j in range(i+1,len(incumbent)):
                tb,ab=incumbent[j]
                if aa['kind'] not in ['transport','swap'] or ab['kind'] not in ['transport','swap']:continue
                va=next((x for x in self._variants[ta.truck_id] if x.get('first_action')==ab['first_action'] and x['task_id']==ab['task_id']),None)
                vb=next((x for x in self._variants[tb.truck_id] if x.get('first_action')==aa['first_action'] and x['task_id']==aa['task_id']),None)
                if va and vb:
                    proposal=list(incumbent);proposal[i]=(ta,va);proposal[j]=(tb,vb);candidates.insert(0,proposal)
        for proposal in candidates[:SPEC['exchange_evaluations']]:
            self.chain_counts['exchange_evaluations']+=1
            value,c,_=self.common_evaluation(proposal,decoder)
            if value>best+1e-9:
                incumbent,best,chains=proposal,value,c;self.chain_counts['exchange_accepted']+=1
        self._selected_chains=chains
        return sorted(incumbent,key=lambda x:(x[1].get('first',{}).get('arrival',now),x[0].truck_id))

    def execute_assignment(self,truck,assignment,now):
        tid=truck.truck_id;chain=self._selected_chains.get(tid,[])
        super().execute_assignment(truck,assignment,now)
        if len(chain)<2:return
        first=chain[0];kind=assignment['kind']
        if kind=='transport':
            task=self.base.public_commitments.get(tid)
            verified=bool(task and any(rid==first['loc'] for rid,a,b in task['resources']))
        elif kind=='swap':
            p=self.base.pending_swap_arrivals.get(tid)
            verified=bool(p and p['station'].station_id==first['loc'])
        else:verified=False
        if verified:
            self.intents[tid]=dict(created=now,release=first['finish'],loc=first['loc'],soc=first['soc'],
              home=truck.home_parking_id,next_action=chain[1]['action'])
            self.chain_counts['persistent_intents_published']+=1
            self.intent_trace.append(dict(time=now,truck=tid,**self.intents[tid]))

    def run(self):
        result=super().run();result['chain_method_spec']=SPEC
        result.update(intent_trigger_counts=dict(self._trigger_counts),intent_calendar_trace=self.intent_trace,
          joint_score_calls=self._score_calls,chain_diagnostics=dict(self.chain_counts))
        return result

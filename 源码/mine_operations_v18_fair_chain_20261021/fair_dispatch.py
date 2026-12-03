"""Fair production-depth preview, diverse tasks and public-calendar coordination."""
import math
import heapq
from collections import Counter
from mixed_dispatch import MixedChainD3QN
from causal_dispatch import EnhancedD3QN

SPEC=dict(version='mixed-fair-chain-v2',horizon_min=120.,max_productions=2,max_actions=4,
          beam_width=2,first_dump_representatives=4,future_action_limit=8,
          common_calendar_rounds=2,event_rechecks_max=3,event_candidates_max=6,
          production_credit_min=120.,elapsed_weight=.15,queue_weight=.05,energy_weight=.02,
          battery_turnover_weight=.05,neural_retraining=False,safety_guard_changes=False)


def clone(state):
    return [dict(state[0]),{k:[list(v[0]),v[1]] for k,v in state[1].items()}]


class FairChainD3QN(MixedChainD3QN):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._variants={}
        self._event_waits={}
        self._exit_context={}
        self._evaluations=0

    def chain_value(self,chain,now):
        if not chain:return -1e6
        horizon=min(SPEC['horizon_min'],self.base.shift_min-now)
        if horizon<=1e-9:return -1e6
        equivalent=0.;last=now
        for value in chain:
            if value['tons']:
                equivalent+=max(0.,min(1.,(now+horizon-last)/max(1e-9,value['finish']-last)))
            last=value['finish']
        return (SPEC['production_credit_min']*equivalent
              -SPEC['elapsed_weight']*min(horizon,max(0.,chain[-1]['finish']-now))
              -SPEC['queue_weight']*sum(v['queue'] for v in chain)
              -SPEC['energy_weight']*sum(v['energy'] for v in chain))

    def ranked_transports(self,decoder,loc,soc,at,state,limit=None):
        """Diverse low-cost representatives, not just the nearest two shovels."""
        if soc<self.config.force_swap_soc:return []
        s=decoder.s;ranked=[]
        for a in s.catalog:
            if a[0]!='transport':continue
            t,e=s.route(loc,a[1],'empty');lt,le=s.route(a[1],a[2],'loaded')
            if soc-e-le<s.reserve_soc-1e-9:continue
            load=max(at+t,state[0][a[1]])+s.load_minutes[a[1]]
            finish=max(load+lt,state[0][a[2]])+s.unload_minutes[a[2]]
            if finish>s.shift_end+1e-9:continue
            material=self.shovel_by_id[a[1]].material
            ranked.append((finish,e+le,t,material,a))
        if limit is None:return [x[-1] for x in ranked]
        keep=[]
        def add(row):
            if row[-1] not in keep:keep.append(row[-1])
        for material in ['coal','spoil']:
            values=[x for x in ranked if x[3]==material]
            for row in sorted(values,key=lambda x:(x[0],x[1],x[-1]))[:2]:add(row)
            if values:add(min(values,key=lambda x:(x[1],x[0],x[-1])))
        for row in sorted(ranked,key=lambda x:(x[0],x[1],x[-1])):
            if len(keep)>=limit:break
            add(row)
        return keep[:limit]

    def expansions(self,decoder,last,state,home):
        s=decoder.s
        actions=self.ranked_transports(decoder,last['loc'],last['soc'],last['finish'],state,SPEC['future_action_limit'])
        # Crucially, opportunity swaps are compared even when a direct job exists.
        if last['soc']<s.preventive_swap_soc:
            actions += [('swap',sid) for sid in s.stations]
        values=[]
        for action in actions:
            st=clone(state)
            v=decoder.action(action,last['loc'],last['soc'],last['finish'],home,st,commit=True)
            if v is not None:
                v=dict(v,action=action);values.append((v,st))
        return values

    def extend(self,decoder,chain,state,home):
        """All first-action types receive the same two-production/four-action cap."""
        now=decoder.s.now;beam=[(chain,clone(state))];best=(chain,clone(state))
        for _ in range(SPEC['max_actions']-len(chain)):
            candidates=[]
            for existing,st in beam:
                if (sum(v['tons']>0 for v in existing)>=SPEC['max_productions'] or
                    existing[-1]['finish']>=min(self.base.shift_min,now+SPEC['horizon_min'])):
                    continue
                for v,newstate in self.expansions(decoder,existing[-1],st,home):
                    # Consecutive full swaps have no productive meaning.
                    if existing[-1]['kind']=='swap' and v['kind']=='swap':continue
                    item=(existing+[v],newstate);candidates.append(item)
                    if self.chain_value(item[0],now)>self.chain_value(best[0],now)+1e-9:best=item
            if not candidates:break
            # Protect a swap-first branch from disappearing before its production
            # becomes visible. Keep a best job and best swap extension when present.
            candidates.sort(key=lambda x:(-self.chain_value(x[0],now),x[0][-1]['finish'],repr(x[0][-1]['action'])))
            selected=[]
            for kind in ['transport','swap']:
                found=next((x for x in candidates if x[0][-1]['kind']==kind),None)
                if found:selected.append(found)
            for item in candidates:
                if len(selected)>=SPEC['beam_width']:break
                if not any(item is x for x in selected):selected.append(item)
            beam=selected[:SPEC['beam_width']]
        return best

    def evaluate(self,decoder,truck,action,now,duplicate=0,state_override=None):
        self._evaluations+=1
        state=clone(state_override) if state_override is not None else decoder.clone()
        if action[0]=='transport' and state_override is None:
            state[0][action[1]]+=duplicate*decoder.s.load_minutes[action[1]]
        first=decoder.action(action,truck.loc_id,truck.soc,now,truck.home_parking_id,state,commit=True)
        if first is None:return None
        first=dict(first,action=action)
        chain,final=self.extend(decoder,[first],state,truck.home_parking_id)
        self._scoring_tid=truck.truck_id
        marginal=self.marginal_price(action,first,duplicate,now)
        # Explicit battery turnover burden is a time cost, never a money price.
        turnover=0.
        for v in chain:
            if v['kind']=='swap':
                sid=v['action'][1]
                # Starting SOC before the swap equals 100 minus charge deficit;
                # recover it from the preceding state for fair chain accounting.
                index=chain.index(v);prior_soc=truck.soc if index==0 else chain[index-1]['soc']
                _,need=decoder.s.route(truck.loc_id if index==0 else chain[index-1]['loc'],sid,'empty')
                turnover+=decoder.s.charge(max(0,min(100,prior_soc-need)))/max(1,len(decoder.s.stations[sid][0]))
        score=self.chain_value(chain,now)-marginal-SPEC['battery_turnover_weight']*turnover
        return dict(cost=-score,first=first,predicted_productions=sum(v['tons']>0 for v in chain),
                    projected_finish=chain[-1]['finish'],first_action=action,
                    planned_chain=chain,turnover_time_proxy=turnover)

    def shortlist_dumps(self,truck,shovel,now):
        b=self.base;feasible=[]
        for dump in b.dump_servers[shovel.material]:
            self.chain_counts['transport_pairs_examined']+=1
            e=b.estimate_cycle(truck.loc_id,truck.truck_type,truck.soc,shovel,now,
               safety_soc=self.config.safety_soc,home_parking_id=truck.home_parking_id,dump_id_override=dump.resource_id)
            if e is None:
                self.chain_counts['public_transport_guard_rejected']+=1;continue
            # Downstream opportunity includes complete next-cycle travel and
            # service pressure, not simply distance to any nearby shovel.
            downstream=[]
            for nxt in b.shovels:
                t,need=self.plan_route(dump.resource_id,nxt.shovel_id,'empty')
                tail=min(self.plan_route(nxt.shovel_id,d.resource_id,'loaded')[0]+b.unload_time(nxt.material)
                         for d in b.dump_servers[nxt.material])
                downstream.append(max(e['finish']+t,b.forecast_finish(nxt.shovel_id,now))+nxt.loading_min*1.1+tail)
            to_swap=min(self.plan_route(dump.resource_id,s.station_id,'empty')[0] for s in b.stations)
            feasible.append((dump.resource_id,e,min(downstream),to_swap))
        keep=[]
        keys=[lambda x:(x[1]['finish'],x[0]),lambda x:(-x[1]['remaining_soc'],x[0]),
              lambda x:(x[2],x[1]['finish'],x[0]),lambda x:(x[3],x[1]['finish'],x[0])]
        for key in keys:
            if feasible:
                item=min(feasible,key=key)
                if item[0] not in [x[0] for x in keep]:keep.append(item)
        for item in sorted(feasible,key=lambda x:(x[2],x[1]['finish'],x[0])):
            if len(keep)>=SPEC['first_dump_representatives']:break
            if item[0] not in [x[0] for x in keep]:keep.append(item)
        return keep,feasible

    def has_future_production(self,truck,at):
        """Full public transport check at an announced recheck time."""
        if truck.soc>=self.config.force_swap_soc:
            for shovel in self.base.shovels:
                for dump in self.base.dump_servers[shovel.material]:
                    if self.base.estimate_cycle(truck.loc_id,truck.truck_type,truck.soc,shovel,at,
                       safety_soc=self.config.safety_soc,home_parking_id=truck.home_parking_id,dump_id_override=dump.resource_id):
                        return True
        if truck.soc<self.config.preventive_swap_soc:
            decoder=self.planner([truck],at)
            for station in self.base.stations:
                if EnhancedD3QN.swap_bid(self,truck,station,at,0) is None:continue
                value=self.evaluate(decoder,truck,('swap',station.station_id),at)
                if value and value['predicted_productions']:return True
        return False

    def wait_bid(self,truck,now):
        if self._event_waits.get(truck.truck_id,0)>=SPEC['event_rechecks_max']:return None
        announced=[]
        for task in self.base.public_commitments.values():
            announced += [(end,'public_service_release') for rid,start,end in task['resources'] if end>now+1e-6]
        for station in self.base.stations:
            ready,bay=self.base.public_station_state(station)
            announced += [(t,'public_battery_ready') for t in ready if t>now+1e-6]
            if bay>now+1e-6:announced.append((bay,'public_swap_bay_release'))
        unique={}
        for at,reason in announced:
            if at<=min(self.base.shift_min,now+SPEC['horizon_min']):unique.setdefault(at,reason)
        for at in sorted(unique)[:SPEC['event_candidates_max']]:
            delay=at-now
            if not self.waiting_preserves_return([(now,truck.truck_id)],now,delay):continue
            if self.base.return_plan(truck.loc_id,truck.truck_type,truck.soc,at,19.,home_parking_id=truck.home_parking_id) is None:continue
            if not self.has_future_production(truck,at):continue
            return dict(kind='wait',task_id='wait:'+truck.truck_id,cost=delay,delay_min=delay,
                        recheck_at=at,reason=unique[at])
        return None

    def options(self,truck,now,batch_size,decoder,full_exit=False):
        b=self.base;c=self.config;pool=[];full_count=0
        if truck.soc>=c.force_swap_soc:
            for shovel in b.shovels:
                selected,all_feasible=self.shortlist_dumps(truck,shovel,now)
                full_count+=len(all_feasible)
                candidates=all_feasible if full_exit else selected
                slots=min(batch_size,c.max_duplicates_per_shovel,max(1,math.ceil(batch_size/len(b.shovels))+2))
                for dump_id,*_ in candidates:
                    a=('transport',shovel.shovel_id,dump_id)
                    value=self.evaluate(decoder,truck,a,now)
                    if value is None:continue
                    for slot in range(slots):
                        # Shared slot surcharge is conditional sequencing, not
                        # an extra physical loader for each dump alternative.
                        cost=value['cost']+slot*decoder.s.load_minutes[shovel.shovel_id]
                        pool.append(dict(kind='transport',task_id=f'{shovel.shovel_id}#{slot}',
                           shovel=shovel,dump_id=dump_id,reason='fair_productive_chain',**dict(value,cost=cost)))
        swaps=[]
        if truck.soc<c.preventive_swap_soc:
            for station in b.stations:
                if EnhancedD3QN.swap_bid(self,truck,station,now,0) is None:continue
                value=self.evaluate(decoder,truck,('swap',station.station_id),now)
                if value is None:continue
                if value['predicted_productions'] or truck.soc<c.force_swap_soc:
                    for slot in range(batch_size):
                        swaps.append(dict(kind='swap',station=station,task_id=f'swap:{station.station_id}#{slot}',
                           reason='forced_energy' if truck.soc<c.force_swap_soc else 'fair_opportunity_swap',
                           **dict(value,cost=value['cost']+slot*c.swap_slot_penalty)))
                else:self.chain_counts['unproductive_preventive_swap_filtered']+=1
        if truck.soc<c.force_swap_soc and swaps:pool=swaps
        else:pool+=swaps
        if not pool and not full_exit:
            self.chain_counts['full_exit_candidate_reviews']+=1
            return self.options(truck,now,batch_size,decoder,full_exit=True)
        if pool:
            # A private, prohibitively priced safe-exit arc prevents the generic
            # MCF dummy fallback from duplicating a shared slot when the finite
            # virtual catalogue has insufficient matching capacity. It cannot
            # beat an available productive assignment on ordinary costs.
            direct=self.return_bid(truck,now)
            if direct:pool.append(dict(direct,cost=1e5,reason='shared_slot_no_safe_deferral'))
            self._variants[truck.truck_id]=pool
            grouped={}
            for option in pool:
                key=(option['kind'],option['task_id'])
                if key not in grouped or option['cost']<grouped[key]['cost']:grouped[key]=option
            return list(grouped.values())
        self._exit_context[truck.truck_id]=dict(public_transport_count=full_count,forced_swap=truck.soc<c.force_swap_soc,
                                               full_catalog_checked=full_exit)
        wait=self.wait_bid(truck,now)
        if wait:return [wait]
        direct=self.return_bid(truck,now)
        if direct:return [dict(direct,reason='full_review_no_productive_public_event')]
        exits=[dict(a,reason='required_safe_exit') for s in b.stations
               if (a:=EnhancedD3QN.swap_bid(self,truck,s,now,0)) is not None]
        if exits:return exits
        return [dict(kind='hold',task_id='hold:'+truck.truck_id,cost=c.big_m,reason='no_safe_action')]

    def common_evaluation(self,assignments,decoder):
        """Commit ALL first plans before any future plan, using one copy."""
        state=decoder.clone();chains={};queue=[];byid={t.truck_id:t for t,a in assignments}
        for truck,option in assignments:
            if option['kind'] not in ['transport','swap']:continue
            a=option['first_action']
            value=decoder.action(a,truck.loc_id,truck.soc,decoder.s.now,truck.home_parking_id,state,commit=True)
            if value is None:return -1e9,{},state
            value=dict(value,action=a);chains[truck.truck_id]=[value]
            heapq.heappush(queue,(value['finish'],truck.truck_id))
        while queue:
            at,tid=heapq.heappop(queue);chain=chains[tid];truck=byid[tid]
            if len(chain)>=SPEC['max_actions'] or sum(v['tons']>0 for v in chain)>=SPEC['max_productions']:continue
            if at>=min(decoder.s.now+SPEC['horizon_min'],self.base.shift_min):continue
            extended,_=self.extend(decoder,chain,state,truck.home_parking_id)
            if len(extended)<=len(chain):continue
            a=extended[len(chain)]['action'];last=chain[-1]
            value=decoder.action(a,last['loc'],last['soc'],at,truck.home_parking_id,state,commit=True)
            if value is None:continue
            chain.append(dict(value,action=a));heapq.heappush(queue,(value['finish'],tid))
        value=sum(self.chain_value(chain,decoder.s.now) for chain in chains.values())
        return value,chains,state

    def clear_batch(self,trucks,now):
        self._variants={};decoder=self.planner(trucks,now)
        options={t.truck_id:self.options(t,now,len(trucks),decoder) for t in trucks}
        self.chain_counts['candidate_options']+=sum(map(len,options.values()))
        incumbent=self.clear_batch_ortools_min_cost_flow(trucks,options,now)
        best,chains,_=self.common_evaluation(incumbent,decoder)
        if len(trucks)>1:
            self.chain_counts['common_calendar_batches']+=1
            for _ in range(SPEC['common_calendar_rounds']):
                repriced={}
                for truck in trucks:
                    state=decoder.clone()
                    # Marginal costs see other current first actions. Future
                    # claims are evaluated jointly, not installed as real work.
                    for other,a in incumbent:
                        if other.truck_id==truck.truck_id or a['kind'] not in ['transport','swap']:continue
                        decoder.action(a['first_action'],other.loc_id,other.soc,now,other.home_parking_id,state,commit=True)
                    grouped={}
                    for option in self._variants.get(truck.truck_id,options[truck.truck_id]):
                        updated=option
                        if option['kind'] in ['transport','swap']:
                            value=self.evaluate(decoder,truck,option['first_action'],now,state_override=state)
                            if value is None:continue
                            slot=int(option['task_id'].rsplit('#',1)[1])
                            surcharge=slot*(decoder.s.load_minutes[option['shovel'].shovel_id] if option['kind']=='transport' else self.config.swap_slot_penalty)
                            updated=dict(option,**dict(value,cost=value['cost']+surcharge))
                        key=(updated['kind'],updated['task_id'])
                        if key not in grouped or updated['cost']<grouped[key]['cost']:grouped[key]=updated
                    repriced[truck.truck_id]=list(grouped.values()) or options[truck.truck_id]
                proposal=self.clear_batch_ortools_min_cost_flow(trucks,repriced,now)
                value,newchains,_=self.common_evaluation(proposal,decoder)
                self.chain_counts['common_calendar_rounds']+=1
                if value>best+1e-9:
                    best,chains,incumbent=value,newchains,proposal
                    self.chain_counts['common_calendar_accepted']+=1
                else:break
        self.chain_counts['first_action_swap_two_production_previews']+=sum(
            a['kind']=='swap' and a.get('predicted_productions')==2 for t,a in incumbent)
        return incumbent

    def execute_assignment(self,truck,assignment,now):
        tid=truck.truck_id
        if assignment['kind']=='wait':
            self._event_waits[tid]=self._event_waits.get(tid,0)+1
            self.chain_counts['event_rechecks_scheduled']+=1
            # Parent executor revalidates the same public wait. Do not consume
            # the recheck count until it has constructed its validated bid.
            self._event_waits[tid]-=1
            before=len(self.chain_decisions)
            super().execute_assignment(truck,assignment,now)
            if len(self.chain_decisions)>before and self.chain_decisions[-1]['kind']=='wait':
                self._event_waits[tid]=self._event_waits.get(tid,0)+1
                self.chain_decisions[-1].update(recheck_at=assignment.get('recheck_at'),delay_min=assignment.get('delay_min'))
            return
        if assignment['kind']=='return':
            self.chain_decisions.append(dict(time_min=now,truck=tid,kind='exit_review',
                       reason=assignment.get('reason'),**self._exit_context.get(tid,{})))
        if assignment['kind'] in ['transport','swap']:
            if self._event_waits.pop(tid,0):self.chain_counts['productive_actions_after_event_wait']+=1
        super().execute_assignment(truck,assignment,now)

    def run(self):
        result=super().run()
        result.update(chain_method_spec=SPEC,fair_chain_evaluations=self._evaluations)
        return result

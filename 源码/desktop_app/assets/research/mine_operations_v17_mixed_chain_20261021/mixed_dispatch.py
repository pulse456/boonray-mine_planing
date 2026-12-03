"""Task-chain candidate and continuation adapter; no changes to physical guards."""
import math
from collections import Counter
from causal_dispatch import EnhancedD3QN
from meta_search import MetaDispatcher, Decoder

SPEC = dict(version='mixed-chain-v1', horizon_min=120., alternatives_per_shovel=3,
            successor_shovels_per_material=2, max_vehicle_wait_min=5.,
            vehicle_wait_step_min=1., production_credit_min=120.,
            elapsed_weight=.15, queue_weight=.05, energy_weight=.02,
            neural_retraining=False, safety_guard_changes=False)


class MixedChainD3QN(EnhancedD3QN):
    """Retains D3QN triggering and shared MCF slots, replaces candidate values."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.station_by_id={s.station_id:s for s in self.base.stations}
        self.route_cache={}
        self.wait_streak={}
        self.chain_counts=Counter()
        self.chain_decisions=[]
        self._planner=None

    plan_route=MetaDispatcher.plan_route
    snapshot=MetaDispatcher.snapshot

    def planner(self,trucks,now):
        snapshot=self.snapshot(trucks,now)
        # Full shift permits cross-window first actions. 120 min is for value,
        # never a new admission deadline or a replacement for public guards.
        snapshot.end=self.base.shift_min
        decoder=Decoder.__new__(Decoder)
        decoder.s=snapshot
        return decoder

    def next_actions(self,loc,snapshot):
        by_material={}
        for shovel in self.base.shovels:
            t,e=snapshot.route(loc,shovel.shovel_id,'empty')
            by_material.setdefault(shovel.material,[]).append((t,e,shovel.shovel_id))
        chosen=set()
        for values in by_material.values():
            chosen.update(sid for _,_,sid in sorted(values)[:SPEC['successor_shovels_per_material']])
        return [a for a in snapshot.catalog if a[0]=='transport' and a[1] in chosen]

    def best_successor(self,decoder,first,state,home):
        """One further production, with a necessary intervening swap if needed."""
        s=decoder.s
        options=[]
        for action in self.next_actions(first['loc'],s):
            value=decoder.action(action,first['loc'],first['soc'],first['finish'],home,state)
            if value:
                options.append(([value],state,action))
        # Only consider a bridging swap when a direct next production is absent
        # or forced by the unchanged operational SOC threshold.
        if not options:
            for sid in s.stations:
                st=decoder.clone() if state is None else [dict(state[0]),{k:[list(v[0]),v[1]] for k,v in state[1].items()}]
                swap=decoder.action(('swap',sid),first['loc'],first['soc'],first['finish'],home,st,commit=True)
                if swap is None:continue
                for action in self.next_actions(sid,s):
                    value=decoder.action(action,sid,100.,swap['finish'],home,st)
                    if value:options.append(([swap,value],st,action))
        if not options:return []
        # No search random numbers and no future execution draws.
        chain,_,_=max(options,key=lambda x:(self.chain_value([first]+x[0],s.now),-x[0][-1]['finish'],repr(x[2])))
        return chain

    def chain_value(self,chain,now):
        horizon=min(SPEC['horizon_min'],self.base.shift_min-now)
        if horizon<=1e-9:return -1e6
        # Each predicted completion receives full credit within H; a production
        # crossing H gets a fractional terminal credit, not real booked tonnage.
        equivalent=0.
        last=now
        for value in chain:
            if value['tons']:
                equivalent+=max(0.,min(1.,(now+horizon-last)/max(1e-9,value['finish']-last)))
            last=value['finish']
        elapsed=min(horizon,max(0.,chain[-1]['finish']-now))
        queue=sum(v['queue'] for v in chain)
        energy=sum(v['energy'] for v in chain)
        return (SPEC['production_credit_min']*equivalent-SPEC['elapsed_weight']*elapsed
                -SPEC['queue_weight']*queue-SPEC['energy_weight']*energy)

    def marginal_price(self,action,first,duplicate,now):
        if action[0]=='transport':
            shovel=self.shovel_by_id[action[1]]
            arrival=now+self.plan_route(self.base.trucks[self._scoring_tid].loc_id,action[1],'empty')[0]
            credit=shovel.loading_min/(1+duplicate) if self.base.forecast_finish(action[1],now)<=arrival else 0.
            occupied=sum(max(0,min(now+30,end)-max(now,start))
                         for task in self.base.public_commitments.values()
                         for rid,start,end in task['resources'] if rid==action[2])
            pressure=self.base.unload_time(shovel.material)*min(1,occupied/30)
            return -self.config.alpha*credit+self.config.beta*pressure
        if action[0]=='swap':
            ready,_=self.base.public_station_state(self.station_by_id[action[1]])
            return self.config.beta*self.base.swap_service_time*sum(v>now for v in ready)/max(1,len(ready))
        return 0.

    def evaluate(self,decoder,truck,action,now,duplicate=0):
        state=decoder.clone()
        if action[0]=='transport':
            state[0][action[1]]+=duplicate*decoder.s.load_minutes[action[1]]
        first=decoder.action(action,truck.loc_id,truck.soc,now,truck.home_parking_id,state,commit=True)
        if first is None:return None
        chain=[first]+self.best_successor(decoder,first,state,truck.home_parking_id)
        productive=sum(v['tons']>0 for v in chain)
        self._scoring_tid=truck.truck_id
        cost=-self.chain_value(chain,now)+self.marginal_price(action,first,duplicate,now)
        return dict(cost=cost,first=first,predicted_productions=productive,
                    projected_finish=chain[-1]['finish'],first_action=action)

    def wait_bid(self,truck,now):
        used=self.wait_streak.get(truck.truck_id,0.)
        delay=min(SPEC['vehicle_wait_step_min'],SPEC['max_vehicle_wait_min']-used)
        if delay<=1e-9 or now+delay>self.base.shift_min:return None
        # Identical public waiting guard, not the private event heap.
        if not self.waiting_preserves_return([(now,truck.truck_id)],now,delay):return None
        # Also require an explicit feasible exit from the delayed state.
        if self.base.return_plan(truck.loc_id,truck.truck_type,truck.soc,now+delay,19.,home_parking_id=truck.home_parking_id) is None:return None
        return dict(kind='wait',task_id='wait:'+truck.truck_id,cost=delay,
                    delay_min=delay,reason='temporary_no_productive_chain')

    def options(self,truck,now,batch_size,decoder):
        b=self.base;c=self.config
        alternatives=[]
        if truck.soc>=c.force_swap_soc:
            for shovel in b.shovels:
                feasible=[]
                for dump in b.dump_servers[shovel.material]:
                    self.chain_counts['transport_pairs_examined']+=1
                    e=b.estimate_cycle(truck.loc_id,truck.truck_type,truck.soc,shovel,now,
                         safety_soc=c.safety_soc,home_parking_id=truck.home_parking_id,dump_id_override=dump.resource_id)
                    if e is not None:
                        feasible.append((dump.resource_id,e))
                    else:self.chain_counts['public_transport_guard_rejected']+=1
                # Diversified representative first actions, no top12 truncation.
                selected=[]
                keys=[lambda x:(x[1]['finish'],x[0]),lambda x:(-x[1]['remaining_soc'],x[0]),
                      lambda x:(min(self.plan_route(x[0],s.shovel_id,'empty')[0] for s in b.shovels),x[0])]
                for key in keys:
                    if feasible:
                        item=min(feasible,key=key)
                        if item[0] not in [v[0] for v in selected]:selected.append(item)
                slots=min(c.max_duplicates_per_shovel,max(1,math.ceil(batch_size/len(b.shovels))+2))
                for slot in range(slots):
                    scored=[]
                    for dump_id,e in selected:
                        a=('transport',shovel.shovel_id,dump_id)
                        value=self.evaluate(decoder,truck,a,now,slot)
                        if value is not None:
                            scored.append(dict(kind='transport',task_id=f'{shovel.shovel_id}#{slot}',
                                      shovel=shovel,dump_id=dump_id,reason='productive_chain',**value))
                    if scored:
                        # Collapse alternatives per vehicle/shared shovel slot;
                        # do not create extra shovel capacity for each dump.
                        alternatives.append(min(scored,key=lambda x:(x['cost'],x['dump_id'])))
                        self.chain_counts['retained_shared_shovel_slots']+=1
        swaps=[]
        if truck.soc<c.preventive_swap_soc:
            for station in b.stations:
                if super().swap_bid(truck,station,now,0) is None:continue
                value=self.evaluate(decoder,truck,('swap',station.station_id),now)
                if value is None:continue
                if value['predicted_productions'] or truck.soc<c.force_swap_soc:
                    # Enough virtual ordering slots even when every truck can
                    # reach only one station. They do not add physical bays.
                    slots=batch_size
                    for slot in range(slots):
                        swaps.append(dict(kind='swap',station=station,task_id=f'swap:{station.station_id}#{slot}',
                            **dict(value,cost=value['cost']+slot*c.swap_slot_penalty),
                            reason='forced_energy' if truck.soc<c.force_swap_soc else 'productive_opportunity'))
                else:self.chain_counts['unproductive_preventive_swap_filtered']+=1
        # Preserve the operational forced-swap threshold. No production admitted
        # below it even if the physical reserve would permit a short route.
        if truck.soc<c.force_swap_soc and swaps:return swaps
        if alternatives or swaps:
            wait=self.wait_bid(truck,now)
            if wait is not None:
                wait=dict(wait,cost=50.,reason='shared_slot_contention')
            return alternatives+swaps+([wait] if wait else [])
        wait=self.wait_bid(truck,now)
        if wait is not None:return [wait]
        direct=self.return_bid(truck,now)
        if direct:
            direct=dict(direct,reason='no_productive_chain_after_wait' if self.wait_streak.get(truck.truck_id,0)>=SPEC['max_vehicle_wait_min'] else 'exit_deadline_or_no_safe_wait')
            return [direct]
        # A swap needed solely for safe exit must never be filtered by a
        # production-oriented score, including outside the preventive threshold.
        exits=[]
        for station in b.stations:
            a=super().swap_bid(truck,station,now,0)
            if a:exits.append(dict(a,reason='required_safe_exit'))
        if exits:return exits
        return [dict(kind='hold',task_id='hold:'+truck.truck_id,cost=c.big_m,reason='no_safe_action')]

    def clear_batch(self,trucks,now):
        decoder=self.planner(trucks,now)
        options={t.truck_id:self.options(t,now,len(trucks),decoder) for t in trucks}
        self.chain_counts['candidate_options']+=sum(map(len,options.values()))
        return self.clear_batch_ortools_min_cost_flow(trucks,options,now)

    def fallback_option(self,truck,now):
        options=self.options(truck,now,1,self.planner([truck],now))
        return min(options,key=lambda x:(x['cost'],x['task_id']))

    def execute_assignment(self,truck,assignment,now):
        if assignment['kind']=='wait':
            checked=self.wait_bid(truck,now)
            if checked is not None:
                delay=checked['delay_min'];self.assignment_count+=1
                self.wait_streak[truck.truck_id]=self.wait_streak.get(truck.truck_id,0)+delay
                self.chain_counts['vehicle_wait_actions']+=1
                self.base.add_trace(truck,now,now+delay,truck.loc_id,truck.loc_id,'dispatch_hold',None,truck.loc_id)
                self.base.push(now+delay,truck.truck_id)
                self.chain_decisions.append(dict(time_min=now,truck=truck.truck_id,kind='wait',reason=checked['reason'],soc=truck.soc))
                return
            assignment=self.fallback_option(truck,now)
        # The unchanged shared routine can select our safe wait during a recheck.
        # Handle it at this boundary rather than sending an unknown action into it.
        if assignment['kind']=='transport' and self.base.estimate_cycle(truck.loc_id,truck.truck_type,truck.soc,
                assignment['shovel'],now,safety_soc=self.config.safety_soc,home_parking_id=truck.home_parking_id,
                dump_id_override=assignment['dump_id']) is None:
            self.post_assignment_rechecks+=1;self.post_assignment_repairs+=1
            return self.execute_assignment(truck,self.fallback_option(truck,now),now)
        if assignment['kind']=='swap' and super().swap_bid(truck,assignment['station'],now,0) is None:
            self.post_assignment_rechecks+=1;self.post_assignment_repairs+=1
            return self.execute_assignment(truck,self.fallback_option(truck,now),now)
        waited=self.wait_streak.pop(truck.truck_id,0.)
        if waited and assignment['kind']=='transport':self.chain_counts['resumed_production_after_wait']+=1
        self.chain_decisions.append(dict(time_min=now,truck=truck.truck_id,kind=assignment['kind'],
              reason=assignment.get('reason','public_fallback'),soc=truck.soc,
              shovel=assignment['shovel'].shovel_id if assignment['kind']=='transport' else None,
              dump=assignment.get('dump_id'),predicted_productions=assignment.get('predicted_productions')))
        super().execute_assignment(truck,assignment,now)

    def run(self):
        result=super().run()
        result.update(chain_method_spec=SPEC,chain_diagnostics=dict(self.chain_counts),chain_decisions=self.chain_decisions)
        return result

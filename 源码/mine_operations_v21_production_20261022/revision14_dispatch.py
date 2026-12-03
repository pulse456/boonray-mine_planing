"""Bounded, resource-diverse exchanges around the current MCF incumbent."""
from revision12_dispatch import ProductionContinuityMCF as R12,SPEC as R12_SPEC
from intent_dispatch import gap
SPEC=dict(R12_SPEC,version='production-continuity-v4-r14',exchange_evaluations=32,
    exchange_operators=['same_shovel_alternate_dump','different_shovel_or_station','pair_first_task_swap'],
    exchange_incumbent='update after each accepted improvement',
    duplicate_arrival_slots_do_not_exhaust_action_diversity=True)

class ProductionContinuityMCF(R12):
    def clear_batch(self,trucks,now):
        self._variants={};decoder=self.planner(trucks,now);self.prepare_soft(trucks,now,decoder)
        self._slot_starts={}
        for shovel in self.base.shovels:
            rid=shovel.shovel_id;duration=decoder.s.load_minutes[rid]
            arrivals=[now+decoder.s.route(t.loc_id,rid,'empty')[0] for t in trucks]
            cursor=min(arrivals);slots=[]
            while cursor<=max(arrivals)+120:
                start=gap(decoder.intervals.get(rid,()),cursor,duration);slots.append(start);cursor=start+duration
            self._slot_starts[rid]=slots
        options={t.truck_id:self.options(t,now,len(trucks),decoder) for t in trucks}
        self.chain_counts['candidate_options']+=sum(map(len,options.values()))
        incumbent=self.clear_batch_ortools_min_cost_flow(trucks,options,now)
        best,chains,_=self.common_evaluation(incumbent,decoder);used=0
        if len(trucks)>1:self.chain_counts['arrival_multi_vehicle_batches']+=1
        def test(proposal,operator):
            nonlocal incumbent,best,chains,used
            if used>=SPEC['exchange_evaluations']:return
            keys=[(a['kind'],a['task_id']) for t,a in proposal]
            if len(keys)!=len(set(keys)):return
            used+=1;self.chain_counts['exchange_evaluations']+=1
            self.chain_counts['exchange_'+operator+'_tried']+=1
            value,c,_=self.common_evaluation(proposal,decoder)
            if value>best+1e-9:
                incumbent,best,chains=proposal,value,c
                self.chain_counts['exchange_accepted']+=1;self.chain_counts['exchange_'+operator+'_accepted']+=1
        # Rebuild each proposal from the latest accepted incumbent. Preserve
        # unloading alternatives rather than spending the budget on near-identical
        # arrival slots for the same physical action.
        order=sorted(range(len(incumbent)),key=lambda i:(-sum(v['queue'] for v in chains.get(incumbent[i][0].truck_id,[])),incumbent[i][0].truck_id))
        for operator in ['alternate_dump','other_resource']:
            for i in order:
                if used>=SPEC['exchange_evaluations']:break
                t,a=incumbent[i];raw=self._variants.get(t.truck_id,options[t.truck_id]);values=[]
                for alt in raw:
                    if alt['kind'] not in ['transport','swap'] or alt.get('first_action')==a.get('first_action'):continue
                    if operator=='alternate_dump':
                        if a['kind']!='transport' or alt['kind']!='transport' or alt['shovel'].shovel_id!=a['shovel'].shovel_id:continue
                    elif a['kind']=='transport' and alt['kind']=='transport' and alt['shovel'].shovel_id==a['shovel'].shovel_id:continue
                    proposal=list(incumbent);proposal[i]=(t,alt)
                    keys=[(v['kind'],v['task_id']) for _,v in proposal]
                    if len(keys)==len(set(keys)):values.append(alt)
                if values:
                    alt=min(values,key=lambda v:(v['cost'],v['task_id'],repr(v.get('first_action'))))
                    proposal=list(incumbent);proposal[i]=(t,alt);test(proposal,operator)
        for i in order:
            if used>=SPEC['exchange_evaluations']:break
            for j in order:
                if j<=i or used>=SPEC['exchange_evaluations']:continue
                ta,aa=incumbent[i];tb,ab=incumbent[j]
                if aa['kind'] not in ['transport','swap'] or ab['kind'] not in ['transport','swap']:continue
                va=next((x for x in self._variants.get(ta.truck_id,[]) if x.get('first_action')==ab.get('first_action') and x['task_id']==ab['task_id']),None)
                vb=next((x for x in self._variants.get(tb.truck_id,[]) if x.get('first_action')==aa.get('first_action') and x['task_id']==aa['task_id']),None)
                if va and vb:
                    proposal=list(incumbent);proposal[i]=(ta,va);proposal[j]=(tb,vb);test(proposal,'pair')
        self._selected_chains=chains
        return sorted(incumbent,key=lambda x:(x[1].get('first',{}).get('arrival',now),x[0].truck_id))

    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r

"""Material-balanced secondary priority from own public first commitments."""
from collections import Counter
from revision2_dispatch import ProductionContinuityMCF as R2,SPEC as R2_SPEC
SPEC=dict(R2_SPEC,version='production-continuity-v4-r3',
    material_coal_share_preference=.425,material_share_band=.005,
    material_preference_status='exploratory coordination preference, not an enterprise production plan',
    material_counter='accepted public first transport commitments only')

class ProductionContinuityMCF(R2):
    def __init__(self,*a,**k):
        super().__init__(*a,**k);self.accepted_material=Counter()

    def coal_weight(self):
        total=sum(self.accepted_material.values())
        share=self.accepted_material['coal']/max(1,total)
        target=SPEC['material_coal_share_preference'];band=SPEC['material_share_band']
        return 25. if share<target-band else -25. if share>target+band else 0.

    def chain_value(self,chain,now):
        if not chain:return -1e6
        end=min(self.base.shift_min,now+SPEC['horizon_min'])
        productive=[v for v in chain if v['tons'] and v['finish']<=end+1e-9]
        terminal=sum(.25*max(0,min(1,(end-now)/max(1e-9,v['finish']-now)))
                     for v in chain if v['tons'] and v['finish']>end+1e-9)
        coal=sum(self.shovel_by_id[v['action'][1]].material=='coal' for v in productive)
        early=sum(max(0,end-v['finish'])/max(1,end-now) for v in productive)/max(1,len(productive))
        money=sum(v['energy']*8 for v in chain)+20*sum(v['kind']=='swap' for v in chain)
        cost=(.1*sum(v.get('empty_min',0) for v in chain)+.05*sum(v['queue'] for v in chain)
              +money/10+.15*sum(self.overlap_integral(rid,a,b) for v in chain for rid,a,b in v.get('service_intervals',[])))
        bounded=SPEC['secondary_cost_cap']*cost/(SPEC['secondary_cost_cap']+max(0,cost))
        return SPEC['completed_job_credit']*(len(productive)+terminal)+self.coal_weight()*coal+SPEC['early_credit']*early-bounded

    def execute_assignment(self,truck,assignment,now):
        previous=self.base.public_commitments.get(truck.truck_id)
        super().execute_assignment(truck,assignment,now)
        task=self.base.public_commitments.get(truck.truck_id)
        if task is not None and task is not previous:
            loader=next((rid for rid,a,b in task['resources'] if rid in self.shovel_by_id),None)
            if loader:self.accepted_material[self.shovel_by_id[loader].material]+=1

    def run(self):
        r=super().run();r.update(chain_method_spec=SPEC,accepted_material_commitments=dict(self.accepted_material));return r

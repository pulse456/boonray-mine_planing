"""Use the same continuation preference in MCF arcs and joint exchanges."""
from revision6_dispatch import ProductionContinuityMCF as R6,SPEC as R6_SPEC
SPEC=dict(R6_SPEC,version='production-continuity-v4-r7',
    continuation_score_consistent=True,continuation_credit_count='exactly once per feasible selected first action')
class ProductionContinuityMCF(R6):
    def credit(self,truck,action):
        return SPEC['continuation_credit'] if action is not None and action==self.resume_actions.get(truck.truck_id) else 0.

    def evaluate(self,decoder,truck,action,now,*a,**k):
        value=super().evaluate(decoder,truck,action,now,*a,**k)
        if value is not None:value['cost']-=self.credit(truck,action)
        return value

    def options(self,truck,now,batch_size,decoder,full_exit=False):
        pool=super().options(truck,now,batch_size,decoder,full_exit)
        # Remove cumulative credits introduced by inherited recursive candidate
        # review. Arrival-specific resource slots are already in planned_chain.
        seen=set()
        for option in pool+self._variants.get(truck.truck_id,[]):
            if id(option) in seen:continue
            seen.add(id(option))
            if option['kind'] in ['transport','swap'] and option.get('planned_chain'):
                option['cost']=-self.chain_value(option['planned_chain'],now)-self.credit(truck,option.get('first_action'))
        return pool

    def common_evaluation(self,assignments,decoder):
        value,chains,state=super().common_evaluation(assignments,decoder)
        if value>-1e9:
            value+=sum(self.credit(t,a.get('first_action')) for t,a in assignments if t.truck_id in chains)
        return value,chains,state

    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r

"""Carry a soft successor only across swapping, not every production cycle."""
from revision7_dispatch import ProductionContinuityMCF as R7,SPEC as R7_SPEC
SPEC=dict(R7_SPEC,version='production-continuity-v4-r8',coal_secondary_credit=18.,
    continuation_credit=5.,continuation_scope='first productive task following a swap, including bounded standby')
class ProductionContinuityMCF(R7):
    def __init__(self,*a,**k):
        super().__init__(*a,**k);self.last_productive_kind={};self.swap_successors={}

    def coal_weight(self):return SPEC['coal_secondary_credit']
    def credit(self,truck,action):
        return SPEC['continuation_credit'] if action is not None and action==self.resume_actions.get(truck.truck_id) else 0.

    def prepare_soft(self,trucks,now,decoder):
        super().prepare_soft(trucks,now,decoder)
        resumed={}
        for t in trucks:
            item=self.swap_successors.get(t.truck_id)
            if self.last_productive_kind.get(t.truck_id)=='swap' and item and now-item['created']<=150:
                resumed[t.truck_id]=item['next_action']
                self.chain_counts['post_swap_successor_reconsiderations']+=1
        self.resume_actions=resumed

    def execute_assignment(self,truck,assignment,now):
        tid=truck.truck_id;before_kind=self.last_productive_kind.get(tid)
        old=self.base.public_commitments.get(tid)
        super().execute_assignment(truck,assignment,now)
        task=self.base.public_commitments.get(tid)
        if task is not None and task is not old:
            if before_kind=='swap':self.chain_counts['productive_commitments_after_swap']+=1
            self.last_productive_kind[tid]='transport';self.swap_successors.pop(tid,None)
        elif tid in self.base.pending_swap_arrivals:
            self.last_productive_kind[tid]='swap'
            if tid in self.intents:self.swap_successors[tid]=dict(self.intents[tid])
        elif assignment['kind']=='return':self.swap_successors.pop(tid,None)

    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r

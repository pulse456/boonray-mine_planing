"""Form a bounded cohort when publicly known work creates coordination value."""
from revision8_dispatch import ProductionContinuityMCF as R8,SPEC as R8_SPEC
from src.centralized_dispatcher import CentralizedMinCostFlowDispatcher
SPEC=dict(R8_SPEC,version='production-continuity-v4-r9',
    clearing_rule='bounded observed-request cohort under public committed workload',
    maximum_batch_wait_min=1.,uses_hidden_next_arrival=False)
class ProductionContinuityMCF(R8):
    def can_include_batch_candidate(self,batch,candidate_time,candidate_truck_id,batch_start):
        ok,reason=CentralizedMinCostFlowDispatcher.can_include_batch_candidate(self,batch,candidate_time,candidate_truck_id,batch_start)
        if not ok:return False,reason
        if candidate_time-batch_start>self.effective_window(batch_start)+1e-9:return False,'window_limit'
        if any(self.base.trucks[tid].soc<=self.config.force_swap_soc+1 for _,tid in batch):return False,'energy_urgent'
        # The event clock has already exposed these requests. No future heap,
        # real completion draw or unobserved truck request is inspected.
        committed=bool(self.base.public_commitments or self.base.pending_swap_arrivals)
        joint=len(batch)>1
        wait=joint or committed
        self.chain_counts['public_cohort_hold' if wait else 'idle_resource_immediate_clear']+=1
        return wait,'public_work_cohort' if wait else 'no_public_coordination_work'
    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r

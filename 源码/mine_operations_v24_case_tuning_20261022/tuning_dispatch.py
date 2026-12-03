"""Unchanged B decision mechanism, with observation counters only."""
from causal_dispatch import EnhancedD3QN


class ObservedB(EnhancedD3QN):
    def run(self):
        kpi=super().run()
        kpi['trigger_observations']={key:getattr(self,key,0) for key in
          ['d3qn_wait_count','d3qn_clear_count','d3qn_override_count','d3qn_q_count']}
        kpi['trigger_close_reasons']=dict(self.adaptive_close_reasons)
        return kpi

"""Normalize completion-time preference to one tenth of full-job credit."""
from revision10_dispatch import ProductionContinuityMCF as R10,SPEC as R10_SPEC
SPEC=dict(R10_SPEC,version='production-continuity-v4-r11',early_credit=1000.,
    early_to_full_job_credit_ratio=.1,completed_job_credit=10000.)
class ProductionContinuityMCF(R10):
    def chain_value(self,chain,now):
        value=super().chain_value(chain,now)
        if not chain:return value
        end=min(self.base.shift_min,now+120)
        productive=[v for v in chain if v['tons'] and v['finish']<=end+1e-9]
        early=sum(max(0,end-v['finish'])/max(1,end-now) for v in productive)/max(1,len(productive))
        return value+(SPEC['early_credit']-100.)*early
    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r

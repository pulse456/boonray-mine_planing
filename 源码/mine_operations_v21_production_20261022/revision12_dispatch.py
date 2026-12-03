"""Zero extra material reward after production-time normalization."""
from revision11_dispatch import ProductionContinuityMCF as R11,SPEC as R11_SPEC
SPEC=dict(R11_SPEC,version='production-continuity-v4-r12',coal_secondary_credit=0.)
class ProductionContinuityMCF(R11):
    def coal_weight(self):return 0.
    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r

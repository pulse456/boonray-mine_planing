"""Production-completion priority without an unconditional coal preference."""
from revision4_dispatch import ProductionContinuityMCF as R4,SPEC as R4_SPEC
SPEC=dict(R4_SPEC,version='production-continuity-v4-r5',
    material_coal_share_preference=None,coal_secondary_credit=0.,
    material_preference_status='no invented enterprise quotas; material outcomes checked separately',
    production_priority='complete in-horizon jobs before bounded secondary operating costs')

class ProductionContinuityMCF(R4):
    def coal_weight(self):return 0.
    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r

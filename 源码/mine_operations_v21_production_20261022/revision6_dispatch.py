"""Bounded coal preference under full-production-first scoring."""
from revision5_dispatch import ProductionContinuityMCF as R5,SPEC as R5_SPEC
SPEC=dict(R5_SPEC,version='production-continuity-v4-r6',coal_secondary_credit=15.,
    material_preference_status='bounded coal preference after full-job credit, not an enterprise production quota')
class ProductionContinuityMCF(R5):
    def coal_weight(self):return 15.
    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r

"""Count each actual public commitment once, including recursive repairs."""
from revision3_dispatch import ProductionContinuityMCF as R3,SPEC as R3_SPEC
from revision2_dispatch import ProductionContinuityMCF as R2
SPEC=dict(R3_SPEC,version='production-continuity-v4-r4',material_counter='unique accepted public commitment tokens')

class ProductionContinuityMCF(R3):
    def __init__(self,*a,**k):
        super().__init__(*a,**k);self._counted_commitments=set()

    def execute_assignment(self,truck,assignment,now):
        # Bypass R3's provisional accounting. A parent's recursive repair can
        # re-enter this method; the immutable public-plan token prevents doubles.
        R2.execute_assignment(self,truck,assignment,now)
        task=self.base.public_commitments.get(truck.truck_id)
        if task is not None:
            token=(truck.truck_id,task['finish'],tuple(tuple(x) for x in task['resources']))
            if token not in self._counted_commitments:
                self._counted_commitments.add(token)
                loader=next((rid for rid,a,b in task['resources'] if rid in self.shovel_by_id),None)
                if loader:self.accepted_material[self.shovel_by_id[loader].material]+=1

    def run(self):
        r=super().run();r['chain_method_spec']=SPEC
        assert sum(self.accepted_material.values())==r['transport_assignments'],(self.accepted_material,r['transport_assignments'])
        return r

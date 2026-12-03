"""Reduce queue concentration while retaining production and coal priorities."""
from continuity_dispatch import ProductionContinuityMCF as R1,SPEC as R1_SPEC
SPEC=dict(R1_SPEC,version='production-continuity-v4-r2',coal_secondary_credit=25.)

class ProductionContinuityMCF(R1):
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
        return SPEC['completed_job_credit']*(len(productive)+terminal)+SPEC['coal_secondary_credit']*coal+SPEC['early_credit']*early-bounded

    def run(self):
        r=super().run();r['chain_method_spec']=SPEC;return r

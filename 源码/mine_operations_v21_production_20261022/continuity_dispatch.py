"""Production-first MCF with post-swap continuity and bounded public rechecks.

All admission, execution, noise and independent audit code are unchanged.
No archived baseline results or future realized events are read by this policy.
"""
from consistent_dispatch import IntentMCF as V3

SPEC=dict(version='production-continuity-v4-r1',horizon_min=120.,
    completed_job_credit=10000.,coal_secondary_credit=120.,early_credit=100.,
    continuation_credit=15.,secondary_cost_cap=80.,
    endgame_recheck_horizon_min=180.,maximum_continuous_standby_min=30.,
    ordinary_recheck_step_min=1.,material_minimum_targets=None,
    physical_guards_unchanged=True,uses_baseline_outcomes=False,
    neural_retraining=False)

class ProductionContinuityMCF(V3):
    def __init__(self,*a,**k):
        super().__init__(*a,**k)
        self.resume_actions={}

    def chain_value(self,chain,now):
        if not chain:return -1e6
        end=min(self.base.shift_min,now+SPEC['horizon_min'])
        productive=[v for v in chain if v['tons'] and v['finish']<=end+1e-9]
        # First actions outside the short value horizon remain admissible. Their
        # terminal value cannot displace an actually complete in-horizon job.
        terminal=sum(.25*max(0,min(1,(end-now)/max(1e-9,v['finish']-now)))
                     for v in chain if v['tons'] and v['finish']>end+1e-9)
        coal=sum(self.shovel_by_id[v['action'][1]].material=='coal' for v in productive)
        early=sum(max(0,end-v['finish'])/max(1,end-now) for v in productive)/max(1,len(productive))
        money=sum(v['energy']*8 for v in chain)+20*sum(v['kind']=='swap' for v in chain)
        cost=(.1*sum(v.get('empty_min',0) for v in chain)+.05*sum(v['queue'] for v in chain)
              +money/10+.15*sum(self.overlap_integral(rid,a,b) for v in chain for rid,a,b in v.get('service_intervals',[])))
        bounded=SPEC['secondary_cost_cap']*cost/(SPEC['secondary_cost_cap']+max(0,cost))
        return SPEC['completed_job_credit']*(len(productive)+terminal)+SPEC['coal_secondary_credit']*coal+SPEC['early_credit']*early-bounded

    def prepare_soft(self,trucks,now,decoder):
        # Capture the returning vehicle's prior soft successor before the parent
        # removes active intents. It remains a preference, never a hard promise.
        self.resume_actions={t.truck_id:self.intents[t.truck_id]['next_action']
            for t in trucks if t.truck_id in self.intents and now-self.intents[t.truck_id]['created']<=150}
        super().prepare_soft(trucks,now,decoder)

    def options(self,truck,now,batch_size,decoder,full_exit=False):
        pool=super().options(truck,now,batch_size,decoder,full_exit)
        action=self.resume_actions.get(truck.truck_id)
        if action:
            for item in pool:
                if item.get('first_action')==action:
                    item['cost']-=SPEC['continuation_credit']
                    item['reason']='feasible_soft_successor_reconsidered'
                    self.chain_counts['continuation_options_retained']+=1
        return pool

    def wait_bid(self,truck,now):
        if now<self.base.shift_min-SPEC['endgame_recheck_horizon_min']:return None
        used=self.wait_streak.get(truck.truck_id,0.)
        remain=SPEC['maximum_continuous_standby_min']-used
        if remain<=1e-6:return None
        public=[]
        for task in self.base.public_commitments.values():
            public.extend(end for rid,start,end in task['resources'] if end>now+1e-6)
        for station in self.base.stations:
            ready,bay=self.base.public_station_state(station)
            public.extend(t for t in ready if t>now+1e-6)
            if bay>now+1e-6:public.append(bay)
        delay=min(SPEC['ordinary_recheck_step_min'],remain)
        if public:delay=min(delay,min(public)-now)
        if delay<=1e-6:return None
        if not self.waiting_preserves_return([(now,truck.truck_id)],now,delay):return None
        if self.base.return_plan(truck.loc_id,truck.truck_type,truck.soc,now+delay,19.,home_parking_id=truck.home_parking_id) is None:return None
        return dict(kind='wait',task_id='wait:'+truck.truck_id,cost=delay,delay_min=delay,
                    recheck_at=now+delay,reason='bounded_public_state_recheck')

    def run(self):
        result=super().run();result['chain_method_spec']=SPEC;return result

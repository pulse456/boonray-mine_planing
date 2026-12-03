"""Configurable SS-AMBC-B: same causal trigger, MCF and frozen physical guards.

preview_cycles=0 uses the existing short-horizon B allocation; preview_cycles=2
enables the already-developed R14 candidate/calendar/exchange module. This is
an explicit module configuration, not claimed to be purely scalar retuning.
"""
from collections import Counter
from causal_dispatch import EnhancedD3QN
from revision14_dispatch import ProductionContinuityMCF as ChainB

ACTIVE={}

class TriggerParameters:
    def __init__(self,*args,**kwargs):
        self.tune=dict(ACTIVE);self.tune_counts=Counter();self._cohort=False
        super().__init__(*args,**kwargs)

    def effective_window(self,start):
        if self.tune['preview_cycles']==0:
            return EnhancedD3QN.effective_window(self,start)
        cap=self.config.batch_window_min
        return min(cap,.15+(cap-.15)*min(1,max(0,(self.base.shift_min-start)/120)))

    def can_include_batch_candidate(self,batch,candidate_time,candidate_truck_id,batch_start):
        self._cohort=bool(len(batch)>1 or self.base.public_commitments or self.base.pending_swap_arrivals)
        # Reuse the original D3QN gate, including public return/window/SOC guards.
        return EnhancedD3QN.can_include_batch_candidate(self,batch,candidate_time,candidate_truck_id,batch_start)

    def q_values(self,state):
        q=super().q_values(state).copy()
        if self._cohort:
            q[0]+=self.tune['cohort_bonus']
            self.tune_counts['public_cohort_bias_evaluations']+=1
        return q

    def run(self):
        k=super().run()
        k['tuned_method_parameters']=self.tune
        k['tuned_counters']=dict(self.tune_counts)
        k['trigger_observations']={key:getattr(self,key,0) for key in
            ['d3qn_wait_count','d3qn_clear_count','d3qn_override_count','d3qn_q_count']}
        return k

class ShortB(TriggerParameters,EnhancedD3QN):
    pass

class PreviewB(TriggerParameters,ChainB):
    def coal_weight(self):return self.tune['coal_credit']

    def chain_value(self,chain,now):
        if not chain:return -1e6
        end=min(self.base.shift_min,now+120.)
        productive=[v for v in chain if v['tons'] and v['finish']<=end+1e-9]
        terminal=sum(.25*max(0,min(1,(end-now)/max(1e-9,v['finish']-now)))
                     for v in chain if v['tons'] and v['finish']>end+1e-9)
        coal=sum(self.shovel_by_id[v['action'][1]].material=='coal' for v in productive)
        early=sum(max(0,end-v['finish'])/max(1,end-now) for v in productive)/max(1,len(productive))
        money=sum(v['energy']*8 for v in chain)+20*sum(v['kind']=='swap' for v in chain)
        overlap=sum(self.overlap_integral(rid,a,b) for v in chain for rid,a,b in v.get('service_intervals',[]))
        cost=.1*sum(v.get('empty_min',0) for v in chain)+.05*sum(v['queue'] for v in chain)+money/10+.15*overlap
        # Marginal resource effects are measured in minutes before entering the
        # same bounded secondary score. No actual future service draw is read.
        for v in chain:
            if v['kind']=='transport':
                sid=v['action'][1];shovel=self.shovel_by_id[sid]
                avoidable=shovel.loading_min if self.base.forecast_finish(sid,now)<=v['arrival'] else 0.
                dump=v['action'][2]
                occupied=sum(max(0,min(now+30,b)-max(now,a))
                    for task in self.base.public_commitments.values() for rid,a,b in task['resources'] if rid==dump)
                pressure=self.base.unload_time(shovel.material)*min(1,occupied/30)
                cost+=-self.config.alpha*avoidable+self.config.beta*pressure
            elif v['kind']=='swap':
                ready,_=self.base.public_station_state(self.station_by_id[v['action'][1]])
                cost+=self.config.beta*self.base.swap_service_time*sum(x>now for x in ready)/max(1,len(ready))
        bounded=80.*cost/(80.+abs(cost))
        return 10000.*(len(productive)+terminal)+self.coal_weight()*coal+self.tune['early_credit']*early-bounded

def policy(parameters):
    global ACTIVE
    ACTIVE=dict(parameters)
    assert ACTIVE['preview_cycles'] in [0,2]
    return ShortB if ACTIVE['preview_cycles']==0 else PreviewB

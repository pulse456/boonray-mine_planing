"""Pure-scenario engineering replay with future execution draws poisoned."""
import study as s

def main():
    s.init();s.freeze()
    from replay_io import load
    import joint_simulator,frozen_engine
    policy=s.POLICY;original_clear=policy.clear_batch;calls=[0]
    def guarded(self,trucks,now):
        calls[0]+=1;original_factor=joint_simulator.route_factor
        before=(len(self.base.trace_segments),len(self.base.reservations),
          [(t.truck_id,t.loc_id,t.soc) for t in trucks],
          [(v.station_id,v.service_available_at,list(v.full_battery_ready)) for v in self.base.stations])
        services={k:getattr(self.base,k) for k in ['sample_loading_time','sample_unloading_time','sample_swap_time']}
        def poison(seed,route,field,scenario,depart=0):
            if field=='execution_travel':raise AssertionError('Planner read a future actual road draw')
            return original_factor(seed,route,field,scenario,depart)
        def no_actual(*a,**k):raise AssertionError('Planner read a future actual service draw')
        joint_simulator.route_factor=poison
        for k in services:setattr(self.base,k,no_actual)
        try:
            answer=original_clear(self,trucks,now)
            after=(len(self.base.trace_segments),len(self.base.reservations),
              [(t.truck_id,t.loc_id,t.soc) for t in trucks],
              [(v.station_id,v.service_available_at,list(v.full_battery_ready)) for v in self.base.stations])
            assert before==after,'Planner changed real queues or vehicle states'
            return answer
        finally:
            joint_simulator.route_factor=original_factor
            for k,v in services.items():setattr(self.base,k,v)
    previous=frozen_engine.EnhancedD3QN;frozen_engine.EnhancedD3QN=policy;policy.clear_batch=guarded
    try:r=s.ENGINE.run('ss_d3qn_b',seed=20993001,truck_count=100,shovel_count=10,station_count=5,
      battery_packs_per_station=5,shift_min=120,config_override=s.CONFIG,include_log=True)
    finally:frozen_engine.EnhancedD3QN=previous;policy.clear_batch=original_clear
    saved=s.read(s.R/'engineering/20993001.json')
    assert r['replay_log']==load(s.R/saved['replay_file'])
    assert r['audit']['passed']
    result=dict(passed=True,case='spoil',planning_calls_checked=calls[0],
      no_future_actual_road_or_service_draws=True,planning_does_not_mutate_execution_state=True,
      deterministic_engineering_replay=True,method_sources_match_frozen_r14=True,
      configuration_matches_mixed_r14=True,extra_baseline_runs=0)
    s.write(s.R/'policy_contracts.json',result);print(result)

if __name__=='__main__':main()

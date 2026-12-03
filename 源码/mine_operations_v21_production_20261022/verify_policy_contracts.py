"""Unit invariants plus poisoned planning on a new-method engineering replay."""
from pathlib import Path
from types import SimpleNamespace as NS
from collections import Counter
import ast,json,sys,importlib
REV=int(sys.argv[1]) if len(sys.argv)>1 else 8
run=importlib.import_module(f'run_revision{REV}')
Policy=importlib.import_module(f'revision{REV}_dispatch').ProductionContinuityMCF
from revision4_dispatch import ProductionContinuityMCF as CounterPolicy
import revision4_dispatch as counter_module

def main():
    e=run.e
    obj=Policy.__new__(Policy);obj.base=NS(shift_min=1260)
    obj.shovel_by_id={'C':NS(material='coal'),'S':NS(material='spoil')}
    obj.overlap_integral=lambda *a:0.
    job=dict(tons=100.,finish=50.,kind='transport',action=('transport','C','D'),energy=10000.,queue=1000.,empty_min=1000.,service_intervals=[])
    nojob=dict(job,tons=0.,energy=0.,queue=0.,empty_min=0.)
    assert obj.chain_value([job],0)>obj.chain_value([nojob],0)
    obj.resume_actions={'T':('transport','C','D')};truck=NS(truck_id='T')
    assert obj.credit(truck,('transport','C','D'))==5 and obj.credit(truck,('transport','S','D'))==0
    obj.wait_streak={'T':29.5};obj.base=NS(shift_min=1260,public_commitments={},stations=[],return_plan=lambda *a,**k:{'finish':1220})
    obj.waiting_preserves_return=lambda *a:True
    truck.loc_id='P';truck.truck_type='dn145';truck.soc=70;truck.home_parking_id='H'
    assert abs(obj.wait_bid(truck,1200)['delay_min']-.5)<1e-9
    obj.wait_streak['T']=30;assert obj.wait_bid(truck,1200) is None
    obj.wait_streak['T']=0;obj.waiting_preserves_return=lambda *a:False
    assert obj.wait_bid(truck,1200) is None
    # Recursive execution reviews of one public task cannot add multiple jobs.
    obj2=CounterPolicy.__new__(CounterPolicy);obj2.base=NS(public_commitments={})
    obj2._counted_commitments=set();obj2.accepted_material=Counter();obj2.shovel_by_id={'C':NS(material='coal')}
    plan=dict(finish=100.,resources=[('C',20.,30.),('D',90.,100.)])
    original=counter_module.R2.execute_assignment
    counter_module.R2.execute_assignment=lambda self,t,a,now:self.base.public_commitments.update({t.truck_id:plan})
    try:
        CounterPolicy.execute_assignment(obj2,truck,{},0)
        CounterPolicy.execute_assignment(obj2,truck,{},0)
        assert obj2.accepted_material=={'coal':1}
    finally:counter_module.R2.execute_assignment=original
    forbidden={'production_events','trace_segments','_observations','events','loading_rng','initial_soc_rng'}
    for name in ['continuity_dispatch.py']+[f'revision{i}_dispatch.py' for i in range(2,REV+1)]:
        tree=ast.parse((e.W/name).read_text(encoding='utf8'))
        assert not [(n.attr,n.lineno) for n in ast.walk(tree) if isinstance(n,ast.Attribute) and n.attr in forbidden],name
    # This is an engineering repetition, not an extra production comparison.
    original_clear=Policy.clear_batch;calls=[0]
    import joint_simulator,frozen_engine
    def guarded(self,trucks,now):
        calls[0]+=1;original_factor=joint_simulator.route_factor
        before=(len(self.base.trace_segments),len(self.base.reservations),
          [(t.truck_id,t.loc_id,t.soc) for t in trucks],
          [(s.station_id,s.service_available_at,list(s.full_battery_ready)) for s in self.base.stations])
        services={k:getattr(self.base,k) for k in ['sample_loading_time','sample_unloading_time','sample_swap_time']}
        def poison(seed,route,field,scenario,depart=0):
            if field=='execution_travel':raise AssertionError('Private future road draw in planner')
            return original_factor(seed,route,field,scenario,depart)
        def no_actual(*a,**k):raise AssertionError('Future actual service draw in planner')
        joint_simulator.route_factor=poison
        for k in services:setattr(self.base,k,no_actual)
        try:
            answer=original_clear(self,trucks,now)
            after=(len(self.base.trace_segments),len(self.base.reservations),
              [(t.truck_id,t.loc_id,t.soc) for t in trucks],
              [(s.station_id,s.service_available_at,list(s.full_battery_ready)) for s in self.base.stations])
            assert before==after,'Planning mutated real physical state'
            return answer
        finally:
            joint_simulator.route_factor=original_factor
            for k,v in services.items():setattr(self.base,k,v)
    Policy.clear_batch=guarded;old=frozen_engine.EnhancedD3QN;frozen_engine.EnhancedD3QN=Policy
    config=e.parent.read(e.parent.PARENT/'results/selection.json')['mixed']['ss_d3qn_b']['config']
    try:result=e.parent.ENGINE.run('ss_d3qn_b',seed=20992001,truck_count=100,shovel_count=10,station_count=5,battery_packs_per_station=5,shift_min=120,config_override=config,include_log=True)
    finally:Policy.clear_batch=original_clear;frozen_engine.EnhancedD3QN=old
    from replay_io import load
    saved=e.parent.read(e.R/'engineering/20992001.json')
    assert result['replay_log']==load(e.R/saved['replay_file'])
    assert result['audit']['passed']
    out=dict(passed=True,full_job_priority=True,swap_successor_credit_only=True,
      bounded_standby_enforced=True,return_guard_preserved=True,unique_material_commitments=True,
      no_private_event_log_read_in_new_policy=True,poisoned_planning_calls=calls[0],
      deterministic_engineering_replay=True,planning_does_not_mutate_physical_state=True,production_baseline_runs=0)
    e.parent.write(e.W/f'policy_contract_verification_r{REV}.json',out);print(out)

if __name__=='__main__':main()

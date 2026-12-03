import sys, unittest
from pathlib import Path
from types import SimpleNamespace
import numpy as np
W=Path(__file__).resolve().parents[1];sys.path.insert(0,str(W))
from operations_engine import OperatingEngine, OperationsSimulator, FACADE
from causal_dispatch import EnhancedD3QN, EnhancedConfig, ClockedD3QN

class InformationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.engine=OperatingEngine()

    def dispatcher(self, enhanced=True):
        cfg=dict(self.engine.d3qn,enhancement=enhanced,d3qn_state_size=18 if enhanced else 12)
        return EnhancedD3QN(FACADE,self.engine.summary,self.engine.network,seed=20460002,
             truck_count=20,scenario={'hard_constraints':True,'require_shift_end_return':True,
             'loading_time_variation_pct':.1,'battery_packs_per_station':5,'shovel_count':10,
             'station_count':5,'charge_reference_soc_pct':0.,'charge_reference_minutes':75.,
             'transport_reserve_soc_pct':21.5808,'return_reserve_soc_pct':19.,'swap_service_minutes':6.},
             config=EnhancedConfig.from_mapping(cfg))

    def test_future_calendar_and_kpi_not_state(self):
        d=self.dispatcher();d.current_time=0.;batch=[(0.,'T1')]
        batch=[(0.,next(iter(d.base.trucks)))]
        a=d.state_vector(batch,.05)
        for s in d.base.shovels:s.available_at+=999
        for dump in [x for v in d.base.dump_servers.values() for x in v]:dump.available_at+=999
        d.base.kpi['total_tons']+=999999
        d.base.events.append((999.,12345,'T20'))
        d._context_token=None
        d.base._estimate_cache_token=None
        b=d.state_vector(batch,.05)
        np.testing.assert_array_equal(a,b)

    def test_single_truck_can_clear(self):
        d=self.dispatcher();d.current_time=0.
        # Empty/untrained weights explicitly clear, not forced aggregation.
        from dataclasses import replace
        d.config=replace(d.config,d3qn_w1=())
        tid=next(iter(d.base.trucks))
        include,reason=d.can_include_batch_candidate([(0.,tid)],.05,tid,0.)
        self.assertFalse(include)

    def test_observed_queue_only(self):
        d=self.dispatcher();b=d.base;t=next(iter(b.trucks.values()))
        b.add_trace(t,10.,20.,t.loc_id,t.loc_id,'queue_load')
        self.assertEqual(b.observable_totals(5.)[1],0)
        self.assertEqual(b.observable_totals(15.)[1],5)
        self.assertEqual(b.observable_totals(25.)[1],10)

    def test_loading_draw_hidden_from_estimator(self):
        d=self.dispatcher();b=d.base;t=next(iter(b.trucks.values()));s=b.shovels[0]
        a=b.estimate_cycle(t.loc_id,t.truck_type,t.soc,s,0.,home_parking_id=t.home_parking_id)
        b.seed=987654
        b._estimate_cache={}
        c=b.estimate_cycle(t.loc_id,t.truck_type,t.soc,s,0.,home_parking_id=t.home_parking_id)
        self.assertEqual(a,c)

    def test_zero_duration_transfer_is_recorded(self):
        d=self.dispatcher();b=d.base;t=next(iter(b.trucks.values()))
        route=b.route('FAC_026','FAC_026_P2',t.truck_type,'empty')
        self.assertEqual(route.travel_time_min,0)
        before=len(b.trace_segments)
        b.add_trace(t,5.,5.,'FAC_026','FAC_026_P2','to_swap',None,'FAC_026_P2',route)
        self.assertEqual(len(b.trace_segments),before+1)
        self.assertEqual(b.trace_segments[-1]['to'],'FAC_026_P2')

    def test_numpy_and_torch_agree_for_enhanced_state(self):
        from training_agent_source import D3QNAgent
        d=self.dispatcher();agent=D3QNAgent(seed=20464001,state_size=18)
        cfg=agent.export_config(dict(self.engine.d3qn,enhancement=True))
        d.config=EnhancedConfig.from_mapping(cfg)
        x=d.state_vector([(0.,next(iter(d.base.trucks)))],.05)
        np.testing.assert_allclose(agent.online_q(x),d.q_values(x),atol=1e-6)
        agent.commit_action(x,0,0.,0.)
        agent.finish_episode(1.)
        self.assertEqual(agent.replay[-1][3].shape,(18,))

    def test_audit_still_rejects_real_location_discontinuity(self):
        from copy import deepcopy
        from src.independent_audit import audit_serialized_log
        r=self.engine.run('fixed_0p050',seed=20460003,truck_count=10,shift_min=120,include_log=True)
        self.assertTrue(r['physical_audit']['passed'])
        log=deepcopy(r['replay_log'])
        row=next(x for x in log['trace_segments'] if x['state']=='loading')
        row['from']='FAC_002' if row['from']!='FAC_002' else 'FAC_001'
        audit=audit_serialized_log(log,self.engine.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
        self.assertTrue(any(v['kind']=='location_discontinuity' for v in audit['violations']))

    def test_deterministic_replay_non_timing_metrics(self):
        a=self.engine.run('fixed_0p050',seed=20460004,truck_count=20,shift_min=180)
        b=self.engine.run('fixed_0p050',seed=20460004,truck_count=20,shift_min=180)
        for key in ['total_tons','completed_trips','swap_count','batch_count','minimum_soc_pct','unreturned_trucks']:
            self.assertEqual(a['kpi'][key],b['kpi'][key])
        self.assertEqual(a['audit'],b['audit'])

    def test_enhanced_a_and_b_execute_complete_short_shift(self):
        for policy,a,b in [('ss_d3qn_a',0.,0.),('ss_d3qn_b',.5,.5)]:
            cfg=dict(self.engine.d3qn,enhancement=True,d3qn_state_size=18,
                     d3qn_w1=[],alpha=a,beta=b,adaptive_min_batch_size=1)
            result=self.engine.run(policy,seed=20460005,truck_count=20,shift_min=180,
                                   config_override=cfg)
            self.assertTrue(result['physical_audit']['passed'])
            self.assertGreater(result['kpi']['total_tons'],0)

if __name__=='__main__':unittest.main()

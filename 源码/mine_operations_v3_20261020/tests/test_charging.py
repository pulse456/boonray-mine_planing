from pathlib import Path
import sys,unittest,hashlib,json,copy
W=Path(__file__).resolve().parents[1];sys.path.insert(0,str(W))
from charging import charging_minutes
from operations_engine import OperatingEngine,OperationsSimulator
from src.independent_audit import audit_serialized_log
from src.centralized_dispatcher import CentralizedDispatchConfig
from dataclasses import asdict

class ChargingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.engine=OperatingEngine()
    def test_linear_reference(self):
        self.assertEqual(charging_minutes(20),60)
        self.assertEqual(charging_minutes(60),30)
        self.assertEqual(charging_minutes(100),0)
        self.assertEqual(charging_minutes(0),75)
    def test_parameters(self):
        for soc in [-1,101,float('nan')]:
            with self.assertRaises(ValueError):charging_minutes(soc)
    def test_v2_preserved(self):
        for p,h in json.loads((W/'inputs/v2_preservation_manifest.json').read_text(encoding='utf-8')).items():
            self.assertEqual(hashlib.sha256(Path(p).read_bytes()).hexdigest(),h)
    def test_no_future_charge_in_calendar(self):
        scenario={'energy_factor':.9,'executed_energy_factor':1.,'charge_reference_soc_pct':0.,'charge_reference_minutes':75.,'return_reserve_soc_pct':19.,'shovel_count':10,'station_count':5,'swap_service_minutes':6.,'vehicle_mix_dn145':1.}
        sim=OperationsSimulator('basic',self.engine.summary,self.engine.network,truck_count=2,scenario=scenario,shift_min=360)
        truck=next(iter(sim.trucks.values()));station=sim.stations[0]
        before=list(station.full_battery_ready);soc=truck.soc
        sim.schedule_swap(truck,0,station,'preventive')
        self.assertEqual(station.full_battery_ready,before)
        self.assertEqual(truck.soc,soc)
        preview=sim.predicted_station_wait(station,100)
        sim.scenario['executed_energy_factor']=1.5
        sim._swap_wait_cache.clear()
        self.assertEqual(preview,sim.predicted_station_wait(station,100))
        sim.scenario['executed_energy_factor']=1.
        arrival=sim.pending_swap_arrivals[truck.truck_id]['arrival']
        sim.handle_internal_event(truck.truck_id,arrival)
        e=sim.charging_events[0]
        self.assertAlmostEqual(e['ready_at'],e['service_end']+charging_minutes(e['arrival_soc_pct']))
        self.assertGreaterEqual(e['charge_start'],arrival)
    def test_four_policies_replay(self):
        out={}
        for policy in ['basic','fixed_0p050','ss_ambc','d3qn_mcf']:
            r=self.engine.run(policy,truck_count=20,shift_min=360,include_log=True)
            out[policy]={'tons':r['kpi']['total_tons'],'audit':r['audit']}
            self.assertTrue(r['audit']['passed'],str((policy,r['audit']['violations'][:5])))
            self.assertEqual(len(r['replay_log']['charging_events']),r['kpi']['swap_count'])
            self.assertEqual({t['truck_type'] for t in r['replay_log']['initial_trucks'].values()},{'dn145'})
            self.assertAlmostEqual(r['kpi']['equivalent_energy_kwh_assumed'],r['kpi']['soc_consumed_pct_by_type']['dn145']*8)
            self.assertTrue(all(abs((e['service_end']-e['service_start'])-6)<1e-8 for e in r['replay_log']['charging_events']))
            if policy=='d3qn_mcf':self.assertGreater(r['kpi']['d3qn_state_count'],0)
            if r['replay_log']['charging_events']:
                log=copy.deepcopy(r['replay_log']);log['charging_events'][0]['ready_at']-=2
                audit=audit_serialized_log(log,self.engine.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
                self.assertTrue(any(v['kind']=='charging_reconstruction_mismatch' for v in audit['violations']))
        (W/'results/engineering_four_policy_smoke.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    def test_deterministic(self):
        a=self.engine.run('ss_ambc',truck_count=20,shift_min=360)
        b=self.engine.run('ss_ambc',truck_count=20,shift_min=360)
        for key in ['total_tons','swap_count','minimum_soc_pct','unreturned_trucks']:self.assertEqual(a['kpi'][key],b['kpi'][key])
    def test_d3qn_weights_frozen(self):
        original=W.parent/'real_mine_reconstruction/configs/zhao_hrl_d3qn_mcf.json'
        self.assertEqual(original.read_bytes(),(W/'runtime/configs/zhao_hrl_d3qn_mcf.json').read_bytes())
    def test_common_allocator_coefficients(self):
        configs=[asdict(CentralizedDispatchConfig.from_mapping(c)) for c in [self.engine.fixed,self.engine.learned,self.engine.d3qn]]
        for field in configs[0]:
            if field not in {'name','batch_window_min'}:self.assertEqual(len({str(c[field]) for c in configs}),1,field)
    def swap_pair(self,packs):
        scenario={'energy_factor':1.,'executed_energy_factor':1.,'charge_reference_soc_pct':0.,'charge_reference_minutes':75.,'return_reserve_soc_pct':19.,'shovel_count':10,'station_count':5,'battery_packs_per_station':packs,'swap_service_minutes':6.,'vehicle_mix_dn145':1.}
        sim=OperationsSimulator('basic',self.engine.summary,self.engine.network,truck_count=2,scenario=scenario,shift_min=360)
        first,second=list(sim.trucks.values());second.loc_id=first.loc_id
        station=sim.stations[0]
        route=sim.route(first.loc_id,station.station_id,'dn145','empty')
        for truck,soc in [(first,20),(second,80)]:
            truck.soc=soc+route.soc_delta_pct
            sim.schedule_swap(truck,0,station,'preventive')
        at=sim.pending_swap_arrivals[first.truck_id]['arrival']
        sim.handle_internal_event(first.truck_id,at);sim.handle_internal_event(second.truck_id,at)
        return sim.charging_events
    def test_single_slot_returned_energy_controls_recovery(self):
        first,second=self.swap_pair(1)
        self.assertAlmostEqual(first['charge_minutes'],60)
        self.assertAlmostEqual(second['charge_minutes'],15)
        self.assertAlmostEqual(second['service_start'],first['ready_at'])
        self.assertAlmostEqual(second['ready_at'],second['service_end']+15)
    def test_parallel_slots_do_not_block_the_service_bay_until_charged(self):
        first,second=self.swap_pair(2)
        self.assertNotEqual(first['slot_index'],second['slot_index'])
        self.assertAlmostEqual(second['service_start'],first['service_end'])
        self.assertLess(second['ready_at'],first['ready_at'])

if __name__=='__main__':unittest.main()

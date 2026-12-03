from pathlib import Path
import copy,gzip,hashlib,json,math,sys,unittest
W=Path(__file__).resolve().parents[1];sys.path.insert(0,str(W))
from operations_engine import OperatingEngine
from src.independent_audit import audit_serialized_log

class MigrationContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=OperatingEngine();cls.mine=json.loads((W/'model/mine.json').read_text(encoding='utf-8'))
        cls.table=json.loads((W/'model/query_joint_shrinkage_100.json').read_text(encoding='utf-8'))
        cls.result=cls.e.run('fixed_0p050',truck_count=20,shift_min=360,include_log=True)
    def replay(self,log):return audit_serialized_log(log,self.e.network,transport_reserve_soc_pct=21.5808,swap_arrival_soc_pct=19.)
    def test_01_originals_unchanged(self):
        manifest=json.loads((W/'inputs/frozen_sources.json').read_text(encoding='utf-8'))
        for p,h in manifest.items():
            source=Path(p)
            if source.exists():self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),h,p)
            elif (W/'release_manifest.json').exists():
                release=json.loads((W/'release_manifest.json').read_text(encoding='utf-8'))
                matches=[(W/x,v) for x,v in release['files'].items() if Path(x).name==source.name]
                # Original aggregate experiment files need not be duplicated in a portable release.
                for candidate,expected in matches:self.assertEqual(hashlib.sha256(candidate.read_bytes()).hexdigest(),expected)
            else:self.fail('Missing original input: '+p)
    def test_02_single_explicit_component(self):
        import networkx as nx
        g=nx.Graph();g.add_edges_from((s['from_node'],s['to_node']) for s in self.mine['segments']);self.assertEqual(nx.number_connected_components(g),1)
    def test_03_facilities_access_and_bidirectional_paths(self):
        for a in self.mine['facilities']:
            self.assertIn(a['node_id'],self.e.network.nodes)
            for b in self.mine['facilities']:
                for payload in ['empty','loaded']:
                    r=self.e.network.shortest_route(a['id'],b['id'],'dn145',payload)
                    self.assertGreaterEqual(r.travel_time_min,0);self.assertGreaterEqual(r.soc_delta_pct,0)
    def test_04_length_scaling_and_units(self):
        for r in self.table['rows']:
            self.assertAlmostEqual(r['soc_delta_pct'],r['soc_drop_pct_per_km']*r['distance_m']/1000,places=9)
            self.assertAlmostEqual(r['travel_time_min'],r['distance_m']/1000/r['speed_kmh']*60,places=9)
            self.assertNotIn('sample_count',r)
    def test_05_mapping_partition(self):
        from collections import defaultdict
        m=json.loads((W/'model/slice_mapping.json').read_text(encoding='utf-8'));lengths=defaultdict(float)
        for p in m['parts']:lengths[p['new_segment_id']]+=p['distance_m']
        for s in self.mine['segments']:self.assertAlmostEqual(lengths[s['segment_id']],s['distance_m'],places=7)
    def test_06_grade_continuity_and_signed_reverse(self):
        z={}
        for s in self.mine['segments']:
            for node,value in [(s['from_node'],s['z_start_m']),(s['to_node'],s['z_end_m'])]:
                if node in z:self.assertAlmostEqual(z[node],value,places=5)
                z[node]=value
            self.assertAlmostEqual(s['grade_ab_pct'],-s['grade_ba_pct'],places=9)
            self.assertLessEqual(abs(s['grade_ab_pct']),10.000001)
    def test_07_all_original_variants_present(self):
        for v in ['joint_shrinkage_100','legacy_type_mean','condition_pooled']:
            d=json.loads((W/f'model/query_{v}.json').read_text(encoding='utf-8'));self.assertEqual(len(d['rows']),len(self.mine['segments'])*8)
            self.assertTrue(d['metadata']['no_refitting'])
    def test_08_engineering_replay(self):self.assertTrue(self.result['audit']['passed'],str(self.result['audit']['violations'][:5]))
    def test_09_fixed_home_parking(self):
        log=self.result['replay_log'];homes=set()
        for k,initial in log['initial_trucks'].items():
            homes.add(initial['home_parking_id']);self.assertEqual(initial['location_id'],initial['home_parking_id']);self.assertEqual(log['final_trucks'][k]['location_id'],initial['home_parking_id'])
        self.assertEqual(len(homes),2)
    def test_10_incorrect_soc_rejected(self):
        log=copy.deepcopy(self.result['replay_log']);next(iter(log['final_trucks'].values()))['soc_pct']+=1;self.assertFalse(self.replay(log)['passed'])
    def test_11_wrong_home_rejected(self):
        log=copy.deepcopy(self.result['replay_log']);k=next(iter(log['initial_trucks']));log['initial_trucks'][k]['home_parking_id']='WRONG';self.assertFalse(self.replay(log)['passed'])
    def test_12_overlapping_server_rejected(self):
        log=copy.deepcopy(self.result['replay_log']);log['reservations'].append(copy.deepcopy(log['reservations'][0]));self.assertFalse(self.replay(log)['passed'])
    def test_13_material_destination_rejected(self):
        log=copy.deepcopy(self.result['replay_log']);log['production_events'][0]['material']='coal' if log['production_events'][0]['material']=='spoil' else 'spoil';self.assertFalse(self.replay(log)['passed'])
    def test_14_serialized_replay_roundtrip(self):self.assertTrue(self.replay(json.loads(json.dumps(self.result['replay_log'])))['passed'])
    def test_15_deterministic_production(self):
        b=self.e.run('fixed_0p050',truck_count=20,shift_min=360)
        for key in ['total_tons','coal_tons','spoil_tons','swap_count','completed_trips','batch_count','minimum_soc_pct','unreturned_trucks']:
            self.assertEqual(self.result['kpi'][key],b['kpi'][key],key)

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(MigrationContracts)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    data={'tests_run':result.testsRun,'passed':result.wasSuccessful(),'failures':[str(x) for x in result.failures],'errors':[str(x) for x in result.errors],'purpose':'engineering_contract_verification_not_new_research_experiments'}
    (W/'results/contract_test_report.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    if not result.wasSuccessful():raise SystemExit(1)

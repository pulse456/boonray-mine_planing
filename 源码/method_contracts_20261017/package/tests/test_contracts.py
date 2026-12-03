from pathlib import Path
import sys,json,copy,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from validate_bundle import validate,validate_scene,graph_for,reachable,records,unique
from reference_rules import evaluate_cost,eligible,paired_difference,cache_dependencies,verify_teaching_trace,condition_segment

def read(rel):return json.loads((ROOT/rel).read_text(encoding='utf8'))
class ContractTests(unittest.TestCase):
    def setUp(self):
        self.scene=read('examples/shared/scenario.json');self.roads=read('examples/shared/roads.geojson')
        self.facilities=read('examples/shared/facilities.geojson');self.model=read('examples/shared/manual_model.json')
        self.params=read('examples/comparison/cost_parameters.json');self.run=read('examples/comparison/run_fixed_mcf_41.json')
    def reject(self,schema,value):
        with self.assertRaises((ValueError,KeyError)):validate(schema,value)
    def scene_reject(self):
        with self.assertRaises(ValueError):validate_scene(self.scene,self.roads,self.facilities,self.model)
    def test_missing_field(self):
        x=copy.deepcopy(self.scene);del x['shift_min'];self.reject('Scenario',x)
    def test_units_not_silent(self):
        x=read('examples/new_mine/route_request.json');x['distance_m']=100;self.reject('RouteQuery',x)
    def test_soc_fraction_not_accepted_as_new_unit(self):
        x=read('examples/history/processing_config.json');x['soc_unit']='fraction';self.reject('ProcessingConfig',x)
    def test_unknown_grade_is_null(self):
        x=records(ROOT/'examples/shared/slices.jsonl','jsonl','Slice')[0];validate('Slice',x);self.assertIsNone(x['grade_ab_pct'])
    def test_unknown_grade_needs_explicit_rate(self):
        self.model['coefficients']=[c for c in self.model['coefficients'] if c['grade_class']!='unknown']
        with self.assertRaisesRegex(ValueError,'MODEL_CONDITION_MISSING'):condition_segment(self.model,'T100','loaded',None,'ab',1,'conservative_dispatch')
    def test_teaching_route_arithmetic(self):
        out=condition_segment(self.model,'T100','loaded',None,'ab',1.824,'conservative_dispatch',850)
        self.assertAlmostEqual(out['soc_delta_pct'],3.648);self.assertAlmostEqual(out['moving_time_min'],5.472);self.assertAlmostEqual(out['equivalent_energy_kwh_assumed'],31.008)
    def test_negative_net_not_deleted_from_analysis(self):
        for c in self.model['coefficients']:
            if c['grade_class']=='down':c['net_soc_pct_per_km']=-2
        self.assertEqual(condition_segment(self.model,'T100','loaded',-5,'ab',1,'net_analysis')['soc_delta_pct'],-2)
        self.assertEqual(condition_segment(self.model,'T100','loaded',-5,'ab',1,'conservative_dispatch')['soc_delta_pct'],0)
    def test_missing_vehicle_not_scaled(self):
        with self.assertRaisesRegex(ValueError,'MODEL_CONDITION_MISSING'):condition_segment(self.model,'new_type','loaded',None,'ab',1,'net_analysis')
    def test_duplicate_task_rejected(self):
        rows=records(ROOT/'examples/history/tasks.jsonl','jsonl','Task')
        with self.assertRaises(ValueError):unique(rows+[rows[0]],lambda x:(x['vehicle_id'],x['task_id']))
    def test_timestamp_requires_zone(self):
        x=records(ROOT/'examples/history/tasks.jsonl','jsonl','Task')[0];x['start_time']='2026-01-01T09:00:00';self.reject('Task',x)
    def test_reversed_task_time(self):
        x=records(ROOT/'examples/history/tasks.jsonl','jsonl','Task')[0];x['end_time']=x['start_time'];self.reject('Task',x)
    def test_split_no_leakage(self):
        x=read('examples/history/calibration_config.json');x['test_dates']=x['train_dates'];self.reject('CalibrationConfig',x)
    def test_distance_conservation(self):
        x=records(ROOT/'examples/history/intervals.jsonl','jsonl','ObservationInterval')[0];x['distance_km']+=1;self.reject('ObservationInterval',x)
    def test_input_geo_coordinates_range(self):
        self.roads['features'][0]['geometry']['coordinates'][0]=[999,35];self.scene_reject()
    def test_facility_access_not_nearest_silently(self):
        self.facilities['features'][0]['geometry']['coordinates'][0]+=1;self.scene_reject()
    def test_unknown_access_road(self):
        self.facilities['features'][0]['properties']['access_road_id']='missing';self.scene_reject()
    def test_zero_length_road(self):
        r=self.roads['features'][0];r['geometry']['coordinates'][1]=r['geometry']['coordinates'][0];self.scene_reject()
    def test_one_way_return_unreachable(self):
        self.roads['features'][0]['properties']['permitted_direction']='ab';self.scene_reject()
    def test_road_closure_unreachable(self):
        self.roads['features'][1]['properties']['closed']=True;self.scene_reject()
    def test_base_graph_valid(self):
        graph=validate_scene(self.scene,self.roads,self.facilities,self.model);self.assertTrue(reachable(graph,'DUMP','PARK'))
    def test_initial_state_type_unknown(self):
        self.scene['fleet'][0]['vehicle_type_id']='missing';self.scene_reject()
    def test_resource_counts_integer(self):
        self.scene['services'][0]['parallel_servers']=1.5;self.scene_reject()
    def test_pack_ready_slots_match(self):
        self.scene['services'][-1]['initial_pack_ready_min']=[];self.scene_reject()
    def test_pack_turnaround_clock_explicit(self):
        self.scene['services'][-1]['pack_turnaround_from_service_start_min']=2;self.scene_reject()
    def test_unsafe_audit_not_eligible(self):
        self.run['audit']['passed']=False;self.assertFalse(eligible([self.run],100))
    def test_target_all_replicates(self):
        other=copy.deepcopy(self.run);other['kpi']['total_tons']=99;self.assertFalse(eligible([self.run,other],100))
    def test_empty_result_not_eligible(self):self.assertFalse(eligible([],100))
    def test_missing_fees_are_not_zero(self):
        for k in self.params:
            if k not in ['currency_or_unit','swap_fee_includes_energy']:self.params[k]=None
        out=evaluate_cost(self.run,self.scene,self.facilities,self.params);self.assertIsNone(out['total_accounted_cost'])
    def test_explicit_zero_fee_is_counted(self):
        self.params['energy_price_per_kwh']=0;out=evaluate_cost(self.run,self.scene,self.facilities,self.params)
        self.assertTrue(any(c['parameter']=='energy_price_per_kwh' and c['amount']==0 for c in out['components']))
    def test_bundled_energy_not_double_charged(self):
        self.params['swap_fee_includes_energy']=True;out=evaluate_cost(self.run,self.scene,self.facilities,self.params)
        self.assertFalse(any(c['parameter']=='energy_price_per_kwh' for c in out['components']));self.assertEqual(out['total_accounted_cost'],40)
    def test_bundled_missing_service_price(self):
        self.params['swap_fee_includes_energy']=True;self.params['swap_service_fee_per_event']=None
        with self.assertRaises(ValueError):evaluate_cost(self.run,self.scene,self.facilities,self.params)
    def test_negative_price_rejected(self):
        self.params['energy_price_per_kwh']=-1
        with self.assertRaises(ValueError):evaluate_cost(self.run,self.scene,self.facilities,self.params)
    def test_cost_example_matches_arithmetic(self):
        out=evaluate_cost(self.run,self.scene,self.facilities,self.params);expected=read('examples/comparison/cost_response.json')
        self.assertEqual(out,expected);validate('CostResult',out)
    def test_zero_output_per_t_is_null(self):
        self.run['kpi']['total_tons']=0;self.assertIsNone(evaluate_cost(self.run,self.scene,self.facilities,self.params)['accounted_cost_per_t'])
    def test_model_transfer_not_automatic(self):
        self.model['scope']='mine_specific';self.model['applicable_mine_ref']={'object_type':'mine','id':'other','revision':1};self.scene_reject()
    def test_mine_ab_direction_not_portable(self):
        self.model['direction_basis']='mine_ab_ba';self.reject('DemandModel',self.model)
    def test_job_failure_must_have_error(self):
        x=read('examples/mine_edit/01_reviseMine_response.json');x['error']=None;self.reject('Job',x)
    def test_same_seed_comparison_deterministic(self):
        a=[read(f'examples/comparison/run_fixed_mcf_{j}.json') for j in [41,42]];b=[read(f'examples/comparison/run_ss_ambc_{j}.json') for j in [41,42]]
        self.assertEqual(paired_difference(a,b),paired_difference(a,b));self.assertEqual(paired_difference(a,b),(0,[0,0]))
    def test_unpaired_seeds_rejected(self):
        other=copy.deepcopy(self.run);other['seed']=99
        with self.assertRaises(ValueError):paired_difference([self.run],[other])
    def test_no_ci_for_single_seed(self):self.assertEqual(paired_difference([self.run],[self.run]),(0,None))
    def test_cost_only_no_simulation_invalidation(self):self.assertNotIn('runs',cache_dependencies('cost_only'))
    def test_road_edit_invalidates_routes(self):self.assertIn('route_cache',cache_dependencies('topology'))
    def test_goal_scope_conflict(self):
        self.scene['target_tons']=50;self.scene_reject()
    def test_validation_creates_new_revision(self):
        x=read('examples/history/06_validateModel_request.json');x['output_model_ref']['revision']=1;self.reject('ModelValidateRequest',x)
    def test_no_cost_cannot_be_recommended(self):
        x=read('examples/comparison/compare_response.json')
        for row in x['rows']:row['mean_accounted_cost']=None
        self.reject('ComparisonResult',x)
    def trace_files(self):
        return [records(ROOT/self.run[key]['path'],'jsonl',schema) for key,schema in [('replay','ReplayEvent'),('reservations','Reservation'),('pack_events','PackEvent')]]
    def test_teaching_independent_checks(self):self.assertTrue(verify_teaching_trace(self.run,self.scene,*self.trace_files()))
    def test_injected_resource_overlap_detected(self):
        trace,res,packs=self.trace_files();duplicate=copy.deepcopy(res[0]);duplicate['reservation_id']='injected';res.append(duplicate)
        with self.assertRaisesRegex(ValueError,'RESOURCE_OVERLAP'):verify_teaching_trace(self.run,self.scene,trace,res,packs)
    def test_injected_unready_pack_detected(self):
        self.scene['services'][-1]['initial_pack_ready_min']=[100,100]
        with self.assertRaisesRegex(ValueError,'PACK_NOT_READY'):verify_teaching_trace(self.run,self.scene,*self.trace_files())
    def test_injected_return_failure_detected(self):
        trace,res,packs=self.trace_files();trace[-1]['to_facility_id']='LOAD'
        with self.assertRaisesRegex(ValueError,'RETURN_MISSING'):verify_teaching_trace(self.run,self.scene,trace,res,packs)
    def test_injected_negative_soc_detected(self):
        trace,res,packs=self.trace_files();trace[-1]['soc_after_pct']=-1
        with self.assertRaisesRegex(ValueError,'SOC_RANGE'):verify_teaching_trace(self.run,self.scene,trace,res,packs)
    def test_route_directions_required(self):
        trace,_,_=self.trace_files();trace[0]['slice_directions']=[];self.reject('ReplayEvent',trace[0])
    def test_fixture_timeline_and_energy_consistent(self):
        rows=records(ROOT/self.run['replay']['path'],'jsonl','ReplayEvent')
        self.assertEqual(rows[-1]['end_min'],120)
        for a,z in zip(rows,rows[1:]):self.assertAlmostEqual(a['end_min'],z['start_min']);self.assertAlmostEqual(a['soc_after_pct'],z['soc_before_pct'])
        delta=sum(r['soc_before_pct']-r['soc_after_pct'] for r in rows if r['event_type'] in ['travel','return'])
        self.assertAlmostEqual(delta*850/100,self.run['kpi']['equivalent_energy_kwh_assumed'])
        self.assertEqual(sum(r['payload_t'] or 0 for r in rows if r['event_type']=='dump'),self.run['kpi']['total_tons'])

if __name__=='__main__':unittest.main(verbosity=2)

from pathlib import Path
from datetime import datetime,timedelta
import json,csv,math,hashlib,copy
from build_contracts import P,W,D,ENDPOINTS,writej,build_spec

INDEX=[]
def example(rel,schema,value,fmt='json'):
    path=P/rel;path.parent.mkdir(parents=True,exist_ok=True)
    if fmt=='json':writej(rel,value)
    elif fmt=='jsonl':path.write_text(''.join(json.dumps(v,ensure_ascii=False)+'\n' for v in value),encoding='utf8')
    elif fmt=='csv':
        with path.open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(D[schema]['properties']));writer.writeheader()
            for row in value:writer.writerow({k:('' if v is None else json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list,bool)) else v) for k,v in row.items()})
    INDEX.append({'path':rel,'schema':schema,'format':fmt,'provenance':'synthetic_teaching_fixture'})
    return rel
def fref(rel,schema):
    ext=Path(rel).suffix.lstrip('.');return {'path':rel,'format':ext,'record_schema':schema,'sha256':hashlib.sha256((P/rel).read_bytes()).hexdigest()}
def oref(kind,id,rev=1):return {'object_type':kind,'id':id,'revision':rev}
def ev(note='合成教学数据，不是论文结果或企业实测'):return {'source_kind':'synthetic','source_ref':'teaching-fixtures.v1','note':note}
def head(kind,id,rev=1):return {'schema_version':'1.0.0','object_ref':oref(kind,id,rev),'label':id,'evidence':ev()}
def quality(accepted=6):return {'valid':True,'input_record_count':6,'accepted_record_count':accepted,'issues':[],
                               'capabilities':['task_statistics','trajectory_matching','joint_calibration','mine_build','simulation']}

def main():
    build_spec()
    typ={'vehicle_type_id':'T100','label':'教学100t配置','rated_payload_t':100,'nominal_capacity_kwh':850,'parameter_source':'synthetic','note':'仅用于接口说明'}
    vehicles=[{'vehicle_id':f'V{j}','vehicle_type_id':'T100','label':f'教学车辆{j}','evidence':ev()} for j in [1,2]]
    example('examples/shared/vehicle_types.jsonl','VehicleType',[typ],'jsonl')
    example('examples/shared/vehicles.jsonl','Vehicle',vehicles,'jsonl')
    tasks=[];telemetry=[];intervals=[];clean=[]
    for day in range(1,4):
        for j in [1,2]:
            tid=f'task_d{day}_v{j}';t=datetime(2026,1,day,8+j,0);vehicle=f'V{j}'
            iso=lambda tt:tt.isoformat()+'+08:00'
            task={'task_id':tid,'vehicle_id':vehicle,'start_time':iso(t),'end_time':iso(t+timedelta(minutes=10)),
                  'task_kind':'loaded_haul','payload_state':'loaded','origin_facility_id':'LOAD','destination_facility_id':'DUMP',
                  'observed_distance_km':1.824,'observed_soc_delta_pct':4.,'payload_source':'synthetic'}
            tasks.append(task)
            clean.append({**task,'distance_km':1.824,'stop_min':0,'span_ratio':1,'quality_flags':[],'valid_for_calibration':True})
            for q in range(31):
                telemetry.append({'vehicle_id':vehicle,'timestamp':iso(t+timedelta(seconds=20*q)),
                                  'longitude_deg':112.01+.02*q/30,'latitude_deg':35.,'altitude_m':None,
                                  'speed_mps':3.04,'soc_pct':95-4*q/30,'odometer_km':100+1.824*q/30,'task_id':tid})
            for q in range(3):
                intervals.append({'interval_id':tid+f'_w{q}','task_id':tid,'vehicle_id':vehicle,
                                  'start_time':iso(t+timedelta(seconds=200*q)),'end_time':iso(t+timedelta(seconds=200*(q+1))),
                                  'distance_km':.608,'soc_delta_pct':4/3,'duration_min':10/3,'stop_min':0,'matched_fraction':1,
                                  'condition_distances':[{'vehicle_type_id':'T100','payload_state':'loaded','grade_class':'unknown','direction':'ab','distance_km':.608}],
                                  'quality_flags':[],'valid_for_calibration':True})
    example('examples/history/tasks.jsonl','Task',tasks,'jsonl');example('examples/history/telemetry.jsonl','Telemetry',telemetry,'jsonl')
    example('examples/history/clean_tasks.jsonl','CleanTask',clean,'jsonl');example('examples/history/intervals.jsonl','ObservationInterval',intervals,'jsonl')
    dataset={**head('dataset','history'), 'timezone':'Asia/Shanghai','crs':'EPSG:4326','tasks':fref('examples/history/tasks.jsonl','Task'),
             'telemetry':fref('examples/history/telemetry.jsonl','Telemetry'),'vehicles':fref('examples/shared/vehicles.jsonl','Vehicle'),
             'vehicle_types':fref('examples/shared/vehicle_types.jsonl','VehicleType'),'raw_adapter_id':'canonical.v1'}
    example('examples/history/dataset.json','Dataset',dataset)
    roads={'type':'FeatureCollection','features':[]}
    nodes={'A':[112.,35.],'B':[112.01,35.],'C':[112.03,35.],'D':[112.01,35.01]}
    for rid,a,b in [('R1','A','B'),('R2','B','C'),('R3','B','D')]:
        roads['features'].append({'type':'Feature','geometry':{'type':'LineString','coordinates':[nodes[a],nodes[b]]},
                                  'properties':{'road_id':rid,'from_node_id':a,'to_node_id':b,'permitted_direction':'bidirectional','closed':False,
                                                'speed_limit_kmh':25,'elevation_source':'unknown','successor_road_ids':[]}})
    facilities={'type':'FeatureCollection','features':[]}
    for fid,kind,node,rid,fraction in [('PARK','parking','A','R1',0),('LOAD','loader','B','R2',0),('DUMP','dump','C','R2',1),('SWAP','swap','D','R3',1)]:
        facilities['features'].append({'type':'Feature','geometry':{'type':'Point','coordinates':nodes[node]},
                                      'properties':{'facility_id':fid,'label':fid,'facility_type':kind,'material':'ore' if kind in ['loader','dump'] else None,
                                                    'access_road_id':rid,'access_fraction':fraction,'evidence':ev()}})
    example('examples/shared/roads.geojson','RoadsGeoJSON',roads);example('examples/shared/facilities.geojson','FacilitiesGeoJSON',facilities)
    mine={**head('mine','mine_demo'),'roads':fref('examples/shared/roads.geojson','RoadsGeoJSON'),
          'facilities':fref('examples/shared/facilities.geojson','FacilitiesGeoJSON'),'input_crs':'EPSG:4326','computation_crs':'EPSG:32649',
          'slice_length_m':'30','maximum_facility_access_distance_m':25,'topology_rule':'explicit_nodes_no_proximity_autoconnect'}
    example('examples/shared/mine_source.json','MineSource',mine)
    slices=[]
    # Educational compiled rows have a simple 30m total, not surveyed geometry.
    for k in range(61):
        slices.append({'slice_id':f'R2_S{k:04d}','road_id':'R2','ordinal':k,'from_node_id':'B' if k==0 else f'R2_N{k}',
                       'to_node_id':'C' if k==60 else f'R2_N{k+1}','length_m':30 if k<60 else 24,
                       'grade_ab_pct':None,'grade_source':'unknown','permitted_direction':'bidirectional'})
    # Other roads are represented too; compiled fixture uses illustrative declared lengths.
    for rid,a,z,length in [('R1','A','B',912),('R3','B','D',1112)]:
        remain=length;k=0
        while remain>0:
            take=min(30,remain);slices.append({'slice_id':f'{rid}_S{k:04d}','road_id':rid,'ordinal':k,
                 'from_node_id':a if k==0 else f'{rid}_N{k}','to_node_id':z if remain<=30 else f'{rid}_N{k+1}',
                 'length_m':take,'grade_ab_pct':None,'grade_source':'unknown','permitted_direction':'bidirectional'});remain-=take;k+=1
    example('examples/shared/slices.jsonl','Slice',slices,'jsonl')
    fn=[{'facility_id':fid,'node_id':node,'access_road_id':rid,'access_distance_m':0} for fid,node,rid in [('PARK','A','R1'),('LOAD','B','R2'),('DUMP','C','R2'),('SWAP','D','R3')]]
    example('examples/shared/facility_nodes.jsonl','FacilityNode',fn,'jsonl')
    example('examples/shared/connectivity.json','QualityReport',quality())
    compiled={**head('mine','mine_demo'),'source_ref':mine['object_ref'],'build_config_sha256':'0'*64,
              'slices':fref('examples/shared/slices.jsonl','Slice'),'facility_nodes':fref('examples/shared/facility_nodes.jsonl','FacilityNode'),
              'connectivity_report':fref('examples/shared/connectivity.json','QualityReport'),'road_count':3,'slice_count':len(slices),'facility_count':4}
    example('examples/shared/mine_model.json','MineModel',compiled)
    proc={'sample_interval_s':10,'max_gap_s':60,'min_task_span_ratio':.9,'endpoint_tolerance_s':60,'moving_speed_mps':.5,
          'max_position_speed_mps':25,'soc_service_jump_pct':10,'minimum_interval_km':.5,'minimum_task_km':.5,
          'map_match_max_distance_m':25,'minimum_matched_fraction':.8,'odometer_to_gps_ratio':[.5,2],
          'duplicate_timestamp_rule':'keep_last_in_stable_source_order','soc_interpolation':False,'transport_requires_odometer':True}
    example('examples/history/processing_config.json','ProcessingConfig',proc)
    cal={'split_unit':'whole_local_date','train_dates':['2026-01-01'],'validation_dates':['2026-01-02'],'test_dates':['2026-01-03'],
         'methods':['task_type_mean','condition_statistics','joint_shrinkage'],'alpha_grid':[.1,1,10,100],
         'shrinkage_pseudo_task_count':20,'selection_metric':'vehicle_macro_mae','simplicity_tolerance_fraction':.01,
         'minimum_tasks_per_split':1,'time_ridge_alpha':10,'grade_smoothing_window_m':150,'grade_min_points':3,'grade_min_span_m':50,
         'grade_max_median_residual_m':5,'grade_threshold_pct':2,'net_downhill_min_pct_per_km':-5,'net_max_pct_per_km':30,
         'speed_bounds_kmh':[3,45],'refit_train_plus_validation':False}
    example('examples/history/calibration_config.json','CalibrationConfig',cal)
    coeff=[{'vehicle_type_id':'T100','payload_state':p,'grade_class':g,'direction':None,'net_soc_pct_per_km':2 if p=='loaded' else 1,
            'moving_time_min_per_km':3,'source_kind':'synthetic','support_task_count':None,'support_distance_km':None,
            'note':'合成恒定强度，grade_only示例不继承矿区ab/ba系数'} for p in ['empty','loaded'] for g in ['down','flat','up','unknown']]
    model={**head('demand_model','model_demo'),'scope':'condition_only','applicable_mine_ref':None,'training_dataset_ref':None,
           'direction_basis':'grade_only','validation_status':'unvalidated','validation_report':None,'training_cohort_task_count':None,
           'coefficients':coeff,'dispatch_energy_rule':'clip_negative_at_zero','missing_condition_rule':'reject_unless_explicit_unknown_coefficient',
           'residual_interval_pct':None}
    example('examples/shared/manual_model.json','DemandModel',model)
    example('examples/history/quality.json','QualityReport',quality())
    processed={'output_dataset_ref':oref('dataset','processed'),'source_dataset_ref':dataset['object_ref'],'mine_ref':mine['object_ref'],
               'clean_tasks':fref('examples/history/clean_tasks.jsonl','CleanTask'),'intervals':fref('examples/history/intervals.jsonl','ObservationInterval'),
               'quality_report':fref('examples/history/quality.json','QualityReport'),'processing_config':proc}
    example('examples/history/processed_dataset.json','ProcessedDataset',processed)
    trained={**copy.deepcopy(model),'object_ref':oref('demand_model','trained_demo'),'scope':'mine_specific','applicable_mine_ref':mine['object_ref'],
             'training_dataset_ref':oref('dataset','processed'),'training_cohort_task_count':2}
    # Remains unvalidated until a separate validation report is supplied. No fabricated trained performance.
    trained['evidence']=ev('仅表示标定输出的结构；附件不执行拟合，也不宣称得到有效训练结果')
    example('examples/history/model_output_shape.json','DemandModel',trained)
    policies=[]
    for kind in ['basic','fixed_mcf','ss_ambc']:
        p={**head('policy',kind),'kind':kind,'feature_contract':'ss_ambc_legacy_features.v1','batch_window_min':.05 if kind=='fixed_mcf' else .430226,
           'runtime_profile_id':{'basic':'explicit_basic_v1','fixed_mcf':'legacy_fixed_v1','ss_ambc':'legacy_ss_ambc_v1'}[kind],
           'max_batch_size':20,'minimum_batch_size':2,'target_batch_size':5,'urgent_soc_margin_pct':4,'urgent_max_wait_min':.2,
           'assignment_weights':{'travel':1,'load_wait':1.009,'dump_wait':1.15,'swap_wait':1.815,'balance':.04,'payload_reward':.038,'soc_reward':.0452},
           'learned_weights':{'bias':.580609,'hold':.906122,'gap':1.713859,'pressure':.749452,'underfill':.057755,'soc_margin':-1.5,'remaining_shift':-.146115} if kind=='ss_ambc' else None,
           'cross_mine_status':'unvalidated'}
        example(f'examples/shared/policy_{kind}.json','Policy',p);policies.append(p)
    scenario={**head('scenario','scenario_demo'),'mine_ref':mine['object_ref'],'model_ref':model['object_ref'],'vehicle_types':[typ],
              'fleet':[{'vehicle_id':'V1','vehicle_type_id':'T100','initial_facility_id':'PARK','initial_soc_pct':95,'home_station_id':'SWAP'}],
              'services':[{'facility_id':fid,'parallel_servers':1,'service_time_min':time,'battery_pack_count':2 if fid=='SWAP' else None,
                           'initial_pack_ready_min':[0,0] if fid=='SWAP' else [],'pack_turnaround_from_service_start_min':60 if fid=='SWAP' else None}
                          for fid,time in [('LOAD',5),('DUMP',3),('SWAP',9)]],
              'production_flows':[{'flow_id':'ore_flow','loader_id':'LOAD','dump_id':'DUMP','material':'ore','allowed_vehicle_type_ids':['T100'],'target_tons':100}],
              'shift_min':120,'target_tons':100,'safety':{'transport_reserve_soc_pct':21.5808,'swap_arrival_min_soc_pct':19,'return_min_soc_pct':19,'require_shift_end_return':True},
              'disruptions':[],'planned_energy_factor':1,'executed_energy_factor':1,'adaptation_status':'conditional_new_mine'}
    example('examples/shared/scenario.json','Scenario',scenario)
    route={'mine_ref':mine['object_ref'],'model_ref':model['object_ref'],'scenario_ref':scenario['object_ref'],'from_facility_id':'LOAD','to_facility_id':'DUMP',
           'vehicle_type_id':'T100','payload_state':'loaded','energy_mode':'conservative_dispatch','departure_min':0,'objective':'minimum_moving_time'}
    example('examples/new_mine/route_request.json','RouteQuery',route)
    routeout={k:v for k,v in route.items() if k not in ['departure_min','objective']}
    routeout.update(slice_ids=[s['slice_id'] for s in slices if s['road_id']=='R2'],distance_km=1.824,moving_time_min=5.472,
                    soc_delta_pct=3.648,equivalent_energy_kwh_assumed=31.008,unknown_grade_distance_fraction=1,
                    evidence_status='conditional_estimate',warnings=['全部坡度未知；使用显式unknown参数','合成教学算例，不是实矿预测结果'])
    example('examples/new_mine/route_response.json','RouteResult',routeout)
    fees={'currency_or_unit':'教学费用单位','swap_fee_includes_energy':False,'energy_price_per_kwh':1,'vehicle_fee_per_hour':10,
          'swap_service_fee_per_event':20,'maintenance_fee_per_km':None,'shovel_fee_per_hour':None,'station_fee_per_hour':None,'revenue_per_t':None}
    example('examples/comparison/cost_parameters.json','CostParameters',fees)
    runs=[]
    for kind,tons,energy,swaps in [('fixed_mcf',100,80.92,1),('ss_ambc',100,80.92,1)]:
        for seed in [41,42]:
            runid=f'run_{kind}_{seed}';rr=oref('run',runid)
            # Deliberately synthetic result records. No simulated production claim.
            events=[]
            r1=[s['slice_id'] for s in slices if s['road_id']=='R1'];r2=[s['slice_id'] for s in slices if s['road_id']=='R2'];r3=[s['slice_id'] for s in slices if s['road_id']=='R3']
            traces=[('travel',None,0,2.736,95,94.088,None,r1),('load','LOAD',2.736,7.736,94.088,94.088,100,[]),
                    ('travel',None,7.736,13.208,94.088,90.44,100,r2),('dump','DUMP',13.208,16.208,90.44,90.44,100,[]),
                    ('travel',None,16.208,25.016,90.44,87.504,None,list(reversed(r2))+r3),
                    ('swap','SWAP',25.016,34.016,87.504,95,None,[]),
                    ('return',None,34.016,40.088,95,92.976,None,list(reversed(r3))+list(reversed(r1))),
                    ('idle','PARK',40.088,120,92.976,92.976,None,[])]
            for q,(kind_,resource,a,z,soc_a,soc_z,load,ids) in enumerate(traces):
                locs=[('PARK','LOAD'),('LOAD','LOAD'),('LOAD','DUMP'),('DUMP','DUMP'),('DUMP','SWAP'),('SWAP','SWAP'),('SWAP','PARK'),('PARK','PARK')]
                dirs=(['ba']*len(r2)+['ab']*len(r3)) if q==4 else ['ba']*len(ids) if q==6 else ['ab']*len(ids)
                events.append({'event_id':runid+f'_e{q}','event_type':kind_,'vehicle_id':'V1','resource_id':resource,'start_min':a,'end_min':z,
                               'from_facility_id':locs[q][0],'to_facility_id':locs[q][1],'vehicle_type_id':'T100',
                               'resource_server_id':resource+'_server1' if kind_ in ['load','dump','swap'] else None,
                               'reservation_id':runid+f'_res{q}' if kind_ in ['load','dump','swap'] else None,
                               'pack_slot_id':'pack0' if kind_=='swap' else None,
                               'soc_before_pct':soc_a,'soc_after_pct':soc_z,'payload_t':load,'slice_ids':ids,'slice_directions':dirs,
                               'planned_soc_delta_pct':soc_a-soc_z if kind_ in ['travel','return'] else 0,
                               'realized_soc_delta_pct':soc_a-soc_z if kind_ in ['travel','return'] else 0})
            example(f'examples/comparison/{runid}_replay.jsonl','ReplayEvent',events,'jsonl')
            reservations=[{'reservation_id':e['reservation_id'],'facility_id':e['resource_id'],'server_id':e['resource_server_id'],
                            'vehicle_id':'V1','start_min':e['start_min'],'end_min':e['end_min'],'service_kind':e['event_type'],'pack_slot_id':e['pack_slot_id']}
                          for e in events if e['event_type'] in ['load','dump','swap']]
            packs=[{'event_id':runid+'_packevent','facility_id':'SWAP','pack_slot_id':'pack0','used_at_min':25.016,'ready_again_at_min':85.016,'reservation_id':runid+'_res5'}]
            example(f'examples/comparison/{runid}_reservations.jsonl','Reservation',reservations,'jsonl')
            example(f'examples/comparison/{runid}_packs.jsonl','PackEvent',packs,'jsonl')
            audit={'run_ref':rr,'passed':True,'violation_count':0,'issues':[],'checked_items':['soc','resource_overlap','pack_inventory','return','timeline']}
            r={**head('run',runid),'scenario_ref':scenario['object_ref'],'mine_ref':mine['object_ref'],'model_ref':model['object_ref'],
               'policy_ref':oref('policy',kind),'seed':seed,'state':'complete','kpi':{'total_tons':tons,'completed_trips':1,'swap_count':swaps,
                 'load_wait_truck_min':0,'swap_wait_truck_min':0,'dispatch_hold_truck_min':0,'mcf_call_count':3,'minimum_soc_pct':87.504,
                 'empty_distance_km':5.872,'loaded_distance_km':1.824,'equivalent_energy_kwh_assumed':energy,'shift_min':120},
               'replay':fref(f'examples/comparison/{runid}_replay.jsonl','ReplayEvent'),
               'reservations':fref(f'examples/comparison/{runid}_reservations.jsonl','Reservation'),'pack_events':fref(f'examples/comparison/{runid}_packs.jsonl','PackEvent'),
               'audit':audit,'engine_version':'synthetic_contract_fixture_only',
               'parameters_sha256':'0'*64,'elapsed_wall_seconds':0}
            example(f'examples/comparison/{runid}.json','RunResult',r);runs.append(r)
    example('examples/comparison/cost_request.json','CostRequest',{'run_ref':runs[0]['object_ref'],'parameters':fees})
    example('examples/comparison/cost_response.json','CostResult',{'run_ref':runs[0]['object_ref'],'currency_or_unit':fees['currency_or_unit'],
          'components':[{'parameter':'energy_price_per_kwh','quantity':80.92,'unit_price':1,'amount':80.92},
                        {'parameter':'vehicle_fee_per_hour','quantity':2,'unit_price':10,'amount':20},
                        {'parameter':'swap_service_fee_per_event','quantity':1,'unit_price':20,'amount':20}],
          'omitted_parameters':['maintenance_fee_per_km','shovel_fee_per_hour','station_fee_per_hour','revenue_per_t'],
          'total_accounted_cost':120.92,'accounted_cost_per_t':1.2092,'conditional_net_revenue':None,
          'energy_basis':'nominal_capacity_conversion_not_metering','empirical_enterprise_cost':False})
    comparison={'run_refs':[r['object_ref'] for r in runs],'cost_parameters':fees,'target_tons':100,'all_replicates_must_pass':True,
                'paired_seed_required':True,'bootstrap_replicates':10000,'bootstrap_seed':20261017}
    example('examples/comparison/compare_request.json','ComparisonRequest',comparison)
    example('examples/comparison/compare_response.json','ComparisonResult',{'rows':[{'scenario_ref':scenario['object_ref'],'policy_ref':oref('policy',kind),
           'replicates':2,'all_audits_passed':True,'all_targets_met':True,'eligible':True,'mean_tons':100,'mean_accounted_cost':cost}
           for kind,cost in [('fixed_mcf',120.92),('ss_ambc',120.92)]],'recommended_scenario_ref':scenario['object_ref'],'recommended_policy_ref':oref('policy','fixed_mcf'),
           'paired_mean_difference_t':0,'paired_bootstrap_ci95_t':[0,0],'warnings':['合成记录仅测试比较规则，不代表策略性能','教学两种子不是正式稳定性检验']})
    revised=copy.deepcopy(mine);revised['object_ref']['revision']=2
    changed=copy.deepcopy(roads);changed['features'][0]['properties']['permitted_direction']='ab'
    example('examples/mine_edit/roads.geojson','RoadsGeoJSON',changed)
    revised['roads']=fref('examples/mine_edit/roads.geojson','RoadsGeoJSON')
    example('examples/mine_edit/revision_request.json','MineRevisionRequest',{'base_mine_ref':mine['object_ref'],'replacement_source':revised,
                                                                         'change_note':'教学R1改为单行；原版本不变，需重新验证返场'})
    example('examples/shared/adapter.json','AdapterConfig',{'adapter_id':'legacy_nested_v1','timezone':'Asia/Shanghai','timestamp_field':'received_at',
          'vehicle_id_field':'sn','task_id_field':'task_id','telemetry_array_field':'rt_message','source_speed_unit':'mps','source_odometer_unit':'km',
          'task_type_mapping':[{'source_code':'101','task_kind':'empty_haul','payload_state':'empty'},{'source_code':'102','task_kind':'loaded_haul','payload_state':'loaded'}],
          'bounds_wgs84':None})
    def job(id,kind,resrel,schema):
        return {'job_id':id,'kind':kind,'state':'succeeded','progress_fraction':1,'created_at':'2026-01-01T00:00:00Z','updated_at':'2026-01-01T00:00:01Z',
                'result_schema':schema,'result':fref(resrel,schema),'error':None}
    def step(flow,idx,oid,request,response,res_schema,status=200):
        endpoint=next(z for z in ENDPOINTS if z[2]==oid)
        rq=example(f'examples/{flow}/{idx:02d}_{oid}_request.json',endpoint[3],request) if request is not None else None
        rp=example(f'examples/{flow}/{idx:02d}_{oid}_response.json',res_schema,response)
        return {'operation_id':oid,'request_file':rq,'response_file':rp,'http_status':status}
    history_steps=[step('history',1,'registerDataset',dataset,dataset,'Dataset',201),
       step('history',2,'validateDataset',{'dataset_ref':dataset['object_ref']},quality(),'QualityReport'),
       step('history',3,'buildMine',{'source':mine},job('build_demo','mine_build','examples/shared/mine_model.json','MineModel'),'Job',202),
       step('history',4,'processDataset',{'dataset_ref':dataset['object_ref'],'mine_ref':mine['object_ref'],'config':proc,'output_dataset_ref':oref('dataset','processed')},
            job('process_demo','process','examples/history/processed_dataset.json','ProcessedDataset'),'Job',202),
       step('history',5,'calibrateModel',{'dataset_ref':oref('dataset','processed'),'mine_ref':mine['object_ref'],'config':cal,'output_model_ref':trained['object_ref']},
            job('calibrate_demo','calibrate','examples/history/model_output_shape.json','DemandModel'),'Job',202)]
    validated_ref=oref('demand_model','trained_demo',2)
    valreport={'dataset_ref':oref('dataset','processed'),'mine_ref':mine['object_ref'],'model_ref':validated_ref,'split':cal,
               'net_soc_task_metrics':{'mae':.352,'rmse':.352,'bias':-.352,'n_tasks':2,'n_vehicles':2},
               'conservative_soc_task_metrics':{'mae':.352,'rmse':.352,'bias':-.352,'n_tasks':2,'n_vehicles':2},
               'moving_time_task_metrics':{'mae':4.528,'rmse':4.528,'bias':-4.528,'n_tasks':2,'n_vehicles':2},
               'slice_ground_truth_available':False,'heldout_vehicle_checks':[],'heldout_route_checks':[],
               'note':'合成系数与合成任务的算术误差，用于接口演示；未执行科学拟合或独立矿区实验'}
    example('examples/history/validation_report.json','ValidationReport',valreport)
    validated=copy.deepcopy(trained);validated.update(object_ref=validated_ref,validation_status='task_validated',validation_report=fref('examples/history/validation_report.json','ValidationReport'))
    example('examples/history/validated_model_shape.json','DemandModel',validated)
    valresult={'validated_model_ref':validated_ref,'model':fref('examples/history/validated_model_shape.json','DemandModel'),
               'report':fref('examples/history/validation_report.json','ValidationReport')}
    example('examples/history/model_validation_result.json','ModelValidationResult',valresult)
    history_steps.append(step('history',6,'validateModel',{'model_ref':trained['object_ref'],'dataset_ref':oref('dataset','processed'),'mine_ref':mine['object_ref'],
                         'config':cal,'output_model_ref':validated_ref},job('validate_demo','validate_model','examples/history/model_validation_result.json','ModelValidationResult'),'Job',202))
    history_scene=copy.deepcopy(scenario);history_scene.update(object_ref=oref('scenario','history_scene'),model_ref=validated_ref,adaptation_status='local_validated')
    example('examples/history/scenario.json','Scenario',history_scene)
    history_run=copy.deepcopy(runs[0]);history_run.update(object_ref=oref('run','history_run'),scenario_ref=history_scene['object_ref'],model_ref=validated_ref)
    history_run['audit']['run_ref']=history_run['object_ref']
    example('examples/history/run_shape.json','RunResult',history_run)
    history_steps.extend([step('history',7,'registerScenario',history_scene,history_scene,'Scenario',201),
                          step('history',8,'submitRun',{'scenario_ref':history_scene['object_ref'],'policy_ref':policies[1]['object_ref'],'seed':41,'retain_replay':True},
                               job('history_run','simulate','examples/history/run_shape.json','RunResult'),'Job',202)])
    new_steps=[step('new_mine',1,'buildMine',{'source':mine},job('new_build','mine_build','examples/shared/mine_model.json','MineModel'),'Job',202),
       step('new_mine',2,'registerModel',model,model,'DemandModel',201),step('new_mine',3,'estimateRoute',route,routeout,'RouteResult'),
       step('new_mine',4,'registerScenario',scenario,scenario,'Scenario',201)]
    edit_req=json.loads((P/'examples/mine_edit/revision_request.json').read_text(encoding='utf8'))
    edit_steps=[step('mine_edit',1,'reviseMine',edit_req,{'job_id':'edit_demo','kind':'mine_build','state':'failed','progress_fraction':1,
               'created_at':'2026-01-01T00:00:00Z','updated_at':'2026-01-01T00:00:01Z','result_schema':None,'result':None,
               'error':{'request_id':'edit_request','code':'RETURN_UNREACHABLE','message':'修改后LOAD不能返回PARK；新版本不发布',
                        'issues':[{'code':'RETURN_UNREACHABLE','severity':'error','field':'/roads/features/0/properties/permitted_direction','record_id':'R1','message':'返场路径断开'}]}},'Job',202)]
    comparison_steps=[step('comparison',1,'registerPolicy',policies[1],policies[1],'Policy',201),
       step('comparison',2,'submitRun',{'scenario_ref':scenario['object_ref'],'policy_ref':policies[1]['object_ref'],'seed':41,'retain_replay':True},
            job('run_demo','simulate','examples/comparison/run_fixed_mcf_41.json','RunResult'),'Job',202),
       step('comparison',3,'evaluateCost',{'run_ref':runs[0]['object_ref'],'parameters':fees},json.loads((P/'examples/comparison/cost_response.json').read_text(encoding='utf8')),'CostResult'),
       step('comparison',4,'compareRuns',comparison,job('compare_demo','compare','examples/comparison/compare_response.json','ComparisonResult'),'Job',202)]
    for name,steps in [('history',history_steps),('new_mine',new_steps),('mine_edit',edit_steps),('comparison',comparison_steps)]:
        writej(f'examples/{name}/workflow.json',{'workflow_id':name,'provenance':'synthetic_teaching_fixture','execution':'schema_and_semantic_validation_only_not_backend_execution','steps':steps})
    for schema,rows in [('Task',tasks),('Telemetry',telemetry[:2]),('Vehicle',vehicles),('VehicleType',[typ]),('Facility',[x['properties'] for x in facilities['features']]),('CostParameters',[fees])]:
        example(f'templates/{schema}.csv',schema,rows,'csv')
    writej('examples/index.json',{'examples':INDEX})
    print(f'{len(D)} schemas; {len(ENDPOINTS)} endpoints; {len(INDEX)} example files')

if __name__=='__main__':main()

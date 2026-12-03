"""Build a developer specification, not a replacement for the research engine."""
from pathlib import Path
import json,csv,hashlib,copy,datetime

W=Path(__file__).resolve().parent
P=W/'package'
NS='https://mine-contract.local/schemas/contract.schema.json'
D={}

def s(desc='',**kw):return dict(type='string',description=desc,**kw)
def n(desc='',**kw):return dict(type='number',description=desc,**kw)
def i(desc='',**kw):return dict(type='integer',description=desc,**kw)
def b(desc=''):return dict(type='boolean',description=desc)
def e(values,desc=''):return s(desc,enum=values.split('|'))
def arr(items,desc='',**kw):return dict(type='array',items=items,description=desc,**kw)
def ref(name):return {'$ref':'#/$defs/'+name}
def nullable(x):return {'anyOf':[x,{'type':'null'}]}
def obj(props,req=None,desc=''):
    return dict(type='object',properties=props,required=list(props) if req is None else req,additionalProperties=False,description=desc)
def add(name,props,req=None,desc=''):
    D[name]=obj(props,req,desc);return ref(name)
ID=s('对象或记录的稳定身份，不能使用显示名称替代',pattern=r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$')
DATE=s('本地业务日，按数据集时区分组',format='date')
TS=s('必须包含Z或时区偏移',format='date-time',pattern=r'(Z|[+-]\d{2}:\d{2})$')
POS=n('正数',exclusiveMinimum=0)
NN=n('非负数',minimum=0)
SOC=n('SOC百分数；1表示1个百分点，不是0.01',minimum=0,maximum=100)
FILE=s('相对材料包根目录的POSIX路径；禁止绝对路径和上级目录',minLength=1,pattern=r'^(?!/)(?!.*(?:^|/)\.\.(?:/|$))(?!.*[:\\]).+$')
ORIGIN=e('measured|inferred|configured|calibrated|manual|synthetic','来源类型，synthetic仅用于教学或测试')

add('ObjectRef',{'object_type':e('dataset|mine|demand_model|scenario|policy|run'),'id':ID,'revision':i(minimum=1)})
add('FileRef',{'path':FILE,'format':e('json|jsonl|csv|geojson|jsonl.gz|html'),'record_schema':s('记录对应的Schema定义名；导出HTML为HtmlReport'),'sha256':s(pattern='^[a-f0-9]{64}$')})
add('Evidence',{'source_kind':ORIGIN,'source_ref':s('数据集或人工配置的依据，可读来源'),'note':s()})
def header(kind):return {'schema_version':{'const':'1.0.0'},'object_ref':ref('ObjectRef'),'label':s(),'evidence':ref('Evidence')}
add('Task',{'task_id':ID,'vehicle_id':ID,'start_time':TS,'end_time':TS,'task_kind':e('empty_haul|loaded_haul|swap|parking|other'),
            'payload_state':e('empty|loaded|unknown'),'origin_facility_id':nullable(ID),'destination_facility_id':nullable(ID),
            'observed_distance_km':nullable(NN),'observed_soc_delta_pct':nullable(n('起点SOC减终点SOC，允许负值',minimum=-100,maximum=100)),
            'payload_source':ORIGIN})
add('Telemetry',{'vehicle_id':ID,'timestamp':TS,'longitude_deg':n(minimum=-180,maximum=180),'latitude_deg':n(minimum=-90,maximum=90),
                 'altitude_m':nullable(n()),'speed_mps':nullable(NN),'soc_pct':nullable(SOC),'odometer_km':nullable(NN),'task_id':nullable(ID)})
add('VehicleType',{'vehicle_type_id':ID,'label':s(),'rated_payload_t':POS,'nominal_capacity_kwh':POS,'parameter_source':ORIGIN,'note':s()})
add('Vehicle',{'vehicle_id':ID,'vehicle_type_id':ID,'label':s(),'evidence':ref('Evidence')})
add('Dataset',dict(**header('dataset'),timezone=s('IANA时区，例如Asia/Shanghai'),crs={'const':'EPSG:4326'},
                  tasks=ref('FileRef'),telemetry=nullable(ref('FileRef')),vehicles=ref('FileRef'),vehicle_types=ref('FileRef'),
                  raw_adapter_id=s('现有企业格式适配器身份或canonical.v1')))
add('AdapterConfig',{'adapter_id':ID,'timezone':s(),'timestamp_field':s(),'vehicle_id_field':s(),'task_id_field':s(),
                     'telemetry_array_field':nullable(s()),'source_speed_unit':e('mps|kmh'),'source_odometer_unit':e('km|m'),
                     'task_type_mapping':arr(obj({'source_code':s(),'task_kind':e('empty_haul|loaded_haul|swap|parking|other'),'payload_state':e('empty|loaded|unknown')})),
                     'bounds_wgs84':nullable(arr(n(),minItems=4,maxItems=4))})
add('ProcessingConfig',{'sample_interval_s':POS,'max_gap_s':POS,'min_task_span_ratio':n(minimum=0,maximum=1),
                       'endpoint_tolerance_s':NN,'moving_speed_mps':NN,'max_position_speed_mps':POS,'soc_service_jump_pct':SOC,
                       'minimum_interval_km':POS,'minimum_task_km':POS,'map_match_max_distance_m':POS,'minimum_matched_fraction':n(minimum=0,maximum=1),
                       'odometer_to_gps_ratio':arr(POS,minItems=2,maxItems=2),'duplicate_timestamp_rule':{'const':'keep_last_in_stable_source_order'},
                       'soc_interpolation':{'const':False},'transport_requires_odometer':b()})
add('QualityIssue',{'code':ID,'severity':e('warning|error'),'field':s('JSON Pointer或CSV行列定位'),'record_id':nullable(s()),'message':s()})
add('QualityReport',{'valid':b(),'input_record_count':i(minimum=0),'accepted_record_count':i(minimum=0),'issues':arr(ref('QualityIssue')),
                     'capabilities':arr(e('task_statistics|trajectory_matching|joint_calibration|mine_build|simulation'))})
add('ConditionDistance',{'vehicle_type_id':ID,'payload_state':e('empty|loaded'),'grade_class':e('down|flat|up|unknown'),
                         'direction':nullable(e('ab|ba')),'distance_km':NN})
add('ObservationInterval',{'interval_id':ID,'task_id':ID,'vehicle_id':ID,'start_time':TS,'end_time':TS,'distance_km':POS,
                           'soc_delta_pct':n(minimum=-100,maximum=100),'duration_min':POS,'stop_min':NN,
                           'matched_fraction':n(minimum=0,maximum=1),'condition_distances':arr(ref('ConditionDistance'),minItems=1),
                           'quality_flags':arr(s()),'valid_for_calibration':b()})
add('CleanTask',{**D['Task']['properties'],'distance_km':NN,'stop_min':NN,'span_ratio':n(minimum=0,maximum=1),
                  'quality_flags':arr(s()),'valid_for_calibration':b()})
add('FacilityNode',{'facility_id':ID,'node_id':ID,'access_road_id':ID,'access_distance_m':NN})
coord=arr(n(),minItems=2,maxItems=3)
add('RoadProperties',{'road_id':ID,'from_node_id':ID,'to_node_id':ID,'permitted_direction':e('bidirectional|ab|ba'),
                     'closed':b(),'speed_limit_kmh':POS,'elevation_source':e('survey|gps_checked|unknown|synthetic'),
                     'successor_road_ids':arr(ID,uniqueItems=True)})
add('RoadFeature',{'type':{'const':'Feature'},'geometry':obj({'type':{'const':'LineString'},'coordinates':arr(coord,minItems=2)}),
                   'properties':ref('RoadProperties')})
add('RoadsGeoJSON',{'type':{'const':'FeatureCollection'},'features':arr(ref('RoadFeature'),minItems=1)},desc='RFC7946经纬度输入；计算投影在MineSource单独声明')
add('Facility',{'facility_id':ID,'label':s(),'facility_type':e('parking|loader|dump|swap'),'material':nullable(s()),
                'access_road_id':ID,'access_fraction':n('沿道路折线累计长度比例',minimum=0,maximum=1),'evidence':ref('Evidence')})
add('FacilityFeature',{'type':{'const':'Feature'},'geometry':obj({'type':{'const':'Point'},'coordinates':coord}),'properties':ref('Facility')})
add('FacilitiesGeoJSON',{'type':{'const':'FeatureCollection'},'features':arr(ref('FacilityFeature'),minItems=1)})
add('MineSource',dict(**header('mine'),roads=ref('FileRef'),facilities=ref('FileRef'),
                     input_crs={'const':'EPSG:4326'},computation_crs=s('经确认的米制投影EPSG代码',pattern='^EPSG:[0-9]+$'),
                     slice_length_m=e('30|50','字符串枚举便于区分两个冻结切片版本'),
                     maximum_facility_access_distance_m=POS,topology_rule={'const':'explicit_nodes_no_proximity_autoconnect'}))
add('Slice',{'slice_id':ID,'road_id':ID,'ordinal':i(minimum=0),'from_node_id':ID,'to_node_id':ID,'length_m':POS,
             'grade_ab_pct':nullable(n(minimum=-20,maximum=20)),'grade_source':e('survey|training_gps|unknown|synthetic'),
             'permitted_direction':e('bidirectional|ab|ba')})
add('MineModel',dict(**header('mine'),source_ref=ref('ObjectRef'),build_config_sha256=s(pattern='^[a-f0-9]{64}$'),
                    slices=ref('FileRef'),facility_nodes=ref('FileRef'),connectivity_report=ref('FileRef'),
                    road_count=i(minimum=1),slice_count=i(minimum=1),facility_count=i(minimum=1)))
add('CalibrationConfig',{'split_unit':{'const':'whole_local_date'},'train_dates':arr(DATE,minItems=1,uniqueItems=True),
                        'validation_dates':arr(DATE,minItems=1,uniqueItems=True),'test_dates':arr(DATE,minItems=1,uniqueItems=True),
                        'methods':arr(e('task_type_mean|condition_statistics|joint_shrinkage'),minItems=1,uniqueItems=True),
                        'alpha_grid':arr(POS,minItems=1,uniqueItems=True),'shrinkage_pseudo_task_count':POS,
                        'selection_metric':{'const':'vehicle_macro_mae'},'simplicity_tolerance_fraction':n(minimum=0,maximum=0.1),
                        'minimum_tasks_per_split':i(minimum=1),'time_ridge_alpha':POS,
                        'grade_smoothing_window_m':POS,'grade_min_points':i(minimum=3),'grade_min_span_m':POS,'grade_max_median_residual_m':POS,
                        'grade_threshold_pct':POS,'net_downhill_min_pct_per_km':n(maximum=0),'net_max_pct_per_km':POS,
                        'speed_bounds_kmh':arr(POS,minItems=2,maxItems=2),'refit_train_plus_validation':{'const':False}})
add('ConditionCoefficient',{'vehicle_type_id':ID,'payload_state':e('empty|loaded'),'grade_class':e('down|flat|up|unknown'),
                          'direction':nullable(e('ab|ba')),'net_soc_pct_per_km':n(minimum=-100,maximum=100),
                          'moving_time_min_per_km':POS,'source_kind':ORIGIN,'support_task_count':nullable(i(minimum=0)),
                          'support_distance_km':nullable(NN),'note':s()})
add('DemandModel',dict(**header('demand_model'),scope=e('mine_specific|condition_only'),applicable_mine_ref=nullable(ref('ObjectRef')),
                      training_dataset_ref=nullable(ref('ObjectRef')),direction_basis=e('mine_ab_ba|grade_only'),
                      validation_status=e('unvalidated|task_validated'),validation_report=nullable(ref('FileRef')),
                      training_cohort_task_count=nullable(i(minimum=0)),coefficients=arr(ref('ConditionCoefficient'),minItems=1),
                      dispatch_energy_rule={'const':'clip_negative_at_zero'},missing_condition_rule={'const':'reject_unless_explicit_unknown_coefficient'},
                      residual_interval_pct=nullable(arr(n(),minItems=2,maxItems=2))))
add('Metric',{'mae':NN,'rmse':NN,'bias':n(),'n_tasks':i(minimum=1),'n_vehicles':i(minimum=1)})
add('ValidationReport',{'dataset_ref':ref('ObjectRef'),'mine_ref':ref('ObjectRef'),'model_ref':ref('ObjectRef'),
                        'split':ref('CalibrationConfig'),'net_soc_task_metrics':ref('Metric'),'conservative_soc_task_metrics':ref('Metric'),
                        'moving_time_task_metrics':ref('Metric'),'slice_ground_truth_available':{'const':False},
                        'heldout_vehicle_checks':arr(s()),'heldout_route_checks':arr(s()),'note':s()})
add('FleetInitial',{'vehicle_id':ID,'vehicle_type_id':ID,'initial_facility_id':ID,'initial_soc_pct':SOC,'home_station_id':ID})
add('ServiceResource',{'facility_id':ID,'parallel_servers':i(minimum=1),'service_time_min':POS,
                      'battery_pack_count':nullable(i(minimum=1)),'initial_pack_ready_min':arr(NN),
                      'pack_turnaround_from_service_start_min':nullable(POS)})
add('ProductionFlow',{'flow_id':ID,'loader_id':ID,'dump_id':ID,'material':s(),'allowed_vehicle_type_ids':arr(ID,minItems=1,uniqueItems=True),
                     'target_tons':nullable(POS)})
add('Disruption',{'event_id':ID,'kind':e('truck_breakdown|facility_outage|road_closure'),'resource_id':ID,'start_min':NN,'duration_min':POS})
add('SafetyConfig',{'transport_reserve_soc_pct':SOC,'swap_arrival_min_soc_pct':SOC,'return_min_soc_pct':SOC,'require_shift_end_return':b()})
add('Scenario',dict(**header('scenario'),mine_ref=ref('ObjectRef'),model_ref=ref('ObjectRef'),vehicle_types=arr(ref('VehicleType'),minItems=1),
                   fleet=arr(ref('FleetInitial'),minItems=1),services=arr(ref('ServiceResource'),minItems=1),production_flows=arr(ref('ProductionFlow'),minItems=1),
                   shift_min=POS,target_tons=nullable(POS),safety=ref('SafetyConfig'),disruptions=arr(ref('Disruption')),
                   planned_energy_factor=POS,executed_energy_factor=POS,adaptation_status=e('local_validated|conditional_new_mine')))
add('LearnedWeights',{'bias':n(),'hold':n(),'gap':n(),'pressure':n(),'underfill':n(),'soc_margin':n(),'remaining_shift':n()})
add('AssignmentWeights',{'travel':NN,'load_wait':NN,'dump_wait':NN,'swap_wait':NN,'balance':NN,'payload_reward':NN,'soc_reward':NN})
add('Policy',dict(**header('policy'),kind=e('basic|fixed_mcf|ss_ambc'),feature_contract={'const':'ss_ambc_legacy_features.v1'},
                 runtime_profile_id=e('explicit_basic_v1|legacy_fixed_v1|legacy_ss_ambc_v1','完整高级参数和保护规则的冻结profile，见reference/legacy_effective_policies.json'),
                 batch_window_min=NN,max_batch_size=i(minimum=1),minimum_batch_size=i(minimum=1),target_batch_size=i(minimum=1),
                 urgent_soc_margin_pct=SOC,urgent_max_wait_min=NN,assignment_weights=ref('AssignmentWeights'),
                 learned_weights=nullable(ref('LearnedWeights')),cross_mine_status=e('local_validated|unvalidated')))
add('RouteQuery',{'mine_ref':ref('ObjectRef'),'model_ref':ref('ObjectRef'),'scenario_ref':nullable(ref('ObjectRef')),
                  'from_facility_id':ID,'to_facility_id':ID,'vehicle_type_id':ID,'payload_state':e('empty|loaded'),
                  'energy_mode':e('net_analysis|conservative_dispatch'),'departure_min':NN,'objective':{'const':'minimum_moving_time'}})
add('RouteResult',{'mine_ref':ref('ObjectRef'),'model_ref':ref('ObjectRef'),'scenario_ref':nullable(ref('ObjectRef')),
                   'from_facility_id':ID,'to_facility_id':ID,'vehicle_type_id':ID,'payload_state':e('empty|loaded'),
                   'energy_mode':e('net_analysis|conservative_dispatch'),'slice_ids':arr(ID),'distance_km':NN,'moving_time_min':NN,
                   'soc_delta_pct':n(),'equivalent_energy_kwh_assumed':nullable(n()),'unknown_grade_distance_fraction':n(minimum=0,maximum=1),
                   'evidence_status':e('task_validated|conditional_estimate'),'warnings':arr(s())})
add('RunRequest',{'scenario_ref':ref('ObjectRef'),'policy_ref':ref('ObjectRef'),'seed':i(minimum=0),'retain_replay':{'const':True}})
add('KPI',{'total_tons':NN,'completed_trips':i(minimum=0),'swap_count':i(minimum=0),'load_wait_truck_min':NN,
           'swap_wait_truck_min':NN,'dispatch_hold_truck_min':NN,'mcf_call_count':i(minimum=0),'minimum_soc_pct':n(),
           'empty_distance_km':NN,'loaded_distance_km':NN,'equivalent_energy_kwh_assumed':NN,'shift_min':POS})
add('ReplayEvent',{'event_id':ID,'event_type':e('travel|load|dump|swap|return|idle|reservation|pack_ready|failure'),
                   'vehicle_id':nullable(ID),'resource_id':nullable(ID),'start_min':NN,'end_min':NN,
                   'from_facility_id':nullable(ID),'to_facility_id':nullable(ID),'vehicle_type_id':nullable(ID),
                   'resource_server_id':nullable(ID),'reservation_id':nullable(ID),'pack_slot_id':nullable(ID),
                   'soc_before_pct':nullable(n()),'soc_after_pct':nullable(n()),'payload_t':nullable(NN),'slice_ids':arr(ID),
                   'slice_directions':arr(e('ab|ba')),'planned_soc_delta_pct':nullable(n()),'realized_soc_delta_pct':nullable(n())})
add('Reservation',{'reservation_id':ID,'facility_id':ID,'server_id':ID,'vehicle_id':ID,'start_min':NN,'end_min':NN,
                   'service_kind':e('load|dump|swap'),'pack_slot_id':nullable(ID)})
add('PackEvent',{'event_id':ID,'facility_id':ID,'pack_slot_id':ID,'used_at_min':NN,'ready_again_at_min':NN,'reservation_id':ID})
add('AuditReport',{'run_ref':ref('ObjectRef'),'passed':b(),'violation_count':i(minimum=0),'issues':arr(ref('QualityIssue')),
                   'checked_items':arr(e('soc|resource_overlap|pack_inventory|return|timeline'),minItems=5,uniqueItems=True)})
add('RunResult',dict(**header('run'),scenario_ref=ref('ObjectRef'),mine_ref=ref('ObjectRef'),model_ref=ref('ObjectRef'),policy_ref=ref('ObjectRef'),
                    seed=i(minimum=0),state={'const':'complete'},kpi=ref('KPI'),replay=ref('FileRef'),reservations=ref('FileRef'),pack_events=ref('FileRef'),audit=ref('AuditReport'),
                    engine_version=s(),parameters_sha256=s(pattern='^[a-f0-9]{64}$'),elapsed_wall_seconds=NN))
costkeys=['energy_price_per_kwh','vehicle_fee_per_hour','swap_service_fee_per_event','maintenance_fee_per_km','shovel_fee_per_hour','station_fee_per_hour','revenue_per_t']
add('CostParameters',dict(currency_or_unit=s(),swap_fee_includes_energy=b(),**{k:nullable(NN) for k in costkeys}))
add('CostComponent',{'parameter':e('|'.join(costkeys)),'quantity':NN,'unit_price':NN,'amount':NN})
add('CostResult',{'run_ref':ref('ObjectRef'),'currency_or_unit':s(),'components':arr(ref('CostComponent')),'omitted_parameters':arr(s()),
                  'total_accounted_cost':nullable(NN),'accounted_cost_per_t':nullable(NN),'conditional_net_revenue':nullable(n()),
                  'energy_basis':{'const':'nominal_capacity_conversion_not_metering'},'empirical_enterprise_cost':{'const':False}})
add('ComparisonRequest',{'run_refs':arr(ref('ObjectRef'),minItems=2,uniqueItems=True),'cost_parameters':ref('CostParameters'),
                        'target_tons':nullable(POS),'all_replicates_must_pass':{'const':True},'paired_seed_required':{'const':True},
                        'bootstrap_replicates':i(minimum=1000),'bootstrap_seed':i(minimum=0)})
add('ComparisonRow',{'scenario_ref':ref('ObjectRef'),'policy_ref':ref('ObjectRef'),'replicates':i(minimum=1),'all_audits_passed':b(),
                     'all_targets_met':b(),'eligible':b(),'mean_tons':NN,'mean_accounted_cost':nullable(NN)})
add('ComparisonResult',{'rows':arr(ref('ComparisonRow'),minItems=1),'recommended_scenario_ref':nullable(ref('ObjectRef')),
                        'recommended_policy_ref':nullable(ref('ObjectRef')),'paired_mean_difference_t':nullable(n()),
                        'paired_bootstrap_ci95_t':nullable(arr(n(),minItems=2,maxItems=2)),'warnings':arr(s())})
add('Error',{'request_id':ID,'code':ID,'message':s(),'issues':arr(ref('QualityIssue'))})
add('Job',{'job_id':ID,'kind':e('process|mine_build|calibrate|validate_model|simulate|audit|compare|export'),
           'state':e('queued|running|succeeded|failed|cancelled'),'progress_fraction':n(minimum=0,maximum=1),
           'created_at':TS,'updated_at':TS,'result_schema':nullable(s()),'result':nullable(ref('FileRef')),'error':nullable(ref('Error'))})
add('DatasetRequest',{'dataset_ref':ref('ObjectRef')})
add('ProcessingRequest',{'dataset_ref':ref('ObjectRef'),'mine_ref':ref('ObjectRef'),'config':ref('ProcessingConfig'),'output_dataset_ref':ref('ObjectRef')})
add('ProcessedDataset',{'output_dataset_ref':ref('ObjectRef'),'source_dataset_ref':ref('ObjectRef'),'mine_ref':ref('ObjectRef'),
                        'clean_tasks':ref('FileRef'),'intervals':ref('FileRef'),'quality_report':ref('FileRef'),'processing_config':ref('ProcessingConfig')})
add('MineBuildRequest',{'source':ref('MineSource')})
add('MineValidateRequest',{'source':ref('MineSource')})
add('MineRevisionRequest',{'base_mine_ref':ref('ObjectRef'),'replacement_source':ref('MineSource'),'change_note':s(minLength=1)})
add('CalibrationRequest',{'dataset_ref':ref('ObjectRef'),'mine_ref':ref('ObjectRef'),'config':ref('CalibrationConfig'),'output_model_ref':ref('ObjectRef')})
add('ModelValidateRequest',{'model_ref':ref('ObjectRef'),'dataset_ref':ref('ObjectRef'),'mine_ref':ref('ObjectRef'),'config':ref('CalibrationConfig'),'output_model_ref':ref('ObjectRef')})
add('ModelValidationResult',{'validated_model_ref':ref('ObjectRef'),'model':ref('FileRef'),'report':ref('FileRef')})
add('ScenarioRequest',{'scenario_ref':ref('ObjectRef')})
add('AuditRequest',{'run_ref':ref('ObjectRef')})
add('CostRequest',{'run_ref':ref('ObjectRef'),'parameters':ref('CostParameters')})
add('ExportRequest',{'run_refs':arr(ref('ObjectRef'),minItems=1),'formats':arr(e('json|csv|html'),minItems=1,uniqueItems=True),'include_replay':b()})
add('ExportResult',{'files':arr(ref('FileRef'),minItems=1)})

ENDPOINTS=[
('post','/datasets','registerDataset','Dataset','Dataset',201,'登记标准数据集','待实现'),
('post','/datasets/validate','validateDataset','DatasetRequest','QualityReport',200,'检查记录结构与数据能力','待实现'),
('post','/datasets/process','processDataset','ProcessingRequest','Job',202,'执行清洗及区间构建','待实现'),
('post','/mines/validate','validateMine','MineValidateRequest','QualityReport',200,'检查道路设施与连接','待实现'),
('post','/mines/build','buildMine','MineBuildRequest','Job',202,'建立矿场模型','待实现'),
('post','/mines/revisions','reviseMine','MineRevisionRequest','Job',202,'以完整替换源资料创建新矿场版本','待实现'),
('post','/demand-models/calibrate','calibrateModel','CalibrationRequest','Job',202,'标定需求模型','待实现'),
('post','/demand-models','registerModel','DemandModel','DemandModel',201,'登记人工或经验证模型','待实现'),
('post','/demand-models/validate','validateModel','ModelValidateRequest','Job',202,'独立验证冻结模型','待实现'),
('post','/routes/estimate','estimateRoute','RouteQuery','RouteResult',200,'估算指定路线需求','待实现'),
('post','/scenarios','registerScenario','Scenario','Scenario',201,'登记独立运营场景','待实现'),
('post','/scenarios/validate','validateScenario','ScenarioRequest','QualityReport',200,'检查初态服务及任务链','待实现'),
('post','/policies','registerPolicy','Policy','Policy',201,'登记冻结调度配置','待实现'),
('post','/runs','submitRun','RunRequest','Job',202,'提交离线仿真','待实现'),
('get','/jobs/{job_id}','getJob',None,'Job',200,'查询长任务进度','待实现'),
('get','/runs/{run_id}/revisions/{revision}','getRun',None,'RunResult',200,'获取不可变运行结果','待实现'),
('post','/audits','auditRun','AuditRequest','Job',202,'根据回放独立检查','待实现'),
('post','/costs/evaluate','evaluateCost','CostRequest','CostResult',200,'在冻结运行上重新计费','待实现'),
('post','/comparisons','compareRuns','ComparisonRequest','Job',202,'合格性筛选及配对比较','待实现'),
('post','/exports','exportResults','ExportRequest','Job',202,'导出冻结结果与报告','待实现')]

def writej(rel,value):
    p=P/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf8');return p
def build_spec():
    writej('schemas/contract.schema.json',{'$schema':'https://json-schema.org/draft/2020-12/schema','$id':NS,'title':'矿用运营软件迁移契约','description':'新接口待实现；用于开发与验收，不表示现有HTTP服务已支持。','$defs':D})
    def convert(v):
        if isinstance(v,dict):return {k:(x.replace('#/$defs/','#/components/schemas/') if k=='$ref' else convert(x)) for k,x in v.items()}
        if isinstance(v,list):return [convert(x) for x in v]
        return v
    api={'openapi':'3.1.0','info':{'title':'矿用电动载运装备运营分析接口','version':'1.0.0','description':'目标开发契约，全部/v1接口待实现；不是现有原型的在线接口清单。'},
         'servers':[{'url':'http://127.0.0.1:8765/v1','description':'拟议本地服务地址，不提供已实现保证'}],'paths':{},'components':{'schemas':convert(D)}}
    for method,path,oid,req,res,status,desc,state in ENDPOINTS:
        content=lambda name:{'application/json':{'schema':{'$ref':'#/components/schemas/'+name}}}
        operation={'operationId':oid,'summary':desc,'x-implementation-status':state,'responses':{str(status):{'description':'成功或已入队','content':content(res)}}}
        for c in ['400','404','409','422','500']:operation['responses'][c]={'description':{'400':'格式错误','404':'对象或版本不存在','409':'版本或状态冲突','422':'语义或业务校验失败','500':'内部计算失败'}[c],'content':content('Error')}
        if req:operation['requestBody']={'required':True,'content':content(req)}
        params=[]
        for name in ['job_id','run_id','revision']:
            if '{'+name+'}' in path:params.append({'name':name,'in':'path','required':True,'schema':{'type':'integer','minimum':1} if name=='revision' else ID})
        if params:operation['parameters']=params
        api['paths'].setdefault(path,{})[method]=operation
    writej('api/openapi.json',api)

if __name__=='__main__':build_spec()

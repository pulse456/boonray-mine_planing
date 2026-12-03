from pathlib import Path
import json,csv,hashlib,ast,copy,importlib.metadata
from build_contracts import W,P,D,ENDPOINTS,build_spec

REPO=W.parent
def write(rel,tx):
    p=P/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(tx.strip()+'\n',encoding='utf8')
def paragraphs(items):
    out=''
    previous=''
    for item in items:
        out+=('' if not out else '\n' if item.startswith('|') and previous.startswith('|') else '\n\n')+item
        previous=item
    return out
NOTES={
'reservations':'带服务单元及车辆身份的资源预约文件，用于独立检查重叠',
'pack_events':'备用名额使用及再次就绪时钟文件，不以换电次数替代库存检查',
'slice_directions':'与slice_ids逐项对应的行驶方向，长度必须一致',
'resource_server_id':'本次服务使用的具体并行单元身份，无服务时为空',
'reservation_id':'本次服务关联的预约身份，无预约时为空',
'pack_slot_id':'稳定的备用名额身份，与场景初始就绪时钟对应',
'planned_soc_delta_pct':'调度侧预计SOC需求，单位百分点',
'realized_soc_delta_pct':'执行侧记录的实际SOC变化，单位百分点',
'server_id':'并行服务单元身份，同单元预约不能重叠',
'service_kind':'预约对应的装载卸载或换电服务',
'used_at_min':'备用名额本次消耗的班内时刻min',
'ready_again_at_min':'该名额按模型再次就绪的班内时刻min',
'source_dataset_ref':'处理前的原始标准数据集固定版本',
'task_id':'任务身份，与vehicle_id共同唯一','vehicle_id':'实际车辆身份，引用车辆表','vehicle_type_id':'车型或参数配置身份，不等同车辆身份',
'start_time':'含时区的开始时间','end_time':'含时区的结束时间，必须晚于开始','timestamp':'含时区的遥测观测时刻',
'object_ref':'本对象的不可变类型身份版本三元组','schema_version':'本契约版本','label':'可读显示名称，不作为关联键','evidence':'来源类别、引用和说明',
'object_type':'对象类型','id':'稳定身份','revision':'从1开始的不可变版本号','path':'项目工作目录下受控相对路径','format':'文件序列化格式',
'record_schema':'记录对应的共享定义名','sha256':'文件原始字节SHA256，小写十六进制','timezone':'IANA业务时区','crs':'标准接入经纬度坐标系',
'tasks':'Task记录文件引用','telemetry':'Telemetry记录文件，无逐点记录时为空','vehicles':'Vehicle记录文件引用','vehicle_types':'车型参数列表或其文件引用',
'raw_adapter_id':'原始格式到标准格式的适配器身份','task_kind':'任务业务类别','payload_state':'空车重车或未知，不代表连续载货量',
'origin_facility_id':'任务起点设施身份','destination_facility_id':'任务终点设施身份','payload_source':'载荷状态来源',
'observed_distance_km':'记录中的观测距离，不等于重新计算GPS距离','observed_soc_delta_pct':'起点减终点SOC，允许回升为负',
'longitude_deg':'经度，度','latitude_deg':'纬度，度','altitude_m':'高程m，未知为空不填0','speed_mps':'速度m/s','soc_pct':'SOC百分数0至100',
'odometer_km':'累计里程km，不能当作任务距离','rated_payload_t':'配置额定载重t，不是实测当趟载货量','nominal_capacity_kwh':'配置名义容量kWh，不是可用能量实测',
'parameter_source':'车型参数来源','note':'解释来源或适用边界','source_kind':'来源类型','source_ref':'可追溯的数据或配置依据',
'sample_interval_s':'目标位置采样间隔s，保留端点','max_gap_s':'原轨迹允许的最大连续时间缺口s','min_task_span_ratio':'有效首末观测覆盖任务时长的最小比例',
'endpoint_tolerance_s':'首末观测相对任务边界的容差s','moving_speed_mps':'移动判定速度阈值m/s','max_position_speed_mps':'位置差分异常速度上限m/s',
'soc_service_jump_pct':'相邻SOC回升超过该百分点值时标记补能重置','minimum_interval_km':'标定区间最小累计距离km','minimum_task_km':'准入任务最小距离km',
'map_match_max_distance_m':'轨迹到道路允许的最大匹配距离m','minimum_matched_fraction':'匹配距离占轨迹距离最小比例',
'odometer_to_gps_ratio':'里程计增量除GPS距离的闭区间','duplicate_timestamp_rule':'同时间重复点的确定性保留规则','soc_interpolation':'不对SOC插值',
'transport_requires_odometer':'是否以里程计作为运输样本必需字段','interval_id':'不重叠观测区间身份','distance_km':'计算区间或路线距离km',
'soc_delta_pct':'起点减终点SOC，正值消耗负值回升','duration_min':'观测区间持续时间min','stop_min':'低速停留时间min',
'matched_fraction':'已匹配距离比例','condition_distances':'按工况分解的距离，合计必须守恒','quality_flags':'质量原因集合','valid_for_calibration':'是否满足当前协议准入',
'span_ratio':'任务有效时长覆盖比','grade_class':'上下坡平路未知分类','direction':'ab或ba是道路编码方向；grade_only时为空',
'road_id':'道路身份','from_node_id':'几何起端节点身份','to_node_id':'几何末端节点身份','permitted_direction':'允许的有向行驶关系',
'closed':'基础版本中的永久或静态封路标记','speed_limit_kmh':'允许速度上限km/h','elevation_source':'高程来源','successor_road_ids':'显式后继道路身份列表',
'type':'GeoJSON对象或几何类型','geometry':'GeoJSON标准几何','coordinates':'经纬度点序列，可带高程','properties':'带业务类型约束的几何属性',
'features':'GeoJSON要素数组','facility_id':'业务设施身份','facility_type':'停车装载卸载换电角色','material':'物料类别，不适用为空',
'access_road_id':'明确的接入道路','access_fraction':'沿接入道路累计长度的位置比例0至1','roads':'道路文件引用','facilities':'设施文件引用',
'input_crs':'固定EPSG4326经纬度输入','computation_crs':'适合本项目的米制投影EPSG代码','slice_length_m':'目标切片长度，30或50米版本',
'maximum_facility_access_distance_m':'设施到接入点最大允许距离m','topology_rule':'按显式节点建图，不自动按邻近补边','slice_id':'切片稳定身份',
'ordinal':'道路内切片序号，从0开始','length_m':'道路完整折线切片弧长m','grade_ab_pct':'ab方向有效坡度百分数，未知为空','grade_source':'坡度估计来源',
'node_id':'构建后的节点身份','access_distance_m':'设施坐标与接入点距离m','source_ref':'源矿场声明或其他输入对象身份',
'build_config_sha256':'构建参数规范化序列化摘要，教学值不作为真实计算摘要','slices':'Slice文件引用','facility_nodes':'FacilityNode文件引用',
'connectivity_report':'空间连通性检查文件','road_count':'道路数量','slice_count':'切片数量','facility_count':'设施数量','scope':'矿场专用或可按工况使用的范围',
'applicable_mine_ref':'矿场专用模型必须绑定的矿场版本','training_dataset_ref':'训练数据集版本，无训练时为空','direction_basis':'方向系数含义',
'validation_status':'尚未验证或任务尺度已验证','validation_report':'验证文件引用，不可用口头说明替代','training_cohort_task_count':'整个训练集合任务总量',
'coefficients':'工况参数记录列表','dispatch_energy_rule':'运营查询逐工况截负值为0','missing_condition_rule':'缺少组合拒绝，除非明确提供unknown类别',
'residual_interval_pct':'验证残差经验区间上下界，单位SOC百分点','net_soc_pct_per_km':'每公里净SOC百分点，允许下坡为负',
'moving_time_min_per_km':'每公里移动分钟，不含装卸排队','support_task_count':'本工况支持任务数，未知为空','support_distance_km':'本工况支持距离km，未知为空',
'minimum_tasks_per_split':'每个分组最少任务数量，教学可显式降低但不可当作研究标准','train_dates':'完整训练日期列表','validation_dates':'用于选择的日期列表',
'test_dates':'冻结后评估日期列表','methods':'候选方法集合','alpha_grid':'联合收缩正则化候选值','shrinkage_pseudo_task_count':'统计收缩伪样本数',
'selection_metric':'按车辆宏平均MAE选模型','simplicity_tolerance_fraction':'相近误差下选择更简单方法的容差比例','time_ridge_alpha':'移动时间收缩强度',
'grade_smoothing_window_m':'有效坡度剖面平滑窗口m','grade_min_points':'坡度拟合最小有效点数','grade_min_span_m':'高程支持最小跨度m',
'grade_max_median_residual_m':'坡度拟合中位绝对残差上限m','grade_threshold_pct':'平路与上下坡划分的绝对坡度阈值',
'net_downhill_min_pct_per_km':'下坡净SOC强度下界','net_max_pct_per_km':'工况净SOC强度上界','speed_bounds_kmh':'移动速度下限和上限',
'refit_train_plus_validation':'当前协议不合并训练验证重新拟合','split_unit':'以完整业务日期分组','mae':'平均绝对误差，单位随指标',
'rmse':'均方根误差，单位随指标','bias':'预测减真实的有符号平均误差','n_tasks':'评价任务数量','n_vehicles':'评价车辆数量',
'net_soc_task_metrics':'净SOC任务指标，按车辆宏平均','conservative_soc_task_metrics':'保守查询任务指标，按车辆宏平均','moving_time_task_metrics':'移动时间任务指标min',
'slice_ground_truth_available':'本规范未声称具有切片实测真值','heldout_vehicle_checks':'车辆留出验证说明与独立报告定位','heldout_route_checks':'路线留出验证说明与独立报告定位',
'initial_facility_id':'车辆班初所在设施','initial_soc_pct':'班初SOC百分数','home_station_id':'指定或归属换电站身份',
'parallel_servers':'同一服务设施内并行服务单元数，必须整数','service_time_min':'单次服务时长min','battery_pack_count':'备用就绪名额数，仅换电适用',
'initial_pack_ready_min':'每个备用名额班内初始就绪分钟，长度等于名额数','pack_turnaround_from_service_start_min':'从换电服务开始到名额再就绪的间隔min',
'flow_id':'生产流身份','loader_id':'装载设施身份','dump_id':'卸载设施身份','allowed_vehicle_type_ids':'允许服务该流的车型列表','target_tons':'目标运量t，未指定为空',
'event_id':'事件唯一身份','kind':'策略或扰动类型','resource_id':'事件关联车辆道路或设施身份','start_min':'相对班初的开始分钟','end_min':'相对班初的结束分钟',
'transport_reserve_soc_pct':'运输链所要求的剩余SOC阈值','swap_arrival_min_soc_pct':'到换电站最低SOC','return_min_soc_pct':'返场最低SOC','require_shift_end_return':'是否要求班末返回停车设施',
'fleet':'显式车辆初态列表','services':'显式服务能力及库存时钟','production_flows':'允许的装卸生产流','shift_min':'班次时长min','safety':'完整任务链安全约束',
'disruptions':'场景内故障和临时封路','planned_energy_factor':'调度器可见的预计需求倍率','executed_energy_factor':'仅执行状态更新和审计使用的需求倍率',
'adaptation_status':'本矿已验证或新矿条件性测算','feature_contract':'学习特征计算定义版本，不因改字段名变化','batch_window_min':'最大请求聚合窗口min',
'max_batch_size':'单批最大车辆数','minimum_batch_size':'未达此规模时允许继续聚合的最小批量','target_batch_size':'未满程度的参照批量',
'urgent_soc_margin_pct':'紧急SOC条件在强制换电阈值上的附加裕度','urgent_max_wait_min':'紧急条件允许的最大新增等待min',
'assignment_weights':'MCF内部综合费用权重，不是企业货币费用','learned_weights':'SS-AMBC冻结评分权重，其他策略为空',
'cross_mine_status':'学习配置的本矿验证或跨矿未验证状态','from_facility_id':'查询起点设施','to_facility_id':'查询终点设施',
'energy_mode':'净分析或逐工况保守查询','departure_min':'班内已知的出发时刻min','objective':'当前固定为最短移动时间','slice_ids':'行驶经过的切片有序身份',
'moving_time_min':'预计移动时间min','equivalent_energy_kwh_assumed':'按配置容量换算的kWh，不是电表实测','unknown_grade_distance_fraction':'未知坡度距离占路线距离比例',
'evidence_status':'任务验证支持或条件估算','warnings':'适用范围和边界提示','seed':'显式随机种子','retain_replay':'目标契约要求保留回放',
'total_tons':'班内完成卸载的累计吨位t','completed_trips':'班内完成运输趟次','swap_count':'班内完成换电次数',
'load_wait_truck_min':'装载等待累计车辆分钟','swap_wait_truck_min':'换电等待累计车辆分钟','dispatch_hold_truck_min':'请求滞留累计车辆分钟',
'mcf_call_count':'实际联合分配求解调用数','minimum_soc_pct':'执行轨迹最小SOC百分数','empty_distance_km':'班内空载行驶累计km','loaded_distance_km':'班内重载行驶累计km',
'event_type':'回放事件类别','soc_before_pct':'事件前SOC，非车辆事件为空','soc_after_pct':'事件后SOC，非车辆事件为空','payload_t':'配置或已知载荷t，无关事件为空',
'passed':'执行审计是否通过','violation_count':'违规数量，必须与issues一致','checked_items':'实际检查的约束类别','state':'计算任务或运行生命周期状态',
'kpi':'统一班内边界计算的生产指标','replay':'可独立回放的记录文件','audit':'运行的执行审计报告','engine_version':'计算内核及语义版本',
'parameters_sha256':'规范化实际运行参数摘要','elapsed_wall_seconds':'机器墙钟耗时s，不要求确定性一致','currency_or_unit':'货币或归一化计费单位',
'swap_fee_includes_energy':'服务费是否已经包含电费','energy_price_per_kwh':'每kWh费用','vehicle_fee_per_hour':'每辆配置车辆每小时占用费',
'swap_service_fee_per_event':'每次换电服务费','maintenance_fee_per_km':'每行驶km维护费','shovel_fee_per_hour':'每装载服务器每小时使用费',
'station_fee_per_hour':'每换电站点每小时使用费','revenue_per_t':'每完成t收入，仅用于条件性测算','parameter':'计费项目身份','quantity':'计费数量',
'unit_price':'该项目费率','amount':'数量乘费率的金额','components':'已纳入费用项目列表','omitted_parameters':'未计入项目及原因',
'total_accounted_cost':'已计费用总额，全部未填时为空','accounted_cost_per_t':'已计费用除完成吨位，零产量时为空',
'conditional_net_revenue':'输入收入减已计费用，不是企业实际利润','energy_basis':'容量换算口径','empirical_enterprise_cost':'固定false，不宣称实际企业财务结果',
'run_refs':'固定运行身份列表','cost_parameters':'本次评价使用的统一费率','all_replicates_must_pass':'全部重复均须通过','paired_seed_required':'策略差值要求同种子配对',
'bootstrap_replicates':'配对重采样次数','bootstrap_seed':'区间计算的固定随机种子','rows':'方案汇总记录','replicates':'重复运行数量',
'all_audits_passed':'所有重复运行审计通过','all_targets_met':'所有重复满足目标，未设目标时仅不作目标限制','eligible':'是否可以进入费用推荐',
'mean_tons':'方案平均完成吨位','mean_accounted_cost':'相同计费范围的平均已计费用','recommended_scenario_ref':'推荐场景版本，无合格项为空',
'recommended_policy_ref':'推荐策略版本，无合格项为空','paired_mean_difference_t':'明确方向的配对吨位均差','paired_bootstrap_ci95_t':'配对Bootstrap95%区间t',
'request_id':'请求追踪身份','code':'稳定错误或质量原因编码','message':'给用户的简明解释','issues':'可定位的错误或违规列表','severity':'警告或阻断错误',
'field':'JSON Pointer或CSV行列定位','record_id':'相关记录身份，无具体记录为空','valid':'本次检查是否满足发布条件',
'input_record_count':'输入记录数','accepted_record_count':'准入记录数','capabilities':'该数据实际支持的后续能力',
'job_id':'异步计算身份','progress_fraction':'0至1进度，未知细分进度时仅更新阶段','created_at':'创建时间','updated_at':'最近状态更新时间',
'result_schema':'成功产物的Schema定义名','result':'成功产物文件引用','error':'失败原因结构，成功时为空',
'base_mine_ref':'本次修订依据的原矿场版本','replacement_source':'完整的新源资料声明，不是局部原地修改','change_note':'版本变化说明',
'source':'矿场源资料声明','config':'本次处理标定或验证的显式配置','output_model_ref':'输出的模型版本身份','output_dataset_ref':'处理后的新数据集身份',
'clean_tasks':'带质量标记的清洗任务文件','intervals':'不重叠标定区间文件','quality_report':'数据质量报告文件','processing_config':'实际使用的数据处理参数',
'validated_model_ref':'验证后新发布的模型身份','model':'冻结模型文件','report':'验证报告文件','parameters':'本次独立计费参数',
'formats':'导出格式列表','include_replay':'是否随导出提供事件记录','files':'生成的导出文件引用','dataset_ref':'输入数据集固定版本',
'mine_ref':'输入矿场固定版本','model_ref':'输入需求模型固定版本','scenario_ref':'输入运营场景固定版本','policy_ref':'输入策略固定版本','run_ref':'输入运行固定版本',
'timestamp_field':'原始观测时间字段','vehicle_id_field':'原始车辆身份字段','task_id_field':'原始任务身份字段','telemetry_array_field':'原始嵌套遥测数组字段',
'source_speed_unit':'原始速度单位','source_odometer_unit':'原始里程单位','task_type_mapping':'原任务码到标准业务类型的映射','source_code':'原始任务类型码',
'bounds_wgs84':'可选项目范围，经纬度最小最大值；不使用旧矿区固定边界','adapter_id':'格式转换器身份','split':'实际评价分组协议',
'bias':'评分截距或指标有符号偏差，按所在定义区分','hold':'累计新增滞留特征权重','gap':'到达间隔特征权重','pressure':'资源压力特征权重',
'underfill':'未达目标批量特征权重','soc_margin':'SOC裕度特征权重','remaining_shift':'剩余班次比例权重',
'travel':'移动时间算法权重','load_wait':'装载等待算法权重','dump_wait':'卸载等待算法权重','swap_wait':'换电等待算法权重','balance':'资源均衡算法权重',
'payload_reward':'载重收益算法权重','soc_reward':'SOC收益算法权重'}

def typ(sc):
    if '$ref' in sc:return sc['$ref'].split('/')[-1]
    if 'anyOf' in sc:return ' / '.join(typ(v) for v in sc['anyOf'])
    if 'const' in sc:return repr(sc['const'])
    t=sc.get('type','object')
    if t=='array':return 'array of '+typ(sc['items'])
    return t
def describe(key,sc):
    tx=NOTES.get(key) or sc.get('description') or '见所属记录定义及字段名；按机器类型约束填写'
    if 'enum' in sc:tx+='；枚举 '+', '.join(map(str,sc['enum']))
    if 'const' in sc:tx+='；固定 '+str(sc['const'])
    if 'format' in sc:tx+='；格式 '+sc['format']
    for bound in ['minimum','maximum','exclusiveMinimum','minItems','maxItems']:
        if bound in sc:tx+=f'；{bound}={sc[bound]}'
    return tx
def fields():
    for definition in D.values():
        definition['properties']={k:copy.deepcopy(v) for k,v in definition['properties'].items()}
        for key,value in definition['properties'].items():
            if key in NOTES:value['description']=NOTES[key]
    build_spec()
    rows=[];md=['# 标准数据字典','字段全集与共享Schema由同一定义生成。全部对象拒绝未定义的额外字段。必填且可空的字段仍须出现，值可以为null。JSON Pointer定位可继续进入嵌套对象或数组。']
    for name,sc in D.items():
        md += ['','## '+name,'','| 字段 | 类型 | 必填 | 含义和约束 |','| --- | --- | --- | --- |']
        for k,v in sc['properties'].items():
            req=k in sc['required'];desc=describe(k,v);rows.append({'record':name,'field':k,'type':typ(v),'required':str(req).lower(),'description':desc})
            md.append(f'| {k} | {typ(v)} | {"是" if req else "否"} | {desc.replace("|"," / ")} |')
    write('docs/03_数据字典.md','\n'.join(md))
    with (P/'templates/字段字典.csv').open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=['record','field','type','required','description']);wr.writeheader();wr.writerows(rows)

def api_docs():
    tx=['# 标准接口与模块调用说明',
        '本节所有/v1接口待实现。现有原型以/api开头，字段和状态不同，不通过更换前缀自动兼容。api/openapi.json是与共享Schema一致的接口定义；HTTP返回application/json，UTF-8编码，不允许NaN或Infinity。',
        '## 1 内部模块调用',
        '内部函数不依赖HTTP，引用由resolve_object(ObjectRef)解析为不可变对象，文件由open_records(FileRef)流式读取。读取前校验摘要与授权工作目录。函数输出固定对象或产物引用，错误转换为统一Error；不得在算法内启动Web服务。',
        '| 调用 | 输入 | 输出 |','| --- | --- | --- |',
        '| normalize | 原始文件流与AdapterConfig | Dataset和QualityReport |',
        '| process | ProcessingRequest及引用解析器 | ProcessedDataset |',
        '| build_mine | MineBuildRequest及GIS适配器 | MineModel |',
        '| calibrate | CalibrationRequest及区间流 | DemandModel |',
        '| validate_model | ModelValidateRequest及冻结模型 | ModelValidationResult |',
        '| estimate_route | RouteQuery与冻结图 | RouteResult |',
        '| simulate | RunRequest与版本解析器 | RunResult与回放 |',
        '| audit | AuditRequest与只读执行记录 | AuditReport |',
        '| evaluate_cost | CostRequest及场景资源 | CostResult |',
        '| compare | ComparisonRequest及完整运行组 | ComparisonResult |',
        '## 2 生命周期与通用规则',
        'POST登记对象由调用方提供object_ref；相同身份版本已存在且内容不同返回409，不原地覆盖。文件是受控工作目录中的已暂存资料。同步检查可返回valid=false的QualityReport；非法JSON或错误字段则返回400或422。涉及对象不存在为404。',
        '异步接口返回202和Job，表示任务已登记，不表示计算成功。状态由queued到running，再到succeeded、failed或cancelled；成功必须携带result_schema与可校验的result文件，失败必须携带Error。已成功结果不允许被后续失败覆盖。Job.kind决定预期产物类型。',
        '进度按阶段更新，不能以耗时猜测精确比例。任务和状态落盘，重启发现未完成任务时标记failed并返回INTERRUPTED；不自动重启科学计算，也不将中断记录当作零值成功结果。明确重新提交时生成新job_id，复用同一固定输入与种子。',
        '本版不定义用户调用的取消接口。cancelled仅用于入队任务被本地程序终止的内部状态；运行中的内核是否能安全中止须单独实现，不能删除半份输出冒充取消成功。',
        'GET runs返回指定id和revision，不使用latest隐式指针。FileRef文件交由本地文件访问层读取，不提供任意路径下载接口。服务只绑定127.0.0.1；跨机器部署需要另外设计认证与数据授权。',
        '| Job类型 | 成功产物Schema |','| --- | --- |',
        '| process | ProcessedDataset |','| mine_build | MineModel |','| calibrate | DemandModel |',
        '| validate_model | ModelValidationResult |','| simulate | RunResult |','| audit | AuditReport |',
        '| compare | ComparisonResult |','| export | ExportResult |',
        '## 3 逐接口约定']
    details={
        'registerDataset':'检查引用文件存在、摘要和字段后登记数据集；不等于清洗或重新拟合。',
        'validateDataset':'返回输入实际支持的能力。缺逐点轨迹仍可支持任务统计，但不得授权切片联合标定。',
        'processDataset':'按指定矿场及配置生成新的处理数据集，不覆盖原始任务。',
        'validateMine':'检查道路设施结构与显式接入；连通性问题定位到具体道路或设施。',
        'buildMine':'生成矿场版本包。构建错误保留诊断，不登记为已发布模型。',
        'reviseMine':'使用完整replacement_source创建下一版本；不是对旧结果做原地补丁。',
        'calibrateModel':'训练和选择严格使用config分组，输出未验证的冻结模型版本。',
        'registerModel':'允许登记人工或相似工况参数，但不允许无验证报告标task_validated。',
        'validateModel':'验证冻结模型，输出报告和新模型版本；不重新调参。',
        'estimateRoute':'按移动时间最短路径计算，energy_mode决定净分析或逐工况截负值口径。',
        'registerScenario':'显式指定车队、服务与生产流，禁止将车辆总数自动替换为旧车型比例。',
        'validateScenario':'检查车型、设施角色、库存名额和运输及返场可达性；不替代执行审计。',
        'registerPolicy':'登记冻结策略和学习特征定义，不把新矿运行结果用于隐式调参。',
        'submitRun':'一个请求对应一个策略、一个场景和一个种子。批量比较通过客户端枚举提交，不隐藏未完成的重复。',
        'getJob':'返回持久化的任务状态，未知身份为404。',
        'getRun':'只返回完整冻结结果；未完成任务通过Job查看，不能返回半份RunResult。',
        'auditRun':'从独立回放重检执行，若失败仍保存完整AuditReport。',
        'evaluateCost':'只重算费用，不改变生产指标。场景和资源版本从运行引用解析，不能传入另一个车队偷换占用费。',
        'compareRuns':'费用排名允许不同资源方案；配对策略差值只在同一场景同种子、且恰有两种策略时输出。超过两策略时成对分别调用或将差值字段设null并解释。',
        'exportResults':'从同一组冻结结果导出，不在导出期间独立重算产量或替换模型。'}
    for method,path,oid,req,res,status,desc,state in ENDPOINTS:
        tx+=['','### '+oid,'',f'方法与路径为{method.upper()} /v1{path}。状态为{state}。',
             f'输入定义为{req or "路径参数"}，成功HTTP状态为{status}，响应定义为{res}。',details[oid]]
    tx+=['','## 4 错误返回',
         '统一Error包括request_id、code、message与issues。issues逐项包含severity、field和record_id。field为JSON Pointer或CSV行列定位。不要把数据库路径、完整原始数据或堆栈直接作为用户错误信息。',
         '| 错误码 | 含义 |','| --- | --- |',
         '| SCHEMA_INVALID | 类型、必填或未知字段错误 |','| OBJECT_NOT_FOUND | 对象或指定版本不存在 |',
         '| FILE_HASH_MISMATCH | 引用文件与声明摘要不符 |','| DATA_SPLIT_OVERLAP | 日期或任务划分重叠 |',
         '| MODEL_CONDITION_MISSING | 模型没有对应车型或工况参数 |','| MODEL_MINE_MISMATCH | 专用模型与矿场版本不一致 |',
         '| ROUTE_UNREACHABLE | 指定方向与可用道路下不可达 |','| RETURN_UNREACHABLE | 任务链返场路径不成立 |',
         '| FACILITY_TOO_FAR | 设施与明确接入点距离超限 |','| PACK_COUNT_MISMATCH | 备用名额与就绪数组不一致 |',
         '| SERVICE_PRICE_MISSING | 已选择打包电费但缺少服务费 |','| UNPAIRED_SEEDS | 比较组种子不匹配 |',
         '| REVISION_CONFLICT | 版本已存在或修订号非法 |','| INTERRUPTED | 本地进程中断导致任务未完成 |']
    write('docs/05_接口说明.md',paragraphs(tx))

def mapping():
    sources=[('operations_rebuild_20261014/extract_data.py','M01 M02','stamp,Matcher,main'),
             ('operations_rebuild_20261014/calibrate.py','M03 M04','grades_from_training,feature,fit_models,choose,main'),
             ('real_mine_reconstruction/scripts/02_parse_resources.py','M01 M05','curve_points,polygon_points,main'),
             ('real_mine_reconstruction/scripts/03_build_real_road_segments.py','M03 M05','split_polyline,main'),
             ('real_mine_reconstruction/src/real_route_network.py','M05 M06','RealRouteNetwork,bind_resources,shortest_route,_dijkstra'),
             ('real_mine_reconstruction/src/centralized_dispatcher.py','M07','CentralizedMinCostFlowDispatcher,LearnedAdaptiveBatchDispatcher,learned_features,learned_score,resource_pressure'),
             ('real_mine_reconstruction/src/simulator.py','M07','SmallScaleSimulator,make_trucks,make_shovels,make_stations,estimate_cycle,schedule_swap'),
             ('real_mine_reconstruction/src/independent_audit.py','M08','audit_serialized_log'),
             ('operations_rebuild_20261014/operations_engine.py','M07 M08','OperatingEngine,run,operating_cost'),
             ('operations_rebuild_20261014/server.py','HTTP旧原型','estimate,run_job,do_GET,do_POST')]
    registry=[];snippets=[]
    for rel,modules,names in sources:
        p=REPO/rel;text=p.read_text(encoding='utf-8-sig');lines=text.splitlines();tree=ast.parse(text);symbols=[]
        for node in ast.walk(tree):
            if isinstance(node,(ast.FunctionDef,ast.ClassDef)) and node.name in names.split(','):
                symbols.append({'symbol':node.name,'line':node.lineno,'end_line':node.end_lineno})
                if node.name in ['fit_models','choose','grades_from_training','split_polyline','learned_features','learned_score','resource_pressure','_dijkstra','operating_cost']:
                    snippets += [f'FILE {rel}  SYMBOL {node.name}  LINES {node.lineno}-{node.end_lineno}', '\n'.join(lines[node.lineno-1:node.end_lineno]),'']
        registry.append({'path':rel,'modules':modules,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'symbols':symbols})
    write('reference/legacy_algorithm_excerpts.txt','\n'.join(snippets))
    thesis=Path(r'D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\数据驱动的矿用电动载运装备运营智能决策支持系统研究_七章重构稿_20261014.docx')
    if thesis.exists():registry.append({'path_label':thesis.name,'sha256':hashlib.sha256(thesis.read_bytes()).hexdigest(),'modules':'论文依据，未修改'})
    write('reference/source_map.json',json.dumps(registry,ensure_ascii=False,indent=2))
    fixed=REPO/'real_mine_reconstruction/configs/layer11_refined_loading_objective.json';learned=REPO/'real_mine_reconstruction/configs/layer12_learned_active.json'
    for source,name in [(fixed,'legacy_fixed_parameters.json'),(learned,'legacy_learned_parameters.json')]:
        write('reference/'+name,source.read_text(encoding='utf8'))
        registry.append({'path':source.relative_to(REPO).as_posix(),'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'modules':'冻结配置'})
    import sys
    from dataclasses import asdict
    sys.path.insert(0,str(REPO/'real_mine_reconstruction'))
    from src.centralized_dispatcher import CentralizedDispatchConfig,LearnedBatchConfig
    fixed_params=json.loads(fixed.read_text(encoding='utf8'));fixed_params['batch_window_min']=.05
    effective={'schema':'legacy_runtime_profiles.v1','legacy_fixed_v1':asdict(CentralizedDispatchConfig.from_mapping(fixed_params)),
               'legacy_ss_ambc_v1':asdict(LearnedBatchConfig.from_mapping(json.loads(learned.read_text(encoding='utf8')))),
               'explicit_basic_v1':{'rule':'按显式场景生产流和指定站作固定选择，仍使用公共任务链与执行保护'},
               'precedence':'加载完整profile，再覆盖Policy显式公共字段；记录最终全部参数和摘要。kind与profile必须匹配。',
               'important':'原始固定配置batch_window_min为2.1，OperatingEngine运行时覆盖为0.05；回归必须使用有效参数。'}
    write('reference/legacy_effective_policies.json',json.dumps(effective,ensure_ascii=False,indent=2))
    write('reference/source_map.json',json.dumps(registry,ensure_ascii=False,indent=2))
    r=json.loads((REPO/'operations_rebuild_20261014/results/api_checks_8766.json').read_text(encoding='utf8'))
    hashes=json.loads((REPO/'operations_rebuild_20261014/results/final_delivery_audit.json').read_text(encoding='utf8'))
    q=REPO/'operations_rebuild_20261014/results/query_table_30.json';engine=REPO/'operations_rebuild_20261014/operations_engine.py'
    anchor={'provenance':'archived_actual_packaged_software_test_not_synthetic','source_record':'operations_rebuild_20261014/results/api_checks_8766.json',
            'source_record_sha256':hashlib.sha256((REPO/'operations_rebuild_20261014/results/api_checks_8766.json').read_bytes()).hexdigest(),
            'query_table_sha256':hashlib.sha256(q.read_bytes()).hexdigest(),'engine_sha256':hashlib.sha256(engine.read_bytes()).hexdigest(),
            'policy':'fixed_0p050','seed':20271441,'truck_count':20,'shovel_count':10,'station_count':5,'battery_packs_per_station':5,'shift_min':120,
            'expected':{k:r['actual_kpi'][k] for k in ['total_tons','completed_trips','swap_count']},'audit_passed':r['actual_audit']['passed'],
            'scope':'legacy compatibility mode only; not a new generic model acceptance criterion'}
    write('reference/regression_anchor.json',json.dumps(anchor,ensure_ascii=False,indent=2))
    tx=['# 现有实现映射与迁移清单',
        '本表依据2026年10月17日的定向代码核查。相对路径以原boonray项目根目录为起点。source_map.json保存准确SHA256和符号行号；算法摘录仅供阅读，不是独立可运行内核。现有研究代码和论文未修改。',
        '## 1 方法定位','| 模块 | 原实现入口 | 已有能力与迁移要求 |','| --- | --- | --- |',
        '| M01 M02 | extract_data.py | 单次流式处理、采样与质量筛选；需分离原始路径、字段及地域边界 |',
        '| M03 M04 | calibrate.py | 坡度与工况联合标定、留出验证；需独立发布模型和协议 |',
        '| M05 | 02_parse_resources.py与03_build_real_road_segments.py | 当前资源解析和切片；需显式连接、弧长及标准GeoJSON入口 |',
        '| M05 M06 | RealRouteNetwork | 最短移动时间、设施绑定及缓存；需去除固定设施和隐式近邻连接 |',
        '| M07 | centralized_dispatcher.py与simulator.py | MCF、学习清空、事件和预约；需注入车队、设施、时长与周转配置 |',
        '| M08 | independent_audit.py与operating_cost | 回放与参数计费；需独立对象引用与一致的计费范围 |',
        '## 2 已实现与待实现边界','| 项目 | 现有状态 | 本规范目标 |','| --- | --- | --- |',
        '| /api/import | 已实现，仅JSON或CSV结构检查 | /v1/datasets及process分开，实现清洗与产物发布 |',
        '| /api/estimate | 已实现，当前矿场或快速工况 | 显式矿场模型与需求模型版本 |',
        '| /api/run及/api/jobs | 已实现，内存任务表与固定内核 | 持久化Job，一个场景策略种子一个运行 |',
        '| /api/map及/api/slices | 已实现，冻结地图与查询库 | 跟随矿场版本和需求模型切换 |',
        '| /api/export | 已实现，CSV JSON HTML | 从版本化结果导出，包含完整引用 |',
        '| 新矿导入和设施移动 | 未提供通用实现 | 文件或表单编辑，检查后创建新版本 |',
        '| 仅改费用后重评 | 原型主要随运行计费 | 新接口从冻结运行独立重新计费 |',
        '## 3 需要明确处理的差异',
        '旧请求用from_id、to_id、truck_type；新请求用from_facility_id、to_facility_id、vehicle_type_id并增加版本引用。字段转换不能弥补车型证据缺失。旧fixed_0p050对应新策略kind fixed_mcf及0.050 min窗口；策略显示名可变，但冻结配置身份不可丢失。',
        '旧任务状态complete映射为Job.succeeded；旧结果中的kpi.total_tons保留意义，旧truck_queue_min不能不加区分地映射成某一种等待，需按装载、换电及调度滞留分开。原内核的班次显示字段曾采用固定班次，新接口应以实际RunRequest所引用场景为准。',
        '现有运行用环境变量及全局查询缓存选择能耗表，不适合在同进程同时运行不同模型。迁移时采用每运行独立的只读模型上下文，或隔离工作进程，不让模型B覆盖模型A的缓存。这个差异只通过规范说明，本次不修改现有实现。',
        '现有学习配置还包含强制换电、预防换电、返场保护、班末缩窗、候选数量、费用缩放及修复等完整参数。reference保存完整冻结配置，Policy中的公共字段是新接口摘要。实现兼容模式时必须同时持有这些冻结配置，不能只取七个学习权重便声称复现SS-AMBC。通用重实现则应将全部实际生效参数纳入其引擎版本和参数摘要。',
        'Policy.runtime_profile_id绑定完整高级参数。原始固定配置文件的batch_window_min为2.1，但OperatingEngine将其覆盖为0.050 min。reference/legacy_effective_policies.json已应用运行时覆盖并展开数据类默认值；不能拿原文件的窗口值直接复现短固定基准。加载完整profile后，以Policy显式公共字段覆盖对应项，最后保存全部实际参数；安全SOC阈值以Scenario.safety为准。未开放的高级参数只能通过新profile及引擎版本变更，不能在界面隐藏修改。',
        '## 4 建议开发顺序',
        '先实现标准记录、文件校验和不可变对象，再实现显式拓扑与路线查询。其次接入原内核兼容模式并跑冻结回归，随后把资源、初态和服务规则从常量转为场景注入。最后完成长任务持久化、独立计费与多方案报告。每步用同包Schema与边界测试验收，不以页面能打开替代计算验证。']
    write('docs/07_现有实现映射与迁移清单.md',paragraphs(tx))

if __name__=='__main__':fields();api_docs();mapping();print('Field dictionary, API guide and source mapping generated')

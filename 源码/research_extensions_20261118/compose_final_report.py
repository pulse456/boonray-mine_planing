"""Build a discussion report from verified research records, never a thesis edit."""
from pathlib import Path
import json,csv,statistics
P=Path(__file__).resolve().parent
read=lambda f:json.loads((P/f).read_text(encoding='utf8'))
summary=read('network_exploration_summary.json');assert summary['completed']==summary['planned']==30
groups=summary['groups'];get=lambda mode,q,length=300:next(r for r in groups if r['mode']==mode and r['fraction']==q and r['narrow_m']==length)
base=get('ordinary',1);half=get('ordinary',.5);narrow=get('narrow',1);free=get('free',1);short=get('narrow',1,100)
stability=read('cluster_transferability_checks.json');veh=[r['ari_to_full_month'] for r in stability['checks'] if r['subset'].startswith('leave_vehicle')]
def fmt(x,n=1):return f'{x:,.{n}f}'
lines=[]
def add(s):lines.append(s.strip())
add('# 矿用电动载运装备工况聚类与载荷交通联动研究')
add('研究报告 2026年11月18日')
add(f'''本轮研究已经形成道路运行特征分组、公开载荷数据分析、人民币损耗与维修风险情景，以及整矿生产和中观交通联动的探索结果。当前证据更支持在重量、车厢体积和车辆部件允许范围内研究较高装载率，同时把交通影响落实到具体窄路、路口和已承诺的资源任务。研究未得到“半载普遍更经济”的证据。

整矿部分采用独立研究模型和固定参考控制器，完成30个100车、21小时情景运行，另以独立程序检查归档事件。结果用于评价物理机制和费用假设，与旧论文中的SS-AMBC、ALNS、GA或MCF归档不构成新算法排名比较。正式软件、大论文、冻结需求库和历史基线均保持原样。''')
add('## 1 研究安排与证据层次')
add('历史数据仍承担工况识别与能耗参照任务。新增公开数据用于检验载荷、车速与耗能关系的可辨识性。连续载荷、车道与会车点、车辆损耗和维修费用采用明确记录的情景参数，在独立模型中观察运行反馈。三个层次分别保存来源和适用范围，避免将外部柴油车规律或扩展道路参数写成本矿实测结论。')
add('''| 研究内容 | 本轮完成工作 | 结果用途 |
| --- | --- | --- |
| 道路工况 | 10368个有效任务的局部速度提取与聚类 | 识别较稳定通行与转向波动等运行特征 |
| 公开数据 | 两处FORWARD机器信号和Mendeley载荷表的下载与核验 | 外部机制检验及载荷质量分析 |
| 载荷费用 | 单车循环、非线性磨耗、期望维修与停机费用敏感性 | 判断排序和盈亏平衡条件 |
| 交通联动 | 跟车、窄路、路口、有限存储、服务和换电库存 | 检验延误向生产和能量状态的传播 |
| 整矿探索 | 30个统一版本的混合工况运行与独立回放 | 研究载荷和交通条件的共同影响 |''')
add('## 2 历史道路运行特征聚类')
add('旧30 m库包含5710个几何切片和45680条车型、载荷及方向查询记录，但固定车型与载荷下只有8种速度—SOC强度组合。直接对该表聚类，主要会重新划分原有共享参数。因此，本轮定向重读原处理中已准入的10368个任务，补提约10 s间隔的局部速度、坐标位移、方向变化和匹配质量，不改变原能耗标定。')
add('共提取899517个匹配移动区间。近邻平行线存在歧义的区间约占35.76%；剔除这些区间、任务首末60 m邻域和低速片段后，保留532437个区间。遥测速度与坐标位移速度的比值中位数约1.004，5%—95%范围为0.892—1.164，支持沿用历史处理中的m/s口径。完全静止点缺少可靠行驶方向，未混入道路方向分类。')
add('连续5个30 m切片形成约150 m空间块，方向和空重载分别组织。满足至少20个任务、3辆车、5个日期和40个移动区间的记录共有276条，对应163个空间块。以速度中位数、速度四分位距及方向变化中位数作稳健尺度变换，比较2—6类后选择2类，轮廓系数为0.523。另用对数变换检验偏态方向变化，仍选择2类，但类别边界有所变化。')
add(f'当前分组覆盖历史有效任务已匹配行驶距离的{stability["covered_matched_distance_fraction"]*100:.1f}%。逐车留出重算后的调整兰德指数为{min(veh):.3f}—{max(veh):.3f}，前后半月的共有记录也保持一定一致性。它说明主要结构可以复现，但不能将类别解释为与车辆、日期无关的固定道路属性。方向变化由车辆轨迹计算，不等同于道路几何曲率。')
add('[[FIG observed_road_clusters.png|图1 历史道路运行特征分组|Figure 1 Historic road operating condition clusters]]')
add('## 3 速度坡度与能耗空间画像')
add('为直接回答不同道路的速度、坡度和能耗水平如何对应，另在坡度支持覆盖不少于80%的空间块中开展联合画像。该分析使用局部观测速度、冻结坡度估计和模型SOC需求，空载与重载分别处理。空载133条记录选2类，重载124条记录选3类，形成可比较的运行条件画像。')
add('这组画像与上一节的运行特征聚类具有不同含义：前者描述含模型能耗的组合状态，后者主要识别观测运动差异。模型能耗参与分组时，类间能耗差异本身不能证明预测精度提高。缺失坡度不补为零，未覆盖的新道路也不自动继承观测类别。')
add('[[FIG joint_road_profiles.png|图2 分载荷的速度坡度与模型能耗画像|Figure 2 Speed grade and modeled energy profiles by payload]]')
add('扩展地图另外制作空间参数图，保留3852个切片的方向和来源。图3采用空间着色、方向差异和纵向剖面组合，参考Mining Technology的道路能耗图以及IEEE Access的共同横轴剖面表达。扩展道路高程属于情景高程，查询需求来自历史参数迁移，图中已明确标注。示例坡道选取共享流量较高且具有明显坡度的S00077@102，完整路段图同时保留其他道路，未以示例代替总体结果。')
add('[[FIG spatial_energy_atlas.png|图3 扩展矿区方向性能耗参数与道路剖面|Figure 3 Directional energy parameter atlas and corridor profile]]')
add('## 4 公开数据适用性与载荷证据')
add('FORWARD v2提供两处瑞典林业集材车的空、半、满载试验和机器信号。本轮取得约264 MB的Björsjö文件与407 MB的Märrviken文件，均通过发布方SHA 256校验。它是柴油集材车数据，适合检验相同路线条件下的载荷与速度变化，不提供电牛145的绝对电耗或维修真值。Mendeley两份载荷表则适合检验欠载和装载离散，没有同步油耗、电耗或维修字段。')
add('''| 数据来源 | 已核实的信息 | 适合本研究的用途 |
| --- | --- | --- |
| FORWARD v2 | 机器速度、燃油流量、姿态、位置及命名载荷试验 | 同路线载荷与车速机制检验 |
| Mendeley载荷数据 | 两期载荷、车型、班次和设施记录 | 载荷分布、欠载与计量异常 |
| Fleet DNA与DriveCAT | 官方公开驾驶循环和统计产品 | 工况特征的外部参照 |
| Dryad电动重卡路径实例 | 距离、时间、需求和服务矩阵 | 外部路径算法算例 |
| OpenMines与MineSim | 作者公开仿真或规划场景 | 交通机制与模型接口参考 |''')
add('FORWARD分析先处理UTC与当地时间差，并区分两地控制字段的名称和量程。去除嵌套子片段、怠速和覆盖不足后，进一步按路线、距离及起终点筛查。Märrviken得到13组满载与半载对照，其满载单位里程燃油比值为1.002—1.214，中位数约1.092。相同控制档位下，实际车速仍会变化，因此载荷响应不能只由吨位倍率解释。')
add('若满载质量恰为半载的两倍，则上述燃油比值对应更低的单位相对载荷里程燃油；但本轮未将标签核实为实际吨数，因此该换算仅保留为条件说明。统计单位是有限试验区间，不把连续记录或嵌套子片段当成独立车辆试验。瞬时燃油采用字典标注的L/h积分，累计燃油计数字段的换算尚不一致，没有用来宣称独立精度验证。')
add('[[FIG forward_payload_diagnostics.png|图4 公开数据的载荷速度与燃油对照|Figure 4 Payload speed and fuel comparisons in the public dataset]]')
add('对既有应用也进行了定向核查。FORWARD数据论文介绍了数据结构和可通行性等用途；2026年Mistra Digital Forest项目报告明确使用其中数据校准多体车辆模型，并分析地形、轮径与能量回收。该成果属于技术报告，不能写成已发表期刊验证。矿车方面，Nobahar等的2026年现场研究展示了载荷区间与道路能耗地图的结合，但其车型和柴油系统不同，不能把其最优载荷数值移植给电牛145。')
add('## 5 装载边界与人民币损耗模型')
add('官网列出的电牛145整备质量为58 t、总质量145 t、车厢55 m³和电池800 kWh。新增研究以87 t差值作为临时质量上限，并同时满足车厢体积。煤炭与剥离物密度分别设置为0.9和1.8 t/m³时，其有效装载上限分别为49.5和87 t。因此，整矿试验中的50%、70%、85%、100%均指各物料有效上限的比例。煤炭满箱不等于87 t重量满载，旧100 t实验维持原设定与原解释。')
add('''| 装载率 | 煤炭载荷 t | 剥离载荷 t |
| --- | --- | --- |
| 50% | 24.75 | 43.50 |
| 70% | 34.65 | 60.90 |
| 85% | 42.08 | 73.95 |
| 100% | 49.50 | 87.00 |''')
add('质量和部件边界仍需厂家确认。87 t差值并非有效载荷证书；同为505/95R29的轮胎也存在不同负荷等级、压力与工况要求。物料密度、轮胎数量和可用电驱功率在本轮均作为情景参数，不能替代称重或车辆技术确认。')
add('费用分为固定占用、电量、换电服务、正常使用磨耗和非计划维修风险。示例取电价0.8元/kWh，整车180元/h，电铲150元/h，换电站120元/h，换电服务60元/次且不含电费。电量是模型电池侧等效电量，尚非含全部充电损耗的现场表计电量。若实际租赁或服务费已覆盖某项维护支出，应扣除相应重复项。')
add('轮胎参考价格取8000元/条、数量暂设10条、寿命4000 h，并检验4000—12000元和2000—6000 h范围。参考速度20 km/h，使用质量及超过参考速度的非线性倍率调整单位里程磨耗。正常磨耗和计划保养的示例费率不包含另列的非计划故障维修。TKPH相关文献支持检查载荷和速度的共同作用，但并不直接给出本车型的寿命指数。')
add('[[EQ wear]]')
add('其中，q以t计，v以km/h计，d以km计，p为质量指数，β为额外速度系数。基准单位里程费用由轮胎总价、参考寿命和参考速度换算，另计机械使用磨耗。若小时磨耗率仅与速度成正比，换算到相同距离后速度项会抵消，因此本轮另设超过参考速度的惩罚项，明确检验速度效应。')
add('停车风险采用假设故障强度和首故障概率，区分直接维修费与停机占用费。示例参考故障率为0.0025次/行驶小时，以总质量145 t和速度20 km/h为参照，按质量比与速度比的平方缩放。单次直接维修取5000元、维修4 h、车辆占用180元/h，并设置无风险和较高风险范围。这些指数和金额用于敏感性检验。')
add('[[EQ failure]]')
add('H为移动小时数，λ为对应工况的小时故障强度。直接维修费与维修小时乘占用费分开记录。单车完成固定里程时，维修延长占用时间；固定21小时的整矿算例已经包含整班车辆占用费，故只追加预期直接维修费，将预期停机小时另作能力风险指标，不重复收费。')
add('在该组示例参数下，43.5 t、20 km/h对应磨耗及预期维修停机费用约1.33元/km，87 t、20 km/h约2.71元/km，87 t、30 km/h约3.56元/km。它们不包含正常车辆占用、电量和设施费用，也不是企业实测报价。其作用是把“速度和载荷会增加损耗”转化成可检查的金额假设。')
add('[[FIG wear_speed_payload_money_surface.png|图5 速度载荷与条件性损耗费用曲面|Figure 5 Conditional wear and repair cost by speed and payload]]')
add('单车循环另外完成2100条磨耗设定、1620条功率滚阻与价格组合，以及2160条假设故障风险评估。当前范围内均未出现半载或中间载荷取得最低单位费用的结果。在平路示例中，87 t循环需要再增加约104.8元未计入费用，才与43.5 t的单位费用打平；与73.95 t打平的门槛约18.3元。这类门槛比反向挑选强损耗系数制造中间最优更便于核实。')
add('[[FIG payload_cost_sensitivity.png|图6 单车循环载荷与费用敏感性|Figure 6 Payload and conditional cost sensitivity in an isolated cycle]]')
add('105%、110%临时上限分别对应91.35和95.7 t，只保留假想风险计算。平路单车示例的条件单位费用分别约1.60和1.54元/t，表明忽略质量与部件约束时，费用目标可能继续奖励加重。这些设置超过本轮87 t临时质量上限，没有进入整矿可实施方案推荐；也未获得相应轴荷、制动及轮胎条件下的故障标定，不能将低费用直接写成超载收益。')
add('## 6 中观交通与整矿联动方法')
add('交通模型按物理道路区段组织，而非将每个30 m能耗切片设为单车闭塞。普通双向路分别管理两方向车道，指定窄路共用通行资源，同向车辆保持进入和离开间隔，路口冲突组具有清空时间。下游存储已满时，车辆保留上游位置，阻塞向上游传递。若形成死锁则报告，不以强制释放掩盖。')
add('旧地图的设施接入节点有些插在30 m图中，而未拆分父道路元数据。研究副本构图时保留这些节点，已经检查29个设施均可从两个固定停车点往返。交通原型通过11项工程检查，联动模型另通过8项检查，包括可达性、短班次复现、损坏SOC记录的拒绝以及未来事件信息隔离。')
add('常态联合波动贯穿本轮：实际道路时间独立±10%均匀波动，道路点预测±5%，能耗点预测±10%，装载、卸载和换电服务各±10%三角波动。没有加入SOC观测误差、充电随机误差和偶发故障。道路随机场扩展到物理区段，幅度与原协议一致，但键值不同，故不能声称精确复用了旧归档的每次扰动。')
add('执行抽样在道路准入或服务开始时发生。调度器只使用当前占用、已到站队列、已承诺任务的预测到达和确定性充电计划，不读取未来真实完成时刻。加入在途承诺后，预测日历能反映尚未到站的资源竞争，避免每次只看空队列而重复派往同一设施。')
add('换电站分别管理工位、5个周转名额和电池充电，换电基准6 min，0%至100%线性充电75 min。充电时间依据换下电池的SOC变化，保留原独立通道假设。牵引功率和回收功率设置为600和400 kW情景值，考虑队列附件耗电及长等待后的再启动代理能耗。SOC、服务、库存和固定停车点返场均可从事件记录重算。')
add('初始工程版本有2辆车在过晚换电后不能满足班末返场，已保留完整记录。该问题促使研究模型补齐在途服务承诺与电池周转预测，没有将旧软件的修订混入新方法收益。下文统一采用冻结的v3，工程版本间差异不作为算法改进结果。')
add('## 7 载荷与交通联动实验结果')
add(f'冻结试验为100辆车、4台采煤电铲、6台剥离电铲、5座换电站、每站5个周转名额，班次1260 min。40辆车固定承担煤炭、60辆固定承担剥离，避免靠减少采煤获得较低费用。普通双向道路与3处300 m窄路各设置4种装载率和3个探索种子，另在有效满载下增加无内生交通和100 m窄路两组，共30次。30份记录中有{summary["external_audits_passed"]}份通过独立归档检查，所有记录都进入汇总。')
add('本轮只有3个探索种子，报告均值、范围及配对差，不据此进行正式显著性或全局最优宣称。独立审计重新计算道路能量、SOC顺序、车道容量与方向冲突、服务和充电库存、物料运量及固定停车点返场。未通过方案不进入可实施费用推荐。')
headers=['道路情景','装载率','总运量 t','采煤量 t','剥离量 t','条件费用 元每吨','审计']
table=['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']
order=[('ordinary',300,q) for q in [.5,.7,.85,1]]+[('narrow',300,q) for q in [.5,.7,.85,1]]+[('narrow',100,1),('free',300,1)]
names={'ordinary':'普通双向','narrow':'窄路','free':'无内生交通'}
for mode,length,q in order:
 g=get(mode,q,length);label=names[mode]+(f'{length} m' if mode=='narrow' else '')
 table.append('| '+' | '.join([label,f'{q*100:g}%',fmt(g['total_tons_mean'],0),fmt(g['coal_tons_mean'],0),fmt(g['spoil_tons_mean'],0),fmt(g['conditional_cny_per_t_mean'],2),f'{g["audits_passed"]}/{g["n_runs"]}'])+' |')
add('\n'.join(table))
add(f'普通双向条件下，有效满载平均总运量{fmt(base["total_tons_mean"],0)} t，50%装载率为{fmt(half["total_tons_mean"],0)} t，两者相差{(base["total_tons_mean"]/half["total_tons_mean"]-1)*100:.1f}%。增幅小于单趟吨位翻倍，反映了装载时间、功率限制、服务排队与补能需求的共同作用。有效满载的采煤和剥离完成量也均高于较低装载率，因此该结论没有通过削减采煤获得。')
add('[[FIG network_payload_results.png|图7 装载率对分物料运量及费用的影响|Figure 7 Payload fraction effects on material throughput and conditional cost]]')
add(f'在有效满载下，300 m窄路平均运量为{fmt(narrow["total_tons_mean"],0)} t，相对普通双向变化{(narrow["total_tons_mean"]/base["total_tons_mean"]-1)*100:.2f}%。其累计道路等待由{fmt(base["traffic_wait_truck_min_mean"],0)}增加至{fmt(narrow["traffic_wait_truck_min_mean"],0)}车分钟。100 m窄路的平均运量为{fmt(short["total_tons_mean"],0)} t；缩短冲突区段是否值得，仍应结合道路改造或会车点建设费用判断。上述窄路均是指定情景，不代表已经测定现场窄路。')
add('[[FIG network_traffic_results.png|图8 交通区段设置的整矿反馈|Figure 8 Mine wide response to traffic resource scenarios]]')
add(f'道路延误并非唯一主导项。有效满载普通双向情景的平均装载等待约{fmt(base["loading_wait_truck_min_mean"],0)}车分钟，平均电铲利用率约{base["loader_mean_utilization_mean"]*100:.1f}%。道路等待、服务等待和利用率需要联合解释，不能看到窄路排队就断定全系统产能只由道路决定。当前参考控制器仍存在资源组织空间，故这些产量不是该矿路网或SS-AMBC的能力上限。')
add('费用采用参数化人民币测算，固定车辆及设施费用、电量、换电和使用磨耗分别计入。预期维修风险只作同一归档轨迹上的费用敏感性，没有在这30次运行中注入故障，也没有将期望停机直接冒充实际产量损失。煤与剥离量始终分开列示，进一步经济推荐应在明确生产目标或两类运量前沿下进行，而非只按总吨位费用作结论。')
add(f'归档后的费用敏感性另比较速度系数0、1、2及参考故障率0、0.0025、0.01次/行驶小时。普通双向条件下，有效满载单位费用范围约{base["cost_beta0_hazard0_cny_per_t_mean"]:.2f}—{base["cost_beta2_hazard0.01_cny_per_t_mean"]:.2f}元/t，50%装载率约{half["cost_beta0_hazard0_cny_per_t_mean"]:.2f}—{half["cost_beta2_hazard0.01_cny_per_t_mean"]:.2f}元/t。该组范围内，较高有效装载率的费用排序没有改变。这是所检验参数范围的稳健性，不是维修参数已被实测确定。')
add('## 8 对后续研究与论文组织的建议')
add('已有道路聚类结果适合作为历史数据分析的新增证据，重点展示观测覆盖、类别稳定性及与模型能耗的联系。扩展道路空间参数图可增强矿区建模表达，但图题和来源说明应保留迁移估计与情景高程的口径。公开载荷对照可作为外部机制检验，不能与本矿数据合并成一套实测矿卡训练集。')
add('载荷经济性宜研究“物料和工况约束下的有效装载范围”，而不是预先寻找半载最优。较高装载率在当前范围内更有支持；车辆损耗、维修和停机风险的价值在于检验这一判断对费用假设是否稳健，并给出改变排序所需的额外费用门槛。若后续取得称重或维修台账，可直接替换对应参数，不必重写总体结构。')
add('交通研究建议保留中观层。优先调查共享坡道、设施接入点和路口，而非均匀给所有道路加拥堵倍率。可进一步按运输流量与单位能耗共同筛选道路养护位置，并用节约费用与改造支出的盈亏平衡条件评价会车点或道路整治。')
add('换电站的总功率约束也值得单独核实。现有每个周转名额独立充电的设定不等于厂家640 kW必然支持5路同时满功率充电。若实际为站级总功率，应重新建立功率分配后再做资源经济性比较；本轮没有静默改变这一假设。软件和论文接入可在上述参数与研究取舍确认后进行，本报告未替代正式稿件。')
add('## 9 数据来源与复现记录')
refs=[
'[1] LUNDBÄCK M, 等. FORWARD: Dataset of a forwarder operating in rough terrain[J]. Data in Brief, 2026, 66: 112725. DOI:10.1016/j.dib.2026.112725.',
'[2] FORWARD研究团队. FORWARD dataset version 2[DS/OL]. 2026[2026-11-18]. https://researchdata.se/en/catalogue/dataset/2025-283/2. DOI:10.71540/89rs-s553.',
'[3] QUIROZ FLORES J C. Improving Payload Efficiency in Open-Pit Mining: An Integrated Model Using Six Sigma and Artificial Intelligence version 1[DS/OL]. [2026-11-18]. https://data.mendeley.com/datasets/v3pv2ys3rz/1. DOI:10.17632/v3pv2ys3rz.1.',
'[4] NOBAHAR P, XU C, DOWD P, et al. Multi-factor analysis of haul truck fuel consumption in open-pit mining: Insights from continuous real-time monitoring[J]. Mining Technology, 2026, 135(3): 256-266. DOI:10.1177/25726668261449728.',
'[5] BARANAUSKAS M, PIPPURI-MÄKELÄINEN J, RAHKOLA P, et al. Feasibility and Benefits of Off-Highway Mining Trucks Electrification for Different Mine Profiles[J]. IEEE Access, 2025, 13: 117024-117042. DOI:10.1109/ACCESS.2025.3586728.',
'[6] LUNDBÄCK M. Size matters? Methods for analysis of the effect of forest machine design on terrain trafficability and energy consumption[R/OL]. Umeå: Umeå University, 2026[2026-11-18]. https://www.mistradigitalforest.se/wp-content/uploads/2026/03/d134.pdf.',
'[7] LINDEQUE G C. A critical investigation into tyre life on an iron ore haulage system[J]. Journal of the Southern African Institute of Mining and Metallurgy, 2016, 116(4): 317-322. DOI:10.17159/2411-9717/2016/v116n4a3.',
'[8] 伯镭科技. 智车产品及充换电矿卡规格[EB/OL]. [2026-11-18]. https://en.boonray.com/p/zccp.html.',
'[9] 贵州轮胎股份有限公司. GLR66pro产品规格[EB/OL]. [2026-11-18]. https://www.gztyre.com/product/pro-detail-17086.htm.',
'[10] 贵州轮胎股份有限公司. 电擎系列产品 为电动工程机械用户提供专业的电动轮胎解决方案[EB/OL]. [2026-11-18]. https://www.gztyre.com/news/news-detail-10113.htm.'
]
add('\n\n'.join(refs))
add('主要复现文件：observed_road_extraction_audit.json记录历史速度提取；cluster_transferability_checks.json记录覆盖与稳定性；forward_payload_findings.json记录公开数据对照；payload_cost_scenario.json和wear_speed_payload_money_parameters.json记录人民币假设；network_exploration_plan.json锁定30组新情景；network_archive_verification保存独立回放；network_code_versions保存每种实现的代码快照。数据、图件和逐次结果均在独立研究目录。')
out='\n\n'.join(lines)+'\n';(P/'完整研究报告_20261118.md').write_text(out,encoding='utf8')
print(json.dumps({'characters':len(out),'groups':len(groups),'completed':30,'external_audits_passed':summary['external_audits_passed']},ensure_ascii=False))

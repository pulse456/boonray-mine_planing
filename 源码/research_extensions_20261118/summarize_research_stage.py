from pathlib import Path
import json,hashlib,csv
P=Path(__file__).resolve().parent;R=P.parent
def read(n):return json.loads((P/n).read_text(encoding='utf8'))
c=read('observed_road_clustering_report.json');cp=read('road_profile_sensitivity_report.json');f=read('forward_payload_findings.json');t=read('traffic_single_corridor_sensitivity.json');cost=read('payload_cost_sensitivity_report.json');risk=read('payload_failure_risk_report.json');engine=read('meso_traffic_prototype_checks.json')
old=read('research_progress.json');audit=read('input_feasibility_audit.json')
checks={name:hashlib.sha256((R/name).read_bytes()).hexdigest()==digest for name,digest in audit['source_sha256'].items()}
assert all(checks.values())
text='''# 路段聚类、载荷经济性与中观交通：阶段研究结果

日期：2026年11月18日。性质：独立研究与工程验证，不是已完成的大论文改稿，也不是正式运营比较。全部新文件位于research_extensions_20261118；正式软件、论文、冻结模型和历史对照未改动。

## 1 本轮决定及研究状态

已按用户确认执行：新增载荷研究暂用87 t上限；缺少企业称重和维修台账时采用文献支持的方法结构及透明费用敏感性；交通采用普通双向道路加显式窄路、路口冲突区的中观事件模型，车道与会车点先作情景参数。旧100 t实验保留原义。

本阶段已经完成实际历史特征提取、探索性聚类、公开载荷数据下载与分析、单车费用和期望维修风险算例、交通原型与固定需求的单路段检查。尚未完成新物理条件下的整矿车队联动仿真，不能给出正式调度策略排名或矿区整体增减产比例。

## 2 路段聚类：已有可用结果，但必须区分观测和模型参数

### 2.1 为什么补提历史速度

旧30 m库有5710个几何切片、45680条车型/载荷/方向查询，但每种固定车型与载荷只有8种速度—SOC强度组合。对它直接聚类，主要是在重新识别建表规则。扩展矿区约88.4%的道路长度依赖相似工况外推，其高程也是情景构造，不能把全图彩色分区直接解释成全矿实测分类。

因此，本轮仅定向重读已通过原处理规则的10368个运输任务，提取约10 s间隔的局部速度、坐标位移、方向变化及匹配质量，没有重新标定能耗，没有重跑原实验。保留899517个匹配移动区间，其中35.76%存在近邻平行线歧义。剔除歧义、任务首末60 m邻域及低速片段后，留下532437个区间。完全静止点没有可靠行驶方向，单独排除，因而本结果不声称已经测出完整道路停车率。

遥测速度与坐标位移速度的比值中位数为1.004，5%—95%范围约0.892—1.164，支持沿用历史程序的m/s口径。该检查比直接把任务总里程除以总时长赋给每条道路更可靠。

### 2.2 空间与统计单元

将同一旧道路身份下连续5个30 m切片组成约150 m空间块，短尾段保留。方向及空/重载分别成记录。筛选每组至少20个任务、3辆车、5个日期、40个局部区间，得到163个空间块、276条方向/载荷记录。方向组合不能作为276条完全独立道路，也不能把53万相邻区间作为53万次独立车辆试验。

以速度中位数、速度四分位距和方向变化中位数进行稳健尺度变换，比较2—6类K-means，限制最小类占比。首轮选择2类，轮廓系数0.523；不同初始化得到一致划分。隔日子集与全月共有270条可比记录，调整兰德指数约0.823。原始方向变化具有偏态，因此另做log变换敏感性，仍选择2类，但类别边界发生变化。两类是当前特征及筛选规则下的探索性结构，不是证明矿区客观上只有两种工况。

两类大体对应较多转向、速度波动较大的区段与较稳定通行区段。方向变化来自车辆运动轨迹，不能直接命名为道路几何曲率或推断路面损坏。它也可能受任务操作和GPS噪声影响。分类结果更适合称为“道路运行特征分组”。

### 2.3 速度—坡度—能耗联合画像

另外保留坡度支持覆盖至少80%的空间块，以实测速度、冻结坡度估计和模型SOC需求共同作描述性分组，空/重载分别处理：空载133条记录选2类，重载124条记录选3类。其目的在于展示低/中/高模型需求对应的运行条件，不是新增切片电耗真值，更不能据轮廓系数较高宣称能耗预测精度提高。

建议主线使用“观测运行特征聚类＋独立标记的工况能耗画像”。无支持坡度不补为零，新增道路情景单独显示。后续若进一步研究，应先改善歧义路段的拓扑/连续性匹配，再评价按完整道路、日期和车辆分组的稳定性。现有结果已可用于研究讨论，但尚未替代冻结工况库。

图件：observed_road_clusters.png，joint_road_profiles.png；均另存SVG和PDF。采用期刊常见的路网分布—特征投影—类别画像组合，并参考IEEE Access 2025矿卡电动化论文的共同横轴速度/载荷剖面表达，未复制其图像和数据。

## 3 公开数据：FORWARD适合外部机制检验，Mendeley适合载荷分布

### 3.1 文件核验和数据边界

FORWARD v2公开目录约1.07 TiB，本轮仅下载必要变量、场景表和两处机器信号。Björsjö信号263748445字节、Märrviken信号407476688字节，均通过发布方SHA-256。数据为瑞典林业柴油集材车，不能直接给电牛145标定绝对电耗、轮胎寿命或人民币维修费用。

两处信号与试验表需要处理UTC与当地时间差。场景时间减2 h后，控制档位与机器记录更吻合。两地控制字段名称和范围不同：Björsjö为InchFactor，Märrviken为InchPedalPosition，其满量程分别约1000和250；未将相同档位编号直接当成相同实际车速。Märrviken按此对齐后的档位偏差中位数约1（原始任意单位）。

燃油积分采用字典明确标注L/h的瞬时燃油流量。累计燃油字段与瞬时积分的转换在不同试验中不一致，尚未用它作为独立精度证明。车体俯仰角除以10转换为度，图中明确标为车体姿态，不将其直接当成道路纵坡。

去掉嵌套一分钟子片段和怠速区间后，Björsjö有20个完整命名区间、20个通过基本覆盖检查；Märrviken有65个，62个通过。进一步按路线命名、距离比例和起终点筛查，得到Björsjö 7组满/空载对照，Märrviken 17组满/空载和13组满/半载对照。它们来自有限车辆及试验安排，不是37辆独立车辆样本，不报告虚假的大样本显著性。

### 3.2 目前能够得到的结论

Märrviken的13组满/半载对照，满载单位里程燃油比值为1.002—1.214，中位数1.092。满载比半载耗更多燃油，但增幅并非简单翻倍。若额外假设实际满载恰好为半载的2倍，则单位相对载荷里程燃油比值约为上述比值的一半；由于试验标签没有在本轮核实成吨数，该换算只作条件说明。

Björsjö满/空载的单位里程油耗中位比值约1.113，但满载/空载的平均速度中位比值约0.826。Märrviken满/空载的速度比值中位数约1.004。不同地表、目标档位和线路下的速度响应不同，因此不适合用一个跨数据域的统一载荷倍率替代动力与时间计算。

这组证据支持研究“载荷、速度和地表共同影响循环效率”，不支持“半载一定省单位成本”，也不能证明超载经济。图件forward_payload_diagnostics.png提供共同横轴的速度—油耗—姿态剖面及匹配对照。

Mendeley数据已取得Before和After两份XLSX及发布哈希。有效数据行分别52175、29898，包含装载吨位、车型、班次和设施信息，但没有同步能耗、车速和维修记录。发现3个超过800 t的异常值，保留标记，不能不清洗便计算变异系数。它适合检验载荷分布、欠载和计量异常，不适合拟合本矿载荷—维修函数；两期差异不被解释为本文方法的因果提升。

Fleet DNA/DriveCAT、Dryad电动重卡路径实例、OpenMines和MineSim分别提供驾驶循环、外部算法实例及交通机制参照，范围各不相同。没有将它们一概称作公开电动矿卡连续载荷数据。详细可用字段和来源见研究核查与实验讨论稿.md。

## 4 载荷经济性：先明确边界，再看人民币敏感性

### 4.1 重量和体积是两个约束

电牛145官网列整备58 t、总质量145 t、电池800 kWh、车厢55 m³。87 t是总质量与整备质量之差，也是用户认可的临时研究上限；并非厂家已确认的有效载荷证书。官网同时存在营销措辞与总质量定义差异，后续仍需确认轴荷、轮胎及车型配置。

即便重量允许87 t，55 m³车厢也可能先到体积上限。若松散密度取情景值0.9、1.4、1.8 t/m³，则可装重量上限分别49.5、77、87 t（最后一项按质量约束截断）。要在55 m³内达到87 t，密度至少约1.582 t/m³。不能把“煤装满一箱”与“87 t重量满载”当作同一个水平，更不能把同一密度无说明地用于煤和剥离物。

### 4.2 已做的算例及金额含义

本轮建立独立单车循环，重载4 km、空载4 km，两程坡度相反，比较43.5—87 t。考虑质量、滚阻、坡度、空气阻力、牵引功率上限、牵引/回收效率、附件功率、载荷相关装载时间、换电服务及周转充电需求。充电通道需求与车辆换电停留分开，没有把换下电池充电时间全部算作车辆停车。

初步情景采用600 kW轮端可用功率、滚阻0.02、牵引效率0.90、回收效率0.60、附件8 kW；这些是研究设定，不是厂家已核实的电驱参数。人民币示例采用电价0.8元/kWh、车辆占用180元/h、换电服务60元/次；轮胎假设10条、8000元/条、参考4000 h，其他使用磨耗20元/参考小时。其价格及轮胎数量不冒称企业报价或该车型正式配置。换电服务费在此假设不含电费，避免重复计入。

文献支持使用轮胎热负荷、路况、载荷及速度分析损耗，但不能仅凭TKPH唯一恢复寿命。新资料中厂家同规格轮胎的负荷等级、压力及适用工况不同，因此仅靠505/95R29尺寸不能认证全车允许轴荷。本轮轮胎价格4000—12000元、寿命2000—6000 h是透明敏感性范围，不称为本矿实测置信区间。制造商个案“超过6000 h”也不等于矿区平均寿命。

已完成2100条载荷—坡度—非线性磨耗算例、1620条功率/滚阻/轮胎价格/寿命组合、2160条假设故障风险算例。这些是代数循环评估，不是5880次完整矿区班次仿真。故障部分明确假设参考风险率、载荷指数、人民币直接维修费和维修时长，计算首故障概率、期望维修费及停机时间。费用计直接维修与车辆占用，产能分母计停机，不再重复添加同一损失吨位的收入。

### 4.3 结果与适用解释

当前四水平物理/价格网格405组均由87 t获得最低条件单位费用，假设故障网格540组也未出现较小载荷胜出；2100条连续载荷磨耗网格没有中间最小值。这说明在本轮设定范围，循环固定费用的分摊仍占优势。它不能证明所有矿区都应87 t，更不能忽略体积、轮胎、制动或实际维修台账。

在平路示例中，要让43.5 t与87 t的单位费用打平，87 t循环还需增加约104.8元目前未计入的额外费用；要与73.95 t打平，需增加约18.3元。+4%重载坡道下约为110.8元和19.4元。这是给定情景价格下的盈亏平衡门槛，不是估计出的维修费。它比随意选一个强损耗系数得到“半载最优”更便于解释和后续核实。

另保留105%、110%超过临时上限的假想计算，只用于说明忽略许可和部件边界时费用目标可能继续奖励加重。它们不进入可实施方案推荐，不宣称厂家允许超载，不据此给出现场操作建议。

建议下一阶段保持“质量—体积—部件约束内的较高装载率”作为待检验方向，将道路交通、分物料生产目标及补能排队接入后再判断车队层面的最经济载荷。当前证据不支持把“半载更经济”写成论文结论。图件payload_cost_sensitivity.png。

## 5 中观交通：机制已经验证，整矿生产反馈尚未接入

### 5.1 与旧拥堵原型的区别

旧冻结运营场景的道路拥堵开关关闭；已有代码按出发时整条路线的重叠比例加延误，不具有逐路段跟车、会车和路口容量。±10%外生行驶时间波动也不是内生拥堵。软件V4.2的三维显示改进没有改变这一物理边界。

新独立原型把物理道路/车道作为存储资源，普通双向路分别管理两个方向，只对指定窄路共用资源。车辆在下游满时占用上游位置，方向相反的窄路请求不能交叠，同向车辆不能越过前车，路口冲突组设清空时间。执行随机时长仅在准入后抽样，公开策略状态没有未来实际到达时间。原型遇到循环阻塞会报告，不会为得到完成结果而任意释放。

已通过10项工程检查：单车时间、跟车不超越、普通双向路不误设互斥、窄路对向互斥、路口清空、有限存储阻塞传播、死锁报告、种子复现、隐藏未来抽样、分段运行与恢复。容量检查另从事件时间线重建，未只相信内部峰值计数。尚未接入完整SOC/返场审计，因此不能把这些单元检查称为整矿安全验证通过。

### 5.2 归档运行暴露诊断与单路段情景

只读一份既有混合运行的4555段车辆移动，全部能与冻结道路对应，经过138条物理道路。子路段时间由整条路线实际时长按原查询权重分配，是重建暴露，不是实测路段时间。共享主干路上有较长对向共存，普通双向道路允许这种状态，不能将其直接统计为碰撞或拥堵损失。

在3条较高暴露道路上固定原重建需求，比较普通双向3/6 s间隔、100/300 m指定窄路。12组均完成独立交通时间线检查。普通双向3 s的平均附加延误约0.006—0.014 min/次；100 m窄路约0.057—0.071 min/次；300 m窄路约1.18—3.85 min/次，95%分位约3.57—12.12 min。这里的窄路长度、存储间距和放行规则都是情景设置，不是识别出的真实矿区窄路。

该检查保持到达需求不变，没有把延误传回下一趟作业、换电和班末，因此不能将延误加总后直接换算成产量下降比例，也不能与ALNS等旧归档做新算法优劣比较。它支持的是“瓶颈长度和会车间距可能比统一道路噪声更重要”。图件traffic_single_corridor_sensitivity.png。

### 5.3 下一阶段建议

普通道路默认双向两条有效车道，不根据旧GPS文件4—4.55 m绘图宽度自动判窄路。电牛145车宽约4.956 m，NIOSH资料的双向道路宽度参考不能冒充本矿实测或国内强制规范。只在情景配置显式指定窄路和路口，保留道路身份、区段范围、车道来源、会车点间距、车距、放行规则及路口冲突组。

先将中观交通接入独立研究副本，冻结一套生产策略，分析少量交通情景对循环、补能和班末退出的反馈；随后再决定是否需要正式多策略比较。87 t和内生交通改变物理条件，旧100 t无拥堵归档不能直接充当新对照。新增正式比较须另行确认范围，不能自动补跑旧基线。

## 6 当前可交付材料与暂不作的结论

可交付：历史观测特征与质量记录、探索性类别表、公开数据文件及SHA记录、7幅研究诊断图（多格式）、透明人民币情景及逐项算例、交通原型与工程检查、单路段敏感性记录。脚本均为研究目录新增文件。

暂不声称：全矿道路均有实测坡度和能耗；公开林业数据验证了电牛145维修模型；87 t是所有物料的允许或最优载荷；新增拥堵已完成整矿产量验证；任一策略在新条件下已优于旧基线。

建议本轮新研究形成“可观测工况分组—载荷与物料约束—交通资源约束—条件费用及风险”的证据链。最终论文与软件修改仍按用户要求留待研究设计讨论后安排。

## 7 来源与复现

- FORWARD v2，CC BY 4.0，https://researchdata.se/en/catalogue/dataset/2025-283/2 ，DOI 10.71540/89rs-s553。正式数据论文DOI 10.1016/j.dib.2026.112725。
- Mendeley载荷数据，CC BY 4.0，https://data.mendeley.com/datasets/v3pv2ys3rz/1 ，DOI 10.17632/v3pv2ys3rz.1。
- 厂家整车及换电站规格：https://en.boonray.com/p/zccp.html 。87 t为差值与临时研究设定，未作厂家有效载荷认证。
- Baranauskas等，IEEE Access 2025，DOI 10.1109/ACCESS.2025.3586728。作者机构公开PDF见sources目录，仅供风格和研究方法参考。
- Zhang等，TRC 2023，A dynamic dispatching problem for autonomous mine trucks in open-pit mines considering endogenous congestion，https://www.sciencedirect.com/science/article/pii/S0968090X23000694 。支持研究内生交通而非简单外生噪声的必要性。
- TRB 2026，Scheduling trucks in a time-space network of open-pit mines，DOI 10.1016/j.trb.2026.103400。
- Lindeque，SAIMM 2016，DOI 10.17159/2411-9717/2016/v116n4a3，https://www.saimm.co.za/Journal/v116n04p317.pdf 。轮胎磨损、提前失效及成本分析，不移植其旧矿区货币金额。
- Pascual等，JCP 2019，DOI 10.1016/j.jclepro.2019.04.069。路线上轮胎热负荷与选型的研究结构。
- Badu，2022，A Review of Haul Truck Tyre Life and Its Impacts on Mining Production and Cost – A Case Study，https://ir.umat.edu.gh/handle/123456789/920 。支持区分磨耗、提前失效及停产影响，不按吨位比例移植费用。
- 贵州轮胎产品规格：https://www.gztyre.com/product/pro-detail-17086.htm ，厂家使用个案：https://www.gztyre.com/news/news-detail-10113.htm 。只支持具体产品条件及寿命可变性，不提供电牛145采购报价或总体寿命分布。
- NIOSH道路检查参考：https://www.cdc.gov/niosh/media/pdfs/2024/10/Haul-Truck-Audit-ErgoMine2.0.pdf 。

复现依赖：Python 3.12，numpy/pandas/scipy/matplotlib；公开信号解析另可用随Codex的Python。下载脚本只访问公开文件，不运行第三方下载代码。extract_observed_road_features.py定向读原任务；cluster_observed_roads.py与cluster_profile_sensitivity.py生成聚类；analyze_forward_cycles.py分别处理两处数据；payload_cost_sensitivity.py与payload_failure_risk_sensitivity.py生成费用；meso_traffic_prototype.py完成工程检查；screen_traffic_scenarios.py完成固定需求情景。所有新输出均可由对应脚本重新生成，正式原始文件只读。
'''
(P/'阶段研究结果与后续实施建议.md').write_text(text,encoding='utf8')
old['stage']='exploratory_results_and_isolated_prototypes_completed_before_production_integration'
old['completed']+=['both_FORWARD_machine_signals_downloaded_publisher_sha256_verified','site_specific_UTC_and_command_scale_checked','public_within_route_full_half_payload_analysis','all_10368_admitted_tasks_observed_speed_extracted','observed_kinematic_and_speed_grade_modeled_energy_profiles','synthetic_payload_cost_and_expected_failure_sensitivity','mesoscopic_engine_ten_checks','fixed_demand_single_corridor_twelve_scenarios','seven_scientific_diagnostic_figures']
old['user_decisions']['traffic_model']='mesoscopic ordinary two-way plus explicit narrow/intersection scenarios; lane and passing-bay parameters assumed'
old['pending']=['improved_topology_aware_matching_and_cluster_stability_if_required','manufacturer_axle_tyre_power_and_effective_payload_confirmation','production_network_integration_in_isolated_research_copy','integrated_SOC_return_and_resource_replay_after_traffic_integration','agree_scope_before_any_new_physical_environment_strategy_comparison']
old['live_download_sessions']={};old['source_checks']=checks;old['new_production_simulations']=0;old['baseline_reruns']=0;old['manuscript_or_software_edits']=0
old['engineering_scenarios']=12;old['traffic_engine_checks_passed']=engine['n_pass'];old['synthetic_cost_rows']=cost['evaluated_rows']+cost['physical_price_factorial_rows'];old['expected_failure_cost_rows']=risk['rows']
(P/'research_progress.json').write_text(json.dumps(old,ensure_ascii=False,indent=2),encoding='utf8')
manifest=[]
for file in sorted(P.iterdir()):
 if file.is_file() and file.suffix in ['.json','.csv','.py','.mjs','.svg','.png','.pdf','.md'] and file.name!='stage_manifest.json':manifest.append({'name':file.name,'bytes':file.stat().st_size,'sha256':hashlib.sha256(file.read_bytes()).hexdigest()})
(P/'stage_manifest.json').write_text(json.dumps({'scope':'research outputs only','files':manifest,'frozen_sources_unchanged':checks},ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({'report_chars':len(text),'files':len(manifest),'frozen_sources_unchanged':checks},ensure_ascii=False,indent=2))

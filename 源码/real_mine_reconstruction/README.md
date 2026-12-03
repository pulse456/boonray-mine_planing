# 真实矿山重建与速度/能耗校准任务

> 论文结果更新（2026-07-14）：已修正集中式批处理提前调度和 KPI 跨班次累计问题，并完成20场景稳健性实验、12场景组件消融及装载分配权重的独立留出验证。论文引用请以 `docs/kpi_accounting_and_thesis_validation.md`、`docs/robustness_analysis.md`、`docs/layer11_policy_ablation.md`、`docs/loading_assignment_weight_refinement.md` 为准；下文旧单场景数值仅作为开发历史。

> 平台重构（2026-07-17）：Layer11 已拆分为可注入配置的
> `CentralizedMinCostFlowDispatcher` 和离线参数搜索，旧编号脚本保留为兼容入口。新实验统一从
> `scripts/32_run_refactored_experiment.py` 运行，并使用 `experiment-result.v2`；
> 架构、硬约束、随机数和复现说明见
> `docs/refactored_dispatch_architecture.md`。

> Layer12（2026-07-17）：在Layer11最小费用流联合分配之上新增机会成本驱动的自适应微批，
> 根据边际等待、资源压力、SOC紧迫度和班末剩余时间决定清算时机。方法、创新点和边界见
> `docs/thesis_innovations_and_layer12.md`；正式配对验证入口为
> `scripts/34_run_layer12_validation.py`。

这个目录是新的真实数据建模任务。根目录现有简化仿真原型没有删除，已复制归档到：

```text
examples/synthetic_prototype/
```

本任务不复制原始 GPS 大文件和 `资源文件.json`，而是在配置中引用根目录原始文件，避免重复占用磁盘。

## 数据来源

```text
../gps_data(1)/gps_data/*.json
../资源文件.json
```

GPS 数据用于提取真实运行轨迹、速度、SOC、里程和高程变化。

`资源文件.json` 用于解析真实高精地图资源，包括 HD 车道、临时车道、限速区、上下坡区、装料位、卸料位、换电站、停车场和矿边界。

## 推荐运行顺序

从仓库根目录运行：

```powershell
py real_mine_reconstruction/scripts/01_inspect_data_schema.py
py real_mine_reconstruction/scripts/02_parse_resources.py
py real_mine_reconstruction/scripts/03_build_real_road_segments.py
py real_mine_reconstruction/scripts/04_map_match_gps_sample.py
py real_mine_reconstruction/scripts/05_calibrate_speed_energy_table.py
py real_mine_reconstruction/scripts/06_full_gps_match_and_calibrate.py
```

输出会写到：

```text
real_mine_reconstruction/outputs/
```

## 当前阶段目标

1. 不全量读取 GPS 大文件，先完成数据画像。
2. 从 `资源文件.json` 解析真实矿山地图和设施。
3. 把 HD 车道切成 30m 级道路段。
4. 用 GPS 样本验证轨迹能否匹配到道路段。
5. 生成初版 `energy_speed_table.json`。
6. 后续将 `src/energy_model.py` 改造成“优先查真实表，缺失时回退经验公式”。

## 关键风险

- GPS 任务中目前没有直接看到载重字段，需要结合任务类型、装卸点区域和任务方向推断空载/满载。
- `资源文件.json` 中有多坐标体系，解析时必须过滤经纬度范围。
- 车速字段初步判断为 m/s，进入速度表前要转换为 km/h。
- SOC 粒度可能较粗，不能直接对每 30m 小段估能耗，建议先按路线/坡段/方向聚合。

## 本次初始化运行结果

已完成一次轻量验证：

- 数据画像：发现 GPS 文件 10 个，资源对象 1972 个。
- 资源解析：车道/临时车道 1284 条，设施 395 个，区域约束 124 个。
- 道路切段：修正为沿车道累计长度后，按 30m 切出 5,710 个真实道路段。
- GPS 小样本匹配：使用空间索引后，样本可在秒级完成。
- 全量 GPS 匹配：处理 3,276 个任务、5,530,051 个 GPS 点，其中移动点 3,157,013 个，成功匹配 2,953,360 个，移动点匹配率约 93.55%。
- 全量速度表：生成 4,007 条满足最小样本数的路段速度统计记录。
- 全量处理耗时：约 522.842 秒。修正前 1m 级细段耗时约 11,178 秒，30m 聚合段后速度提升明显。

注意：当前速度表的 `payload_state` 仍为 `unknown_payload`，因为 GPS 任务还没有明确载重字段。下一步需要结合装料/卸料区域和 `task_type_id` 解释空载/满载。


## 最新真实数据推断与可视化结果

已新增并跑通：

```powershell
py real_mine_reconstruction/scripts/07_infer_task_types.py --buffer-m 80 --slow-stride 10
py real_mine_reconstruction/scripts/08_build_real_energy_model_table.py
py real_mine_reconstruction/scripts/09_build_real_viewer_data.py
```

关键输出：

```text
outputs/task_type_inference.json
outputs/real_energy_model_table.json
web/viewer_data.json
web/index.html
```

`task_type_id` 目前根据数据特征推断为：

| task_type_id | 推断含义 | 主要证据 |
|---:|---|---|
| 101 | 空车返回装料区 | 主路线 `dump_site -> loading_area`，平均 SOC 约 0.541 %/km，平均海拔变化 -126.9m |
| 102 | 重载运往排土/卸料端 | 主路线 `loading_area -> dump_site`，平均 SOC 约 3.675 %/km，平均海拔变化 +140.7m |
| 103 | 停车场出入/回收 | 终点 162/164 次落到 `parking_lot` |
| 104 | 换电相关通行 | 终点 323/325 次落到 `battery_swap_position` |

这个结论仍需要现场业务字典确认，但已经足够用于第一版真实数据速度/能耗表：速度是路段级 GPS 匹配统计，能耗是任务类型级 SOC/km 分摊到路段。

可视化运行：

```powershell
py -m src.server --port 8002
```

浏览器打开：

```text
http://127.0.0.1:8002/real_mine_reconstruction/web/index.html
```

页面已验证：渲染 5,710 个道路段、395 个设施、124 个区域、3,000 个 GPS 样本点，移动点匹配率 93.55%。

## 本地可视化服务启动命令

从 PowerShell 打开真实数据可视化，先进入项目根目录：

```powershell
cd "C:\Users\pulse\Desktop\作业\课题组作业\伯镭矿车优化\boonray"
```

后台启动服务，推荐平时使用：

```powershell
Start-Process -FilePath py -ArgumentList '-m','src.server','--port','8002' -WorkingDirectory 'C:\Users\pulse\Desktop\作业\课题组作业\伯镭矿车优化\boonray' -WindowStyle Hidden
```

然后浏览器打开：

```text
http://127.0.0.1:8002/real_mine_reconstruction/web/index.html
```

如果想在命令行窗口里看服务日志，可以用前台启动方式：

```powershell
cd "C:\Users\pulse\Desktop\作业\课题组作业\伯镭矿车优化\boonray"
py -m src.server --port 8002
```

检查服务是否已能访问：

```powershell
Invoke-WebRequest -Uri 'http://127.0.0.1:8002/real_mine_reconstruction/web/index.html' -UseBasicParsing -TimeoutSec 5
```

检查 8002 端口进程：

```powershell
Get-NetTCPConnection -LocalPort 8002 -ErrorAction SilentlyContinue | Select-Object LocalAddress,LocalPort,State,OwningProcess
```

关闭后台服务时，先查到 `OwningProcess`，再替换下面的 `<PID>`：

```powershell
Stop-Process -Id <PID>
```

如果端口 8002 被占用，可以改用 8003：

```powershell
py -m src.server --port 8003
```

对应浏览器地址改成：

```text
http://127.0.0.1:8003/real_mine_reconstruction/web/index.html
```

## 可视化页面几个显示规则说明

### 设施标签为什么合并

设施多边形仍然逐个显示，但页面会把屏幕距离很近、类别相同的设施标签合并成一个标签，例如 `loading_area x12`。这样可以减少装料区、卸料位密集区域的文字重叠。鼠标悬停合并标签可以看到合并数量和部分名称。

### “区域”是什么意思

区域来自 `资源文件.json` 里的多边形约束，不是道路本身。当前包括矿边界、限速区、上下坡区、会车区、碾压区、作业控制区等。区域的作用是给道路和车辆运行附加约束，例如限速、坡度规则、会车/禁停/作业范围。页面默认关闭区域图层，是因为区域面积大，打开后会遮挡道路和设施。

### 为什么有些路段是灰色或 ba 方向缺标识

灰色道路表示在当前筛选条件下没有足够 GPS 样本形成校准记录。筛选条件包括 `loaded/empty`、`ab/ba` 方向和最小样本数阈值。真实矿区任务流大多有固定方向，101/102 构成主要循环，因此很多路段只在一个方向上有足够样本。`ba` 缺得更多，说明这些路段历史数据中反向行驶少，或者反向样本没有达到当前最小样本阈值。

## 完整模型补全与 20 车策略对比

为了让所有路段、方向、载重、车型组合都有速度/能耗可查值，已新增完整表生成脚本：

```powershell
py real_mine_reconstruction/scripts/12_build_complete_energy_model_table.py
```

输出：

```text
real_mine_reconstruction/outputs/complete_energy_model_table.json
real_mine_reconstruction/docs/fallback_assumptions.md
```

完整表覆盖：

```text
5710 road segments × 2 directions × 2 truck types × 2 payload states = 45680 rows
```

每条记录都带 `source` 与 `confidence`，区分 GPS 校准值和假设补全值。

20 车小规模策略对比脚本：

```powershell
py real_mine_reconstruction/scripts/13_run_small_scale_policy_comparison.py
```

输出：

```text
real_mine_reconstruction/outputs/small_scale_policy_comparison.json
real_mine_reconstruction/outputs/small_scale_policy_animation.json
real_mine_reconstruction/web/policy_animation_data.json
real_mine_reconstruction/docs/small_scale_policy_comparison.md
```

网页端动画对比：

```text
http://127.0.0.1:8002/real_mine_reconstruction/web/policy_animation.html
```

动画页面会并排播放 `Basic Rule` 和 `Rolling Optimization` 两个解。页面使用 5 分钟一个快照；车辆行驶时间、SOC 消耗和动画位置都来自真实路网最短时间路径。底图来自真实道路数据，当前按 `lane_uid` 把 5,710 个 30m 道路段合并为 180 条主要车道骨架。挖机、换电站、停车场和卸载点使用真实资源坐标上的小规模算例分配，业务含义后续仍需现场确认。

`outputs/small_scale_policy_animation.json` 保留完整真实路径轨迹，文件较大；`web/policy_animation_data.json` 是网页瘦身版，只保留 5 分钟快照和 KPI。完整真实路网仍在：

```text
http://127.0.0.1:8002/real_mine_reconstruction/web/index.html
```

当前确定性算例结果：

```text
Basic Rule total_tons: 70200
Rolling Optimization total_tons: 73580
产量提升: +3380 t (+4.81%)
完成趟数: 834 -> 875，增加 41 趟
总排队: 175.740 min -> 134.238 min，下降 23.62%
卸载排队: 0 -> 0，卸载点按可并行卸载建模
低 SOC 风险: 1 -> 0
```

50 车真实路网算例命令：

```powershell
py real_mine_reconstruction/scripts/13_run_small_scale_policy_comparison.py --truck-count 50 --suffix _50
```

50 车网页入口：

```text
http://127.0.0.1:8002/real_mine_reconstruction/web/policy_animation.html?data=policy_animation_data_50.json
```

50 车当前结果：

```text
Basic Rule total_tons: 164120
Rolling Optimization total_tons: 169720
产量提升: +5600 t (+3.41%)
完成趟数: 1952 -> 2018，增加 66 趟
总排队: 4465.733 min -> 2267.133 min，下降 49.23%
卸载排队: 0 -> 0，卸载点按可并行卸载建模
换电排队: 1597.478 min -> 1072.047 min，下降 525.431 min
低 SOC 风险: 15 -> 0
```

## 分层策略升级实验

新增分层实验命令：

```powershell
py real_mine_reconstruction/scripts/14_run_strategy_layer_experiments.py
py real_mine_reconstruction/scripts/15_tune_strategy_weights.py
py real_mine_reconstruction/scripts/16_alns_parameter_search.py
py real_mine_reconstruction/scripts/17_task_chain_alns.py
py real_mine_reconstruction/scripts/18_rolling_window_task_chain_alns.py
py real_mine_reconstruction/scripts/19_centralized_auction_assignment.py
py real_mine_reconstruction/scripts/20_tune_ortools_objective.py
py real_mine_reconstruction/scripts/21_safety_constrained_objective_search.py
```

输出文档：

```text
real_mine_reconstruction/docs/layer0_baseline_conclusion.md
real_mine_reconstruction/docs/layer1_mpc_conclusion.md
real_mine_reconstruction/docs/layer2_auction_conclusion.md
real_mine_reconstruction/docs/layer3_alns_conclusion.md
real_mine_reconstruction/docs/layer4_task_chain_alns_conclusion.md
real_mine_reconstruction/docs/layer5_rolling_window_task_chain_alns_conclusion.md
real_mine_reconstruction/docs/layer6_centralized_auction_conclusion.md
real_mine_reconstruction/docs/layer7_objective_tuning_conclusion.md
real_mine_reconstruction/docs/layer8_safety_constrained_objective_conclusion.md
real_mine_reconstruction/docs/strategy_layer_experiment_report.md
real_mine_reconstruction/docs/strategy_weight_tuning_report.md
```

Layer 3 当前是 ALNS 风格参数邻域搜索，不是完整任务链 ALNS。它输出：

```text
real_mine_reconstruction/outputs/layer3_alns_parameter_search.json
```

完整任务链 ALNS 原型输出：

```text
real_mine_reconstruction/outputs/layer4_task_chain_alns.json
```

滚动窗口任务链 ALNS 输出：

```text
real_mine_reconstruction/outputs/layer5_rolling_window_task_chain_alns.json
```

集中式拍卖/任务分配输出：

```text
real_mine_reconstruction/outputs/layer6_centralized_auction_assignment.json
```

OR-Tools 目标函数重标定输出：

```text
real_mine_reconstruction/outputs/layer7_objective_tuning.json
real_mine_reconstruction/configs/layer7_best_objective.json
real_mine_reconstruction/configs/layer7_best_score_objective.json
real_mine_reconstruction/outputs/layer8_safety_constrained_objective.json
real_mine_reconstruction/configs/layer8_best_safe_objective.json
```

注意：当前模型已按现场补充信息修改为“卸载点可多车并行卸载，无卸载服务台容量限制”，因此 `dump_queue_min = 0`。这一约束变化会显著提高 Basic、Rolling 和 OR-Tools 的产量，旧的卸载排队结果不再作为当前结论使用。

Layer 7 当前评分/产量优先配置为 `larger_batch`：

```text
50车 total_tons: 173620
相对 Rolling: +3900 t (+2.30%)
相对 Basic: +9500 t (+5.79%)
truck_queue_min: 3183.483 min
swap_queue_min: 2361.253 min
low_soc_events: 1
```

若把低 SOC 风险作为硬约束，使用 `production_safe`：

```text
50车 total_tons: 171480
相对 Rolling: +1760 t (+1.04%)
相对 Basic: +7360 t (+4.48%)
truck_queue_min: 2249.844 min
swap_queue_min: 1247.035 min
low_soc_events: 0
```

Layer 8 在 `larger_batch` 附近继续做安全约束局部搜索，当前推荐 `middle_batch_safe46`：

```text
50车 total_tons: 173460
相对 Rolling: +3740 t (+2.20%)
相对 Basic: +9340 t (+5.69%)
truck_queue_min: 2399.467 min
swap_queue_min: 1476.628 min
low_soc_events: 0
```

这个配置只比产量优先的 `larger_batch` 少 160 t，但把低 SOC 风险从 1 降到 0，因此当前更适合作为默认安全配置。

当前集中式拍卖清算器优先使用本机已安装的 `OR-Tools`：

```text
ortools.graph.python.min_cost_flow.SimpleMinCostFlow
```

实现方式是：每个调度批次先为车辆生成运输/换电候选 bid，再按成本做 Top-K 裁剪，最后构造 `source -> vehicles -> task_slots -> sink` 的最小费用流网络求车辆-任务分配。过大的批次按 `MAX_BATCH_SIZE` 拆分，避免单次清算规模过大。若 OR-Tools 不可用，脚本会回退到 SciPy Hungarian，再回退到纯 Python 清算器。

当前环境检测结果：

```text
CPU: 12 logical cores
SciPy: available
OR-Tools: available
NetworkX: available
PyTorch: available, CPU build only
CUDA/GPU: unavailable
Numba/CuPy: not installed
NumPy: pinned to 2.2.6 for SciPy compatibility
```

因此当前可直接利用的是 OR-Tools/SciPy 的底层优化例程和 CPU 批处理；GPU 在这台环境下不能加速。第 6 层脚本优先用 `ProcessPoolExecutor` 并行执行 20/50 车等独立算例；如果当前运行环境禁止 Windows multiprocessing pipe，会自动回退到 `ThreadPoolExecutor`。单个离散事件仿真内部仍保持串行，因为车辆状态、排队状态和电池状态存在时间递推依赖。若后续要做更严格的 VRP 或 MILP，可再接入商业 MILP 求解器，或把第 6 层清算器扩展为显式容量网络模型。

注意：这是 20 车小规模算例，用于证明模型闭合、可运行、可比较；不是最终现场效果结论。正式证明还需要历史回放验证、fallback 敏感性分析和生产计划约束。

## 2026-07-20 新增 GPS 数据更新

已把 `gps_data(1)/gps_data` 与 `gps_data(1)/批量下载-车辆数据6.14-7.8等10个文件/车辆数据6.14-7.8`
合并去重，按原流程重新完成轨迹匹配、任务类型推断、分路段速度/电耗校准和完整模型表构建。合并后覆盖
2026-06-08 至 2026-07-07，共 13,998 个任务、22,861,557 个 GPS 点；移动点匹配率为 89.52%，
有 GPS 样本达到建模门槛的道路段由 2,042 增至 2,800 段，至少被匹配一次的道路段为
3,353/5,710 段（58.72%）。

当前建模入口表仍为：

```text
outputs/complete_energy_model_table.json
```

该表保持 45,680 行，覆盖 5,710 个路段、双向、`dn145/dn105` 两种车型和空载/重载两种载重状态；
GPS 直接校准行由 6,046 增至 12,866。GPS 观测拓扑保存在
`outputs/gps_observed_topology.json`。资源文件中 4 处断开的 successor 候选均未获得 GPS 转移验证，
因此没有把它们强行接入模拟路网。

同一组 20 个随机种子的 Layer 对比、完整指标和限制说明见：

```text
docs/gps_update_20260720_comparison.md
outputs/gps_update_20260720/gps_update_comparison.json
outputs/gps_update_20260720/新增GPS数据与Layer模拟对比.xlsx
```

## 随机事件压力测试

仿真器支持配对的车辆临时故障、挖机停机和换电站停机事件。正式压力测试使用 100 车、
4 档风险、每档 20 个配对重复，对比 Rolling、0.050-min fixed MCF、Layer11 和 Layer12，
共 320 次运行：

```text
python scripts/42_run_random_event_stress_test.py --truck-count 100 --replicates 20
```

结果与论文使用边界见：

```text
outputs/layer12_random_event_stress_test.json
docs/layer12_random_event_stress_test.md
```

## DR-SS-AMBC 升级（脚本 51-57）

- `51_probe_policy_family_headroom.py` — 策略族上限探测（Table-8 种子）。
- `52_train_robust_layer12.py` — DR-SS-AMBC 训练（因果 ETA + 上下文 MLP +
  成本塑形 [+ 上下文窗口 v3]，混合工况鲁棒目标）。
- `53_confirm_robust_layer12.py` — 行为活性门控 + 20 种子配对确认（逐运行审计）。
- `54_ablate_robust_layer12.py` — 模块消融（oracle gap / 塑形开关）。
- `55_rerun_table8_robust.py` — Table-8 压力重跑（含 fixed 0.430 对照）。
- `56_explore_mcf_objective_robust.py` — 共享 MCF 权重鲁棒重调探索（未保留）。
- `57_basic_rule_table8_rerun.py` — Basic 规则在 Table-8 种子上的当前代码重跑。

新策略注册名 `layer12_robust`；部署配置
`configs/layer12_robust_trained_v2.json`；方法与结论见
`docs/layer12_robust_dr_ss_ambc.md`。

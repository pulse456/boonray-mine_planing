# Layer11 渐进式重构后的调度研究平台

## 1. 模块边界

新内核不再用 Layer 编号表示软件结构：

```text
ExperimentRunner
  ├─ ScenarioConfig / common random seeds
  ├─ SmallScaleSimulator (heapq DES)
  │    ├─ EventPool
  │    ├─ vehicle/resource state and reservations
  │    ├─ RealRouteNetwork -> EnergyModel
  │    └─ KPI audit
  └─ Dispatcher
       ├─ rule policies
       └─ CentralizedMinCostFlowDispatcher
            └─ CentralizedDispatchConfig
```

- `src/simulator.py` 只维护时间推进、车辆状态、资源服务、SOC、预留和 KPI。
- `src/dispatch_contract.py` 定义不可变快照、请求、动作、动作掩码、验证器和 RL 预留契约。
- `src/centralized_dispatcher.py` 是原 Layer11 的在线最小费用流调度器；所有权重均由构造配置注入。
- `src/experiment_runner.py` 统一策略选择、种子、配置哈希、结果版本、配对统计和验收。
- `src/cp_sat_benchmark.py` 提供 5–15 分钟小窗口最优性基准，不改变在线调度接口。

旧的 `13_*.py` 和 `19_*.py` 文件保留为薄兼容入口，因此原命令和关键 JSON 字段仍可使用。新的研究结果使用
`experiment-result.v2`，不得覆盖旧论文结果。

## 2. 正常场景契约

默认 `normal-v2` 场景采用：

- 正常设备、确定性道路查表、卸载点无限并行；
- 挖机装载时间在开始装载时按 90%/100%/110% 三角分布抽样一次；
- 场景、初始 SOC、装载波动使用独立随机流；策略间按种子配对；
- 2.1 分钟集中式异步微批，车辆等待单列为 `dispatch_hold_min`；
- 运输动作进行“空载到挖机—重载到卸载点—卸载后安全到换电站或停车场”的全链检查；
- 来不及完成任务并回场时只允许换电、回场或等待；班末不要求满电；
- 低 SOC、不可达、未回场、时间线重叠和时间闭合误差在正式实验中必须为零。

`legacy-v1` 仅用于核对旧结果，关闭新增随机波动和硬约束，不应作为新论文实验场景。

## 3. 运行与复现

冻结兼容基线：

```powershell
py real_mine_reconstruction/scripts/33_freeze_legacy_baselines.py
```

运行单次正常场景：

```powershell
py real_mine_reconstruction/scripts/32_run_refactored_experiment.py `
  --truck-count 100 --seeds 1 `
  --policies rolling layer11_refined `
  --include-events
```

运行 20 个配对种子：

```powershell
py real_mine_reconstruction/scripts/32_run_refactored_experiment.py `
  --truck-count 100 --seeds 20 --seed-start 20260708 `
  --policies rolling layer11_refined `
  --output outputs/refactored_normal_100_paired20.json
```

每次运行输出：

- 场景与调度配置哈希；
- 总运量及装载、换电、总排队与微批等待；
- 调度调用次数、P50/P95 耗时、候选/可行动作统计；
- GPS 校准、推断、公式回退的实际行驶距离和占比；
- 硬约束、班末回场、时间线重叠和闭合审计；
- 配对差值及 95% 置信区间。

结构化事件日志可用 `--include-events` 嵌入结果；批量配对实验默认省略完整事件明细以控制文件体积，
但始终保留事件计数和全部 KPI 审计字段。

100 车、20 个配对种子的正式验收结果见
`docs/refactored_normal_100_acceptance.md`。

## 5. Layer12 自适应微批

Layer12保留Layer11的车辆—任务最小费用流，但把固定微批窗口改为机会成本驱动的提前清算：

- 下一车辆加入批次造成的边际 `dispatch_hold`；
- 当前挖机和换电站资源压力；
- 批内低SOC车辆紧迫度；
- 班末剩余可行时间；

共同决定是否继续等待。固定2.1分钟仅作为最大窗口，因此Layer12不会扩大Layer11的最坏等待
上界。实现位于 `OpportunityCostAdaptiveBatchDispatcher`，配置为
`configs/layer12_adaptive_microbatch.json`。

```powershell
py real_mine_reconstruction/scripts/35_screen_layer12_adaptive_batch.py
py real_mine_reconstruction/scripts/34_run_layer12_validation.py
py real_mine_reconstruction/scripts/36_ablate_layer12_components.py
```

创新点提炼、数学定义和论文措辞见
`docs/thesis_innovations_and_layer12.md`。

## 4. 配置搜索与后续算法

离线搜索只生成 `CentralizedDispatchConfig`，不修改模块级变量。候选按以下顺序比较：

1. 硬约束违规最少；
2. 总运量最高；
3. 总排队最低；
4. 换电排队最低。

`RLObservationAdapter` 只提供 `observe(snapshot)`、稳定动作编码和动作掩码；当前代码不依赖
Gymnasium 或 PPO。后续自适应微批、CP-SAT 滚动窗口、道路容量和故障模型必须继续实现同一
Dispatcher 契约，并先通过正常场景验收。

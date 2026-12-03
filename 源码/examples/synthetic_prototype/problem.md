# 无人电动矿卡调度优化问题定义与仿真方案

## 1. 研究目标

研究对象是一个露天矿无人电动矿卡系统。系统包含约 100 辆无人电动矿卡、10 台挖机、5 个换电站、1 个排土场、1 个固定卸煤点，以及连接这些设施的矿区道路网络。

核心目标是在一个工作班次内最大化有效运输产出。默认班次长度设为 21 小时。

主目标：最大化煤矿与渣土运输量。若暂时没有价格或优先级数据，先取煤矿、渣土权重相同。

辅助目标：最小化矿卡排队时间、挖机空闲时间、换电站等待时间、低电量风险次数。

这两个目标可能冲突。例如，为保证挖机连续工作，可能让矿卡在挖机前排队；为降低车辆排队，可能牺牲部分挖机利用率。因此建议采用分层目标：

1. 第一优先级：最大化 21 小时内煤矿和渣土有效运输量。
2. 第二优先级：在产量相近时，最小化总排队时间和换电拥堵。
3. 第三优先级：均衡设备利用率、减少极端低电量和站点过载风险。

## 2. 系统对象与默认参数

### 2.1 矿卡

默认先考虑单一车型，后续可扩展为多车型。

| 参数 | 默认值 | 说明 |
|---|---:|---|
| 矿卡数量 | 100 | 可按车队、任务类型拆分 |
| 电池容量 | 100% SOC | 初版仿真归一化 |
| 满载载重 | 90 t | 需用真实车型校准 |
| 最低安全 SOC | 15% | 不能派发无法完成的任务 |
| 强制换电阈值 | 30% | basic rule |
| 预防换电阈值 | 40% | basic rule |

车辆状态集合包括：空闲、去挖机、排队装车、装车、去排土场、排队卸渣、卸渣、去卸煤点、卸煤、去换电站、排队换电、换电、出站。

车辆决策包括：下一趟任务类型、选择哪台挖机、选择哪条路径、是否现在换电、选择哪个换电站。

### 2.2 挖机

默认 10 台挖机，每台挖机可生产煤矿或渣土，位置随时间缓慢移动。

| 参数 | 默认值 | 说明 |
|---|---:|---|
| 挖机数量 | 10 | 可分煤矿/渣土采区 |
| 单车装载时间 | 4 min | 需要现场数据校准 |
| 挖机移动频率 | 每 2 h 更新一次 | 初始仿真简化 |
| 挖机移动距离 | 20-80 m | 对应 GIS 网格上的邻近点 |

一台挖机同一时刻只能服务一辆车，其余车辆排队。

### 2.3 卸载点

系统包含 1 个排土场和 1 个固定卸煤点。排土场位置会缓慢变化，卸煤点固定不变。

| 卸载对象 | 默认值 |
|---|---:|
| 排土场卸载 | 2 min |
| 卸煤点卸载 | 3 min |

如果实际存在地磅、破碎站、料仓、道路交汇口等瓶颈，需要加入卸载服务台数量和容量约束。

### 2.4 换电站

默认 5 个换电站，每站覆盖约 20 辆车，但车辆可跨站换电。站点分配和车辆管辖区存在优化空间。

| 参数 | 默认值 | 说明 |
|---|---:|---|
| 换电站数量 | 5 | 可优化位置和管辖区 |
| 每站电池数 | 5 块 | 站内可用/充电/满电电池库存 |
| 进站时间 | 2.5 min | 排队后进入换电流程 |
| 机械换电时间 | 4 min | 初版假设每站 1 个服务台 |
| 出站时间 | 2.5 min | 完成后离站 |
| 单车总占用 | 9 min | 无排队时 2.5+4+2.5 |
| 充电倍率 | 1C | 空电到满电约 1 h |
| 并行满功率充电块数 | 默认 3 | 受站点总功率限制，待验证 |

如果两辆车同时到站，且站内只有一个换电服务位，第二辆车需要等待第一辆机械换电完成。近似总完成时间为 2.5+4+4+2.5=13 min；更多车辆按 FCFS 或调度优先级排队。

待调研验证点：每站是否只有一个换电工位；5 块电池是否都可同时以 1C 充电；站点总功率上限；换下电池的 SOC 分布和最低可再用 SOC。

## 3. 路网与 GIS/地块建模

建议采用两层空间模型：

1. 图模型：道路、路口、挖机、换电站、排土场、卸煤点抽象为节点和边，用于路径搜索与调度。
2. 地块模型：道路边由若干地块或栅格组成，每个地块根据车型、载重、方向、坡度、路况输出通行时间和耗电量。

你设想的“地块-车型-载重-方向 -> 通过时间/耗电量”系统可以直接作为仿真和优化的底层接口：

```text
(time, energy) = F(cell_id, truck_type, payload_state, direction, road_condition)
```

地块大小建议：

| 场景 | 建议边长 | 理由 |
|---|---:|---|
| 早期原型 | 50 m | 建模快，路网规模可控 |
| 有较好 GIS/坡度/路况数据 | 20-30 m | 能表达坡度和转弯差异 |
| 精细能耗校准 | 10 m | 更接近车端轨迹，但计算量明显增加 |

建议先用 30 m 或 50 m。对于近实时调度，不建议一开始用过细网格，否则路径和滚动优化计算量会很大。可以把连续多个属性相近的地块合并成道路边。

## 4. Basic Rule 基准策略

当前规则可整理为以下可执行版本：

1. 若车辆当前 SOC < 30%，强制去换电。
2. 若 30% <= SOC < 40%，进入预防换电判断：
   - 若推荐换电站等待车辆数 <= 2，则去换电。
   - 若等待车辆数 > 2，且车辆 SOC 足以安全完成下一趟任务并到达某个换电站，则允许再跑一趟。
   - 若不足以安全完成下一趟任务并到站，则仍然去换电。
3. 若 SOC >= 40%，优先执行运输任务。

需要补充一个安全约束，否则 basic rule 可能派出无法回站的车辆：

```text
SOC_now - energy(next_trip) - energy(to_nearest_swap_after_trip) >= reserve_soc
```

默认 reserve_soc = 15%。

## 5. 数学抽象与约束

集合：

- I：矿卡集合，|I|=100
- E：挖机集合，|E|=10
- B：换电站集合，|B|=5
- R：道路边集合
- N：道路节点集合
- K={coal, spoil}：任务类型集合
- T：离散时间集合，例如每 1 min 一个决策步

核心决策变量：

- x[i,e,k,t]：车辆 i 在时间 t 是否被派往挖机 e 执行任务 k
- y[i,b,t]：车辆 i 是否被派往换电站 b
- p[i,r,t]：车辆 i 是否经过道路边 r
- soc[i,t]：车辆 SOC
- battery[b,m,t]：换电站 b 第 m 块电池状态

目标函数建议采用词典序或加权多目标：

```text
第一阶段：maximize total_payload_completed
第二阶段：minimize truck_queue + excavator_idle + swap_queue + low_soc_risk
```

关键约束：

1. 任务唯一性：同一车辆同一时刻只能执行一个动作。
2. 状态连续性：车辆状态由上一状态、动作和事件共同决定。
3. SOC 更新：SOC 随路径、载重、车型和换电事件变化。
4. SOC 安全：SOC 不低于最低安全阈值。
5. 任务可达：派车前必须保证完成任务后仍可到达某个换电站。
6. 挖机服务能力：一台挖机同一时刻只能装一辆车。
7. 卸载点服务能力：排土场、卸煤点存在服务能力上限。
8. 换电服务台能力：每个换电站同时服务车辆数不超过换电工位数。
9. 满电电池库存：开始换电时站内必须有可用满电电池。
10. 充电功率约束：同时 1C 充电的电池数不超过站点功率能力。
11. 道路容量约束：若有窄路、会车限制、交叉口规则，需要约束道路上的同时车辆数。

换电站功率约束可以先用近似形式：

```text
number_of_batteries_charging_at_1C[station, t] <= charge_parallel_limit[station]
```

默认 charge_parallel_limit=3，但这是待现场调研验证点。

## 6. 推荐求解框架

这是近实时动态调度问题，精确解很难。推荐采用“滚动时域优化 + 离散事件仿真 + 快速启发式/元启发式”的架构。

每隔 1-5 分钟触发一次调度：

1. 读取当前系统状态：车辆位置、SOC、载重、任务状态、队列、挖机状态、站点电池库存。
2. 预测未来 30-90 分钟：挖机产能、道路时间、站点队列、车辆到达。
3. 生成候选动作：去哪个挖机、执行煤/渣土、去哪一站换电。
4. 用快速仿真评估候选方案。
5. 执行最近一个动作或短时间动作序列。
6. 下一个调度周期重新优化。

### 方法 A：规则增强 + 滚动仿真评分

对每辆可决策车辆枚举候选挖机、任务和换电站。评分函数：

```text
Score = expected_payload
      - cycle_time_penalty
      - queue_time_penalty
      - low_soc_risk_penalty
      - station_congestion_penalty
      - excavator_idle_penalty
```

优点是速度快、可解释、容易和 basic rule 对比，适合作为第一版工程方法。

### 方法 B：MPC + 大邻域搜索 LNS

把未来 60 分钟作为滚动窗口，初始解由启发式生成，再用大邻域搜索改进：

1. 固定大部分车辆决策。
2. 每轮释放 10-30 辆关键车辆，例如低 SOC、等待时间长、临近拥堵站点的车。
3. 对释放车辆重新分配任务和换电站。
4. 用快速仿真评估产量和排队时间。
5. 接受改进解，或用模拟退火接受少量劣解避免局部最优。

该方法比 MILP 更适合近实时，也比纯规则更容易显著超过 basic rule。

### 方法 C：强化学习/模仿学习

当仿真环境和历史数据成熟后，可尝试 RL。建议不要一开始让 RL 直接控制全部车辆，而是：

1. 用规则和 LNS 生成高质量样本。
2. 训练策略网络做候选排序。
3. 在线仍用安全规则和仿真校验兜底。

## 7. 数据导入与验证方案

必须数据：

1. 车辆 GPS/轨迹、速度、SOC、载重、状态。
2. 挖机位置、装车开始/结束时间、产量、停机记录。
3. 换电站到达、排队、进站、换电、出站时间。
4. 电池库存、换下 SOC、充电开始/结束、充电功率。
5. 道路 GIS、坡度、路况、限速、方向限制。
6. 煤矿/渣土任务完成记录。

建议数据表：

- truck_events.csv：time, truck_id, event, node_id, soc, payload, task_type
- road_segments.csv：from_node, to_node, distance_m, grade, roughness, speed_empty, speed_loaded, energy_empty, energy_loaded
- excavators.csv：time, excavator_id, node_id, material_type, loading_time_min, available
- swap_station_events.csv：time, station_id, event, truck_id, battery_id, battery_soc
- battery_events.csv：time, station_id, battery_id, soc, charging_power_kw, status

仿真校准指标：单趟循环时间误差、路段通行时间误差、SOC 消耗误差、挖机排队时间误差、换电站排队时间误差、每小时产量误差。

建议验收标准：单趟循环时间 MAPE < 10%-15%；班次总产量误差 < 5%-10%；换电站平均等待时间误差 < 15%。

优化效果证明：用同一批历史初始状态和扰动场景，对比 Basic Rule、增强规则、MPC+LNS。评估 21 小时总运输量、煤/渣土分别运输量、车辆利用率、挖机空闲、车辆排队、换电站平均和 95 分位等待、低 SOC 风险、站点负载均衡。

## 8. 已创建的仿真原型

本仓库新增 `mine_simulation.html`，可直接用浏览器打开。它包含：100 辆矿卡、10 台挖机、5 个换电站、1 个排土场、1 个卸煤点、固定道路网络、车辆 SOC、装载、卸载、换电排队、Basic Rule 与增强策略、产量和排队 KPI。

该原型不是最终精确仿真器，而是用于确认系统逻辑、状态转换、可视化和指标口径。下一步应把路段通行时间/能耗替换为真实 GIS 地块查询结果。

## 9. 参考论文与资料

1. OpenMines: A Light and Comprehensive Mining Simulation Environment for Truck Dispatching, 2024. https://arxiv.org/abs/2404.00622
2. Mining-Gym: A Configurable RL Benchmarking Environment for Truck Dispatch Scheduling, 2025. https://arxiv.org/abs/2503.19195
3. Reinforcement Learning with Curriculum-inspired Adaptive Direct Policy Guidance for Truck Dispatching, 2025. https://arxiv.org/abs/2502.20845
4. Scheduling of EV Battery Swapping, I: Centralized Solution, 2016. https://arxiv.org/abs/1611.07943
5. Scheduling of EV Battery Swapping, II: Distributed Solutions, 2016. https://arxiv.org/abs/1611.10296
6. Adaptive Strategies for The Open-Pit Mine Optimal Scheduling Problem, 2017. https://arxiv.org/abs/1706.08264
7. On the Use of Evolutionary Optimization for the Dynamic Chance Constrained Open-Pit Mine Scheduling Problem, 2026. https://arxiv.org/abs/2604.13385
8. Bi-Objective Evolutionary Optimization for Large-Scale Open Pit Mine Scheduling Problem under Uncertainty with Chance Constraints, 2025. https://arxiv.org/abs/2511.08275

建议关键词：Discrete Event Simulation、Rolling Horizon Optimization、Model Predictive Control、Large Neighborhood Search、Tabu Search、Genetic Algorithm、NSGA-II、Ant Colony Optimization、Reinforcement Learning、Queueing Network、Battery Swapping Scheduling。

## 10. 当前缺失条件与临时假设

| 缺失条件 | 临时假设 | 后续需要验证 |
|---|---|---|
| 真实道路网络 | 使用固定抽象路网 | GIS 路网、坡度、道路等级 |
| 车型参数 | 单一车型，90 t | 车型、电池容量、能耗曲线 |
| 挖机产能 | 装车 4 min/车 | 挖机型号、物料、自动化影响 |
| 卸载能力 | 排土 2 min，卸煤 3 min | 是否存在破碎站/料仓/排土拥堵 |
| 换电服务台 | 每站 1 个 | 是否可并行换电 |
| 站内电池 | 每站 5 块 | 初始满电数量、备用电池策略 |
| 充电功率 | 默认 3 块并行 1C | 站点总功率和充电曲线 |
| 道路拥堵 | 暂不限制道路容量 | 会车、窄路、交叉口规则 |
| 挖机移动 | 每 2 小时小幅移动 | 真实采掘推进计划 |
| 任务优先级 | 煤/渣土权重相同 | 生产计划、煤质、剥采比要求 |

下一步建议先做三件事：

1. 用 1-3 天历史数据校准仿真，让 basic rule 的产量和排队时间接近真实。
2. 把“地块-方向-载重-车型”的通行时间/能耗接口接入路网。
3. 在仿真上比较 basic rule、增强规则、MPC+LNS 三套策略，输出 21 小时班次 KPI 对比。

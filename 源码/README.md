# 无人电动矿卡 GIS 仿真原型

> 论文结果更新（2026-07-14）：Layer 9/10/11 原单场景结果存在集中式批处理提前调度导致的 KPI 时间重叠，已完成修正。论文最终定量结论应使用 `real_mine_reconstruction/docs/kpi_accounting_and_thesis_validation.md`、`real_mine_reconstruction/docs/loading_assignment_weight_refinement.md` 和对应实验 JSON；下文旧分层数值仅保留为开发过程记录。

## 运行方式

本机 Python 命令使用 Windows 启动器 `py`：

```powershell
py -m src.run_pipeline
py -m src.server --port 8001
```

打开：

```text
http://127.0.0.1:8001/web/index.html
```

## 文件结构

```text
src/
  energy_model.py        # 速度/能耗查询接口，未来接入真实数据优先替换这里
  mine_model.py          # GIS 网格、道路切段、设施、车辆场景生成
  dispatch_policies.py   # basic rule 和增强调度策略
  simulator.py           # 离散时间仿真器，处理车辆、排队、换电、班末返回停车场
  run_pipeline.py        # 生成 scenario.json 并运行 basic/smart 仿真

data/
  scenario.json          # 场景、地块、道路段、速度图层
  simulation_basic.json  # Basic Rule 仿真轨迹和 KPI
  simulation_smart.json  # 增强规则仿真轨迹和 KPI

web/
  index.html             # GIS 风格可视化入口
  app.js                 # 地块、速度图层、车辆轨迹绘制
  style.css              # 页面样式
```

## 当前默认设定

- 网格地块：30 m。
- 道路切段：约 30 m 一段。
- 车型：`dn145` 60 辆，载重 100 t；`dn105` 40 辆，载重 60 t。
- 车辆初始状态：100 辆车满电从停车场出发。
- 班次：21 小时，最后 60 分钟停止派新运输任务并进入收车逻辑。
- 班末：车辆换满电后返回停车场；仿真会继续收车阶段直到 100/100 返回。
- 换电站：5 个站，每站 5 块电池、1 个换电工位、最多 3 块电池并行 1C 充电。

## 替换真实速度/能耗数据

只需要保持 `src/energy_model.py` 的主接口不变：

```python
query_speed_energy(truck_type, payload, segment, direction)
```

返回字段保持：

```text
speed_kmh, travel_time_min, energy_kwh, soc_delta_pct
```

后续可以把当前经验公式替换为：

- 查表：cell_id + truck_type + payload + direction。
- 回归模型：坡度、曲率、路况、载重、速度限制输入模型。
- 真实轨迹校准模型：用 GPS/SOC/载重历史数据反推。

## 参数配置

统一配置文件：

```text
data/simulation_config.json
```

页面底部“仿真参数设置”可以修改：

- basic rule：强制换电 SOC、预防换电 SOC、安全保留 SOC、队列阈值。
- 换电流程：进站、机械换电、出站时间。
- 换电站能力：电池数量、初始满电池、并行 1C 充电数量。
- 总仿真时间、额外收车仿真时间、装车时间、班末停止派新任务时间。

点击“仅保存”会写回配置文件；点击“保存并重新仿真”会重新生成 `scenario.json`、`simulation_basic.json`、`simulation_smart.json` 并刷新页面。

## 状态统计说明

页面当前状态现在拆成：路上行驶、装/卸/换电、排队车辆、停车场、待派/空闲、其他状态、状态合计。状态合计应等于 100。

默认总仿真时间为 1260 分钟，也就是 21 小时。`额外收车仿真 min` 默认为 0；如果设为大于 0，时间轴会显示 21 小时之后的回场补能过程。

排队车辆很多不是车辆消失，而是当前参数下系统瓶颈明显：100 辆车同时服务 10 台挖机和 5 个单工位换电站，且 basic/smart 策略还比较简单，容易把车辆集中派到局部队列。后续优化目标之一就是降低这些队列，同时不能牺牲 21 小时总产量。

## 真实矿山重建与100车优化

真实路网、GPS校准、策略对比和滚动优化升级放在：

```text
real_mine_reconstruction/
```

启动真实矿山可视化：

```powershell
py -m src.server --port 8002
```

打开：

```text
http://127.0.0.1:8002/real_mine_reconstruction/web/index.html
```

运行100车策略对比：

```powershell
py real_mine_reconstruction\scripts\22_run_100_truck_policy_comparison.py
```

运行100车安全约束搜索，也就是 Layer 9：

```powershell
py real_mine_reconstruction\scripts\23_tune_100_truck_safety.py
```

Layer 9 当前最佳配置为 `safe55_guard`。在卸载点可多车并行卸载的约束下，100车、21小时结果为：

```text
总运量：218,660 t
完成趟次：2,599
总排队：49,561.983 min
换电排队：16,281.694 min
低 SOC 事件：0
```

相对 Basic Rule：总运量 +9,400 t / +4.49%，低 SOC 事件 71 -> 0。

相对 Rolling Optimization：总运量 +5,480 t / +2.57%，低 SOC 事件保持 0。

相对上一版 OR-Tools 安全优先：总运量 +240 t / +0.11%，低 SOC 事件 7 -> 0。

主要输出文件：

```text
real_mine_reconstruction\outputs\layer9_100_truck_safety_constrained.json
real_mine_reconstruction\configs\layer9_best_100_truck_safe_objective.json
real_mine_reconstruction\docs\layer9_100_truck_safety_constrained_conclusion.md
```

## Layer 10 机器学习辅助搜索

Layer 10 把调度目标函数参数视为可学习策略，采用 surrogate-assisted CEM：

- 用 Layer 9 的100车候选结果作为初始训练样本。
- 用 ridge surrogate 预测参数组合的安全奖励。
- 采样高预测值候选并回到真实仿真器验证。
- 新增可学习特征 `payload_reward_weight`，让模型自动决定是否优先高载重 `dn145` 车辆获得运输任务。

运行：

```powershell
py real_mine_reconstruction\scripts\24_ml_cem_policy_search.py
```

当前最佳 ML 配置为 `ml_g0_02`：

```text
总运量：219,180 t
完成趟次：2,599
总排队：49,178.034 min
换电排队：14,830.219 min
低 SOC 事件：0
```

相对 Layer 9 `safe55_guard`：总运量 +520 t / +0.24%，总排队 -383.949 min，换电排队 -1,451.475 min，低 SOC 保持 0。

相对 Basic Rule：总运量 +9,920 t / +4.74%，低 SOC 事件 71 -> 0。

相对 Rolling Optimization：总运量 +6,000 t / +2.81%，低 SOC 保持 0。

主要输出文件：

```text
real_mine_reconstruction\outputs\layer10_ml_policy_search.json
real_mine_reconstruction\configs\layer10_best_ml_policy_objective.json
real_mine_reconstruction\docs\layer10_ml_policy_search_conclusion.md
```

## Layer 11 顶刊方法启发的混合优化

Layer 11 在 Layer 10 基础上继续升级，方法组合来自仿真优化、Cross-Entropy Method 和 ALNS/大邻域搜索思想：

- surrogate trust region：用已评估仿真样本训练代理模型，只把计算预算投给高潜力区域。
- cross-entropy elite refinement：围绕精英样本更新采样分布。
- large-neighborhood perturbation：成组扰动批窗口、候选集、SOC阈值、换电站权重、载重奖励等参数。

运行：

```powershell
py real_mine_reconstruction\scripts\25_literature_hybrid_refinement.py
```

当前最高产量配置为 `l11_batch_13`：

```text
总运量：219,220 t
完成趟次：2,599
总排队：49,333.954 min
换电排队：14,801.615 min
低 SOC 事件：0
```

相对 Layer 10 `ml_g0_02`：总运量 +40 t / +0.02%，低 SOC 保持 0。

相对 Layer 9 `safe55_guard`：总运量 +560 t / +0.26%，低 SOC 保持 0。

如果目标更偏向“排队更短”而不是“产量最高”，可以看 `l11_batch_12`：总运量 219,180 t，低 SOC 0，总排队 48,995.863 min，换电排队 13,568.950 min。

主要输出文件：

```text
real_mine_reconstruction\outputs\layer11_literature_hybrid_refinement.json
real_mine_reconstruction\configs\layer11_best_literature_hybrid_objective.json
real_mine_reconstruction\docs\layer11_literature_hybrid_refinement_conclusion.md
```


# 无人电动矿卡调度优化项目交接说明

> 2026-07-14 论文验证更新：已修正集中式批处理提前调度造成的 KPI 时间重叠。原 Layer 9/10/11 单场景绝对数值仅作开发记录；当前论文结果以 `real_mine_reconstruction/docs/kpi_accounting_and_thesis_validation.md`、`docs/loading_assignment_weight_refinement.md` 及对应实验 JSON 为准。当前推荐配置为 `configs/layer11_refined_loading_objective.json`。

## 当前完成情况

本项目已经完成两条线：

1. 简化 GIS 仿真原型
   - 路径：`src/`、`data/`、`web/`
   - 内容：网格矿山、道路切段、速度/能耗查询接口、Basic Rule 与增强规则、HTML 可视化。

2. 真实矿山重建与调度优化
   - 路径：`real_mine_reconstruction/`
   - 内容：基于 GPS 与资源文件抽取真实路网、设施、道路速度/能耗表、仿真器、Basic/Rolling/OR-Tools/ML/混合优化策略。

关键结果，均为 100 车、21 小时、卸载点可多车并行卸载：

| 策略 | 总运量 | 趟次 | 总排队 | 换电排队 | 低 SOC |
|---|---:|---:|---:|---:|---:|
| Basic Rule | 209,260 t | 2,473 | 51,679 min | 16,558 min | 71 |
| Rolling Optimization | 213,180 t | 2,531 | 49,562 min | 35,564 min | 0 |
| Layer 9 `safe55_guard` | 218,660 t | 2,599 | 49,562 min | 16,282 min | 0 |
| Layer 10 `ml_g0_02` | 219,180 t | 2,599 | 49,178 min | 14,830 min | 0 |
| Layer 11 `l11_batch_13` | 219,220 t | 2,599 | 49,334 min | 14,802 min | 0 |

当前最高产量配置是 Layer 11 `l11_batch_13`。

如果更重视排队而不是最高产量，可参考 `l11_batch_12`：219,180 t、总排队 48,995.863 min、换电排队 13,568.950 min、低 SOC 为 0。

## 关键设计思路

1. 真实路网驱动
   - 车辆不是在展示层随便移动，而是基于真实路网节点和路段进行路径规划。
   - 路段速度/能耗来自 `complete_energy_model_table.json` 一类表，未来可替换为真实能耗模型。

2. 离散事件仿真
   - 车辆事件包括派车、空载行驶、装车排队、装车、重载行驶、卸载、换电排队、换电。
   - 卸载点按现场补充信息建模为可多车并行卸载，因此卸载点不是当前瓶颈。

3. Basic Rule 与优化策略可对比
   - Basic Rule 保留为基准。
   - Rolling Optimization 代表近实时滚动规则。
   - OR-Tools 层使用集中式拍卖/任务分配模型。

4. 安全约束优先
   - 低 SOC 事件被视为硬风险。
   - Layer 9 起加入换电到站 SOC 安全惩罚，避免低电车辆选择过远换电站。

5. 机器学习与顶刊方法启发优化
   - Layer 10：surrogate-assisted CEM，把调度目标函数参数视为可学习策略。
   - Layer 11：surrogate trust region + cross-entropy elite refinement + large-neighborhood perturbation。
   - 这比直接深度强化学习更适合当前项目，因为 100 车真实路网仿真较昂贵。

## 重要命令

启动可视化服务：

```powershell
py -m src.server --port 8002
```

打开真实矿山页面：

```text
http://127.0.0.1:8002/real_mine_reconstruction/web/index.html
```

运行 100 车策略对比：

```powershell
py real_mine_reconstruction\scripts\22_run_100_truck_policy_comparison.py
```

运行 Layer 9：

```powershell
py real_mine_reconstruction\scripts\23_tune_100_truck_safety.py
```

运行 Layer 10：

```powershell
py real_mine_reconstruction\scripts\24_ml_cem_policy_search.py
```

运行 Layer 11：

```powershell
py real_mine_reconstruction\scripts\25_literature_hybrid_refinement.py
```

## 剩余 TODO

1. 数据层
   - 明确 `task_type_id=101/102/103/104` 的业务含义。
   - 用更多真实 GPS/SOC/载重数据校准能耗模型。
   - 验证换电站电池数量、充电并行度、总功率限制等真实参数。

2. 模型层
   - 加入班末回场与满电约束到 100 车真实路网优化结果中。
   - 将挖机移动、卸载点移动从静态近似升级为时间变动资源。
   - 对道路拥堵、会车、路段容量进行建模。

3. 优化层
   - 将当前启发式/仿真优化结果升级为更严格的滚动时域优化框架。
   - 研究 MILP/CP-SAT 小窗口精确优化与启发式组合。
   - 做多随机种子、多天数据、多车队规模的稳健性验证。

4. 可视化层
   - 将 Layer 9/10/11 的策略结果接入网页端动画切换。
   - 增加关键 KPI 对比图、SOC 风险图、换电站负载图、挖机利用率图。

5. 工程层
   - 把大型原始数据放到对象存储、Git LFS 或外部网盘。
   - 增加一键运行脚本和依赖环境文件。
   - 增加测试，至少覆盖路径查询、换电排队、低 SOC 统计、策略 KPI 回归。

## 仓库提交策略

本仓库准备提交代码、配置、文档、关键小型结果文件。

不提交：

- `gps_data(1)/`：原始 GPS，约 1.94GB。
- `资源文件.json`：约 30.75MB，可能包含现场资源原始数据。
- 大型动画输出：`real_mine_reconstruction/outputs/small_scale_policy_animation*.json`。
- 网页动画大 JSON：`real_mine_reconstruction/web/policy_animation_data*.json`，可重新生成。
- 临时 Office 渲染目录和缓存文件。

另一个账号接手时，如果需要复现实车数据重建，需要单独拿到原始 GPS 与资源文件。

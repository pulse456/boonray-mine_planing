# 20 车小规模策略对比实验

## 实验目的

本实验用于验证：在完整速度/能耗查询条件已经补齐后，模型可以进行策略求解和指标对比。

对比策略：

- Basic Rule：固定挖机管辖分配，SOC < 30% 强制换电，30%-40% 按队列阈值预防换电。
- Rolling Optimization：近实时滚动优化，在每次车辆可决策时综合评估挖机队列、换电站等待、SOC 风险和预计循环时间；卸载点按可并行卸载建模。

实验规模：

```text
车辆数: 20
挖机数: 10
换电站数: 5
班次长度: 1260 min = 21 h
随机种子: 20260708
```

## 数据来源

小规模仿真使用真实 GPS 推断任务参数：

```text
101: 空车返回装料区
102: 重载运往排土/卸料端
103: 停车场出入/回收
104: 换电相关通行
```

速度/能耗查询使用：

```text
outputs/complete_energy_model_table.json
```

## KPI 结果

| 指标 | Basic Rule | Rolling Optimization | 变化 |
|---|---:|---:|---:|
| 总产量 t | 70,200 | 73,580 | +3,380 (+4.81%) |
| 完成趟次 | 834 | 875 | +41 |
| 煤矿产量 t | 32,720 | 33,600 | +880 |
| 渣土产量 t | 37,480 | 39,980 | +2,500 |
| 总排队 min | 175.740 | 134.238 | -41.502 (-23.62%) |
| 装车排队 min | 63.712 | 79.601 | +15.889 |
| 卸载排队 min | 0.000 | 0.000 | 0.000 |
| 换电排队 min | 112.028 | 54.637 | -57.391 |
| 单趟平均排队 min | 0.211 | 0.153 | -0.058 |
| 低 SOC 风险次数 | 1 | 0 | -1 |
| 平均挖机利用率 % | 32.50 | 34.11 | +1.61 |
| 挖机空闲 min | 8,505.550 | 8,302.000 | -203.550 |

## 结果解释

在该小规模算例中，Rolling Optimization 同时提升产量并降低总排队：

```text
产量提升: 4.81%
总排队下降: 23.62%
低 SOC 风险: 1 -> 0
```

这说明模型已经具备“真实路网可求解、可对比、可输出确定指标”的闭环能力。当前版本的车辆行驶时间、SOC 消耗和动画位置均来自真实 30m 道路段上的最短时间路径。

本轮已按现场补充信息修改约束：卸载点允许多车并行卸载，不再设置有限卸载服务台，因此 `dump_queue_min = 0`。瓶颈从卸载端转移到挖机装车和换电站服务。

需要注意：若生产计划要求维持剥采比、煤矿最低运输量或渣土最低运输量，需要加入物料比例约束：

```text
spoil_tons ≥ lower_bound_spoil
coal_tons / spoil_tons ∈ [R_min, R_max]
```

## 运行命令

从项目根目录执行：

```powershell
py real_mine_reconstruction/scripts/12_build_complete_energy_model_table.py
py real_mine_reconstruction/scripts/13_run_small_scale_policy_comparison.py
```

输出：

```text
outputs/complete_energy_model_table.json
outputs/small_scale_policy_comparison.json
outputs/small_scale_policy_animation.json
web/policy_animation_data.json
docs/fallback_assumptions.md
docs/small_scale_policy_comparison.md
```

网页动画入口：

```text
http://127.0.0.1:8002/real_mine_reconstruction/web/policy_animation.html
```

动画底图来自真实道路数据：脚本按 `lane_uid` 将 5,710 个 30m 道路段合并为主要车道骨架，并选取 180 条长车道显示。挖机、换电站、停车场、煤矿卸载点和渣土场使用真实资源坐标上的小规模算例分配。

`outputs/small_scale_policy_animation.json` 保留完整路径轨迹；`web/policy_animation_data.json` 是网页瘦身版，只保留 5 分钟快照和 KPI。

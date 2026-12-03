# 滚动窗口任务链 ALNS 结论

## 本层增加内容

本层把固定全天任务链改成滚动窗口任务链。每 15 分钟基于当前车辆位置、SOC、挖机队列、卸载队列和换电状态，重新规划未来 60 分钟的短任务链。

```text
window_solution = {truck_id: [EX03, EX07, EX02, EX09]}
replan_interval = 15 min
horizon = 60 min
ALNS iterations per window = 8
```

真实执行仍然由离散事件仿真完成，车辆行驶时间和 SOC 消耗来自真实路网。

实现中加入了在线保护：如果窗口任务链给出的下一挖机明显差于当前 Rolling Greedy 最优选择，则回退到 Rolling Greedy。这样可以避免任务链计划把车辆派到明显不合适的点。

## 20 车结果

- 总产量：64420.0 t
- 完成趟次：767
- 总排队：1163.366 min
- 换电排队：18.298 min
- 低 SOC 风险：0
- 重规划次数：79

相对 Rolling Greedy：

```json
{
  "total_tons_delta": -5560.0,
  "total_tons_pct": -7.95,
  "completed_trips_delta": -66,
  "truck_queue_min_delta": 881.025,
  "swap_queue_min_delta": -11.582,
  "low_soc_events_delta": 0
}
```

## 50 车结果

- 总产量：119580.0 t
- 完成趟次：1419
- 总排队：17180.692 min
- 换电排队：655.515 min
- 低 SOC 风险：0
- 重规划次数：84

相对 Rolling Greedy：

```json
{
  "total_tons_delta": -5140.0,
  "total_tons_pct": -4.12,
  "completed_trips_delta": -61,
  "truck_queue_min_delta": 2663.609,
  "swap_queue_min_delta": -129.1,
  "low_soc_events_delta": 0
}
```

## 结论

滚动窗口任务链比固定全天任务链更符合近实时调度思想：它保留了任务链优化结构，同时能周期性响应当前队列和 SOC 状态。

但当前结果仍弱于 Rolling Greedy。20 车少 5,560 t，50 车少 5,140 t。说明当前窗口评价函数和 repair 规则还不够强，短窗口链条虽然能周期性更新，但仍损失了单车即时决策的灵活性。

正面结果是：两个规模下换电排队均低于 Rolling Greedy，且低 SOC 风险为 0，说明任务链计划更保守、更稳定，但产量不足。

下一步应让窗口评价器显式模拟换电站电池库存，并把 `swap(BS)` 作为任务链元素一起优化。更进一步，应把窗口内的任务链优化目标改成多目标 Pareto：产量、总排队、换电排队、SOC 风险同时输出，而不是单一加权分数。

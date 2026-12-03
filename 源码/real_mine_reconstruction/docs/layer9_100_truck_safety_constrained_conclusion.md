# Layer 9 100车安全约束搜索结论

## 本层增加内容

本层直接在100车场景上搜索参数，不再用50车结果外推。新增了换电站选择的到站SOC安全惩罚：当车辆到某换电站后的SOC低于安全余量时，该换电候选会被显著加价，从而优先选择能安全到达的换电站。

硬安全评分：

```text
hard_safety_score = total_tons - 1000000 * low_soc_events - 0.03 * truck_queue_min - 0.06 * swap_queue_min
```

也就是说，先压低SOC风险，再比较产量和排队。

## 100车候选结果 Top 8

| 配置 | 总运量 t | 趟次 | 总排队 min | 换电排队 min | 低SOC | 安全评分 |
|---|---:|---:|---:|---:|---:|---:|
| safe55_guard | 218,660 | 2,599 | 49,561.983 | 16,281.694 | 0 | 216,196.239 |
| safe52_swap_light | 218,580 | 2,599 | 49,589.380 | 18,119.401 | 0 | 216,005.155 |
| safe52_more_swap_candidates | 218,460 | 2,599 | 49,571.749 | 15,014.768 | 0 | 216,071.961 |
| safe50_swap_light | 218,460 | 2,599 | 49,752.085 | 16,939.660 | 0 | 215,951.058 |
| force32_safe50 | 218,420 | 2,599 | 49,718.948 | 15,377.682 | 0 | 216,005.771 |
| safe52_wide_transport | 218,380 | 2,599 | 49,770.591 | 15,243.468 | 0 | 215,972.274 |
| safe52_smaller_batch | 218,340 | 2,599 | 49,088.489 | 14,626.818 | 0 | 215,989.736 |
| score_safe52_smaller_batch | 218,340 | 2,599 | 49,088.489 | 14,626.818 | 0 | 215,989.736 |

## 最佳结果对比

- 最佳配置：`safe55_guard`
- 总运量：218,660 t
- 完成趟次：2,599
- 总排队：49,561.983 min
- 换电排队：16,281.694 min
- 低SOC事件：0

相对 Basic Rule：

```json
{
  "total_tons_delta": 9400.0,
  "total_tons_pct": 4.49,
  "completed_trips_delta": 126,
  "truck_queue_min_delta": -2117.318,
  "swap_queue_min_delta": -276.525,
  "low_soc_events_delta": -71
}
```

相对 Rolling Optimization：

```json
{
  "total_tons_delta": 5480.0,
  "total_tons_pct": 2.57,
  "completed_trips_delta": 68,
  "truck_queue_min_delta": 0.404,
  "swap_queue_min_delta": -19282.583,
  "low_soc_events_delta": 0
}
```

相对上一版 OR-Tools 安全优先：

```json
{
  "total_tons_delta": 240.0,
  "total_tons_pct": 0.11,
  "completed_trips_delta": 0,
  "truck_queue_min_delta": -254.054,
  "swap_queue_min_delta": 638.859,
  "low_soc_events_delta": -7
}
```

## 结论

100车下已经找到零低SOC配置 `safe55_guard`。它相对上一版安全优先配置的产量变化为 +240 t，低SOC从 7 降到 0。
# Layer 7 OR-Tools 目标函数重标定结论

## 本层增加内容

本层没有改变真实路网、车辆运行和排队仿真，只调整集中式拍卖的 bid 成本函数，并批量搜索 OR-Tools 最小费用流的目标权重。

搜索重点：

- 移除卸载端容量惩罚，按新约束将卸载点视为可并行卸载。
- 重新搜索装车等待、挖机负载均衡、换电安全阈值和批次规模。
- 测试更大的候选集 `TOP_K_TRANSPORT/TOP_K_SWAP` 和更大的批次上限 `MAX_BATCH_SIZE`。
- 测试 SOC 更保守或更激进的换电阈值。

评分函数用于筛选，不替代最终 KPI：

```text
score = total_tons - 1200 * low_soc_events - 0.035 * truck_queue_min - 0.08 * swap_queue_min
```

产量仍是主导项；低 SOC 和排队只用于近似打破产量接近的配置。

## 50 车筛选结果 Top 5

### larger_batch

- score: 172119.678
- total_tons: 173620.0 t
- completed_trips: 2065
- truck_queue_min: 3183.483 min
- dump_queue_min: 0.0 min
- swap_queue_min: 2361.253 min
- low_soc_events: 1
- elapsed_sec: 9.59

### wide_candidates

- score: 171972.523
- total_tons: 173360.0 t
- completed_trips: 2064
- truck_queue_min: 2189.198 min
- dump_queue_min: 0.0 min
- swap_queue_min: 1385.683 min
- low_soc_events: 1
- elapsed_sec: 8.897

### load_very_heavy

- score: 171963.767
- total_tons: 173320.0 t
- completed_trips: 2064
- truck_queue_min: 1804.231 min
- dump_queue_min: 0.0 min
- swap_queue_min: 1163.56 min
- low_soc_events: 1
- elapsed_sec: 10.102

### anti_clump

- score: 171487.787
- total_tons: 172860.0 t
- completed_trips: 2059
- truck_queue_min: 1930.123 min
- dump_queue_min: 0.0 min
- swap_queue_min: 1308.235 min
- low_soc_events: 1
- elapsed_sec: 9.447

### queue_balanced

- score: 171378.361
- total_tons: 172760.0 t
- completed_trips: 2056
- truck_queue_min: 2145.093 min
- dump_queue_min: 0.0 min
- swap_queue_min: 1332.015 min
- low_soc_events: 1
- elapsed_sec: 10.197

## Top 配置回测

### larger_batch / 20 车

- total_tons: 75020.0 t
- completed_trips: 893
- truck_queue_min: 360.482 min
- dump_queue_min: 0.0 min
- swap_queue_min: 327.388 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": 1440.0,
  "total_tons_pct": 1.96,
  "completed_trips_delta": 18,
  "truck_queue_min_delta": 226.244,
  "swap_queue_min_delta": 272.751,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 4820.0,
  "total_tons_pct": 6.87,
  "completed_trips_delta": 59,
  "truck_queue_min_delta": 184.742,
  "swap_queue_min_delta": 215.36,
  "low_soc_events_delta": -1
}
```

### larger_batch / 50 车

- total_tons: 173620.0 t
- completed_trips: 2065
- truck_queue_min: 3183.483 min
- dump_queue_min: 0.0 min
- swap_queue_min: 2361.253 min
- low_soc_events: 1

相对 Rolling：

```json
{
  "total_tons_delta": 3900.0,
  "total_tons_pct": 2.3,
  "completed_trips_delta": 47,
  "truck_queue_min_delta": 916.35,
  "swap_queue_min_delta": 1289.206,
  "low_soc_events_delta": 1
}
```

相对 Basic：

```json
{
  "total_tons_delta": 9500.0,
  "total_tons_pct": 5.79,
  "completed_trips_delta": 113,
  "truck_queue_min_delta": -1282.25,
  "swap_queue_min_delta": 763.775,
  "low_soc_events_delta": -14
}
```

### wide_candidates / 20 车

- total_tons: 73040.0 t
- completed_trips: 868
- truck_queue_min: 342.977 min
- dump_queue_min: 0.0 min
- swap_queue_min: 311.779 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": -540.0,
  "total_tons_pct": -0.73,
  "completed_trips_delta": -7,
  "truck_queue_min_delta": 208.739,
  "swap_queue_min_delta": 257.142,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 2840.0,
  "total_tons_pct": 4.05,
  "completed_trips_delta": 34,
  "truck_queue_min_delta": 167.237,
  "swap_queue_min_delta": 199.751,
  "low_soc_events_delta": -1
}
```

### wide_candidates / 50 车

- total_tons: 173360.0 t
- completed_trips: 2064
- truck_queue_min: 2189.198 min
- dump_queue_min: 0.0 min
- swap_queue_min: 1385.683 min
- low_soc_events: 1

相对 Rolling：

```json
{
  "total_tons_delta": 3640.0,
  "total_tons_pct": 2.14,
  "completed_trips_delta": 46,
  "truck_queue_min_delta": -77.935,
  "swap_queue_min_delta": 313.636,
  "low_soc_events_delta": 1
}
```

相对 Basic：

```json
{
  "total_tons_delta": 9240.0,
  "total_tons_pct": 5.63,
  "completed_trips_delta": 112,
  "truck_queue_min_delta": -2276.535,
  "swap_queue_min_delta": -211.795,
  "low_soc_events_delta": -14
}
```

### load_very_heavy / 20 车

- total_tons: 71660.0 t
- completed_trips: 853
- truck_queue_min: 195.91 min
- dump_queue_min: 0.0 min
- swap_queue_min: 173.702 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": -1920.0,
  "total_tons_pct": -2.61,
  "completed_trips_delta": -22,
  "truck_queue_min_delta": 61.672,
  "swap_queue_min_delta": 119.065,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 1460.0,
  "total_tons_pct": 2.08,
  "completed_trips_delta": 19,
  "truck_queue_min_delta": 20.17,
  "swap_queue_min_delta": 61.674,
  "low_soc_events_delta": -1
}
```

### load_very_heavy / 50 车

- total_tons: 173320.0 t
- completed_trips: 2064
- truck_queue_min: 1804.231 min
- dump_queue_min: 0.0 min
- swap_queue_min: 1163.56 min
- low_soc_events: 1

相对 Rolling：

```json
{
  "total_tons_delta": 3600.0,
  "total_tons_pct": 2.12,
  "completed_trips_delta": 46,
  "truck_queue_min_delta": -462.902,
  "swap_queue_min_delta": 91.513,
  "low_soc_events_delta": 1
}
```

相对 Basic：

```json
{
  "total_tons_delta": 9200.0,
  "total_tons_pct": 5.61,
  "completed_trips_delta": 112,
  "truck_queue_min_delta": -2661.502,
  "swap_queue_min_delta": -433.918,
  "low_soc_events_delta": -14
}
```

### production_safe / 20 车

- total_tons: 72800.0 t
- completed_trips: 866
- truck_queue_min: 213.395 min
- dump_queue_min: 0.0 min
- swap_queue_min: 166.996 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": -780.0,
  "total_tons_pct": -1.06,
  "completed_trips_delta": -9,
  "truck_queue_min_delta": 79.157,
  "swap_queue_min_delta": 112.359,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 2600.0,
  "total_tons_pct": 3.7,
  "completed_trips_delta": 32,
  "truck_queue_min_delta": 37.655,
  "swap_queue_min_delta": 54.968,
  "low_soc_events_delta": -1
}
```

### production_safe / 50 车

- total_tons: 171480.0 t
- completed_trips: 2046
- truck_queue_min: 2249.844 min
- dump_queue_min: 0.0 min
- swap_queue_min: 1247.035 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": 1760.0,
  "total_tons_pct": 1.04,
  "completed_trips_delta": 28,
  "truck_queue_min_delta": -17.289,
  "swap_queue_min_delta": 174.988,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 7360.0,
  "total_tons_pct": 4.48,
  "completed_trips_delta": 94,
  "truck_queue_min_delta": -2215.889,
  "swap_queue_min_delta": -350.443,
  "low_soc_events_delta": -15
}
```

## 结论

本轮评分最高配置为 `larger_batch` / 50 车，产量 173620.0 t，低 SOC 风险 1。

若把低 SOC 风险作为硬约束，最佳零风险配置为 `production_safe` / 50 车，产量 171480.0 t，低 SOC 风险 0。

本层说明：卸载点改为无限并行后，主要瓶颈会从卸载端转向挖机装车和换电。下一步应重点做挖机任务槽容量与未来回流预测，而不是继续调高 dump wait 权重。
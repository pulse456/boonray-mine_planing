# Layer 8 安全约束目标搜索结论

## 本层增加内容

Layer 8 在卸载点可并行卸载的新约束下，围绕 Layer 7 的 `larger_batch` 高产配置进行安全约束搜索。目标是把低 SOC 风险作为硬约束，同时尽量保留产量。

硬安全评分：

```text
safety_score = total_tons - 100000 * low_soc_events - 0.03 * truck_queue_min - 0.06 * swap_queue_min
```

## 50 车筛选 Top 6

### middle_batch_safe46

- safety_score: 173299.418
- soft_score: 173257.888
- total_tons: 173460.0 t
- completed_trips: 2067
- truck_queue_min: 2399.467 min
- load_queue_min: 922.839 min
- swap_queue_min: 1476.628 min
- low_soc_events: 0

### middle_batch_safe47

- safety_score: 172893.82
- soft_score: 172850.436
- total_tons: 173060.0 t
- completed_trips: 2063
- truck_queue_min: 2401.968 min
- load_queue_min: 833.278 min
- swap_queue_min: 1568.69 min
- low_soc_events: 0

### middle_batch_18_safe

- safety_score: 172786.623
- soft_score: 172746.633
- total_tons: 172940.0 t
- completed_trips: 2057
- truck_queue_min: 2227.204 min
- load_queue_min: 784.523 min
- swap_queue_min: 1442.681 min
- low_soc_events: 0

### middle_batch_load_relaxed

- safety_score: 172690.955
- soft_score: 172646.765
- total_tons: 172860.0 t
- completed_trips: 2059
- truck_queue_min: 2431.632 min
- load_queue_min: 830.031 min
- swap_queue_min: 1601.602 min
- low_soc_events: 0

### middle_batch_force32

- safety_score: 172602.888
- soft_score: 172556.845
- total_tons: 172780.0 t
- completed_trips: 2057
- truck_queue_min: 2599.009 min
- load_queue_min: 946.643 min
- swap_queue_min: 1652.366 min
- low_soc_events: 0

### middle_batch_duplicate_light

- safety_score: 172566.458
- soft_score: 172521.415
- total_tons: 172740.0 t
- completed_trips: 2055
- truck_queue_min: 2560.712 min
- load_queue_min: 948.708 min
- swap_queue_min: 1612.004 min
- low_soc_events: 0

## 回测结果

### middle_batch_safe46 / 20 车

- total_tons: 74040.0 t
- completed_trips: 880
- truck_queue_min: 340.607 min
- load_queue_min: 36.863 min
- swap_queue_min: 303.744 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": 460.0,
  "total_tons_pct": 0.63,
  "completed_trips_delta": 5,
  "truck_queue_min_delta": 206.369,
  "swap_queue_min_delta": 249.107,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 3840.0,
  "total_tons_pct": 5.47,
  "completed_trips_delta": 46,
  "truck_queue_min_delta": 164.867,
  "swap_queue_min_delta": 191.716,
  "low_soc_events_delta": -1
}
```

### middle_batch_safe46 / 50 车

- total_tons: 173460.0 t
- completed_trips: 2067
- truck_queue_min: 2399.467 min
- load_queue_min: 922.839 min
- swap_queue_min: 1476.628 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": 3740.0,
  "total_tons_pct": 2.2,
  "completed_trips_delta": 49,
  "truck_queue_min_delta": 132.334,
  "swap_queue_min_delta": 404.581,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 9340.0,
  "total_tons_pct": 5.69,
  "completed_trips_delta": 115,
  "truck_queue_min_delta": -2066.266,
  "swap_queue_min_delta": -120.85,
  "low_soc_events_delta": -15
}
```

### middle_batch_safe47 / 20 车

- total_tons: 73480.0 t
- completed_trips: 874
- truck_queue_min: 337.959 min
- load_queue_min: 33.395 min
- swap_queue_min: 304.565 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": -100.0,
  "total_tons_pct": -0.14,
  "completed_trips_delta": -1,
  "truck_queue_min_delta": 203.721,
  "swap_queue_min_delta": 249.928,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 3280.0,
  "total_tons_pct": 4.67,
  "completed_trips_delta": 40,
  "truck_queue_min_delta": 162.219,
  "swap_queue_min_delta": 192.537,
  "low_soc_events_delta": -1
}
```

### middle_batch_safe47 / 50 车

- total_tons: 173060.0 t
- completed_trips: 2063
- truck_queue_min: 2401.968 min
- load_queue_min: 833.278 min
- swap_queue_min: 1568.69 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": 3340.0,
  "total_tons_pct": 1.97,
  "completed_trips_delta": 45,
  "truck_queue_min_delta": 134.835,
  "swap_queue_min_delta": 496.643,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 8940.0,
  "total_tons_pct": 5.45,
  "completed_trips_delta": 111,
  "truck_queue_min_delta": -2063.765,
  "swap_queue_min_delta": -28.788,
  "low_soc_events_delta": -15
}
```

### middle_batch_18_safe / 20 车

- total_tons: 73380.0 t
- completed_trips: 875
- truck_queue_min: 225.236 min
- load_queue_min: 37.567 min
- swap_queue_min: 187.669 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": -200.0,
  "total_tons_pct": -0.27,
  "completed_trips_delta": 0,
  "truck_queue_min_delta": 90.998,
  "swap_queue_min_delta": 133.032,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 3180.0,
  "total_tons_pct": 4.53,
  "completed_trips_delta": 41,
  "truck_queue_min_delta": 49.496,
  "swap_queue_min_delta": 75.641,
  "low_soc_events_delta": -1
}
```

### middle_batch_18_safe / 50 车

- total_tons: 172940.0 t
- completed_trips: 2057
- truck_queue_min: 2227.204 min
- load_queue_min: 784.523 min
- swap_queue_min: 1442.681 min
- low_soc_events: 0

相对 Rolling：

```json
{
  "total_tons_delta": 3220.0,
  "total_tons_pct": 1.9,
  "completed_trips_delta": 39,
  "truck_queue_min_delta": -39.929,
  "swap_queue_min_delta": 370.634,
  "low_soc_events_delta": 0
}
```

相对 Basic：

```json
{
  "total_tons_delta": 8820.0,
  "total_tons_pct": 5.37,
  "completed_trips_delta": 105,
  "truck_queue_min_delta": -2238.529,
  "swap_queue_min_delta": -154.797,
  "low_soc_events_delta": -15
}
```

## 结论

本轮最佳零低 SOC 配置为 `middle_batch_safe46` / 50 车：产量 173460.0 t，低 SOC 风险 0。

如果生产安全要求低 SOC 必须为 0，应优先采用该配置；如果允许极少量低 SOC 风险，再考虑 Layer 7 的 `larger_batch` 产量优先配置。
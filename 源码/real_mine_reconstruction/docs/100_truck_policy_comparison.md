# 100 车策略对比结论

## 实验条件

- 车辆数：100
- 班次：21 小时
- 真实路网：5,710 个约 30m 路段
- 卸载点：按现场补充信息建模为可多车并行卸载，因此 `dump_queue_min = 0`
- 对比策略：Basic Rule、Rolling Optimization、OR-Tools 产量优先、OR-Tools 安全优先

## KPI 汇总

| 策略 | 总产量 t | 趟次 | 总排队 min | 装车排队 min | 换电排队 min | 低 SOC | 单车产量 t |
|---|---:|---:|---:|---:|---:|---:|---:|
| Basic Rule | 209,260 | 2,473 | 51,679.301 | 35,121.082 | 16,558.219 | 71 | 2,092.6 |
| Rolling Optimization | 213,180 | 2,531 | 49,561.579 | 13,997.302 | 35,564.277 | 0 | 2,131.8 |
| OR-Tools score-first (larger_batch) | 218,540 | 2,599 | 50,390.980 | 33,781.305 | 16,609.675 | 31 | 2,185.4 |
| OR-Tools safety-first (middle_batch_safe46) | 218,420 | 2,599 | 49,816.037 | 34,173.202 | 15,642.835 | 7 | 2,184.2 |

## 相对 Rolling

### OR-Tools score-first (larger_batch)

```json
{
  "total_tons_delta": 5360.0,
  "total_tons_pct": 2.51,
  "completed_trips_delta": 68,
  "truck_queue_min_delta": 829.401,
  "swap_queue_min_delta": -18954.602,
  "low_soc_events_delta": 31
}
```

### OR-Tools safety-first (middle_batch_safe46)

```json
{
  "total_tons_delta": 5240.0,
  "total_tons_pct": 2.46,
  "completed_trips_delta": 68,
  "truck_queue_min_delta": 254.458,
  "swap_queue_min_delta": -19921.442,
  "low_soc_events_delta": 7
}
```

## 相对 Basic

### Rolling Optimization

```json
{
  "total_tons_delta": 3920.0,
  "total_tons_pct": 1.87,
  "completed_trips_delta": 58,
  "truck_queue_min_delta": -2117.722,
  "swap_queue_min_delta": 19006.058,
  "low_soc_events_delta": -71
}
```

### OR-Tools score-first (larger_batch)

```json
{
  "total_tons_delta": 9280.0,
  "total_tons_pct": 4.43,
  "completed_trips_delta": 126,
  "truck_queue_min_delta": -1288.321,
  "swap_queue_min_delta": 51.456,
  "low_soc_events_delta": -40
}
```

### OR-Tools safety-first (middle_batch_safe46)

```json
{
  "total_tons_delta": 9160.0,
  "total_tons_pct": 4.38,
  "completed_trips_delta": 126,
  "truck_queue_min_delta": -1863.264,
  "swap_queue_min_delta": -915.384,
  "low_soc_events_delta": -64
}
```

## 结论

100 车下，安全优先 OR-Tools 配置 `middle_batch_safe46` 产量为 218,420 t，低 SOC 风险为 7。

如果 100 车下低 SOC 风险明显增加，说明 50 车调出来的参数不能直接外推到 100 车，需要再做 100 车专门的安全约束搜索。
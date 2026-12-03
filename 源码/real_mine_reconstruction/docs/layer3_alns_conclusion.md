# Layer 3 ALNS 风格邻域搜索结论

## 本层增加内容

本层实现的是 ALNS 风格的参数邻域搜索，而不是完整任务链 ALNS。搜索对象是 Auction 策略的参数向量；每个候选参数都会完整运行一次真实路网 21 小时仿真。

当前解结构：

```text
solution = {Auction 策略参数}
destroy = 随机选择一部分参数释放
repair = 在邻近离散取值中重建参数
accept = 改善即接受，劣解按模拟退火概率接受
```

评价目标：

```text
score = total_tons - 0.025 * truck_queue_min - 0.015 * swap_queue_min - 120 * low_soc_events
```

## 20 车结果

- 初始 Auction 产量：74520.0 t
- ALNS 最优产量：75120.0 t
- ALNS 最优总排队：634.021 min
- ALNS 最优换电排队：3.426 min
- ALNS 低 SOC 风险：0
- 最优出现迭代：17

相对 Rolling Greedy：

```json
{
  "total_tons_delta": 5140.0,
  "total_tons_pct": 7.34,
  "completed_trips_delta": 61,
  "truck_queue_min_delta": 351.68,
  "swap_queue_min_delta": -26.454,
  "low_soc_events_delta": 0
}
```

相对默认 Auction：

```json
{
  "total_tons_delta": 7280.0,
  "total_tons_pct": 10.73,
  "completed_trips_delta": 86,
  "truck_queue_min_delta": 329.465,
  "swap_queue_min_delta": -30.856,
  "low_soc_events_delta": 0
}
```

最优参数：

```json
{
  "safety_soc": 18.0,
  "load_wait_price": 0.8,
  "dump_wait_price": 0.4,
  "shovel_price": 0.0,
  "dump_price": 0.28,
  "station_wait_price": 2.4,
  "station_balance_price": 0.6,
  "swap_buffer": 20.0,
  "opportunistic_wait": 2.0
}
```

## 50 车结果

- 初始 Auction 产量：125480.0 t
- ALNS 最优产量：125720.0 t
- ALNS 最优总排队：14767.214 min
- ALNS 最优换电排队：490.499 min
- ALNS 低 SOC 风险：0
- 最优出现迭代：1

相对 Rolling Greedy：

```json
{
  "total_tons_delta": 1000.0,
  "total_tons_pct": 0.8,
  "completed_trips_delta": 12,
  "truck_queue_min_delta": 250.131,
  "swap_queue_min_delta": -294.116,
  "low_soc_events_delta": 0
}
```

相对默认 Auction：

```json
{
  "total_tons_delta": 1160.0,
  "total_tons_pct": 0.93,
  "completed_trips_delta": 14,
  "truck_queue_min_delta": -400.019,
  "swap_queue_min_delta": -220.142,
  "low_soc_events_delta": 0
}
```

最优参数：

```json
{
  "safety_soc": 18.0,
  "load_wait_price": 1.2,
  "dump_wait_price": 0.6,
  "shovel_price": 0.2,
  "dump_price": 0.28,
  "station_wait_price": 1.9,
  "station_balance_price": 1.4,
  "swap_buffer": 22.0,
  "opportunistic_wait": 4.0
}
```

## 边界说明

这不是最终形态的任务链 ALNS。完整 ALNS 需要把车辆未来任务序列显式化，例如：

```text
truck_route = [load(EX), dump(site), swap(BS), load(EX), ...]
```

然后 destroy/repair 直接作用在任务序列上。当前实现先用参数邻域搜索验证 Auction 机制的可调优空间，工程风险低，能快速给出可复现实验结论。
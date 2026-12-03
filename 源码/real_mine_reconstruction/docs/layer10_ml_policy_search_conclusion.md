# Layer 10 机器学习辅助调度搜索结论

## 本层增加内容

本层把调度目标函数参数视为一个可学习策略模型，采用 surrogate-assisted CEM：先用 Layer 9 已跑过的100车样本作为训练集，用 ridge surrogate 预测参数组合的安全奖励，再采样并仿真验证高预测值候选。

同时新增一个可学习特征 `payload_reward_weight`，用于让模型自动决定是否应显式优先高载重 dn145 车辆获得运输任务。

硬安全奖励：

```text
reward = total_tons - 1000000 * low_soc_events - 0.03 * truck_queue_min - 0.06 * swap_queue_min
```

## 最佳 ML 候选

- 配置：`ml_g0_02`
- 总运量：219,180 t
- 完成趟次：2,599
- 总排队：49,178.034 min
- 换电排队：14,830.219 min
- 低 SOC 事件：0

## 对比

相对 Basic Rule：

```json
{
  "total_tons_delta": 9920.0,
  "total_tons_pct": 4.74,
  "completed_trips_delta": 126,
  "truck_queue_min_delta": -2501.267,
  "swap_queue_min_delta": -1728.0,
  "low_soc_events_delta": -71
}
```

相对 Rolling Optimization：

```json
{
  "total_tons_delta": 6000.0,
  "total_tons_pct": 2.81,
  "completed_trips_delta": 68,
  "truck_queue_min_delta": -383.545,
  "swap_queue_min_delta": -20734.058,
  "low_soc_events_delta": 0
}
```

相对 Layer 9 `safe55_guard`：

```json
{
  "total_tons_delta": 520.0,
  "total_tons_pct": 0.24,
  "completed_trips_delta": 0,
  "truck_queue_min_delta": -383.949,
  "swap_queue_min_delta": -1451.475,
  "low_soc_events_delta": 0
}
```

## ML 搜索 Top 10

| 配置 | 总运量 t | 趟次 | 总排队 min | 换电排队 min | 低SOC | payload权重 |
|---|---:|---:|---:|---:|---:|---:|
| ml_g0_02 | 219,180 | 2,599 | 49,178.034 | 14,830.219 | 0 | 0.0380 |
| ml_g1_07 | 219,060 | 2,599 | 48,786.115 | 17,373.166 | 0 | 0.0093 |
| ml_g0_04 | 219,060 | 2,599 | 49,252.725 | 15,284.870 | 0 | 0.0100 |
| ml_g1_04 | 219,060 | 2,599 | 49,306.037 | 15,256.904 | 0 | 0.0096 |
| ml_g0_01 | 219,020 | 2,599 | 49,141.330 | 20,889.103 | 0 | 0.0050 |
| ml_g1_01 | 219,020 | 2,599 | 49,202.810 | 14,262.792 | 0 | 0.0159 |
| ml_g0_07 | 218,980 | 2,599 | 49,086.793 | 17,511.725 | 0 | 0.0302 |
| ml_g1_06 | 218,940 | 2,599 | 49,461.833 | 13,638.589 | 0 | 0.0132 |
| ml_g1_02 | 218,900 | 2,599 | 48,564.601 | 14,404.585 | 0 | 0.0313 |
| ml_g2_07 | 218,860 | 2,599 | 48,922.050 | 16,507.862 | 0 | 0.0118 |

## 结论

ML 搜索得到的 `ml_g0_02` 已达到或超过 Layer 9：总运量变化 +520 t，低 SOC 保持 0。
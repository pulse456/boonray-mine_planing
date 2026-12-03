# Layer 2 Auction 动态价格策略结论

## 本层增加内容

Layer 2 把任务选择改造成动态价格机制。车辆仍独立决策，但候选任务的代价中加入拥堵价格：

```text
任务得分 = 真实路网周期成本 + 队列价格 + 挖机负载价格 + 卸载端负载价格
换电站得分 = 真实路网到站时间 + 换电等待价格 + 换电站负载价格
```

实现位置：

- `13_run_small_scale_policy_comparison.py`
- 新增策略名：`auction`
- 新增 `choose_shovel_auction()`
- 新增 `choose_station_auction()`

## 默认参数结果

| 规模 | Rolling Greedy 产量 t | Auction 默认产量 t | 产量变化 | Rolling 排队 min | Auction 排队 min |
|---|---:|---:|---:|---:|---:|
| 20 车 | 69,980 | 67,840 | -2,140 (-3.06%) | 282.341 | 304.556 |
| 50 车 | 124,720 | 124,560 | -160 (-0.13%) | 14,517.083 | 15,167.233 |

默认 Auction 在 50 车下接近 Rolling，但仍略低；20 车下价格惩罚过强，错过了一些高收益运输机会。

## 权重搜索后结果

搜索目标：

```text
score = total_tons - 0.03 * truck_queue_min - 8 * low_soc_events
```

| 规模 | Rolling Greedy 产量 t | Auction 搜索最优产量 t | 产量变化 | Rolling 排队 min | Auction 排队 min | 低 SOC |
|---|---:|---:|---:|---:|---:|---:|
| 20 车 | 69,980 | 74,520 | +4,540 (+6.49%) | 282.341 | 509.792 | 0 |
| 50 车 | 124,720 | 125,480 | +760 (+0.61%) | 14,517.083 | 14,835.241 | 0 |

20 车最优参数：

```json
{
  "safety_soc": 18.0,
  "load_wait_price": 1.8,
  "dump_wait_price": 0.6,
  "shovel_price": 0.0,
  "dump_price": 0.28,
  "station_wait_price": 1.9,
  "station_balance_price": 0.8,
  "swap_buffer": 22.0,
  "opportunistic_wait": 4.0
}
```

50 车最优参数：

```json
{
  "safety_soc": 18.0,
  "load_wait_price": 1.8,
  "dump_wait_price": 0.6,
  "shovel_price": 0.2,
  "dump_price": 0.28,
  "station_wait_price": 1.9,
  "station_balance_price": 1.4,
  "swap_buffer": 22.0,
  "opportunistic_wait": 4.0
}
```

## 结论

Auction 动态价格策略在调参后显示出明确产量潜力：

- 20 车：相对 Rolling Greedy 多运 4,540 t。
- 50 车：相对 Rolling Greedy 多运 760 t。
- 两个规模下低 SOC 风险均为 0。

代价是总排队时间增加。由于当前目标仍以“产量最大”为主，这个结果是可接受候选；如果论文目标要同时控制排队，应把排队作为显式约束或多目标 Pareto 指标，而不是只放在评分惩罚项中。

下一步建议将 Auction 作为后续主线之一，并做：

- 更密集的权重搜索。
- 多随机种子/多初始 SOC 场景验证。
- 加入煤/渣比例约束。
- 将换电站容量作为硬约束或高惩罚项。

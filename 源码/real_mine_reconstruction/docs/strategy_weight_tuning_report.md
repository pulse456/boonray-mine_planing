# Layer 1/2 权重搜索结论

## 搜索目的

上一轮分层实验显示 MPC 和 Auction 机制已经接入真实路网仿真，但默认权重没有超过 Rolling Greedy。本轮将策略参数显式化，并做小规模网格搜索，目标函数以总产量为主，排队和低 SOC 风险为次级惩罚。

目标函数：

```text
score = total_tons - 0.03 * truck_queue_min - 8 * low_soc_events
```

## 20 车 mpc 最优候选

- 候选数量：18
- 总产量：69020.0 t
- 完成趟次：821
- 总排队：346.506 min
- 换电排队：36.124 min
- 低 SOC 风险：0
- 参数：`{"safety_soc": 18.0, "next_weight": 0.0, "load_wait_weight": 1.2, "dump_wait_weight": 0.7, "balance_weight": 0.18, "soc_reward": 0.03, "swap_buffer": 18.0, "opportunistic_wait": 6.0}`

## 20 车 auction 最优候选

- 候选数量：18
- 总产量：74520.0 t
- 完成趟次：886
- 总排队：509.792 min
- 换电排队：22.313 min
- 低 SOC 风险：0
- 参数：`{"safety_soc": 18.0, "load_wait_price": 1.8, "dump_wait_price": 0.6, "shovel_price": 0.0, "dump_price": 0.28, "station_wait_price": 1.9, "station_balance_price": 0.8, "swap_buffer": 22.0, "opportunistic_wait": 4.0}`

## 50 车 mpc 最优候选

- 候选数量：18
- 总产量：125540.0 t
- 完成趟次：1491
- 总排队：14718.022 min
- 换电排队：374.159 min
- 低 SOC 风险：1
- 参数：`{"safety_soc": 18.0, "next_weight": 0.12, "load_wait_weight": 1.2, "dump_wait_weight": 0.7, "balance_weight": 0.18, "soc_reward": 0.03, "swap_buffer": 18.0, "opportunistic_wait": 6.0}`

## 50 车 auction 最优候选

- 候选数量：18
- 总产量：125480.0 t
- 完成趟次：1490
- 总排队：14835.241 min
- 换电排队：548.99 min
- 低 SOC 风险：0
- 参数：`{"safety_soc": 18.0, "load_wait_price": 1.8, "dump_wait_price": 0.6, "shovel_price": 0.2, "dump_price": 0.28, "station_wait_price": 1.9, "station_balance_price": 1.4, "swap_buffer": 22.0, "opportunistic_wait": 4.0}`

## 结论

1. 权重搜索用于判断机制潜力，不代表最终最优参数。
2. 如果搜索最优仍弱于 Rolling Greedy，下一步应扩大搜索空间或改目标结构，而不是继续增加复杂度。
3. 50 车场景更能暴露换电与卸载瓶颈，后续建议把换电站容量和物料比例作为硬约束纳入。
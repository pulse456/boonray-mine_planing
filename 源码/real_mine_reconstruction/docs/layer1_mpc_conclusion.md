# Layer 1 MPC 短时域策略结论

## 本层增加内容

Layer 1 在 Rolling Greedy 基础上加入短时域预测。车辆不只评价当前一趟，而是评价：

```text
当前趟成本 + 下一趟可行性/预计成本 + SOC 缓冲
```

实现位置：

- `13_run_small_scale_policy_comparison.py`
- 新增策略名：`mpc`
- 新增 `estimate_cycle()`，统一计算一趟运输的真实路网时间、排队、SOC、完成时刻。
- 新增 `choose_shovel_mpc()`，对候选挖机做短时域评分。

## 默认参数结果

| 规模 | Rolling Greedy 产量 t | MPC 默认产量 t | 产量变化 | Rolling 排队 min | MPC 排队 min |
|---|---:|---:|---:|---:|---:|
| 20 车 | 69,980 | 68,380 | -1,600 (-2.29%) | 282.341 | 376.279 |
| 50 车 | 124,720 | 123,040 | -1,680 (-1.35%) | 14,517.083 | 15,309.409 |

默认 MPC 没有超过 Rolling Greedy。原因是当前短时域预测权重偏保守，牺牲了部分即时高收益任务。

## 权重搜索后结果

搜索目标：

```text
score = total_tons - 0.03 * truck_queue_min - 8 * low_soc_events
```

| 规模 | Rolling Greedy 产量 t | MPC 搜索最优产量 t | 产量变化 | Rolling 排队 min | MPC 排队 min | 低 SOC |
|---|---:|---:|---:|---:|---:|---:|
| 20 车 | 69,980 | 69,020 | -960 (-1.37%) | 282.341 | 346.506 | 0 |
| 50 车 | 124,720 | 125,540 | +820 (+0.66%) | 14,517.083 | 14,718.022 | 1 |

50 车最优参数：

```json
{
  "safety_soc": 18.0,
  "next_weight": 0.12,
  "load_wait_weight": 1.2,
  "dump_wait_weight": 0.7,
  "balance_weight": 0.18,
  "soc_reward": 0.03,
  "swap_buffer": 18.0,
  "opportunistic_wait": 6.0
}
```

## 结论

MPC 短时域机制已经接入真实路网仿真，但当前只在 50 车拥堵场景下表现出产量潜力：相对 Rolling Greedy 多运 820 t，但排队增加 200.939 min，并出现 1 次低 SOC 风险。

下一步如果继续升级 MPC，应增加硬约束：

- SOC 不低于安全阈值。
- 换电排队不能超过上限。
- 煤/渣产量比例约束。
- 预测窗口从“下一趟”扩展到 30-60 分钟滚动时域。

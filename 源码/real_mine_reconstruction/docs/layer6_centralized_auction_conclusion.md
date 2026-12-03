# 集中式拍卖/任务分配模型结论

## 本层增加内容

本层将逐车 Auction 升级为集中式批量任务分配。每个决策批次收集当前可派车辆，构造车辆-任务 bid 矩阵，然后做一次清算。

任务集合包括：

- 运输任务：`truck -> shovel -> dump`，同一挖机按批次复制多个任务槽位。
- 换电任务：`truck -> battery station`，换电站容量由排队模型处理。

bid 成本包括真实路网周期时间、装车等待价格、挖机负载价格、换电等待价格、SOC 缓冲奖励和同一挖机重复分配惩罚。卸载点按可并行卸载建模，不再作为有限容量服务台。

清算器：OR-Tools 最小费用流。网络结构为 `source -> vehicles -> task_slots -> sink`，车辆候选任务先按 bid 成本做 Top-K 裁剪，过大的批次按 `MAX_BATCH_SIZE` 拆分，避免单次清算规模过大。

批次窗口：2.0 min。

## 20 车结果

- 总产量：73760.0 t
- 完成趟次：878
- 总排队：194.439 min
- 换电排队：162.041 min
- 低 SOC 风险：0
- 批次数：418
- 分配数：1085

相对 Rolling Greedy：

```json
{
  "total_tons_delta": 180.0,
  "total_tons_pct": 0.24,
  "completed_trips_delta": 3,
  "truck_queue_min_delta": 60.201,
  "swap_queue_min_delta": 107.404,
  "low_soc_events_delta": 0
}
```

相对逐车 Auction：

```json
{
  "total_tons_delta": 3280.0,
  "total_tons_pct": 4.65,
  "completed_trips_delta": 38,
  "truck_queue_min_delta": 97.858,
  "swap_queue_min_delta": 121.488,
  "low_soc_events_delta": 0
}
```

## 50 车结果

- 总产量：173560.0 t
- 完成趟次：2066
- 总排队：1948.475 min
- 换电排队：977.631 min
- 低 SOC 风险：2
- 批次数：510
- 分配数：2581

相对 Rolling Greedy：

```json
{
  "total_tons_delta": 3840.0,
  "total_tons_pct": 2.26,
  "completed_trips_delta": 48,
  "truck_queue_min_delta": -318.658,
  "swap_queue_min_delta": -94.416,
  "low_soc_events_delta": 2
}
```

相对逐车 Auction：

```json
{
  "total_tons_delta": 4200.0,
  "total_tons_pct": 2.48,
  "completed_trips_delta": 54,
  "truck_queue_min_delta": 34.686,
  "swap_queue_min_delta": -121.929,
  "low_soc_events_delta": 2
}
```

## 结论

集中式拍卖已经实现了批量收集车辆、构造 bid、一次性清算的任务分配闭环。它比逐车拍卖更接近论文中的 assignment problem。

当前清算器已经从逐车贪心升级为集中式批量 assignment，并使用 OR-Tools 最小费用流替代纯 Python 清算器。它不是最终严格 MILP，但已经能表达车辆-任务竞争、换电候选和挖机重复分配惩罚。卸载点在当前约束下不是瓶颈；下一步如果要进一步提高数学严谨性，应把挖机装车容量、换电站服务/电池容量和班末回场约束显式建模，也可以切换到 MILP 以加入更多业务约束。
# Layer 11 顶刊方法启发的混合优化结论

> 重要更新（2026-07-14）：本文件记录的是 KPI 时间口径修正前的单场景开发结果。集中式批处理曾提前调度未来才空闲的车辆，因此本文件中的绝对 KPI 不再作为论文最终结论。修正后的结果见 `kpi_accounting_and_thesis_validation.md`、`robustness_analysis.md` 和 `layer11_policy_ablation.md`。

## 方法来源与本层实现

本层参考三类高水平文献路线：

- 仿真优化/代理模型：用已评估样本训练低成本 surrogate，再把昂贵仿真预算集中到高潜力候选。
- Cross-Entropy Method：围绕精英样本更新采样分布，持续向高奖励区域收缩。
- ALNS/大邻域思想：对当前最佳解做成组扰动，例如批窗口、候选集、SOC阈值、换电站权重和载重奖励。

硬安全奖励仍然保持：

```text
reward = total_tons - 1000000 * low_soc_events - 0.03 * truck_queue_min - 0.06 * swap_queue_min
```

## 最佳结果

- 配置：`l11_batch_13`
- 总运量：219,220 t
- 完成趟次：2,599
- 总排队：49,333.954 min
- 换电排队：14,801.615 min
- 低 SOC：0

相对 Basic Rule：

```json
{
  "total_tons_delta": 9960.0,
  "total_tons_pct": 4.76,
  "completed_trips_delta": 126,
  "truck_queue_min_delta": -2345.347,
  "swap_queue_min_delta": -1756.604,
  "low_soc_events_delta": -71
}
```

相对 Rolling Optimization：

```json
{
  "total_tons_delta": 6040.0,
  "total_tons_pct": 2.83,
  "completed_trips_delta": 68,
  "truck_queue_min_delta": -227.625,
  "swap_queue_min_delta": -20762.662,
  "low_soc_events_delta": 0
}
```

相对 Layer 10 ML：

```json
{
  "total_tons_delta": 40.0,
  "total_tons_pct": 0.02,
  "completed_trips_delta": 0,
  "truck_queue_min_delta": 155.92,
  "swap_queue_min_delta": -28.604,
  "low_soc_events_delta": 0
}
```

## Top 10

| 配置 | 总运量 t | 趟次 | 总排队 min | 换电排队 min | 低SOC |
|---|---:|---:|---:|---:|---:|
| l11_batch_13 | 219,220 | 2,599 | 49,333.954 | 14,801.615 | 0 |
| l11_batch_12 | 219,180 | 2,599 | 48,995.863 | 13,568.950 | 0 |
| ml_g0_02 | 219,180 | 2,599 | 49,178.034 | 14,830.219 | 0 |
| l11_swap_16 | 219,100 | 2,599 | 49,170.821 | 15,029.747 | 0 |
| l11_mutate_05 | 219,100 | 2,599 | 49,195.685 | 18,376.865 | 0 |
| ml_g1_07 | 219,060 | 2,599 | 48,786.115 | 17,373.166 | 0 |
| l11_swap_14 | 219,060 | 2,599 | 49,165.152 | 15,391.806 | 0 |
| l11_batch_10 | 219,060 | 2,599 | 49,186.902 | 15,738.161 | 0 |
| ml_g0_04 | 219,060 | 2,599 | 49,252.725 | 15,284.870 | 0 |
| ml_g1_04 | 219,060 | 2,599 | 49,306.037 | 15,256.904 | 0 |

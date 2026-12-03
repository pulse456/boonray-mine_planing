# 完整速度/能耗表补全假设

## 目的

真实 GPS 校准表只覆盖历史车辆实际走过且样本数足够的组合。为了让调度优化模型可以求解，需要补齐所有：

```text
segment_id × direction × truck_type × payload_state
```

组合。补全结果写入：

```text
real_mine_reconstruction/outputs/complete_energy_model_table.json
```

该文件不覆盖真实校准表。每条记录都带有 `source` 和 `confidence`，用于区分真实数据和假设值。

## 补全优先级

1. `gps_calibrated`
   - 直接使用 GPS 匹配得到的真实路段速度和任务级 SOC/km。
   - 置信度：`high`。

2. `reverse_direction_inferred`
   - 若目标方向缺失，但反方向同载重同车型存在校准值，则按坡度差修正速度和 SOC/km。
   - 置信度：`medium`。

3. `payload_state_inferred`
   - 若目标载重缺失，但同方向同车型另一载重存在校准值，则用载重系数修正。
   - loaded 速度低于 empty，SOC/km 高于 empty。
   - 置信度：`medium_low`。

4. `truck_type_scaled`
   - 若目标车型缺失，但另一车型存在记录，则按车型和电池容量比例缩放。
   - 当前完整表生成中较少触发，因为 dn145/dn105 已同时展开。
   - 置信度：`medium`。

5. `formula_fallback`
   - 完全没有可参考记录时，用道路长度、有效坡度、载重状态和车型经验公式补齐。
   - 置信度：`low`。

## 坡度异常处理

资源文件中少量短路段存在高程跳变，直接计算会出现超过 1000% 的异常坡度。为了避免 fallback 能耗失真，补全表中用于假设估计的有效坡度裁剪到：

```text
-12% ≤ effective_grade ≤ 12%
```

原始路段几何仍保留在 `real_road_segments.json`，这里只影响缺失值补全。

## 当前覆盖结果

最新生成结果：

```text
segment_count: 5710
row_count: 45680
coverage: all segment_id x direction x truck_type x payload_state combinations
```

来源分布：

```text
gps_calibrated: 6046
reverse_direction_inferred: 4918
payload_state_inferred: 2840
formula_fallback: 31876
```

SOC/km 分布：

```text
empty mean ≈ 0.691 %/km
loaded mean ≈ 3.221 %/km
```

该量级与历史任务推断结果一致：101 空车约 0.541 %/km，102 重载约 3.675 %/km。

## 使用注意

完整表让模型具备可求解性，但不代表所有路段能耗都是真实观测值。优化结果报告中应说明低置信度 fallback 的比例。如果最优策略大量依赖 `formula_fallback` 路段，应做敏感性分析或补充现场数据。

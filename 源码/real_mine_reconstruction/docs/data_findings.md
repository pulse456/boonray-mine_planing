# 当前数据画像结论

## GPS 数据

目录：`gps_data(1)/gps_data`

已发现 10 个车辆文件，每个文件约 174-197MB，总量接近 2GB。文件名对应车辆 SN，例如 `TLE00860CR1450020_data.json`。

单个车辆文件结构：

```text
[
  task,
  task,
  ...
]
```

任务字段：

- `task_id`
- `transport_device_id`
- `task_type_id`
- `actual_start_time`
- `actual_end_time`
- `sn`
- `rt_message`

轨迹点字段：

- `received_at`
- `longitude`
- `latitude`
- `altitude`
- `speed`
- `pitch`
- `soc`
- `odometer`

初步判断：

- `speed` 更像 m/s，不是 km/h。样本最大约 8-10，折算 29-36 km/h，符合矿卡速度。
- `altitude` 可用于坡度估计。
- `pitch` 可用于校验坡度或道路状态。
- `soc` 可用于估计能耗，但粒度较粗，适合先做路线级或坡段级聚合。
- `odometer` 可用于校验 GPS 轨迹距离。
- `task_type_id` 样本中主要有 `101/102/103/104`，需要业务确认其含义。

## 资源文件

文件：`资源文件.json`，约 32MB，共 1972 个资源对象。

资源类型分布摘录：

| 类型ID | 数量 | 说明 |
|---:|---:|---|
| 116 | 1112 | HD临时车道 |
| 152 | 335 | HD卸料位 |
| 101 | 172 | HD车道 |
| 107 | 61 | HD限速区 |
| 153 | 29 | HD停车位 |
| 118 | 16 | HD均衡碾压区 |
| 110 | 16 | HD上下坡区 |
| 181 | 16 | HD排土工作区 |
| 151 | 13 | HD装料位 |
| 182 | 10 | HD装料工作区 |
| 102 | 8 | HD排土场 |
| 13 | 5 | 会车区 |
| 105 | 3 | HD换电站 |
| 113 | 3 | HD停车场 |
| 155 | 2 | HD换电位 |
| 50 | 1 | 矿边界 |

可用于建模的字段：

- 车道中心线：`central_curve.segment[].line_segment.point[]`
- 车道拓扑：`successor_uid`, `predecessor_uid`
- 道路属性：`width`, `direction`, `speed_limit`, `temp_road`
- 区域多边形：`polygon.point[]` 或 `gpsPoints`
- 设施连接：`enter_lane_id`, `leave_lane_id`
- 坡区属性：`up_speed_limit`, `down_speed_limit`, `empty_speed_limit`, `heavy_speed_limit`

结论：

`资源文件.json` 可以作为真实矿山空间模型主数据源；GPS 数据可以作为真实运行速度和能耗校准数据源。

## task_type_id 推断补充

全量 GPS 与资源多边形关联后，`task_type_id` 可以初步解释：

- `101`: 空车从排土/卸料端返回装料区。主路线 `dump_site -> loading_area`，SOC/km 低，整体下坡。
- `102`: 装料区到排土/卸料端的重载运输。主路线 `loading_area -> dump_site`，SOC/km 明显最高，整体上坡。
- `103`: 停车场出入/回收任务。绝大多数任务终点落到停车场。
- `104`: 换电相关任务。绝大多数任务终点落到换电位。

该结论来自数据证据，不是现场系统字典。后续拿到业务字典后应把 `outputs/task_type_inference.json` 中的推断映射替换为确认映射。

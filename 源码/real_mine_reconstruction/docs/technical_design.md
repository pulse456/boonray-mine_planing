# 技术设计：真实矿山重建与 energy_model 校准

## 1. 总体路线

真实矿山模型应由两层数据构成：

1. 静态地图层：来自 `资源文件.json`。
2. 运行校准层：来自车辆 GPS 任务轨迹。

静态地图层生成真实路网、设施、区域约束；运行校准层生成路段速度表和能耗估计表。

## 2. 数据流

```text
资源文件.json
  -> parse_resources
  -> real_lanes.json / real_facilities.json / resource_summary.json
  -> build_real_road_segments
  -> real_road_segments.json

GPS JSON files
  -> inspect_data_schema
  -> map_match_gps_sample / full map matching
  -> matched_gps_sample.json / matched_gps_full.json
  -> infer_trip_state
  -> calibrate_speed_energy_table
  -> energy_speed_table.json

energy_speed_table.json + real_road_segments.json
  -> real energy_model.py
  -> simulator
```

## 3. 路网重建

### 3.1 车道解析

优先使用资源类型：

- `101 HD车道`
- `116 HD临时车道`

每条车道解析：

- `uid`
- `central_curve`
- `width`
- `direction`
- `speed_limit`
- `temp_road`
- `successor_uid`
- `predecessor_uid`

### 3.2 道路切段

把每条车道中心线按 `segment_length_m=30` 切成路段：

```text
segment_id
lane_uid
x1, y1, z1
x2, y2, z2
distance_m
grade_ab_pct
grade_ba_pct
speed_limit
width
temp_road
```

后续 `energy_model.py` 的真实查询粒度就是这个 `segment_id + direction + truck_type + payload_state`。

## 4. 设施与区域

设施类型：

- 换电站：105
- 换电位：155
- 停车场：113
- 装料位：151
- 装料工作区：182
- 卸料位：152
- 排土场：102
- 排土工作区：181

区域约束：

- 限速区：107
- 上下坡区：110
- 均衡碾压区：118
- 禁停区：114
- 会车区：13
- 矿边界：50

这些区域应通过点在多边形内、或 `overlap` 中的 lane_id/start_s/end_s 映射到道路段。

## 5. GPS 匹配

第一版采用最近路段匹配：

1. 过滤低速点，例如 `speed < 0.5 m/s`。
2. 对每个 GPS 点找最近路段。
3. 若距离小于 `max_match_distance_m=25`，认为匹配成功。
4. 输出点到 `segment_id/lane_uid` 的映射。

全量版本需要空间索引，否则 2GB GPS 数据直接 O(N*M) 会很慢。可以后续引入网格索引，不一定需要第三方库。

## 6. 载重状态推断

GPS 中暂未看到直接载重字段。建议推断规则：

- 从装料位/装料工作区出发，到卸料位/排土场/卸煤点方向：满载。
- 从卸料位/排土场返回装料区域方向：空载。
- 到换电站/停车场：空载或未知，按任务上下文判断。
- `task_type_id=101/102/103/104` 的业务含义需要向现场系统确认。

在未确认前，校准表中 payload_state 只能标为 `unknown_payload`。

## 7. 速度与能耗校准

### 7.1 速度表

聚合维度：

```text
segment_id, direction, truck_type, payload_state
```

统计：

- sample_count
- speed_kmh_mean
- speed_kmh_p50
- speed_kmh_p85
- speed_kmh_p95
- stop_ratio

### 7.2 能耗表

GPS 的 SOC 粒度通常不足以直接估计每 30m 小段能耗。推荐分两层：

1. 路线级：按任务或连续行驶片段估计 SOC/km。
2. 路段级：用坡度、载重、速度、路况把路线级能耗分摊到路段。

最终输出：

```text
segment_id
truck_type
payload_state
direction
speed_kmh_p50
speed_kmh_p85
soc_delta_pct_per_km
energy_kwh_per_km, optional
confidence
```

## 8. 与现有仿真器集成

现有 `src/energy_model.py` 已复制到本任务目录。后续改造原则：

1. 优先读取 `outputs/energy_speed_table.json`。
2. 查到真实记录时，直接返回真实速度/能耗估计。
3. 查不到时，回退到当前经验公式。
4. 保持 `query_speed_energy(truck_type, payload, segment, direction)` 接口不变。

这样仿真器、调度策略和前端不用大改。

## 9. 验证指标

真实模型校准后，需要用历史数据回放验证：

- 路段匹配成功率。
- 任务行驶时间误差。
- 任务 SOC 消耗误差。
- 路线距离误差：GPS/odometer/地图距离三者对比。
- 挖机/卸料/换电区域识别准确率。
- 21 小时产量和排队时间与历史记录的误差。

## 10. 初始化运行记录

当前脚本已在本地跑通：

```text
01_inspect_data_schema.py -> outputs/data_schema_report.json
02_parse_resources.py -> lanes=1284, facilities=395, regions=124
03_build_real_road_segments.py -> segments=151103
04_map_match_gps_sample.py -> sample points=898, matched=834, now uses grid spatial index
05_calibrate_speed_energy_table.py -> table rows=822
06_full_gps_match_and_calibrate.py -> points=5,530,051, moving=3,157,013, matched=2,953,360, match rate over moving=93.55%, rows=4,007
```

空间索引已实现于 `src/spatial_index.py`。当前全量处理已经跑通，下一步工程重点是：

1. 解释 `task_type_id=101/102/103/104` 的业务含义。
2. 用装料位/卸料位/排土场/换电站区域推断空载、满载和补能状态。
3. 把 `energy_speed_table_full.json` 接入真实版 `energy_model.py`。
4. 用历史任务行驶时间和 SOC 消耗验证速度/能耗表。


## 11. 空间索引与全量处理结果

已新增：

- `src/spatial_index.py`
- `scripts/06_full_gps_match_and_calibrate.py`

处理策略：

- 道路段按 30m 聚合，共 5,710 段。
- 空间索引网格大小默认使用 `candidate_search_radius_m=60`。
- GPS 点过滤 `speed < 0.5 m/s` 的低速/停车点。
- 对移动点匹配最近道路段，最大匹配距离 25m。
- 输出全量聚合表，不输出全量逐点明细。

全量结果：

```text
tasks: 3276
points: 5530051
low_speed_points: 2373038
moving_points: 3157013
matched_points: 2953360
unmatched_points: 203653
matched_rate_over_moving: 0.935492
elapsed_sec: 522.842
energy_speed_table_full rows: 4007
```

输出文件：

- `outputs/full_match_summary.json`
- `outputs/energy_speed_table_full.json`
- `outputs/matched_gps_full_sample.json`

`energy_speed_table_full.json` 已可作为真实速度表雏形，但还不是最终能耗表，因为载重状态仍需推断，SOC 能耗也需要按任务级/路线级分摊。

## 12. task_type_id 数据驱动推断

在没有业务字典的情况下，已使用 `scripts/07_infer_task_types.py` 将任务起点、终点、低速停留点、SOC/里程/海拔变化和任务序列关联到资源区位。

全量结果：

```text
101: empty_return_to_loader
  task_count=1351
  top_route=dump_site->loading_area
  soc_drop_pct_per_km_mean=0.5409
  altitude_delta_m_mean=-126.8777

102: loaded_haul_to_dump
  task_count=1436
  top_route=loading_area->dump_site
  soc_drop_pct_per_km_mean=3.6753
  altitude_delta_m_mean=140.6730

103: parking_departure_or_return
  task_count=164
  end_category parking_lot=162
  soc_drop_pct_per_km_mean=0.7621

104: battery_service_or_access
  task_count=325
  end_category battery_swap_position=323
  soc_drop_pct_per_km_mean=0.5345
```

强序列证据：

```text
101->102: 1317
102->101: 992
104->101: 278
102->104: 218
102->103: 135
103->104: 101
```

解释：101/102 构成主要运输循环；102 后接 104/103 表示重载卸完后可能去换电或回停车场；104 后接 101 表示换电后返回装料区继续循环。

## 13. 真实 energy_model 接入

已新增 `scripts/08_build_real_energy_model_table.py`，输出 `outputs/real_energy_model_table.json`。

表结构分两层：

- `rows`: 按 `segment_id + direction + task_type_id + truck_type` 展开。
- `lookup_rows_best_by_payload`: 按 `segment_id + direction + truck_type + payload_state` 选择样本数最高的查询行。

`src/energy_model.py` 已改造为：

1. 优先查 `real_energy_model_table.json`。
2. 查到真实记录时使用 GPS p50 速度，不再用理论最低速度截断。
3. SOC/能耗使用 task_type 级 SOC/km 乘以路段距离。
4. 查不到真实记录时回退经验公式。

当前局限：能耗还不是独立的 30m 路段观测值，而是任务类型 SOC/km 的第一版分摊。后续可用坡度、速度、载重和电池功率数据进一步做路段级分摊校准。

## 14. 真实 GIS 可视化

已新增：

```text
real_mine_reconstruction/web/index.html
real_mine_reconstruction/web/app.js
real_mine_reconstruction/web/style.css
real_mine_reconstruction/web/viewer_data.json
```

页面功能：

- 150m GIS 参考网格。
- 真实道路段图层，支持速度、SOC/km、样本数、坡度切换。
- 支持 `loaded/empty` 和 `ab/ba` 方向切换。
- 设施和区域多边形显示。
- GPS 样本点和运行点动画。
- 任务类型推断卡片。

验证结果：

```text
roads=5710
facilities=395
regions=124
gps_sample=3000
taskCards=4
console_errors=0
```

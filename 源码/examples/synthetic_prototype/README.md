# 无人电动矿卡 GIS 仿真原型

## 运行方式

本机 Python 命令使用 Windows 启动器 `py`：

```powershell
py -m src.run_pipeline
py -m src.server --port 8001
```

打开：

```text
http://127.0.0.1:8001/web/index.html
```

## 文件结构

```text
src/
  energy_model.py        # 速度/能耗查询接口，未来接入真实数据优先替换这里
  mine_model.py          # GIS 网格、道路切段、设施、车辆场景生成
  dispatch_policies.py   # basic rule 和增强调度策略
  simulator.py           # 离散时间仿真器，处理车辆、排队、换电、班末返回停车场
  run_pipeline.py        # 生成 scenario.json 并运行 basic/smart 仿真

data/
  scenario.json          # 场景、地块、道路段、速度图层
  simulation_basic.json  # Basic Rule 仿真轨迹和 KPI
  simulation_smart.json  # 增强规则仿真轨迹和 KPI

web/
  index.html             # GIS 风格可视化入口
  app.js                 # 地块、速度图层、车辆轨迹绘制
  style.css              # 页面样式
```

## 当前默认设定

- 网格地块：30 m。
- 道路切段：约 30 m 一段。
- 车型：`dn145` 60 辆，载重 100 t；`dn105` 40 辆，载重 60 t。
- 车辆初始状态：100 辆车满电从停车场出发。
- 班次：21 小时，最后 60 分钟停止派新运输任务并进入收车逻辑。
- 班末：车辆换满电后返回停车场；仿真会继续收车阶段直到 100/100 返回。
- 换电站：5 个站，每站 5 块电池、1 个换电工位、最多 3 块电池并行 1C 充电。

## 替换真实速度/能耗数据

只需要保持 `src/energy_model.py` 的主接口不变：

```python
query_speed_energy(truck_type, payload, segment, direction)
```

返回字段保持：

```text
speed_kmh, travel_time_min, energy_kwh, soc_delta_pct
```

后续可以把当前经验公式替换为：

- 查表：cell_id + truck_type + payload + direction。
- 回归模型：坡度、曲率、路况、载重、速度限制输入模型。
- 真实轨迹校准模型：用 GPS/SOC/载重历史数据反推。

## 参数配置

统一配置文件：

```text
data/simulation_config.json
```

页面底部“仿真参数设置”可以修改：

- basic rule：强制换电 SOC、预防换电 SOC、安全保留 SOC、队列阈值。
- 换电流程：进站、机械换电、出站时间。
- 换电站能力：电池数量、初始满电池、并行 1C 充电数量。
- 总仿真时间、额外收车仿真时间、装车时间、班末停止派新任务时间。

点击“仅保存”会写回配置文件；点击“保存并重新仿真”会重新生成 `scenario.json`、`simulation_basic.json`、`simulation_smart.json` 并刷新页面。

## 状态统计说明

页面当前状态现在拆成：路上行驶、装/卸/换电、排队车辆、停车场、待派/空闲、其他状态、状态合计。状态合计应等于 100。

默认总仿真时间为 1260 分钟，也就是 21 小时。`额外收车仿真 min` 默认为 0；如果设为大于 0，时间轴会显示 21 小时之后的回场补能过程。

排队车辆很多不是车辆消失，而是当前参数下系统瓶颈明显：100 辆车同时服务 10 台挖机和 5 个单工位换电站，且 basic/smart 策略还比较简单，容易把车辆集中派到局部队列。后续优化目标之一就是降低这些队列，同时不能牺牲 21 小时总产量。


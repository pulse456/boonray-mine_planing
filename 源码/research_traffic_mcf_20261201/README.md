# 窄路限容下的通行日历配对实验

在工作树根目录运行：

```powershell
py -3.12 -B -X utf8 research_traffic_mcf_20261201/study.py run --workers 4
```

研究入口核验方向感知参考、联动放行和硬时隙预留三组兼容归档。主实验仅运行新增通行日历的两种微批触发配置，使用种子 20884002–20884005 和既有入口限容工况。运行中断后可安全重用校验值一致的已完成记录。两个短班次工程检查的记录分别在 `engineering_initial` 和 `engineering`。

`traffic_policy.py` 用 300 s 的占用日历估计下游余位、路口延误和对向车辆的边际等待。首个动作通过原安全准入后提交，同批剩余请求根据已公开的任务更新代价。变更仅在研究原型生效。D3QN 配置沿用原网络，等待加分通过独立短班次工程样本调整，正式配对前锁定。

`results.json` 包含逐种子指标和归档基准。运行归档及独立回放分别位于 `runs` 与 `replay`，路径及哈希由 `design.json` 和结果记录保留。使用带 `python-docx` 的工作区 Python 运行 `report.py` 生成 Word。

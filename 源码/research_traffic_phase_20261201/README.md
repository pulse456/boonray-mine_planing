# 窄路方向排队配对实验

在工作树根目录运行：

```powershell
py -3.12 -B -X utf8 research_traffic_phase_20261201/run_phase.py run --workers 4
py -3.12 -B -X utf8 research_traffic_phase_20261201/review_traces.py
```

运行入口只执行 `phase_supply`。它核对三个历史方案在 20884002–20884005 上的路网、资源、限容、常态联合波动与回放哈希。保持上一版选择性触发和批内逐车提交后重算。短班预检另用 20884001，正式班次和回放存于 `runs`、`replay`，位置及哈希写入结果。

预测使用公共排队与已承诺任务。S00071@96 的两端排队预测考虑核心区方向、同向间隔及对向优先。剥离铲补位按偏晚到达仍可填充的空档计价。S00110@99 的远期残余等待衰减并受实际放行间隔约束。沙箱实现与正式软件分开。

`review_traces.py` 使用结果及归档生成 20884003、20884005 的分路段统计。用带 `python-docx` 的工作区 Python 执行 `report.py` 生成 Word 文件。

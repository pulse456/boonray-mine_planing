# 换电站停运与复运实验复现

本目录使用独立的研究入口，复用上一轮的扩展矿区模型、常态联合波动以及设施停运执行层。在 PowerShell 中从项目根目录运行：

```powershell
py -3.12 -u research_swap_recovery_20261201/run_campaign.py --workers 10
py -3.12 -u research_swap_recovery_20261201/analyze_review.py
```

第一个命令先核验原 SS-AMBC、前瞻 R14 的40份有故障和40份无故障归档，再按顺序运行两个新增版本。中断后重用相同命令，经过设计和回放校验的已完成运行直接复用。指定 `--stage station_calendar` 或 `--stage preventive_review` 可只恢复一个阶段。

- `station_calendar` 按公开到站时间、已承诺安排、工位和满电包就绪时刻评估站点，给同批申请提供互斥的预测时隙。
- `preventive_review` 在阶段一基础上重检先做下一趟运输后的换电可行性。当同物料、同等预期任务数的换电优先路径更及时且安全时，重新排列当前运输候选。

新增逻辑仅在观测到 FAC_027 停运后、复运后120分钟内启用。原无故障归档用于两阶段的无故障对照，原来负责建模、任务准入、执行和审计的代码均从原路径加载。结果保存在 `runs` 与 `replays`。分析以 `design.json` 和 `analysis.json` 中的归档索引、哈希和逐种子结果为依据。

使用安装了 `python-docx` 的工作区 Python 运行 `word_report.py` 生成 Word 文件。采用已有比较种子进行配对复核。

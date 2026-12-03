# 立即清空MCF基线

这是V7后的独立机制诊断目录，不修改V7代码、模型、配置、历史结果或默认软件策略。

## 实现

复用`../mine_operations_v7_ssambc_20261020/operations_engine.py`，调用：

```python
engine.run("fixed_0p050", config_override={"batch_window_min": 0.0}, ...)
```

虽然底层分配器调用名为`fixed_0p050`，真实参数覆盖为零等待，归档中的`label=immediate_mcf`，并显式记录`engine_policy`和`config_override`。这不是把旧0.050分钟结果改名。生产代价、候选筛选、批量上限20、资源预约、换电与返场保护均不变。不训练神经网络，不主动等待，但允许同一事件时刻已经到达的请求联合匹配。

## 复现

在仓库根目录使用原科学计算环境：

```powershell
py -3.12 mine_operations_v8_immediate_20261020/run_baseline.py --workers 5
```

六配置及五个既有验证种子写入`inputs/manifest.json`；已有结果按输入与引擎散列恢复，不覆盖旧实验。共30次科学运行，另加一次350车配置确定性复核，不计入科学均值。每次回放经独立审计。报告同时比较固定MCF、原冻结D3QN、重训D3QN、A和B；A另做逐种子完整执行回放一致性检查。

## 统计与限制

本轮使用已看过结果的验证种子，是后验机制诊断，不是20种子确认性测试，也不重开前期正式比较闸门。均值以五次运行计算；资源等待为整个班次装载、卸载、换电队列之和除以矿车数。最低到站SOC均值与跨种子绝对最低值分开保存。费用仅为统一示例，不代表实测企业成本。

主要输出：`立即清空MCF对比分析.md`、`results/analysis.json`、`results/completed.json`、`results/verification.json`与30份可独立回放日志。

# Direct-action D3QN pilot

本目录是独立于V12的探索性实现；不覆盖旧模型、旧实验或论文。

## 范围

- 固定100车、10铲、5站、每站5个电池周转名额；1260分钟班次。
- 两类工况各12个训练班次、2个检查点各2个验证班次、5个配对测试种子。
- 新增24训练、8验证、10测试；短工程检查和失败验证的无干预诊断不计入测试样本。
- 基线使用V12同配置、同5种子已有记录，不重新仿真。
- 标准Dueling Double-DQN直接选择装卸点组合、换电站、等待及返场；不调用MCF，也不读取MCF代价。
- 路径查询、物料兼容性、安全可行性屏蔽、执行与独立审计仍然存在；不是连续驾驶控制或整车队联合动作学习。

## 运行

需要本目录与已冻结的 `mine_operations_v12_joint_20261021` 同级。仿真使用Python3.12及numpy、scipy、ortools、torch。V12提供两类地图、资源配置、查询表与仿真内核。

```powershell
py -3.12 mine_operations_v13_direct_20261021/study.py engineering
py -3.12 mine_operations_v13_direct_20261021/study.py train
py -3.12 mine_operations_v13_direct_20261021/study.py validate
py -3.12 mine_operations_v13_direct_20261021/study.py test
py -3.12 mine_operations_v13_direct_20261021/diagnose_validation.py
py -3.12 mine_operations_v13_direct_20261021/verify.py
py -3.12 mine_operations_v13_direct_20261021/analyze.py
```

已存在的训练、验证和测试记录会复用。`inputs/design.json`锁定源码、父版本文件、预算和种子，不可修改这些文件后继续解释为同一试验。

## 结果边界

本轮测试共10次，8次通过完整审计；混合工况2次未完成班末返场，未删去失败运行。验证也有返场失败，混合工况未选出两次验证均合格的权重。候选间排序不等于达到生产发布条件。

每工况仅单个训练初始化、12班次从随机权重学习，未经收敛验证；既有触发模型是不同起点和动作空间。因此不能将结果作为直接强化学习性能上限，不能用弱基线论证MCF算法新颖性。所有数值及适用范围见中文分析报告。

`verify.py`在新进程独立检查全部18份验证/测试回放、随机字段、SOC与资源审计、冻结文件散列。失败按原样验证，不通过不改为通过。

`diagnose_validation.py`对已有失败验证无干预重放，独立保存准入计划与事后实际日历；实际日历仅用于失败诊断，从不输入策略，且完整回放必须与原验证完全一致。

底层兼容入口保留原引擎参数散列；包装后的直接策略参数散列和权重身份由`results/analysis.json`中`artifact_index`提供。不要仅凭原实例化策略名判断是否运行了MCF。

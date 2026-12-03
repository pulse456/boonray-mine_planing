# 矿用电动载运装备论文方法与软件迁移材料

本材料把论文中的历史数据处理、工况标定、矿场建模、路线查询、联合调度和费用评价整理为可供开发者重新实现的契约。版本为1.0.0，编制日期为2026年10月17日。

先阅读同目录的Word总说明，再按docs中的方法、矿场编辑、接口及验收文档实施。机器可读的权威定义为schemas/contract.schema.json与api/openapi.json。字段字典由同一Schema生成，避免三套字段口径不一致。

## 当前交付的能力

这是说明书、开发规范、数据模板、教学样例和可执行校验工具的组合，不是已完成通用矿场导入的新软件。所有/v1业务接口均为待实现接口。已有本地原型的实际接口与限制另见现有实现映射。

examples下全部数据和API响应均为合成教学夹具，不是论文数据，不是企业实测，也不是通过目标API运行生成的预测。校验通过表示结构、引用和规定的语义检查通过，不能证明仿真算法、能耗拟合、投影精度或生产安全已经通过验收。

## 阅读顺序

1. docs/01_总流程与对象管理.md。
2. docs/02_方法实现与模块契约.md。
3. docs/04_矿场构建与微调.md及docs/06_模型版本与新矿估算.md。
4. docs/03_数据字典.md、docs/05_接口说明.md及对应机器规范。
5. docs/09_四条示例流程.md，最后执行验证工具和开发验收。

## 运行材料包校验

需要Python 3.11及以上。在解压目录中安装验证依赖后执行：

```powershell
python -m pip install -r requirements.txt
python tools/validate_bundle.py --write-report
python -m unittest discover -s tests -v
```

工具只校验本材料包，不上传数据，不启动现有软件，不重新训练模型，不运行论文仿真。生成的verification报告与论文结果分开保存。依赖锁定快照另见verification/dependency_versions.json。

## 文件索引

| 目录 | 用途 |
| --- | --- |
| docs | 开发说明、字段字典、现有实现及验收清单 |
| schemas | JSON Schema 2020-12，共享数据定义 |
| api | OpenAPI 3.1接口定义，JSON为其合法序列化格式 |
| templates | 带示例行的UTF-8 CSV模板，不是空表 |
| examples | 四条工作流、GeoJSON、JSON、JSONL及请求响应 |
| tools | 材料包检查与少量可执行规则示例 |
| tests | 契约、边界、费用及教学回放一致性测试 |
| reference | 原实现定位、哈希和冻结回归锚点 |
| verification | 本次校验记录及覆盖边界 |

package_manifest.json记录交付文件的SHA256；它用于确认交付版本，不能替代数据质量或执行审计。

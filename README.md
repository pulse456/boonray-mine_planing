# 矿山运营决策工作台 V5.4.0

面向纯电动矿卡露天矿运输运营的 Windows 工作台。V5.4.0 包含道路与设施编辑，百车运营方案及资源矩阵，二维与三维回放，实车 GPS/SOC 对照，以及五类工况和按载重显示的车速、净电量曲线。

## 获取运行版

本仓库为私有仓库。需要有访问权限的 GitHub 账号、GitHub CLI 和 Windows x64 Python 3.12 来取得数据。请把仓库克隆到 D 盘短路径。下载完成后，Windows 运行版可离线启动。

    gh auth login
    git clone --branch v5.4.0 https://github.com/pulse456/boonray-mine_planing.git D:\MineWorkbench
    cd D:\MineWorkbench
    py -3.12 .\tools\fetch_release_assets.py --profile runtime
    .\启动工作台.cmd

默认打开原煤剥混合项目的交接副本。资源方案对比矩阵提供已保存的班次、费用、审计和回放。GitHub 版本附件入口为 [V5.4.0 Release](https://github.com/pulse456/boonray-mine_planing/releases/tag/v5.4.0)。

## 继续开发和复刻

| 方式 | 下载内容 |
| --- | --- |
| runtime | Windows 可运行程序、项目、既有工作台运行、演示视频和字幕 |
| developer | 加入桌面应用构建资产、离线依赖、原始地图和论文冻结归档 |
| full | 加入两批原始 GPS/SOC 遥测和现有研究数据、模型与结果 |
| only | 指定、单独补齐列出的数据组 |

    py -3.12 .\tools\fetch_release_assets.py --list
    py -3.12 .\tools\fetch_release_assets.py --profile developer
    .\安装开发环境.cmd
    .\启动源码调试.cmd
    .\构建Windows版.cmd

如需使用原始数据重新做车辆曲线校准，可以运行以下命令补齐遥测资料。

    py -3.12 .\tools\fetch_release_assets.py --only raw-gps

Python 安装程序和固定哈希的离线依赖在 offline-dev 附件内。机器尚未装 Python 时，可先在 Release 页面下载该组，按包内目录安装 Python 3.12，再执行取数命令。其他组件也可从 Release 逐个下载。取数命令校验附件 SHA-256，发现本地文件冲突时建议用干净的 checkout。

## 代码与数据

- [开发与数据说明](交接说明/开发与数据说明.md) 说明模块、路径、复刻和验收。
- [桌面源码](源码/desktop_app) 以 main.py 为入口，覆盖界面、三维、模型和工作进程。
- [实验协议](源码/experiment_protocol_20261023/README.md) 记录原固定种子、模型范围和复用方式。冻结论文文件和工作台结果各按归档保存。
- [发布数据索引](release-assets.json) 记录每个下载项的大小、用途、安装路径约定和 SHA-256。
- [车辆工况验收](交接说明/车辆工况验收.json) 和 [资源矩阵验收](交接说明/资源矩阵验收.json) 记录交接构建结果。

在开发配置下，源码/desktop_app 的构建命令可重复生成 Windows 程序，构建产物默认输出到 工作台/开发构建。包内仅为移机调整了工作台与冻结档案的路径解析。旧主分支内容保留在历史提交和 pre-v5.4.0-legacy 标签。

原始轨迹含实车位置和矿区资料。仓库维持私有，需按项目授权共享。


核查原项目、工作台 696 条回放和论文冻结文件，可在取得开发材料并安装依赖后运行：

    .\.venv\Scripts\python.exe -X utf8 .\tools\verify_reproduction.py

[完整复刻验收](交接说明/完整复刻验收.json) 记录从独立检出还原后的文件与回放校验。运行版和数据均可从 V5.4.0 的版本附件取得。

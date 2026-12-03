"""Build the mathematical problem-definition DOCX.

This script intentionally uses only the Python standard library to generate a
DOCX package, because python-docx is not available in the current environment.
"""

from __future__ import annotations

import html
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "无人电动矿卡调度优化问题数学定义.docx"


def esc(text: object) -> str:
    return html.escape(str(text), quote=False)


def r(text: object, bold: bool = False, italic: bool = False) -> str:
    props = []
    if bold:
        props.append("<w:b/>")
    if italic:
        props.append("<w:i/>")
    text = str(text)
    parts = []
    for idx, line in enumerate(text.split("\n")):
        if idx:
            parts.append("<w:br/>")
        parts.append(f'<w:t xml:space="preserve">{esc(line)}</w:t>')
    return f"<w:r>{'<w:rPr>' + ''.join(props) + '</w:rPr>' if props else ''}{''.join(parts)}</w:r>"


def p(text: object = "", style: str | None = None, keep_next: bool = False) -> str:
    ppr = []
    if style:
        ppr.append(f'<w:pStyle w:val="{style}"/>')
    if keep_next:
        ppr.append("<w:keepNext/>")
    return f"<w:p>{'<w:pPr>' + ''.join(ppr) + '</w:pPr>' if ppr else ''}{r(text)}</w:p>"


def formula(text: str) -> str:
    return p(text, style="Formula")


def note(text: str) -> str:
    return p(text, style="Note")


def cell(text: object, width: int, header: bool = False) -> str:
    style = "TableHeader" if header else "TableText"
    paras = "".join(p(line, style=style) for line in str(text).split("\n"))
    fill = '<w:shd w:fill="E8EEF5"/>' if header else ""
    return (
        f"<w:tc><w:tcPr><w:tcW w:w=\"{width}\" w:type=\"dxa\"/>"
        f"<w:tcMar><w:top w:w=\"80\" w:type=\"dxa\"/><w:bottom w:w=\"80\" w:type=\"dxa\"/>"
        f"<w:start w:w=\"120\" w:type=\"dxa\"/><w:end w:w=\"120\" w:type=\"dxa\"/></w:tcMar>{fill}</w:tcPr>{paras}</w:tc>"
    )


def table(headers: list[str], rows: list[list[object]], widths: list[int]) -> str:
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    borders = "".join(
        f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="D0D7DE"/>'
        for side in ["top", "left", "bottom", "right", "insideH", "insideV"]
    )
    xml = [
        "<w:tbl>",
        (
            '<w:tblPr><w:tblW w:w="9360" w:type="dxa"/><w:tblInd w:w="120" w:type="dxa"/>'
            '<w:tblLayout w:type="fixed"/><w:tblBorders>'
            + borders
            + "</w:tblBorders></w:tblPr>"
        ),
        f"<w:tblGrid>{grid}</w:tblGrid>",
        "<w:tr>" + "".join(cell(h, widths[i], header=True) for i, h in enumerate(headers)) + "</w:tr>",
    ]
    for row in rows:
        xml.append("<w:tr>" + "".join(cell(row[i], widths[i]) for i in range(len(widths))) + "</w:tr>")
    xml.append("</w:tbl>")
    return "".join(xml)


def page_break() -> str:
    return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


def content() -> str:
    body: list[str] = []
    body.append(p("无人电动矿卡调度优化问题的数学抽象定义", style="Title"))
    body.append(p("面向真实矿山路网、换电站约束与近实时滚动调度的形式化建模", style="Subtitle"))
    body.append(note("版本：数学问题定义稿；默认班次长度 H=21 h。本文档把原始问题整理为可用于仿真、优化求解和论文表述的数学模型。"))

    body.append(p("1. 问题边界", style="Heading1"))
    body.append(
        p(
            "研究对象是露天矿无人电动矿卡系统。系统包含无人矿卡、挖机、装卸点、排土/卸煤区域、换电站、电池库存和矿区道路网络。调度系统需要在近实时条件下决定车辆下一步执行运输、等待、换电或回场等动作。"
        )
    )
    body.append(
        p(
            "该问题不是单纯车辆路径问题，也不是单纯换电排队问题，而是带有能量约束、服务资源约束、道路时变通行时间和队列反馈的动态调度优化问题。"
        )
    )
    body.append(note("建模原则：精确全局优化模型用于定义问题边界；工程求解采用滚动时域优化和离散事件仿真近似。"))

    body.append(p("2. 集合、索引与时间结构", style="Heading1"))
    body.append(
        table(
            ["符号", "含义"],
            [
                ["I", "矿卡集合，i ∈ I。当前矿区约 100 辆车，可按车型扩展为 I_m。"],
                ["M", "车型集合，例如 dn145、dn105。"],
                ["E", "挖机集合，e ∈ E，当前约 10 台。"],
                ["B", "换电站集合，b ∈ B，当前约 5 个。"],
                ["N, A", "道路网络节点集合 N 与有向道路段集合 A。道路段按 30 m 左右切分。"],
                ["K", "运输任务类型集合，K={coal, spoil}，分别表示煤矿运输和渣土运输。"],
                ["D", "卸载目的地集合，包括排土场、卸煤点等。"],
                ["T", "离散时间集合，t=0,1,...,H。默认时间步 Δ=1 min，H=1260 min。"],
                ["Ω(t)", "滚动优化在时刻 t 能看到的系统状态信息。"],
            ],
            [1600, 7760],
        )
    )

    body.append(p("3. 参数定义", style="Heading1"))
    body.append(
        table(
            ["参数", "含义"],
            [
                ["Q_i^k", "车辆 i 完成一次任务 k 的有效载重，单位 t。dn145 可取 100 t，dn105 可取 60 t。"],
                ["w_k", "任务 k 的产量权重。若没有生产优先级，先取 w_coal=w_spoil=1。"],
                ["τ_a^{m,l,d}", "车型 m、载重状态 l、方向 d 在道路段 a 上的通行时间。"],
                ["g_a^{m,l,d}", "车型 m、载重状态 l、方向 d 在道路段 a 上的 SOC 消耗或能耗。"],
                ["s_i^min", "车辆 i 最低安全 SOC。默认 15%。"],
                ["s^force", "强制换电 SOC 阈值。Basic Rule 中默认 30%。"],
                ["s^pre", "预防换电 SOC 阈值。Basic Rule 中默认 40%。"],
                ["L_e", "挖机 e 单车装载服务时间，可由历史数据估计。"],
                ["U_d", "卸载点 d 单车卸载服务时间。"],
                ["c_b", "换电站 b 同时换电服务台数量。若未知，初版取 c_b=1。"],
                ["ρ_b", "换电站 b 可同时满功率充电的电池数，受站点总功率限制。"],
                ["P_b^max", "换电站 b 总充电功率上限。"],
                ["Cap_a", "道路段 a 的容量或会车约束上限。"],
            ],
            [2200, 7160],
        )
    )

    body.append(p("4. 状态变量与决策变量", style="Heading1"))
    body.append(p("4.1 状态变量", style="Heading2"))
    body.append(
        table(
            ["变量", "含义"],
            [
                ["loc_{i,t}", "车辆 i 在 t 时刻的位置，可为道路段、挖机、卸载点、换电站或停车场。"],
                ["soc_{i,t}", "车辆 i 在 t 时刻的 SOC。"],
                ["q^E_{e,t}", "挖机 e 前的排队车辆数。"],
                ["q^B_{b,t}", "换电站 b 前的排队车辆数。"],
                ["F_{b,t}", "换电站 b 在 t 时刻可用满电电池数。"],
                ["C_{b,t}", "换电站 b 在 t 时刻处于充电状态的电池数。"],
                ["u^E_{e,t}", "挖机 e 是否处于工作状态。"],
            ],
            [2200, 7160],
        )
    )
    body.append(p("4.2 决策变量", style="Heading2"))
    body.append(
        table(
            ["变量", "定义"],
            [
                ["x_{i,e,k,t} ∈ {0,1}", "若 t 时刻车辆 i 被派往挖机 e 执行任务 k，则为 1。"],
                ["y_{i,b,t} ∈ {0,1}", "若 t 时刻车辆 i 被派往换电站 b，则为 1。"],
                ["r_{i,a,t} ∈ {0,1}", "若车辆 i 在 t 时刻占用道路段 a，则为 1。"],
                ["l_{i,t} ∈ {empty, loaded}", "车辆 i 在 t 时刻的载重状态。"],
                ["h_{i,k,t} ∈ {0,1}", "若车辆 i 在 t 时刻完成任务 k 并形成有效产量，则为 1。"],
                ["z^S_{i,b,t} ∈ {0,1}", "若车辆 i 在 t 时刻正在换电站 b 接受换电服务，则为 1。"],
                ["v_{b,m,t} ∈ {0,1}", "若换电站 b 的电池 m 在 t 时刻以有效功率充电，则为 1。"],
            ],
            [2400, 6960],
        )
    )

    body.append(page_break())
    body.append(p("5. 目标函数", style="Heading1"))
    body.append(p("5.1 第一优先级：最大化班次有效运输量", style="Heading2"))
    body.append(p("班次总产量定义为完成任务的有效载重加权和："))
    body.append(formula("F_1 = Σ_{t∈T} Σ_{i∈I} Σ_{k∈K} w_k · Q_i^k · h_{i,k,t}"))
    body.append(formula("max F_1"))
    body.append(p("其中 h_{i,k,t}=1 表示车辆 i 在时刻 t 完成一次任务 k。若煤矿与渣土同等重要，可取 w_k=1；若煤矿更重要，可令 w_coal>w_spoil。"))

    body.append(p("5.2 第二优先级：最小化系统等待与拥堵", style="Heading2"))
    body.append(p("在产量相同或接近的解中，进一步最小化车辆排队、挖机空闲、换电站拥堵和低 SOC 风险："))
    body.append(
        formula(
            "F_2 = α_E · Σ_{e,t} Idle^E_{e,t} + α_Q · Σ_{i,t} Wait_{i,t}\n"
            "    + α_B · Σ_{b,t} q^B_{b,t} + α_S · Σ_{i,t} RiskSOC_{i,t} + α_R · Σ_{a,t} Cong_{a,t}"
        )
    )
    body.append(formula("min F_2   subject to F_1 ≥ F_1^* − ε"))
    body.append(p("这里 F_1^* 是第一阶段最大产量，ε 是允许的极小产量损失。例如 ε 可设为 0 或 0.5% 班次产量。"))

    body.append(p("5.3 单阶段加权形式", style="Heading2"))
    body.append(p("若工程上希望一次评分完成，可使用加权目标："))
    body.append(formula("max Z = F_1 − λ_E Σ Idle^E − λ_Q Σ Wait − λ_B Σ q^B − λ_S Σ RiskSOC − λ_R Σ Cong"))
    body.append(note("建议论文和问题定义中采用词典序目标；工程实现中可采用加权评分，便于快速滚动优化。"))

    body.append(p("6. 主要约束条件", style="Heading1"))
    constraints = [
        (
            "6.1 车辆动作唯一性",
            "同一车辆在同一决策时刻只能选择运输、换电、等待、回场等一种主动作。",
            "Σ_{e∈E}Σ_{k∈K} x_{i,e,k,t} + Σ_{b∈B} y_{i,b,t} + wait_{i,t} + park_{i,t} ≤ 1,  ∀i,t",
        ),
        (
            "6.2 路网流守恒",
            "车辆在道路网络中必须沿可行连通路径移动。对除起终点外的中间节点，进入流量等于离开流量。",
            "Σ_{a∈δ^-(n)} r_{i,a,t} − Σ_{a∈δ^+(n)} r_{i,a,t} = b_{i,n,t},  ∀i,n,t",
        ),
        (
            "6.3 通行时间与能耗约束",
            "道路段通行时间和能耗由真实路段、车型、载重、方向共同决定。",
            "τ_{i,a,t}=τ_a^{m_i,l_{i,t},d};   g_{i,a,t}=g_a^{m_i,l_{i,t},d}",
        ),
        (
            "6.4 SOC 状态转移",
            "车辆 SOC 随行驶能耗下降，完成换电后恢复到目标满电状态。",
            "soc_{i,t+1}=soc_{i,t} − Σ_{a∈A} g_{i,a,t}·r_{i,a,t} + swap_{i,t}·(s^full − soc_{i,t})",
        ),
        (
            "6.5 最低安全 SOC",
            "任何时刻车辆 SOC 不能低于安全保留阈值。",
            "soc_{i,t} ≥ s_i^min,  ∀i,t",
        ),
        (
            "6.6 派车可达性",
            "派发运输任务前，必须保证车辆完成任务后仍能到达某个可用换电站并保留安全 SOC。",
            "soc_{i,t} − G(path_to_loader) − G(haul_path) − min_{b∈B}G(path_to_b) ≥ s_i^min",
        ),
        (
            "6.7 挖机服务能力",
            "一台挖机同一时刻最多服务一辆矿卡，其他车辆进入挖机队列。",
            "Σ_{i∈I} load_{i,e,t} ≤ 1,  ∀e,t",
        ),
        (
            "6.8 物料类型一致性",
            "车辆只能从能够生产对应物料的挖机接任务。",
            "x_{i,e,k,t} ≤ avail_{e,k,t},  ∀i,e,k,t",
        ),
        (
            "6.9 卸载点服务能力",
            "排土场、卸煤点或破碎站的服务能力有限，超出部分形成队列。",
            "Σ_{i∈I} unload_{i,d,t} ≤ μ_d,  ∀d,t",
        ),
        (
            "6.10 换电站服务台能力",
            "每个换电站同一时刻接受机械换电的车辆数不能超过服务台数量。",
            "Σ_{i∈I} z^S_{i,b,t} ≤ c_b,  ∀b,t",
        ),
        (
            "6.11 满电电池库存",
            "车辆开始换电时，站内必须存在可用满电电池。",
            "Σ_{i∈I} startSwap_{i,b,t} ≤ F_{b,t},  ∀b,t",
        ),
        (
            "6.12 电池库存动态",
            "换电消耗满电电池，换下电池进入待充/充电队列，充满后补充满电库存。",
            "F_{b,t+1}=F_{b,t} − Σ_i startSwap_{i,b,t} + FullCharged_{b,t}",
        ),
        (
            "6.13 充电功率约束",
            "站点总功率限制决定可同时高功率充电的电池数。",
            "Σ_m v_{b,m,t} ≤ ρ_b;   Σ_m P_{b,m,t}·v_{b,m,t} ≤ P_b^max,  ∀b,t",
        ),
        (
            "6.14 道路容量与冲突约束",
            "窄路、会车区和交叉口可通过道路容量或冲突边集合建模。",
            "Σ_{i∈I} r_{i,a,t} ≤ Cap_a,  ∀a,t;   r_{i,a,t}+r_{j,a',t}≤1,  若(a,a')冲突",
        ),
        (
            "6.15 班次开始与结束约束",
            "班次开始车辆从停车场出发；班次结束车辆返回停车场，并满足回场补能要求。",
            "loc_{i,0}=Parking;   loc_{i,H}=Parking;   soc_{i,H}≥s^end",
        ),
    ]
    for title, desc, expr in constraints:
        body.append(p(title, style="Heading2"))
        body.append(p(desc))
        body.append(formula(expr))

    body.append(page_break())
    body.append(p("7. Basic Rule 基准策略的数学表达", style="Heading1"))
    body.append(p("Basic Rule 不作为最优模型的一部分，而作为对照策略 π_basic。其规则可写为分段决策函数："))
    body.append(
        formula(
            "π_basic(i,t)=\n"
            "  go_swap,  if soc_{i,t}<s^force\n"
            "  go_swap,  if s^force≤soc_{i,t}<s^pre and q^B_{b*,t}≤2\n"
            "  one_more_trip, if s^force≤soc_{i,t}<s^pre and q^B_{b*,t}>2 and feasibility(i,t)=1\n"
            "  transport, otherwise"
        )
    )
    body.append(p("其中 b* 是推荐换电站，feasibility(i,t)=1 表示车辆可以安全完成下一趟并到达某个换电站。优化方法必须在同一仿真环境中与 π_basic 对比。"))

    body.append(p("8. 滚动时域近实时优化模型", style="Heading1"))
    body.append(p("实际系统无法一次求解完整 21 小时全局模型。推荐在每个调度时刻 t_0 解一个窗口长度 W 的近似问题："))
    body.append(formula("max Z(t_0,W) = Σ_{t=t_0}^{t_0+W} Σ_{i,k} w_k Q_i^k h_{i,k,t} − penalty(t)"))
    body.append(formula("subject to current state Ω(t_0), constraints 6.1-6.15, and forecast demand/supply in [t_0,t_0+W]"))
    body.append(p("滚动求解只执行最近一个动作或短时间动作序列，到下一调度周期重新读取状态并再优化。"))
    body.append(
        table(
            ["模块", "工程含义"],
            [
                ["状态读取", "车辆位置、SOC、载重、队列、换电站电池库存、挖机状态。"],
                ["预测", "未来 30-90 min 的行驶时间、挖机产能、换电拥堵和卸载队列。"],
                ["候选生成", "为可决策车辆枚举挖机、任务类型、路径和换电站。"],
                ["快速评估", "用离散事件仿真计算产量、等待、低 SOC 风险和站点拥堵。"],
                ["局部改进", "用大邻域搜索 LNS 或模拟退火重排关键车辆。"],
                ["执行", "只下发当前最稳健的近期动作，下一周期再修正。"],
            ],
            [2200, 7160],
        )
    )

    body.append(p("9. 与真实数据建模的连接", style="Heading1"))
    body.append(p("在真实数据版本中，道路段 a 来自资源文件中的 HD 车道和临时车道，并按约 30 m 切分。GPS 匹配后可得到路段速度统计；SOC 目前适合先在任务级估计，再分摊到路段。"))
    body.append(
        formula(
            "τ_a^{m,l,d} = distance_a / v_a^{m,l,d}\n"
            "g_a^{m,l,d} ≈ SOCPerKm(task_type,l) · distance_a / 1000"
        )
    )
    body.append(note("当前真实数据已能支持路段级速度表；路段级能耗仍需要电池功率、电流或更高质量 SOC 数据进一步校准。"))

    body.append(p("10. 优化效果证明口径", style="Heading1"))
    body.append(p("使用同一批历史初始状态、同一道路网络和同一仿真参数，对比 Basic Rule 与优化策略。至少报告以下指标："))
    body.append(
        table(
            ["指标", "定义", "优化方向"],
            [
                ["班次总产量", "Σ w_k Q_i^k h_{i,k,t}", "越大越好"],
                ["煤矿/渣土分项产量", "按 k 分组统计完成载重", "越大越好"],
                ["车辆利用率", "行驶+装卸+换电服务时间 / 班次时间", "越高越好，但不能牺牲安全"],
                ["挖机空闲时间", "挖机可工作但无车服务的时间", "越小越好"],
                ["车辆排队时间", "装车、卸载、换电等队列等待时间", "越小越好"],
                ["换电站等待 P95", "车辆换电等待时间的 95 分位", "越小越好"],
                ["低 SOC 风险次数", "SOC 低于安全阈值或接近阈值的事件数", "越小越好"],
                ["站点负载均衡", "各换电站服务量和等待时间差异", "越均衡越好"],
            ],
            [1900, 5460, 2000],
        )
    )

    body.append(p("11. 建模缺口与待验证假设", style="Heading1"))
    body.append(
        table(
            ["缺口", "当前假设", "后续验证方式"],
            [
                ["task_type_id 业务字典", "101 空返、102 重载、103 回场、104 换电", "向调度系统确认字段含义"],
                ["换电站服务台数量", "每站 1 个机械换电工位", "现场流程与日志验证"],
                ["并行充电能力", "每站最多 3 块电池可满功率充电", "站点功率和充电机配置验证"],
                ["路段能耗", "任务级 SOC/km 分摊", "接入电池功率、电流或更高频 SOC"],
                ["道路容量/会车", "初版用简单容量约束", "根据道路宽度、会车区和交通规则建模"],
                ["挖机移动", "缓慢移动，按时间更新节点", "接入采掘推进计划和挖机定位"],
            ],
            [2200, 3300, 3860],
        )
    )

    body.append(p("12. 推荐论文表述", style="Heading1"))
    body.append(
        p(
            "本文研究一个带有电池换电约束和道路时变通行特性的无人电动矿卡动态调度问题。给定矿区道路网络、挖机与卸载点位置、换电站服务能力及电池库存状态，系统需要在滚动时间窗口内为车辆分配运输任务、路径和换电决策，使 21 小时班次内煤矿与渣土有效运输量最大，同时降低车辆排队、挖机空闲、换电拥堵和低 SOC 风险。该问题可形式化为带资源容量、能量状态转移、队列服务和道路冲突约束的混合整数动态优化问题。由于全局精确求解在百车规模下计算困难，本文采用离散事件仿真校准模型，并设计滚动时域启发式或大邻域搜索方法求近实时近似解。"
        )
    )

    body.append(
        '<w:sectPr><w:footerReference w:type="default" r:id="rIdFooter1"/>'
        '<w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/>'
        "</w:sectPr>"
    )
    return "".join(body)


def document_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<w:body>{content()}</w:body></w:document>"
    )


def styles_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:sz w:val="22"/></w:rPr></w:rPrDefault>
    <w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:sz w:val="22"/></w:rPr><w:pPr><w:spacing w:after="120" w:line="300" w:lineRule="auto"/></w:pPr></w:style>
  <w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:spacing w:before="0" w:after="160"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:b/><w:color w:val="0B2545"/><w:sz w:val="44"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Subtitle"><w:name w:val="Subtitle"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="200"/></w:pPr><w:rPr><w:color w:val="555555"/><w:sz w:val="24"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="360" w:after="200"/></w:pPr><w:rPr><w:b/><w:color w:val="2E74B5"/><w:sz w:val="32"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="280" w:after="140"/></w:pPr><w:rPr><w:b/><w:color w:val="2E74B5"/><w:sz w:val="26"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="200" w:after="100"/></w:pPr><w:rPr><w:b/><w:color w:val="1F4D78"/><w:sz w:val="24"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Formula"><w:name w:val="Formula"/><w:basedOn w:val="Normal"/><w:pPr><w:ind w:left="360"/><w:spacing w:before="80" w:after="120" w:line="280" w:lineRule="auto"/><w:shd w:fill="F4F6F9"/></w:pPr><w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math" w:eastAsia="Microsoft YaHei"/><w:sz w:val="20"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Note"><w:name w:val="Note"/><w:basedOn w:val="Normal"/><w:pPr><w:ind w:left="240"/><w:spacing w:before="80" w:after="120"/><w:shd w:fill="FFF8E1"/></w:pPr><w:rPr><w:color w:val="5F4B00"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="TableText"><w:name w:val="Table Text"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="0" w:line="280" w:lineRule="auto"/></w:pPr><w:rPr><w:sz w:val="20"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="TableHeader"><w:name w:val="Table Header"/><w:basedOn w:val="TableText"/><w:pPr><w:spacing w:after="0" w:line="280" w:lineRule="auto"/></w:pPr><w:rPr><w:b/><w:color w:val="0B2545"/><w:sz w:val="20"/></w:rPr></w:style>
</w:styles>"""


def footer_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:p>
    <w:pPr><w:pStyle w:val="Normal"/><w:jc w:val="right"/></w:pPr>
    <w:r><w:rPr><w:color w:val="777777"/><w:sz w:val="18"/></w:rPr><w:t>无人电动矿卡调度优化问题数学定义</w:t></w:r>
  </w:p>
</w:ftr>"""


def rels_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""


def doc_rels_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rIdFooter1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>
</Relationships>"""


def content_types_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
</Types>"""


def settings_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:zoom w:percent="100"/>
  <w:proofState w:spelling="clean" w:grammar="clean"/>
</w:settings>"""


def build() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml())
        zf.writestr("_rels/.rels", rels_xml())
        zf.writestr("word/document.xml", document_xml())
        zf.writestr("word/_rels/document.xml.rels", doc_rels_xml())
        zf.writestr("word/styles.xml", styles_xml())
        zf.writestr("word/settings.xml", settings_xml())
        zf.writestr("word/footer1.xml", footer_xml())
    print(OUT)


if __name__ == "__main__":
    build()

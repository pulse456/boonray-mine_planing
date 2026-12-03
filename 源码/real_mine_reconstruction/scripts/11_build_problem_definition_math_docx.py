"""Build a DOCX with MathType-like mathematical notation.

The generated document uses Word OOXML directly and writes equations as OMML
math paragraphs instead of code-style text formulas.
"""

from __future__ import annotations

import html
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "无人电动矿卡调度优化问题数学定义_公式优化版.docx"


def esc(value: object) -> str:
    return html.escape(str(value), quote=False)


def wr(text: object, bold: bool = False, italic: bool = False) -> str:
    rpr = []
    if bold:
        rpr.append("<w:b/>")
    if italic:
        rpr.append("<w:i/>")
    lines = []
    for idx, line in enumerate(str(text).split("\n")):
        if idx:
            lines.append("<w:br/>")
        lines.append(f'<w:t xml:space="preserve">{esc(line)}</w:t>')
    return f"<w:r>{'<w:rPr>' + ''.join(rpr) + '</w:rPr>' if rpr else ''}{''.join(lines)}</w:r>"


def p(text: object = "", style: str | None = None) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{ppr}{wr(text)}</w:p>"


def note(text: str) -> str:
    return p(text, "Note")


def mrun(text: object, italic: bool = False) -> str:
    sty = '<m:rPr><m:sty m:val="i"/></m:rPr>' if italic else ""
    return f"<m:r>{sty}<m:t>{esc(text)}</m:t></m:r>"


def mi(text: object) -> str:
    return mrun(text, italic=True)


def mn(text: object) -> str:
    return mrun(text, italic=False)


def sub(base: str, subscript: str) -> str:
    return f"<m:sSub><m:e>{base}</m:e><m:sub>{subscript}</m:sub></m:sSub>"


def sup(base: str, superscript: str) -> str:
    return f"<m:sSup><m:e>{base}</m:e><m:sup>{superscript}</m:sup></m:sSup>"


def subsup(base: str, subscript: str, superscript: str) -> str:
    return f"<m:sSubSup><m:e>{base}</m:e><m:sub>{subscript}</m:sub><m:sup>{superscript}</m:sup></m:sSubSup>"


def sum_nary(subscript: str, expr: str, superscript: str | None = None) -> str:
    sup_part = f"<m:sup>{superscript}</m:sup>" if superscript is not None else ""
    return (
        '<m:nary><m:naryPr><m:chr m:val="∑"/><m:limLoc m:val="subSup"/>'
        "<m:grow m:val=\"1\"/></m:naryPr>"
        f"<m:sub>{subscript}</m:sub>{sup_part}<m:e>{expr}</m:e></m:nary>"
    )


def max_nary(subscript: str, expr: str) -> str:
    return (
        '<m:nary><m:naryPr><m:chr m:val="max"/><m:limLoc m:val="undOvr"/>'
        "</m:naryPr>"
        f"<m:sub>{subscript}</m:sub><m:e>{expr}</m:e></m:nary>"
    )


def eq(*parts: str, label: str | None = None) -> str:
    label_xml = f"{mn('    ' + label)}" if label else ""
    return (
        '<w:p><w:pPr><w:pStyle w:val="Formula"/></w:pPr>'
        "<m:oMathPara><m:oMath>"
        + "".join(parts)
        + label_xml
        + "</m:oMath></m:oMathPara></w:p>"
    )


def math_text(text: str, label: str | None = None) -> str:
    return eq(mn(text), label=label)


def cell(text: object, width: int, header: bool = False) -> str:
    style = "TableHeader" if header else "TableText"
    fill = '<w:shd w:fill="E8EEF5"/>' if header else ""
    paras = "".join(p(line, style) for line in str(text).split("\n"))
    return (
        f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>'
        f'<w:tcMar><w:top w:w="90" w:type="dxa"/><w:bottom w:w="90" w:type="dxa"/>'
        f'<w:start w:w="120" w:type="dxa"/><w:end w:w="120" w:type="dxa"/></w:tcMar>{fill}</w:tcPr>{paras}</w:tc>'
    )


def table(headers: list[str], rows: list[list[object]], widths: list[int]) -> str:
    grid = "".join(f'<w:gridCol w:w="{width}"/>' for width in widths)
    borders = "".join(
        f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="D0D7DE"/>'
        for side in ["top", "left", "bottom", "right", "insideH", "insideV"]
    )
    out = [
        "<w:tbl>",
        '<w:tblPr><w:tblW w:w="9360" w:type="dxa"/><w:tblInd w:w="120" w:type="dxa"/>'
        '<w:tblLayout w:type="fixed"/><w:tblBorders>'
        + borders
        + "</w:tblBorders></w:tblPr>",
        f"<w:tblGrid>{grid}</w:tblGrid>",
        "<w:tr>" + "".join(cell(h, widths[i], True) for i, h in enumerate(headers)) + "</w:tr>",
    ]
    for row in rows:
        out.append("<w:tr>" + "".join(cell(row[i], widths[i], False) for i in range(len(widths))) + "</w:tr>")
    out.append("</w:tbl>")
    return "".join(out)


def page_break() -> str:
    return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


def var_x() -> str:
    return sub(mi("x"), mi("iekt"))


def var_y() -> str:
    return sub(mi("y"), mi("ibt"))


def var_r() -> str:
    return sub(mi("r"), mi("iat"))


def var_soc() -> str:
    return sub(mi("s"), mi("it"))


def content() -> str:
    b: list[str] = []
    b.append(p("无人电动矿卡调度优化问题的数学抽象定义", "Title"))
    b.append(p("目标函数、约束条件与近实时滚动优化模型", "Subtitle"))
    b.append(note("本版将上一版代码式公式改写为更接近论文/MathType 的数学记法。符号侧重表达问题结构，具体工程字段可在仿真程序中映射。"))

    b.append(p("1. 问题描述", "Heading1"))
    b.append(p("考虑一个露天矿无人电动矿卡系统。系统包含矿卡、挖机、排土/卸煤目的地、换电站、电池库存和道路网络。调度系统在每个决策时刻为车辆选择运输任务、服务资源、路径和换电动作，使一个 21 小时班次内的有效运输产出最大，并尽量降低排队、拥堵和低电量风险。"))
    b.append(p("该问题可抽象为带有能量状态转移、队列服务、道路容量和换电站电池库存约束的动态混合整数优化问题。"))

    b.append(p("2. 集合与索引", "Heading1"))
    b.append(
        table(
            ["符号", "含义"],
            [
                ["𝓘", "矿卡集合，i∈𝓘。"],
                ["𝓜", "车型集合，m∈𝓜，例如 dn145、dn105。"],
                ["𝓔", "挖机集合，e∈𝓔。"],
                ["𝓑", "换电站集合，b∈𝓑。"],
                ["𝓝, 𝓐", "道路节点集合与有向道路段集合，a∈𝓐。"],
                ["𝓚", "运输任务类型集合，k∈𝓚={coal, spoil}。"],
                ["𝓓", "卸载目的地集合，包括排土场、卸煤点等。"],
                ["𝓣", "离散时间集合，t∈𝓣={0,1,...,H}，H=1260 min。"],
            ],
            [1600, 7760],
        )
    )

    b.append(p("3. 参数与变量", "Heading1"))
    b.append(p("3.1 关键参数", "Heading2"))
    b.append(
        table(
            ["符号", "含义"],
            [
                ["Qᵢᵏ", "车辆 i 完成任务 k 的有效载重。"],
                ["ωₖ", "任务 k 的产量权重。无优先级时取 ωcoal=ωspoil=1。"],
                ["τₐᵐˡᵈ", "车型 m、载重状态 l、方向 d 在道路段 a 上的通行时间。"],
                ["γₐᵐˡᵈ", "车型 m、载重状态 l、方向 d 在道路段 a 上的 SOC 消耗。"],
                ["sᵢmin", "车辆 i 的最低安全 SOC。"],
                ["Lₑ, U_d", "挖机 e 装车服务时间、卸载点 d 卸载服务时间。"],
                ["c_b", "换电站 b 的并行换电服务台数量。"],
                ["ρ_b, P_bmax", "换电站 b 可并行满功率充电电池数及总功率上限。"],
                ["Capₐ", "道路段 a 的容量或会车约束上限。"],
            ],
            [1900, 7460],
        )
    )
    b.append(p("3.2 决策变量", "Heading2"))
    b.append(
        table(
            ["变量", "定义"],
            [
                ["xᵢₑₖₜ∈{0,1}", "车辆 i 在 t 时刻是否被派往挖机 e 执行任务 k。"],
                ["yᵢᵦₜ∈{0,1}", "车辆 i 在 t 时刻是否被派往换电站 b。"],
                ["rᵢₐₜ∈{0,1}", "车辆 i 在 t 时刻是否占用道路段 a。"],
                ["hᵢₖₜ∈{0,1}", "车辆 i 是否在 t 时刻完成任务 k 并产生有效产量。"],
                ["zᵢᵦₜ∈{0,1}", "车辆 i 是否在 t 时刻于换电站 b 接受换电服务。"],
                ["vᵦₘₜ∈{0,1}", "换电站 b 的电池 m 是否在 t 时刻处于充电状态。"],
                ["sᵢₜ", "车辆 i 在 t 时刻的 SOC。"],
            ],
            [2100, 7260],
        )
    )

    b.append(page_break())
    b.append(p("4. 目标函数", "Heading1"))
    b.append(p("4.1 词典序主目标", "Heading2"))
    b.append(p("第一优先级是最大化班次内煤矿与渣土的有效运输量："))
    inner = (
        sub(mi("ω"), mi("k"))
        + mn(" ")
        + subsup(mi("Q"), mi("i"), mi("k"))
        + mn(" ")
        + sub(mi("h"), mi("ikt"))
    )
    f1 = sum_nary(mn("t∈𝓣"), sum_nary(mn("i∈𝓘"), sum_nary(mn("k∈𝓚"), inner)))
    b.append(eq(sub(mi("F"), mn("1")), mn(" = "), f1, label="(1)"))
    b.append(eq(max_nary(mn("π∈Π"), sub(mi("F"), mn("1"))), label="(2)"))

    b.append(p("第二优先级是在产量相同或接近时，最小化排队、换电拥堵、挖机空闲、低 SOC 风险和道路冲突："))
    f2 = (
        mi("α")
        + sub(mi("W"), mi("Q"))
        + mn(" + ")
        + mi("β")
        + sub(mi("W"), mi("B"))
        + mn(" + ")
        + mi("χ")
        + sub(mi("I"), mi("E"))
        + mn(" + ")
        + mi("η")
        + sub(mi("R"), mi("SOC"))
        + mn(" + ")
        + mi("κ")
        + sub(mi("C"), mi("road"))
    )
    b.append(eq(sub(mi("F"), mn("2")), mn(" = "), f2, label="(3)"))
    b.append(eq(mn("lex "), max_nary(mn("π∈Π"), mn("(") + sub(mi("F"), mn("1")) + mn(", −") + sub(mi("F"), mn("2")) + mn(")")), label="(4)"))
    b.append(note("若工程实现不方便做词典序优化，可将式 (1)-(3) 合并为加权评分，但论文定义建议保留产量优先。"))

    b.append(p("4.2 单目标工程评分", "Heading2"))
    b.append(eq(mi("Z"), mn(" = "), sub(mi("F"), mn("1")), mn(" − "), mi("λ"), sub(mi("F"), mn("2")), label="(5)"))
    b.append(p("其中 λ 用于控制“少量产量提升”和“排队/风险降低”之间的工程权衡。"))

    b.append(p("5. 约束条件", "Heading1"))
    b.append(p("以下约束给出完整问题的数学边界。实际滚动求解时可在预测窗口内使用同一组约束的局部版本。"))

    b.append(p("5.1 车辆动作唯一性", "Heading2"))
    action_sum = sum_nary(mn("e∈𝓔"), sum_nary(mn("k∈𝓚"), var_x())) + mn(" + ") + sum_nary(mn("b∈𝓑"), var_y())
    b.append(eq(action_sum, mn(" + "), sub(mi("w"), mi("it")), mn(" + "), sub(mi("p"), mi("it")), mn(" ≤ 1,   ∀ i∈𝓘,t∈𝓣"), label="(C1)"))

    b.append(p("5.2 道路流守恒", "Heading2"))
    b.append(eq(sum_nary(mn("a∈δ⁻(n)"), var_r()), mn(" − "), sum_nary(mn("a∈δ⁺(n)"), var_r()), mn(" = "), sub(mi("b"), mi("int")), mn(",   ∀ i,n,t"), label="(C2)"))

    b.append(p("5.3 路段通行时间与能耗", "Heading2"))
    b.append(eq(sub(mi("T"), mi("iat")), mn(" = "), subsup(mi("τ"), mi("a"), mi("mᵢlᵢₜd")), sub(mi("r"), mi("iat")), mn(",   "), sub(mi("G"), mi("iat")), mn(" = "), subsup(mi("γ"), mi("a"), mi("mᵢlᵢₜd")), sub(mi("r"), mi("iat")), label="(C3)"))

    b.append(p("5.4 SOC 状态转移", "Heading2"))
    b.append(eq(sub(mi("s"), mi("i,t+1")), mn(" = "), sub(mi("s"), mi("it")), mn(" − "), sum_nary(mn("a∈𝓐"), sub(mi("G"), mi("iat"))), mn(" + "), sub(mi("δ"), mi("it")), mn("("), sup(mi("s"), mn("full")), mn(" − "), sub(mi("s"), mi("it")), mn(")"), label="(C4)"))

    b.append(p("5.5 安全 SOC 与派车可达性", "Heading2"))
    b.append(eq(sub(mi("s"), mi("it")), mn(" ≥ "), sup(mi("s"), mn("min")), mn(",   ∀ i,t"), label="(C5)"))
    b.append(eq(sub(mi("s"), mi("it")), mn(" − "), mi("G"), mn("("), sub(mi("P"), mi("to loader")), mn(") − "), mi("G"), mn("("), sub(mi("P"), mi("haul")), mn(") − "), max_nary(mn("b∈𝓑"), mn("−") + mi("G") + mn("(") + sub(mi("P"), mi("to b")) + mn(")")), mn(" ≥ "), sup(mi("s"), mn("min")), label="(C6)"))
    b.append(p("式 (C6) 表示派车前必须保证车辆完成下一趟运输后仍可安全到达某个换电站。"))

    b.append(p("5.6 挖机与卸载点服务能力", "Heading2"))
    b.append(eq(sum_nary(mn("i∈𝓘"), sub(mi("u"), mi("iet"))), mn(" ≤ 1,   ∀ e,t"), label="(C7)"))
    b.append(eq(sum_nary(mn("i∈𝓘"), sub(mi("o"), mi("idt"))), mn(" ≤ "), sub(mi("μ"), mi("d")), mn(",   ∀ d,t"), label="(C8)"))

    b.append(p("5.7 物料类型一致性", "Heading2"))
    b.append(eq(var_x(), mn(" ≤ "), sub(mi("A"), mi("ekt")), mn(",   ∀ i,e,k,t"), label="(C9)"))
    b.append(p("若挖机 e 在时刻 t 不能生产任务类型 k，则 Aₑₖₜ=0，相应派车变量必须为 0。"))

    b.append(p("5.8 换电站服务能力与电池库存", "Heading2"))
    b.append(eq(sum_nary(mn("i∈𝓘"), sub(mi("z"), mi("ibt"))), mn(" ≤ "), sub(mi("c"), mi("b")), mn(",   ∀ b,t"), label="(C10)"))
    b.append(eq(sum_nary(mn("i∈𝓘"), sub(mi("σ"), mi("ibt")),), mn(" ≤ "), sub(mi("F"), mi("bt")), mn(",   ∀ b,t"), label="(C11)"))
    b.append(eq(sub(mi("F"), mi("b,t+1")), mn(" = "), sub(mi("F"), mi("bt")), mn(" − "), sum_nary(mn("i∈𝓘"), sub(mi("σ"), mi("ibt"))), mn(" + "), sub(mi("ϕ"), mi("bt")), label="(C12)"))

    b.append(p("5.9 充电功率约束", "Heading2"))
    b.append(eq(sum_nary(mn("m∈𝓜_b"), sub(mi("v"), mi("bmt"))), mn(" ≤ "), sub(mi("ρ"), mi("b")), mn(",   "), sum_nary(mn("m∈𝓜_b"), sub(mi("P"), mi("bmt")) + sub(mi("v"), mi("bmt"))), mn(" ≤ "), sup(sub(mi("P"), mi("b")), mn("max")), label="(C13)"))

    b.append(p("5.10 道路容量与冲突", "Heading2"))
    b.append(eq(sum_nary(mn("i∈𝓘"), var_r()), mn(" ≤ "), sub(mi("Cap"), mi("a")), mn(",   ∀ a,t"), label="(C14)"))
    b.append(eq(sub(mi("r"), mi("iat")), mn(" + "), sub(mi("r"), mi("ja′t")), mn(" ≤ 1,   if (a,a′)∈𝓒"), label="(C15)"))

    b.append(p("5.11 班次边界", "Heading2"))
    b.append(eq(sub(mi("loc"), mi("i0")), mn(" = Parking,   "), sub(mi("loc"), mi("iH")), mn(" = Parking,   "), sub(mi("s"), mi("iH")), mn(" ≥ "), sup(mi("s"), mn("end")), label="(C16)"))

    b.append(page_break())
    b.append(p("6. Basic Rule 的数学表达", "Heading1"))
    b.append(p("Basic Rule 是基准策略，不是优化模型。令 πbasic(i,t) 表示车辆 i 在时刻 t 的规则动作："))
    piecewise = (
        "go swap,        sᵢₜ < sforce\n"
        "go swap,        sforce ≤ sᵢₜ < spre and qᵦ*ₜ ≤ 2\n"
        "one more trip,  sforce ≤ sᵢₜ < spre and qᵦ*ₜ > 2 and feasible(i,t)=1\n"
        "transport,      otherwise"
    )
    b.append(math_text("πbasic(i,t) = { " + piecewise + " }", label="(6)"))
    b.append(p("优化策略必须在同一仿真环境、同一初始状态和同一道路/能耗参数下，与 πbasic 对比。"))

    b.append(p("7. 近实时滚动优化模型", "Heading1"))
    b.append(p("完整 21 小时问题在百车规模下难以精确求解。工程上在每个调度时刻 t₀ 解一个长度为 W 的滚动窗口问题："))
    horizon_inner = sub(mi("ω"), mi("k")) + mn(" ") + subsup(mi("Q"), mi("i"), mi("k")) + mn(" ") + sub(mi("h"), mi("ikt"))
    horizon_sum = sum_nary(mn("t=t₀"), sum_nary(mn("i∈𝓘"), sum_nary(mn("k∈𝓚"), horizon_inner)), mn("t₀+W"))
    b.append(eq(max_nary(mn("π∈Π(t₀,W)"), horizon_sum + mn(" − ") + sub(mi("Penalty"), mi("t₀,W"))), label="(7)"))
    b.append(p("滚动求解只执行最近一个动作或短时间动作序列，随后重新读取 GPS、SOC、队列和换电站电池库存，再解下一轮窗口问题。"))
    b.append(
        table(
            ["步骤", "含义"],
            [
                ["状态读取", "读取车辆位置、SOC、载重、队列、换电站电池库存、挖机状态。"],
                ["预测", "预测未来 W 分钟通行时间、挖机服务、卸载队列和换电拥堵。"],
                ["候选生成", "枚举可决策车辆的任务、挖机、路径和换电站。"],
                ["快速评估", "通过离散事件仿真计算产量、等待时间、低 SOC 风险。"],
                ["局部改进", "用大邻域搜索或模拟退火改进候选解。"],
                ["执行", "下发当前最优近期动作，下一周期再修正。"],
            ],
            [1800, 7560],
        )
    )

    b.append(p("8. 与真实数据校准的连接", "Heading1"))
    b.append(p("真实数据版本中，道路段 a 来自 HD 车道和临时车道，按约 30 m 切分。GPS 匹配给出路段速度统计，SOC 数据目前先支持任务级 SOC/km 估计。"))
    b.append(eq(subsup(mi("τ"), mi("a"), mi("mld")), mn(" = "), sub(mi("d"), mi("a")), mn(" / "), subsup(mi("v"), mi("a"), mi("mld")), label="(8)"))
    b.append(eq(subsup(mi("γ"), mi("a"), mi("mld")), mn(" ≈ "), sub(mi("η"), mi("k,l")), mn(" · "), sub(mi("d"), mi("a")), mn(" / 1000"), label="(9)"))
    b.append(note("式 (8) 可由真实 GPS 路段速度直接校准；式 (9) 当前是任务级 SOC/km 分摊，后续应接入电池功率、电流或更高频 SOC 以校准到 30 m 路段级。"))

    b.append(p("9. 优化效果证明指标", "Heading1"))
    b.append(
        table(
            ["指标", "数学口径", "方向"],
            [
                ["班次总产量", "F₁", "越大越好"],
                ["车辆总等待", "Σ Waitᵢₜ", "越小越好"],
                ["挖机空闲", "Σ Idleₑₜ", "越小越好"],
                ["换电等待 P95", "P95(WaitBᵢ)", "越小越好"],
                ["低 SOC 风险", "Σ RiskSOCᵢₜ", "越小越好"],
                ["站点负载均衡", "Var(service_b) 或 Var(wait_b)", "越小越好"],
            ],
            [2200, 4860, 2300],
        )
    )

    b.append(p("10. 论文式问题定义摘要", "Heading1"))
    b.append(p("本文研究带换电约束的无人电动矿卡动态调度问题。给定矿区有向道路网络、车辆电量状态、挖机和卸载点服务能力、换电站服务能力与电池库存，调度系统需要在滚动时间窗口内联合决定车辆任务分配、路径选择和换电动作，使 21 小时班次内煤矿与渣土有效运输量最大，并在产量优先的前提下降低排队、拥堵和低 SOC 风险。该问题可形式化为带能量状态转移、资源容量、道路冲突和电池库存动态的混合整数动态优化问题。"))

    b.append(
        '<w:sectPr><w:footerReference w:type="default" r:id="rIdFooter1"/>'
        '<w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/>'
        "</w:sectPr>"
    )
    return "".join(b)


def styles_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:sz w:val="22"/></w:rPr></w:rPrDefault>
    <w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:sz w:val="22"/></w:rPr><w:pPr><w:spacing w:after="120" w:line="300" w:lineRule="auto"/></w:pPr></w:style>
  <w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:spacing w:after="160"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:b/><w:color w:val="0B2545"/><w:sz w:val="42"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Subtitle"><w:name w:val="Subtitle"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="220"/></w:pPr><w:rPr><w:color w:val="555555"/><w:sz w:val="24"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="360" w:after="200"/></w:pPr><w:rPr><w:b/><w:color w:val="2E74B5"/><w:sz w:val="32"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="260" w:after="120"/></w:pPr><w:rPr><w:b/><w:color w:val="2E74B5"/><w:sz w:val="26"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Formula"><w:name w:val="Formula"/><w:basedOn w:val="Normal"/><w:pPr><w:ind w:left="360"/><w:spacing w:before="120" w:after="140" w:line="320" w:lineRule="auto"/></w:pPr><w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math" w:eastAsia="Cambria Math"/><w:sz w:val="22"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Note"><w:name w:val="Note"/><w:basedOn w:val="Normal"/><w:pPr><w:ind w:left="240"/><w:spacing w:before="80" w:after="120"/><w:shd w:fill="FFF8E1"/></w:pPr><w:rPr><w:color w:val="5F4B00"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="TableText"><w:name w:val="Table Text"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="0" w:line="280" w:lineRule="auto"/></w:pPr><w:rPr><w:sz w:val="20"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="TableHeader"><w:name w:val="Table Header"/><w:basedOn w:val="TableText"/><w:pPr><w:spacing w:after="0" w:line="280" w:lineRule="auto"/></w:pPr><w:rPr><w:b/><w:color w:val="0B2545"/><w:sz w:val="20"/></w:rPr></w:style>
</w:styles>"""


def document_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        f"<w:body>{content()}</w:body></w:document>"
    )


def footer_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:rPr><w:color w:val="777777"/><w:sz w:val="18"/></w:rPr><w:t>问题数学定义 - 公式优化版</w:t></w:r></w:p>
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

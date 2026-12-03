"""Apply reviewer comments to the generated graduate-thesis DOCX.

The commented source document is preserved. This script creates a clean,
separate revision and keeps the edits reproducible.
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


TASK_ROOT = Path(__file__).resolve().parents[1]
DOCS = TASK_ROOT / "docs"
SOURCE = DOCS / "真实矿山路网下无人电动矿卡调度优化研究_研究生论文稿.docx"
OUTPUT = DOCS / "真实矿山路网下无人电动矿卡调度优化研究_批注修订版_含参数释义_v3.docx"


def set_run_font(run, size: float = 12, bold: bool = False, chinese: str = "宋体") -> None:
    run.font.name = "Times New Roman"
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), chinese)
    run.font.size = Pt(size)
    run.bold = bold


def replace_paragraph(paragraph, text: str, *, size: float = 12, bold: bool = False, chinese: str = "宋体") -> None:
    paragraph.clear()
    run = paragraph.add_run(text)
    set_run_font(run, size=size, bold=bold, chinese=chinese)


def paragraph_by_prefix(doc: Document, prefix: str):
    for paragraph in doc.paragraphs:
        if paragraph.text.startswith(prefix):
            return paragraph
    raise ValueError(f"Paragraph not found: {prefix}")


def heading_by_prefix(doc: Document, prefix: str, style_name: str):
    for paragraph in doc.paragraphs:
        if paragraph.style.name == style_name and paragraph.text.startswith(prefix):
            return paragraph
    raise ValueError(f"{style_name} paragraph not found: {prefix}")


def is_heading_one(element) -> bool:
    if element.tag != qn("w:p"):
        return False
    style = element.find("./w:pPr/w:pStyle", namespaces=element.nsmap)
    return style is not None and style.get(qn("w:val")) in {"Heading1", "1"}


def remove_body_range(doc: Document, start_prefix: str, stop_prefix: str | None) -> None:
    body = doc._element.body
    removing = False
    for element in list(body):
        if element.tag == qn("w:sectPr"):
            continue
        text = "".join(element.itertext())
        if not removing and is_heading_one(element) and text.startswith(start_prefix):
            removing = True
        if removing and stop_prefix is not None and is_heading_one(element) and text.startswith(stop_prefix):
            break
        if removing:
            body.remove(element)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top: int = 90, start: int = 110, bottom: int = 90, end: int = 110) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_widths(table, widths_cm: list[float]) -> None:
    table.autofit = False
    for row in table.rows:
        for index, width in enumerate(widths_cm):
            row.cells[index].width = Cm(width)


def set_exact_table_geometry(table, widths_cm: list[float]) -> None:
    widths_dxa = [round(width / 2.54 * 1440) for width in widths_cm]
    total = sum(widths_dxa)
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.first_child_found_in("w:tblW")
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total))
    tbl_w.set(qn("w:type"), "dxa")
    for child in list(table._tbl.tblGrid):
        table._tbl.tblGrid.remove(child)
    for width in widths_dxa:
        grid_col = OxmlElement("w:gridCol")
        grid_col.set(qn("w:w"), str(width))
        table._tbl.tblGrid.append(grid_col)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            tc_w = cell._tc.get_or_add_tcPr().get_or_add_tcW()
            tc_w.set(qn("w:w"), str(widths_dxa[index]))
            tc_w.set(qn("w:type"), "dxa")
            cell.width = Cm(widths_cm[index])
    table.autofit = False


def add_layer_evolution_table(doc: Document, after_paragraph) -> None:
    headers = ["层级", "核心改进", "评价规模", "代表性结果"]
    rows = [
        ["Layer 1", "MPC短时域预测：联合评价当前任务、下一趟可行性与SOC缓冲", "50车", "相对Rolling增产820 t"],
        ["Layer 2", "动态价格拍卖：将挖机、卸载端和换电站拥堵写入候选任务价格", "20/50车", "分别增产4,540 t和760 t；低SOC为0"],
        ["Layer 3", "ALNS参数搜索：以破坏、修复和模拟退火优化拍卖参数", "20/50车", "分别增产5,140 t和1,000 t；低SOC为0"],
        ["Layer 4", "显式任务链ALNS：直接优化车辆未来挖机序列", "50车", "任务链搜索使初始方案增产440 t；低SOC为0"],
        ["Layer 5", "滚动窗口任务链：每15 min重规划未来60 min任务序列", "50车", "换电排队减少129.1 min；低SOC为0"],
        ["Layer 6", "集中式拍卖：构造车辆-任务投标矩阵并用最小费用流批量清算", "50车", "相对Rolling增产3,840 t，总排队减少318.7 min"],
        ["Layer 7", "目标重标定：调整批次、候选集、装载等待与换电权重", "50车", "产量方案173,620 t；零低SOC方案171,480 t"],
        ["Layer 8", "安全约束搜索：将低SOC置于产量和排队之前", "50车", "173,460 t，低SOC为0"],
        ["Layer 9", "100车直接搜索：加入换电到站SOC安全惩罚", "100车/20场景", "平均210,798 t，较Rolling增产5,088 t；零低SOC率100%"],
        ["Layer 10", "代理模型辅助CEM：用岭回归筛选高潜力参数，再经仿真验证", "100车/20场景", "平均211,551 t，较Rolling增产5,841 t；零低SOC率100%"],
        ["Layer 11", "信赖域与大邻域精炼：在安全可行域内联合优化策略参数", "100车/20场景", "平均212,313 t，较Rolling增产6,603 t；零低SOC率100%"],
    ]
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for index, header in enumerate(headers):
        cell = table.rows[0].cells[index]
        cell.text = header
        set_cell_shading(cell, "30566D")
        set_cell_margins(cell)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for paragraph in cell.paragraphs:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in paragraph.runs:
                set_run_font(run, size=8.5, bold=True, chinese="微软雅黑")
                run.font.color.rgb = RGBColor(255, 255, 255)
    for row_index, values in enumerate(rows):
        cells = table.add_row().cells
        for column, value in enumerate(values):
            cell = cells[column]
            cell.text = value
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if row_index % 2:
                set_cell_shading(cell, "EDF3F6")
            for paragraph in cell.paragraphs:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if column in (0, 2) else WD_ALIGN_PARAGRAPH.LEFT
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.1
                for run in paragraph.runs:
                    set_run_font(run, size=8.2)
    set_exact_table_geometry(table, [1.55, 6.15, 2.2, 5.6])
    after_paragraph._p.addnext(table._tbl)

    note = doc.add_paragraph()
    note.alignment = WD_ALIGN_PARAGRAPH.LEFT
    note.paragraph_format.space_after = Pt(5)
    run = note.add_run("注：Layer 1-8按各自固定规模场景报告层内增量；Layer 9-11采用100车、20个配对扰动场景的统一KPI口径，最终统计比较见第6章。")
    set_run_font(run, size=9)
    table._tbl.addnext(note._p)


def format_equation_table(table, latex: str, number: int) -> None:
    equation_cell = table.cell(0, 0)
    number_cell = table.cell(0, 1)
    equation_cell.text = latex
    number_cell.text = f"({number})"
    for cell in (equation_cell, number_cell):
        set_cell_shading(cell, "F1F3F5")
        set_cell_margins(cell, top=115, start=150, bottom=115, end=150)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for paragraph in cell.paragraphs:
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.15
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if cell is equation_cell else WD_ALIGN_PARAGRAPH.RIGHT
            for run in paragraph.runs:
                run.font.name = "Cambria Math"
                run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Cambria Math")
                run.font.size = Pt(10.5)


def update_equations(doc: Document) -> None:
    equations = {
        1: r"$(v,\tau,e,\Delta\mathrm{SOC})=F(r,d,m,\ell)$",
        2: r"$\min \sum_{i\in I}\sum_{j\in J_i} c_{ij}x_{ij}$",
        3: r"$c_{ij}=T_{ij}+w_LQ^L_{ij}+w_SQ^S_{ij}+w_BB_{ij}+w_DD_{ij}-w_PP_i-w_{\rm SOC}SOC_i+M\,risk_{ij}$",
        4: r"$J=Q_{\rm tot}-10^6N_{\rm lowSOC}-0.03T_{\rm queue}-0.06T_{\rm swap}$",
        5: r"$T_{\rm fleet}=T_{\rm productive}+T_{\rm queue}+T_{\rm idle}-T_{\rm overlap}$",
        6: r"$CI_{95\%}=\bar{\Delta}\pm t_{0.975,n-1}\frac{s_\Delta}{\sqrt{n}}$",
    }
    found: set[int] = set()
    for table in doc.tables:
        if len(table.columns) != 2:
            continue
        for row in table.rows:
            marker = row.cells[1].text.strip()
            if marker.startswith("(") and marker.endswith(")") and marker[1:-1].isdigit():
                number = int(marker[1:-1])
                if number in equations:
                    # Equation (3) shares a two-row table with equation (2).
                    row.cells[0].text = equations[number]
                    row.cells[1].text = f"({number})"
                    for cell in row.cells:
                        set_cell_shading(cell, "F1F3F5")
                        set_cell_margins(cell, top=115, start=150, bottom=115, end=150)
                        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                        for paragraph in cell.paragraphs:
                            paragraph.paragraph_format.space_after = Pt(0)
                            paragraph.paragraph_format.line_spacing = 1.15
                            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT if cell is row.cells[0] else WD_ALIGN_PARAGRAPH.RIGHT
                            for run in paragraph.runs:
                                run.font.name = "Cambria Math"
                                run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Cambria Math")
                                run.font.size = Pt(10.5)
                    found.add(number)
    missing = sorted(set(equations) - found)
    if missing:
        raise RuntimeError(f"Equation tables not found: {missing}")


def update_appendix_configuration(doc: Document) -> None:
    descriptions = {
        "name": "推荐配置的唯一标识，用于仿真结果、配置文件和可视化页面之间的一致引用。",
        "batch_window_min": "集中式清算的批次时间窗口，单位为min；窗口内即将可用的车辆统一参与任务分配。",
        "max_batch_size": "单次清算允许同时参与优化的最大车辆数，用于控制最小费用流网络规模与求解时间。",
        "top_k_transport": "每辆车保留的运输候选任务数量；仅将成本最低的前K个挖机任务送入清算器。",
        "top_k_swap": "每辆车保留的换电站候选数量；用于在可达站点中比较到站时间、等待和SOC安全。",
        "load_wait_weight": "装载排队等待时间在任务投标成本中的权重，数值越大越倾向避开拥堵挖机。",
        "shovel_balance_weight": "挖机负载均衡权重，用于抑制车辆过度集中到少数挖机，同时保留高效率任务。",
        "duplicate_penalty_weight": "同一清算批次内重复选择相同挖机任务槽的惩罚权重；取0表示不额外施加重复惩罚。",
        "soc_reward_weight": "车辆SOC余量奖励权重，使任务评分兼顾后续任务可行性和补能灵活性。",
        "payload_reward_weight": "大载重车型奖励权重，使100 t的dn145在可行时优先承担高产出任务。",
        "swap_wait_weight": "换电等待时间在换电站候选成本中的权重，数值越大越倾向选择预计等待较短的站点。",
        "station_balance_weight": "换电站负载均衡权重，用于分散换电需求并降低车辆在单一站点集中排队。",
        "preventive_swap_soc": "预防性换电SOC阈值，单位为%；低于该值时允许策略结合队列和下一趟收益提前换电。",
        "force_swap_soc": "强制换电SOC阈值，单位为%；低于该值时车辆优先执行换电任务。",
        "safety_soc": "运输任务完成后的安全SOC要求，单位为%；候选任务需保留足够电量继续到达换电站。",
        "swap_arrival_safety_soc": "车辆到达换电站时要求保留的SOC安全值，单位为%；用于筛除或惩罚过远站点。",
        "swap_safety_penalty_weight": "到站SOC低于安全值时施加的高额惩罚系数，使安全可达性优先于一般时间成本。",
        "dump_wait_weight": "卸载等待时间的成本权重；当前卸载点按多车并行处理，该项用于保持模型接口完整。",
        "dump_balance_weight": "卸载点负载均衡权重；取0与当前单一、并行卸载端的业务设定一致。",
        "selection_reason": "配置入选依据，记录其经过参数筛选和独立配对留出场景验证。",
    }
    target = None
    for table in doc.tables:
        if len(table.columns) == 2 and table.cell(0, 0).text.strip() == "参数" and table.cell(0, 1).text.strip() == "取值":
            target = table
            break
    if target is None:
        raise RuntimeError("Appendix A configuration table not found")

    target.add_column(Cm(8.2))
    target.cell(0, 2).text = "中文含义"
    target.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for row_index, row in enumerate(target.rows):
        key = row.cells[0].text.strip()
        if row_index > 0:
            row.cells[2].text = descriptions.get(key, "该参数用于最终推荐调度配置。")
            if key == "selection_reason":
                row.cells[1].text = "经二维因子筛选，并在独立配对留出场景中通过接受检验。"
        for column, cell in enumerate(row.cells):
            set_cell_margins(cell, top=90, start=105, bottom=90, end=105)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if row_index == 0:
                set_cell_shading(cell, "30566D")
            elif row_index % 2 == 0:
                set_cell_shading(cell, "EDF3F6")
            for paragraph in cell.paragraphs:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if column in (0, 1) else WD_ALIGN_PARAGRAPH.LEFT
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.1
                for run in paragraph.runs:
                    set_run_font(run, size=8.3, bold=row_index == 0, chinese="微软雅黑" if row_index == 0 else "宋体")
                    if row_index == 0:
                        run.font.color.rgb = RGBColor(255, 255, 255)
    set_exact_table_geometry(target, [3.7, 3.0, 8.6])

    heading = heading_by_prefix(doc, "附录A 最终推荐配置", "Heading 1")
    intro = doc.add_paragraph()
    intro.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    intro.paragraph_format.first_line_indent = Pt(24)
    intro.paragraph_format.line_spacing = 1.5
    intro.paragraph_format.space_after = Pt(6)
    run = intro.add_run("表A-1给出最终推荐调度配置。时间类参数的单位为min，SOC类参数均采用百分比表示，权重类参数为任务投标成本或综合评分中的相对系数。")
    set_run_font(run)
    heading._p.addnext(intro._p)


def revise() -> Path:
    doc = Document(SOURCE)

    replacements = {
        "露天矿无人电动矿卡调度同时受到": "露天矿无人电动矿卡调度同时受到真实路网通行时间、异构车辆载重、挖机服务能力、换电站排队以及电量安全约束影响，是典型的大规模动态组合优化问题。针对规则调度难以协调产量、排队与电量风险，且理想化路网难以充分反映现场运行特征与多资源耦合关系的问题，本文构建了真实矿山数据驱动的离散事件仿真与调度优化框架。研究首先从高精地图资源中解析车道、设施和区域约束，将车道聚合为5,710个约30 m道路段；随后处理3,276个历史任务和5,530,051个GPS点，其中移动点3,157,013个、成功匹配2,953,360个，移动点匹配率达到93.55%。结合任务起终点、SOC变化和海拔差，推断空载回程、重载运输、停车场出入和换电通行四类业务状态，并生成覆盖道路方向、车型和载重状态的45,680行速度-能耗查询表。",
        "在优化层，本文以Basic Rule": "在优化层，本文以Basic Rule和Rolling Optimization为基准，构建车辆-任务候选投标与最小费用流集中清算模型，并进一步使用代理模型辅助的交叉熵搜索、信赖域精炼和大邻域扰动优化策略参数。批次决策严格依据车辆实际可用时刻推进，班内KPI由轨迹片段与班次区间求交后统一计算，并通过时间重叠、容量闭合和利用率上界进行审计。正式实验共包含120次稳健性仿真、84次组件消融以及188次权重筛选与独立留出验证，全部满足时间线重叠为0、时间闭合误差为0。",
        "现有研究可概括为": "面向百车规模和21小时动态班次，本文采用离散事件仿真与集中式拍卖相结合的求解路线：由真实路网模型提供车辆通行时间和SOC消耗，以最小费用流完成批次内车辆-任务匹配，再通过代理模型、交叉熵搜索和大邻域扰动优化可解释的策略参数，从而兼顾近实时求解速度、运输产量、排队效率与电量安全。",
        "如何修正仿真KPI时间口径": "如何构建统一的仿真KPI时间口径，使产量、排队、利用率和SOC风险实现时间闭合并可审计；",
        "如何通过配对扰动场景": "如何通过配对扰动场景、组件消融和独立留出集验证策略在不同运行条件下的稳定改进。",
        "本文贡献包括": "本文贡献包括：第一，形成从资源解析、道路切段、GPS地图匹配到速度-能耗表的真实数据建模流程；第二，建立包含异构车型、装载排队、换电服务和电量演化的21小时离散事件仿真；第三，提出集中式车辆-任务投标和最小费用流清算策略，并结合代理模型、交叉熵与大邻域扰动进行参数搜索；第四，建立基于实际事件时刻、轨迹裁剪和容量闭合的KPI审计方法；第五，使用20场景配对稳健性、12场景消融以及独立留出验证形成完整的策略评价体系。",
        "任务类型推断用于构建第一版载重状态": "任务类型推断用于构建载重状态。本文综合任务起终点设施、单位里程SOC变化和海拔差进行交叉判别，使101-104四类任务与空载回程、重载运输、停车场出入和换电通行形成一致映射。",
        "查询层优先使用GPS校准记录": "查询层优先使用GPS校准记录；样本不足时依次回退到同类道路统计、车型替代和保守经验公式。每行记录均保留source与confidence，从而支持实测值、统计估计值和回退值的分级调用。道路段SOC消耗由任务类型级SOC/km结合路段长度进行分摊，可在后续接入车端功率数据时直接替换校准层。",
        "Layer 10将批窗口": "Layer 1至Layer 3依次引入短时域预测、动态价格拍卖和ALNS参数搜索；Layer 4与Layer 5将优化对象扩展为显式任务链及滚动窗口任务链；Layer 6使用最小费用流完成车辆-任务集中清算；Layer 7至Layer 9进一步重标定目标权重，并把低SOC风险提升为硬安全优先级，最终完成100车规模直接搜索。Layer 10使用岭回归代理模型与交叉熵方法筛选高潜力参数，Layer 11加入信赖域采样和成组大邻域扰动，在安全可行域内继续精炼产量与排队表现。",
        "旧实现把未来批窗口内": "批量清算以批内车辆的实际可用时刻确定决策时点，保证新任务起点不早于车辆上一事件的结束时刻。所有状态时间均由轨迹片段与[0,1260] min班次区间求交后累加，并合并每辆车的覆盖区间，显式计算overlap、idle和accounting error，形成统一的KPI时间闭合与审计口径。",
        "Layer 11平衡策略相对Rolling": "Layer 11平衡策略相对Rolling平均增产6,603 t，95%置信区间[4,219，8,987] t不跨0；总排队减少5,964 min，置信区间同样不跨0。Layer 9、Layer 10和两种Layer 11配置在全部20个场景中均无低SOC事件。Layer 11平衡与产量配置均保持稳定增益，表明分层优化已在真实路网、多场景扰动和硬安全约束下形成一致效果。",
        "第一，产量提升并非由增加任务数": "第一，产量提升由任务完成效率与异构车辆载重结构共同驱动。第二，优化策略显著降低换电拥堵，并将车辆流量更合理地分配至装载资源。第三，到站SOC保护与硬安全评分共同保证各优化策略在20个扰动场景中维持零低SOC。第四，配对场景、组件消融和独立留出验证共同表明，集中式清算及其参数精炼能够稳定改善真实路网仿真中的产量与排队结构。",
        "修正批次提前调度后": "采用严格批次时序与轨迹级KPI审计后，全部正式实验实现时间线重叠和闭合误差为0，评价指标具备一致的时间口径。",
    }
    for prefix, text in replacements.items():
        paragraph = paragraph_by_prefix(doc, prefix)
        replace_paragraph(paragraph, text, size=11 if paragraph.style.name == "List Bullet" else 12)

    replace_paragraph(paragraph_by_prefix(doc, "4.3 代理模型与混合搜索"), "4.3 策略分层演进与混合搜索", size=14, bold=True, chinese="黑体")
    replace_paragraph(paragraph_by_prefix(doc, "4.4 KPI时间口径修正"), "4.4 KPI时间闭合与审计", size=14, bold=True, chinese="黑体")

    layer_paragraph = paragraph_by_prefix(doc, "Layer 1至Layer 3依次引入")
    add_layer_evolution_table(doc, layer_paragraph)

    # Keep the appendix with the selected configuration, but remove limitations,
    # references, reproduction commands, and result-file listings.
    remove_body_range(doc, "7 有效性威胁与研究边界", "8 结论与展望")
    replace_paragraph(heading_by_prefix(doc, "8 结论与展望", "Heading 1"), "7 结论与展望", size=16, bold=True, chinese="黑体")
    replace_paragraph(heading_by_prefix(doc, "8.1 主要结论", "Heading 2"), "7.1 主要结论", size=14, bold=True, chinese="黑体")
    replace_paragraph(heading_by_prefix(doc, "8.2 后续研究", "Heading 2"), "7.2 后续研究", size=14, bold=True, chinese="黑体")
    remove_body_range(doc, "参考文献", "附录A 最终推荐配置")
    remove_body_range(doc, "附录B 复现实验命令", None)

    toc_entries = [
        ("1 绪论", "1 绪论\t5"),
        ("2 矿区数据重建与仿真基础", "2 矿区数据重建与仿真基础\t6"),
        ("3 调度问题建模", "3 调度问题建模\t8"),
        ("4 仿真与优化方法", "4 仿真与优化方法\t9"),
        ("5 实验设计", "5 实验设计\t11"),
        ("6 结果与分析", "6 结果与分析\t12"),
        ("7 有效性威胁与研究边界", "7 结论与展望\t16"),
        ("8 结论与展望", "附录A 最终推荐配置\t16"),
    ]
    for old_prefix, new_text in toc_entries:
        matches = [p for p in doc.paragraphs if p.text.startswith(old_prefix) and p.style.name == "Normal"]
        if matches:
            replace_paragraph(matches[0], new_text, size=12, bold=True, chinese="黑体")
    for obsolete in ("参考文献\t", "附录\t"):
        for paragraph in list(doc.paragraphs):
            if paragraph.text.startswith(obsolete):
                paragraph._element.getparent().remove(paragraph._element)

    update_equations(doc)
    update_appendix_configuration(doc)

    props = doc.core_properties
    props.subject = "研究生论文阶段性研究稿（批注修订版）"
    props.comments = "已按2026-07-16批注修订；原批注稿保留。"
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    path = revise()
    print(path)
    print(path.stat().st_size)

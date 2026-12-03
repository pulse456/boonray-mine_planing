"""Write the paired traffic-calendar study report from archived evidence."""

import json
from pathlib import Path
from statistics import mean
import sys

from docx.shared import Cm, Pt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "research_facility_incident_20261130"))
from build_report import make_doc, table, number


OUT = HERE / "SS-AMBC窄路限容与通行日历_配对实验报告.docx"
SELECTIVE = "calendar_selective"
D3QN = "calendar_d3qn"
LABEL = {
    "reference": "方向感知参考",
    "linked": "联动放行",
    "reserved": "硬时隙预留",
    SELECTIVE: "通行日历＋选择性触发",
    D3QN: "通行日历＋D3QN",
}
ROAD = "traffic_wait_truck_min"
WAIT = "total_wait_truck_min"
COAL, SPOIL, TOTAL = "coal_tons", "spoil_tons", "total_tons"
KEYS = (COAL, SPOIL, TOTAL, ROAD, WAIT)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def differences(data, method, baseline):
    refs = {r["seed"]: r for r in data[baseline]["rows"]}
    return [{"seed": r["seed"], **{k: r[k] - refs[r["seed"]][k] for k in KEYS}}
            for r in data[method]["rows"]]


def arm_status(item):
    return sum(row["returned"] == 100 for row in item["rows"]), item["replay_passes"]


def audit_goal(item):
    return arm_status(item) == (4, 4) and min(item["min_swap_arrival_soc"], item["min_home_soc"]) >= 19.


def movement(x, places=1):
    if abs(x) < .5 * 10 ** -places:
        return "持平"
    return ("增加 " if x > 0 else "减少 ") + number(abs(x), places)


def counters(rows, field, key):
    return sum(r.get(field, {}).get(key, 0) for r in rows)


def main():
    data, design = read(HERE / "results.json"), read(HERE / "design.json")
    assert list(LABEL) == list(data)
    assert all([r["seed"] for r in item["rows"]] == design["seeds"] for item in data.values())
    ref = data["reference"]["means"]
    out = make_doc()
    out.core_properties.title = "SS-AMBC 窄路限容与通行日历配对实验"
    out.sections[0].page_width, out.sections[0].page_height = Cm(21.59), Cm(27.94)
    body = out.styles["Normal"].paragraph_format
    body.line_spacing, body.space_after = 1.30, Pt(6)

    out.add_heading("SS-AMBC 窄路限容与通行日历配对实验", 0)
    out.add_paragraph("煤剥混合工况 · 4 个既有配对种子")
    out.add_heading("1　运量 等待与返场", level=1)
    for method in (SELECTIVE, D3QN):
        item = data[method]
        value = item["means"]
        safety = arm_status(item)
        pairs = differences(data, method, "reference")
        both_wait = sum(d[ROAD] < 0 and d[WAIT] < 0 for d in pairs)
        both_tons = sum(d[COAL] >= 0 and d[SPOIL] >= 0 for d in pairs)
        out.add_paragraph(
            f"{LABEL[method]}相对方向感知参考，平均道路等待{movement(value[ROAD]-ref[ROAD])}车·min，"
            f"总等待{movement(value[WAIT]-ref[WAIT])}车·min。采煤量{movement(value[COAL]-ref[COAL])} t，"
            f"剥离量{movement(value[SPOIL]-ref[SPOIL])} t。"
            f"{both_wait}/4 个班次两项等待同时下降，{both_tons}/4 个班次煤剥运量同时守住。"
            f"{safety[0]}/4 个班次完成全车返场，{safety[1]}/4 个班次通过回放审计。")
    table(out, "表 1　各策略在限容条件下的配对班次均值",
          ["研究策略", "采煤量（t）", "剥离量（t）", "总运量（t）", "道路等待\n（车·min）",
           "总等待\n（车·min）", "全返场／\n通过审计"],
          [(name, *(number(data[key]["means"][metric]) for metric in KEYS),
            f"{arm_status(data[key])[0]}/4／{arm_status(data[key])[1]}/4") for key, name in LABEL.items()],
          [3.7, 1.95, 2.05, 2.15, 2.3, 2.3, 2.25])
    achieved = []
    for k in (SELECTIVE, D3QN):
        s = data[k]["means"]
        if audit_goal(data[k]) and s[COAL] >= ref[COAL] and s[SPOIL] >= ref[SPOIL] and s[ROAD] < ref[ROAD] and s[WAIT] < ref[WAIT]:
            achieved.append(LABEL[k])
    explanation = (f"{'、'.join(achieved)}在本组均值上达到了全部条件，实际一致性可参见逐种子差值。"
                   if achieved else "两种改进均未同时达到全部条件，各指标的取舍可参见表 1 和逐种子差值。")
    out.add_paragraph(
        "判断条件为煤、剥两类运量均达到参考均值，道路等待和全班总等待同时下降，"
        "并且各班次均通过 19% 到站和返场门槛及独立核查。" + explanation)
    out.add_heading("2　运行条件与对照来源", level=1)
    out.add_paragraph(
        "采用既有窄路入口限容工况，100 辆矿车、10 台电铲、5 座换电站、每站 5 个周转名额、"
        "班次 1,260 min。S00110@99 的两侧入口按每方向 3 个位置运行。煤、剥车辆分别服务指定物料，"
        "装载量沿用体积约束和 87 t 载荷上限。")
    out.add_paragraph(
        "沿用常态联合波动的幅度和交通研究的随机场。道路实际时间 ±10%，道路点预测 ±5%，"
        "能耗点预测 ±10%，装载、卸载、换电服务各 ±10%。"
        "直接复用同设定下 12 份运行与回放档案。另有 8 次新运行，使用同一批 4 个种子。")

    out.add_heading("3　短时通行日历如何进入派车", level=1).paragraph_format.page_break_before = True
    out.add_paragraph(
        "在派车时生成 300 s 的通行预测。候选路线按预计到达时刻检查既已占用的窄路方向、"
        "有冲突记录的路口，以及进入后能否获得下游车位。占用及候选到达时刻来自当前观测、"
        "在途车辆的公开计划和已承诺装载后的重载车计划。当前车辆与已排车辆的占用更新时间均采用预测。")
    out.add_paragraph(
        "方向等待沿用原分流模型。新增项对下游余位不足带来的额外等待、路口及下游车列的边际延误计价。"
        "候选造成窄路出口受阻时，还评估占用延长给后续对向车辆造成的等待。"
        "候选代价扣除原预测已经计入的占用等待。MCF 先分配当前批次的装载或其他首个动作，"
        "随后按公开预计时刻提交一个任务，再以更新的交通和设施安排重算余下请求。"
        "仿真中的实际通行仍按执行层的容量、会车和公平规则处理。")
    out.add_paragraph(
        "实验实现沿用窄路研究原型的交通层、任务准入与返场保护。D3QN、微批释放和 MCF 构成 SS-AMBC 架构的研究版接入。"
        "正式论文的普通道路 SS-AMBC 运行条件与本限容工况不同，比较采用兼容的窄路档案。")
    out.add_heading("4　关键位置与等待转移", level=1)
    table(out, "表 2　关键窄路等待与返场裕度",
          ["策略", "S00071@96\n等待（车·min）", "S00110@99\n等待（车·min）", "向 S00110@99\n回堵（车·min）",
           "最小到站\nSOC（%）", "最小返场\nSOC（%）"],
          [(LABEL[k], *(number(v["means"][m]) for m in (
              "road_wait_071_truck_min", "road_wait_110_truck_min", "spillback_to_110_truck_min")),
            number(v["min_swap_arrival_soc"], 3), number(v["min_home_soc"], 3)) for k, v in data.items()],
          [4.1, 2.65, 2.65, 3.0, 2.0, 2.0])
    for method in (SELECTIVE, D3QN):
        item = data[method]["means"]
        out.add_paragraph(
            f"{LABEL[method]}的两条重点道路等待分别{movement(item['road_wait_071_truck_min'] - ref['road_wait_071_truck_min'])}、"
            f"{movement(item['road_wait_110_truck_min'] - ref['road_wait_110_truck_min'])}车·min，"
            f"向 S00110@99 的回堵等待{movement(item['spillback_to_110_truck_min'] - ref['spillback_to_110_truck_min'])}车·min。"
            f"同期装载等待{movement(item['loading_wait_truck_min'] - ref['loading_wait_truck_min'])}车·min。")
    out.add_paragraph(
        "总等待包括道路、装载、卸载、换电、调度滞留与计划开班延迟。"
        "回堵在道路等待内核算，按车在两条道路衔接处的阻滞记录统计。")
    out.add_paragraph(
        "四个种子已用于过往交通研究。本次结果适用于同一入口限容工况的配对评估，"
        "用于识别等待转移与生产取舍。跨场景表现仍需独立验证。")

    out.add_heading("5　微批触发的探索", level=1).paragraph_format.page_break_before = True
    init = read(HERE / "engineering_initial" / "progress.json")
    probe = next(row for row in init if row["method"] == D3QN)["gate_counts"]
    learned = data[D3QN]["rows"]
    calibrated = [counters(learned, "gate_counts", key) for key in (
        "d3qn_scored_positive_gain", "d3qn_wait", "d3qn_clear")]
    out.add_paragraph(
        f"在独立短班预检中，迁移的原网络在 {probe['scored']} 次评分里原始 WAIT 为 {probe.get('raw_wait',0)} 次，"
        f"原阈值补偿把其中 {probe['bias_flipped_to_wait']} 次从 CLEAR 改判为 WAIT。"
        "据此采用有条件的等待加分。先以公开请求及资源信息判断是否有正的联合分配收益，"
        f"再由原 D3QN 评分判断等待或清空。等待加分封顶 {design['d3qn_positive_gain_bonus_cap']:.2f}，"
        "并按预计请求在窗口内出现的概率缩放。短班检查和参数依据均来自独立种子 20884001。")
    out.add_paragraph(
        f"4 个配对班次共进入 D3QN 评分 {calibrated[0]:,} 次，输出 WAIT {calibrated[1]:,} 次、"
        f"CLEAR {calibrated[2]:,} 次。采用原网络参数，探索内容为决策阈值和调用条件的迁移。"
        "两种新方案共用通行日历与 MCF，可直接比较触发策略改变后的实际结果。")
    pairs = differences(data, D3QN, SELECTIVE)
    out.add_paragraph(
        f"按种子配对，D3QN 触发相对选择性触发，平均采煤量{movement(mean(d[COAL] for d in pairs))} t、"
        f"剥离量{movement(mean(d[SPOIL] for d in pairs))} t，道路等待{movement(mean(d[ROAD] for d in pairs))}车·min、"
        f"总等待{movement(mean(d[WAIT] for d in pairs))}车·min。")
    table(out, "表 3　各配对班次相对方向感知参考的差值",
          ["研究策略", "种子", "采煤差（t）", "剥离差（t）", "道路等待差\n（车·min）", "总等待差\n（车·min）"],
          [(LABEL[method], r["seed"], *(number(r[k], 1, True) for k in (COAL, SPOIL, ROAD, WAIT)))
           for method in (SELECTIVE, D3QN) for r in differences(data, method, "reference")],
          [4.2, 2.3, 2.15, 2.15, 2.9, 2.9])
    for method in (SELECTIVE, D3QN):
        rows = data[method]["rows"]
        out.add_paragraph(
            f"{LABEL[method]}在配对班次内记录到 "
            f"{counters(rows,'forecast_counts','changed_first_candidate'):,} 次首选候选重排，"
            f"{counters(rows,'forecast_counts','batch_public_reprices'):,} 次基于批内先前提交的重新分配。"
            f"有 {counters(rows,'forecast_counts','receiving_wait_candidates'):,} 次候选出现额外余位等待，"
            f"其中对向延误计价记录 {counters(rows,'forecast_counts','backpressure_opposing_candidates'):,} 次。"
            "候选级计数涵盖调度与前瞻查询。")
    if not any(counters(data[method]["rows"], "forecast_counts", "changed_first_candidate")
               for method in (SELECTIVE, D3QN)):
        out.add_paragraph(
            "额外计价调整了候选的分值差，但各次查询的首选任务保持原排序。"
            "配对结果反映通行日历与批内顺序重算的组合效果，单项代价的贡献仍待分离。")
    out.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()

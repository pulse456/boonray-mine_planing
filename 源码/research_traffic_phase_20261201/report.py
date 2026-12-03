"""Generate the Word report from completed runs and source-checked traces."""

import json
from pathlib import Path
from statistics import mean
import sys

from docx.shared import Cm, Pt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "research_facility_incident_20261130"))
from build_report import make_doc, table, number


REF, CALENDAR, SUPPLY, NEW = "reference", "calendar_selective", "spillback_supply", "phase_supply"
METHODS = (REF, CALENDAR, SUPPLY, NEW)
FOCUS_METHODS = (CALENDAR, SUPPLY, NEW)
LABEL = {REF: "方向感知参考", CALENDAR: "初版通行日历", SUPPLY: "上一版回堵计价", NEW: "方向排队改进"}
COAL, SPOIL, TONS = "coal_tons", "spoil_tons", "total_tons"
ROAD, WAIT = "traffic_wait_truck_min", "total_wait_truck_min"
KPI = (COAL, SPOIL, TONS, ROAD, WAIT)
OUT = HERE / "窄路方向排队与到铲分流_配对实验报告.docx"


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8-sig"))


def change(x):
    if abs(x) < .05:
        return "持平"
    return ("增加 " if x > 0 else "减少 ") + number(abs(x))


def main():
    design, data, trace = read("design.json"), read("results.json"), read("trace_summary.json")
    seeds = design["seeds"]
    records = {m: {r["seed"]: r for r in data[m]["rows"]} for m in METHODS}
    assert all(list(rows) == seeds for rows in records.values())
    statistics = {m: data[m]["means"] for m in METHODS}

    def avg(m, field):
        if field in statistics[m]:
            return statistics[m][field]
        return mean(row[field] for row in records[m].values())

    def paired(base, seed, field):
        return records[NEW][seed][field] - records[base][seed][field]

    def both_drop(base):
        return sum(paired(base, seed, ROAD) < 0 and paired(base, seed, WAIT) < 0 for seed in seeds)

    def passed(m):
        return (sum(r["returned"] == 100 for r in records[m].values()),
                sum(r["audit_passed"] for r in records[m].values()))

    doc = make_doc()
    doc.core_properties.title = "窄路方向排队与到铲分流配对实验"
    doc.sections[0].page_width, doc.sections[0].page_height = Cm(21.59), Cm(27.94)
    normal = doc.styles["Normal"].paragraph_format
    normal.line_spacing, normal.space_after = 1.29, Pt(6)

    doc.add_heading("窄路方向排队与到铲分流配对实验", 0)
    doc.add_paragraph("SS-AMBC 研究副本 · 4 个既有煤剥混合限容种子")
    doc.add_heading("1　四班次运营结果与安全审计", level=1)
    doc.add_paragraph(
        f"相对上一版，平均道路等待{change(avg(NEW, ROAD)-avg(SUPPLY, ROAD))}车·min，"
        f"全班总等待{change(avg(NEW, WAIT)-avg(SUPPLY, WAIT))}车·min，"
        f"煤、剥运量分别{change(avg(NEW, COAL)-avg(SUPPLY, COAL))} t、"
        f"{change(avg(NEW, SPOIL)-avg(SUPPLY, SPOIL))} t。"
        f"{both_drop(SUPPLY)}/4 个种子两项等待同时下降，{passed(NEW)[0]}/4 个班次完成全部返场，"
        f"{passed(NEW)[1]}/4 个班次通过回放。最低到站和返场 SOC 分别为 "
        f"{number(data[NEW]['min_swap_arrival_soc'], 3)}% 与 {number(data[NEW]['min_home_soc'], 3)}%。")
    table(doc, "表 1　四个配对班次均值", ["方法", "采煤（t）", "剥离（t）", "总运量（t）", "道路等待\n（车·min）",
          "全班等待\n（车·min）", "全返场／\n审计"],
          [(LABEL[m], *(number(avg(m,k)) for k in KPI), f"{passed(m)[0]}/4／{passed(m)[1]}/4") for m in METHODS],
          [3.5, 2.0, 2.15, 2.15, 2.35, 2.35, 2.0])
    table(doc, "表 2　按种子相对上一版的成对差值", ["种子", "采煤差（t）", "剥离差（t）", "道路等待差\n（车·min）",
          "全班等待差\n（车·min）", "返场／审计"],
          [(seed, *(number(paired(SUPPLY, seed, k), 1, True) for k in (COAL, SPOIL, ROAD, WAIT)),
            f"{records[NEW][seed]['returned']}/100／{'通过' if records[NEW][seed]['audit_passed'] else '未通过'}")
           for seed in seeds], [2.45, 2.55, 2.55, 3.0, 3.0, 2.8])
    doc.add_paragraph(
        f"以初版通行日历为另一参考，新版道路等待{change(avg(NEW, ROAD)-avg(CALENDAR, ROAD))}车·min，"
        f"全班等待{change(avg(NEW, WAIT)-avg(CALENDAR, WAIT))}车·min，"
        f"剥离量{change(avg(NEW, SPOIL)-avg(CALENDAR, SPOIL))} t，"
        f"两类等待同时下降的班次为 {both_drop(CALENDAR)}/4。")
    doc.add_paragraph(
        "共新增 4 次运行，12 份相同种子和限容设置的档案直接复用。固定 100 辆车、10 台电铲、"
        "5 个换电站和每站 5 个周转名额，班次 1,260 min。保留常态联合波动、每方向三个接收位置以及 "
        "19% 到站和返场门槛。")

    doc.add_heading("2　20884003 和 20884005 的分路段复核", level=1).paragraph_format.page_break_before = True
    for seed in (20884003, 20884005):
        group = trace[str(seed)]
        first, last = group[NEW]["window"]
        doc.add_heading(str(seed), level=2)
        doc.add_paragraph(
            f"相对上一版，该班全班道路等待{change(paired(SUPPLY, seed, ROAD))}车·min，"
            f"总等待{change(paired(SUPPLY, seed, WAIT))}车·min，剥离量{change(paired(SUPPLY, seed, SPOIL))} t。"
            f"全班剥离量相对初版通行日历的差为 {number(paired(CALENDAR, seed, SPOIL), 1, True)} t。")
        if seed == 20884003:
            name, metric = "S00071@96 两端进路等待（车·min）", "window_entry_wait"
        else:
            name, metric = "S00110@99 接收车道满位时长（min）", "full_window_min"
        labels = [
            (f"第 {first:.0f}–{last:.0f} min {name}", lambda k: group[k][metric]),
            ("S00071@96 全班道路等待（车·min）", lambda k: records[k][seed]["road_wait_071_truck_min"]),
            ("S00110@99 全班道路等待（车·min）", lambda k: records[k][seed]["road_wait_110_truck_min"]),
            ("两路衔接处回堵等待（车·min）", lambda k: group[k]["full_shift_link_wait"]),
            ("衔接处等待超过 5 min 的空车（次）", lambda k: group[k]["link_wait_over_five"]),
            (f"第 {first:.0f}–{last:.0f} min 剥离量（t）", lambda k: group[k]["production_window"]),
            ("FAC_010 全班剥离完成（趟）", lambda k: group[k]["spoil_trips_by_loader"]["FAC_010"]),
            ("全班剥离量（t）", lambda k: records[k][seed][SPOIL]),
        ]
        table(doc, f"表 {3 if seed == 20884003 else 4}　{seed} 的交通与剥离指标",
              ["指标", "初版通行日历", "上一版回堵计价", "方向排队改进"],
              [(label, *(number(value(k), 0 if label.endswith(("（次）", "（趟）")) else 1)
                         for k in FOCUS_METHODS)) for label, value in labels],
              [8.0, 2.75, 2.75, 2.75])

    doc.add_heading("3　等待转移与策略判断", level=1).paragraph_format.page_break_before = True
    components = (ROAD, "loading_wait_truck_min", "unloading_wait_truck_min", "swap_wait_truck_min",
                  "dispatch_hold_truck_min", "planned_launch_hold_truck_min", WAIT)
    table(doc, "表 5　等待组成均值差（车·min）", ["指标", "新方案减上一版", "新方案减初版通行日历"],
          [(name, *(number(avg(NEW, field)-avg(base, field), 1, True) for base in (SUPPLY, CALENDAR)))
           for name, field in zip(("道路等待", "装载等待", "卸载等待", "换电等待", "微批滞留",
                                   "计划开班延迟", "全班总等待"), components)], [6.3, 4.8, 5.25])
    doc.add_paragraph(
        "进入窄路等待按车辆在两个入口就绪至实际放行计量。衔接处回堵统计从 S00071@96 "
        "进入 S00110@99 接收车道的空车，已包含在道路等待内。满位时长从同时占齐 3 个位置的区间复算。")
    doc.add_paragraph(
        "S00071@96 两端的派车候选利用已观测排队、占用方向、早先承诺的预计到达时刻、"
        "同向车队上限和对向等待约束预测换向。该预测进入候选的路线时间及对其他已承诺车辆的边际等待。"
        "预测接入派车层，路口和窄路的实际放行由既有执行规则处理。")
    doc.add_paragraph(
        "电铲补位沿用已有服务承诺，取偏晚到达时刻仍可填入同一空档的部分作为补位收益。"
        "S00110@99 接收位的远期残余等待由估计放行间隔封顶，超过 300 s 后衰减，至 900 s 归零。"
        "自身预计等待通过任务时刻计入代价。选择性触发、批内逐车提交与剩余任务重算保持一致。")
    flags = {k: sum(r["forecast_counts"].get(k, 0) for r in records[NEW].values())
             for k in ("phase_competing_forecasts", "phase_candidate_waits", "receiving_tapered", "receiving_applied")}
    doc.add_paragraph(
        f"四班次共记录 {flags['phase_competing_forecasts']:,} 次方向竞争预测，其中 "
        f"{flags['phase_candidate_waits']:,} 次预计候选需要等待。远期残余等待被削减 "
        f"{flags['receiving_tapered']:,} 次，削减后仍有 {flags['receiving_applied']:,} 次留下正的接收位等待。"
        "这些计数包括候选和前瞻查询。")
    seed03, seed04, seed05 = 20884003, 20884004, 20884005
    case03, case05 = trace[str(seed03)], trace[str(seed05)]
    recovery = paired(SUPPLY, seed03, SPOIL) / (records[CALENDAR][seed03][SPOIL] - records[SUPPLY][seed03][SPOIL])
    retained = paired(CALENDAR, seed05, SPOIL) / (records[SUPPLY][seed05][SPOIL] - records[CALENDAR][seed05][SPOIL])
    doc.add_paragraph(
        f"20884003 原早期拥堵窗口的入口等待降至 {number(case03[NEW]['window_entry_wait'])}车·min，"
        f"追回此前剥离损失的 {recovery:.1%}。同一班的衔接处仍有 "
        f"{number(case03[NEW]['full_shift_link_wait'])}车·min 回堵。"
        f"20884005 相对初版保留了上一版剥离增益的 {retained:.1%}，"
        f"衔接处回堵由 {number(case05[SUPPLY]['full_shift_link_wait'])} 回升至 "
        f"{number(case05[NEW]['full_shift_link_wait'])}车·min。")
    doc.add_paragraph(
        f"20884004 相对上一版的道路等待{change(paired(SUPPLY, seed04, ROAD))}车·min，"
        f"剥离量{change(paired(SUPPLY, seed04, SPOIL))} t。三个班次的反向变化抵消了 20884003 的改善。"
        "本轮结果支持把方向排队预测作为后续研究模块，现有证据不足以用本组合替换主方案。"
        "三个模块在同一版本中实施，各自效果需要独立对照。")
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()

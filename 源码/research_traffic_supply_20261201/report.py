"""Build the report from the completed paired results and checked traffic traces."""

from pathlib import Path
from statistics import mean
import json
import sys

from docx.shared import Cm, Pt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "research_facility_incident_20261130"))
from build_report import make_doc, table, number


NEW, OLD, REF = "spillback_supply", "calendar_selective", "reference"
KEYS = (REF, OLD, NEW)
LABEL = {REF: "方向感知参考", OLD: "上一版通行日历", NEW: "回堵计价与电铲分流"}
COAL, SPOIL, TONS = "coal_tons", "spoil_tons", "total_tons"
ROAD, WAIT = "traffic_wait_truck_min", "total_wait_truck_min"
OUT = HERE / "限容窄路回堵计价与电铲分流_配对实验报告.docx"


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8-sig"))


def signed(value):
    return number(value, 1, sign=True)


def movement(delta):
    if abs(delta) < .05:
        return "持平"
    return ("增加 " if delta > 0 else "减少 ") + number(abs(delta))


def main():
    data, design, traces = read("results.json"), read("design.json"), read("trace_summary.json")
    groups = {key: {r["seed"]: r for r in data[key]["rows"]} for key in KEYS}
    assert all(list(rows) == design["seeds"] for rows in groups.values())
    seeds = design["seeds"]
    means = {key: dict(data[key]["means"], planned_launch_hold_truck_min=mean(
        r["planned_launch_hold_truck_min"] for r in groups[key].values())) for key in KEYS}
    paired = {key: {s: {m: groups[NEW][s][m] - groups[key][s][m] for m in (COAL, SPOIL, ROAD, WAIT)}
                    for s in seeds} for key in (REF, OLD)}
    d = {key: {m: mean(r[m] for r in group.values()) for m in (COAL, SPOIL, ROAD, WAIT)}
         for key, group in paired.items()}
    counts = {key: sum(row[ROAD] < 0 and row[WAIT] < 0 for row in group.values())
              for key, group in paired.items()}
    returned = {key: sum(row["returned"] == 100 for row in group.values()) for key, group in groups.items()}
    audited = {key: sum(row["audit_passed"] for row in group.values()) for key, group in groups.items()}
    doc = make_doc()
    doc.core_properties.title = "限容窄路回堵计价与电铲分流配对实验"
    doc.sections[0].page_width, doc.sections[0].page_height = Cm(21.59), Cm(27.94)
    normal = doc.styles["Normal"].paragraph_format
    normal.line_spacing, normal.space_after = 1.30, Pt(6)

    doc.add_heading("限容窄路回堵计价与电铲分流配对实验", 0)
    doc.add_paragraph("SS-AMBC 研究副本 · 煤剥混合 · 4 个既有配对种子")
    doc.add_heading("1　四班次结果与返场", level=1)
    p = d[OLD]
    doc.add_paragraph(
        f"相对上一版，改进后平均道路等待{movement(p[ROAD])}车·min，全班总等待{movement(p[WAIT])}车·min，"
        f"采煤量{movement(p[COAL])} t，剥离量{movement(p[SPOIL])} t。"
        f"{counts[OLD]}/4 个班次两类等待同时下降，{returned[NEW]}/4 个班次的 100 辆车全部返场，"
        f"{audited[NEW]}/4 个班次通过独立回放。"
        f"最低到站和返场 SOC 分别为 {number(data[NEW]['min_swap_arrival_soc'],3)}% 和 "
        f"{number(data[NEW]['min_home_soc'],3)}%。")
    table(doc, "表 1　同一限容场景的班次均值及审计", ["策略", "采煤（t）", "剥离（t）", "总量（t）",
          "道路等待\n（车·min）", "总等待\n（车·min）", "全返场／\n审计"],
          [(LABEL[key], *(number(means[key][name]) for name in (COAL, SPOIL, TONS, ROAD, WAIT)),
            f"{returned[key]}/4／{audited[key]}/4") for key in KEYS],
          [4.15, 1.85, 2.0, 2.0, 2.25, 2.25, 1.9])
    table(doc, "表 2　各班次相对上一版的成对差值", ["种子", "采煤差（t）", "剥离差（t）",
          "道路等待差\n（车·min）", "总等待差\n（车·min）", "返场／审计"],
          [(seed, *(signed(paired[OLD][seed][k]) for k in (COAL, SPOIL, ROAD, WAIT)),
            f"{groups[NEW][seed]['returned']}/100／{'通过' if groups[NEW][seed]['audit_passed'] else '未通过'}")
           for seed in seeds], [2.45, 2.65, 2.65, 2.95, 2.95, 2.7])
    x = d[REF]
    doc.add_paragraph(
        f"以更早的方向感知方案为参照，平均道路等待{movement(x[ROAD])}车·min，"
        f"总等待{movement(x[WAIT])}车·min，采煤{movement(x[COAL])} t、剥离{movement(x[SPOIL])} t。"
        f"{counts[REF]}/4 个班次相对方向感知方案同时减少两类等待。")
    doc.add_paragraph(
        "4 次新运行使用 20884002–20884005，另外两种方法直接取自 8 份兼容归档。"
        "各班次固定为 100 车、10 铲、5 座站、每站 5 个周转名额和 1,260 min。"
        "S00110@99 的两个受限入口仍按每方向 3 个车位配置。保留常态联合波动及 19% 到站和返场门槛。")

    doc.add_heading("2　20884005 的回堵与剥离恢复", level=1).paragraph_format.page_break_before = True
    seed = 20884005
    spike = paired[OLD][seed]
    s = traces[NEW]
    doc.add_paragraph(
        f"相对上一版，20884005 的衔接处回堵等待{movement(s['link_wait_truck_min'] - traces[OLD]['link_wait_truck_min'])}车·min，"
        f"全班道路等待{movement(spike[ROAD])}车·min，总等待{movement(spike[WAIT])}车·min。"
        f"剥离量{movement(spike[SPOIL])} t，"
        f"较方向感知参考的差值为 {signed(paired[REF][seed][SPOIL])} t。")
    table(doc, "表 3　20884005 的路段和生产对照", ["指标", "方向感知参考", "上一版通行日历", "本次改进"],
          [(label, *(fmt(key) for key in KEYS)) for label, fmt in [
              ("S00071@96 道路等待（车·min）", lambda k: number(groups[k][seed]["road_wait_071_truck_min"])),
              ("S00110@99 道路等待（车·min）", lambda k: number(groups[k][seed]["road_wait_110_truck_min"])),
              ("两路衔接处空车通行次数", lambda k: number(traces[k]["link_count"], 0)),
              ("衔接处回堵等待（车·min）", lambda k: number(traces[k]["link_wait_truck_min"])),
              ("空车在衔接处等待超过 5 min（次）", lambda k: number(traces[k]["over_five_min"], 0)),
              ("衔接处同时等待最大车辆数", lambda k: number(traces[k]["peak_waiting_at_link"], 0)),
              ("第 660–1,020 min 下游满位时长（min）", lambda k: number(traces[k]["window_receiving_full_min"])),
              ("第 660–1,020 min 衔接处等待（车·min）", lambda k: number(traces[k]["window_link_wait_truck_min"])),
              ("第 660–1,020 min 剥离量（t）", lambda k: number(traces[k]["window_spoil_tons"])),
              ("全班剥离量（t）", lambda k: number(groups[k][seed][SPOIL])),
          ]], [8.0, 2.75, 2.8, 2.75])
    doc.add_paragraph(
        "衔接处指 S00071@96 的 T4 出口进入 S00110@99 的 T4 接收车道。"
        "回堵等待按空车就绪至实际进入的时间统计，已包含在道路等待内。"
        "满位时长由 3 个位置同时被占用的区间重算。第 660–1,020 min 沿用上一轮定位拥堵的时间窗。")
    table(doc, "表 4　第 660–1,020 min 三台主要受影响电铲的开工次数",
          ["资源", "方向感知参考", "上一版通行日历", "本次改进"],
          [(site, *(traces[key]["loaders"][site]["loading_starts"] for key in KEYS))
           for site in ("FAC_006", "FAC_009", "FAC_010")], [6.6, 3.25, 3.3, 3.15])
    old_starts = sum(site["loading_starts"] for site in traces[OLD]["loaders"].values())
    new_starts = sum(site["loading_starts"] for site in traces[NEW]["loaders"].values())
    doc.add_paragraph(
        f"上述时间窗内，三台铲合计开工 {old_starts} → {new_starts} 次。"
        f"剥离量由 {number(traces[OLD]['window_spoil_tons'],0)} t 增至 "
        f"{number(traces[NEW]['window_spoil_tons'],0)} t。全班道路等待同步下降，"
        f"装载等待{movement(groups[NEW][seed]['loading_wait_truck_min']-groups[OLD][seed]['loading_wait_truck_min'])}"
        "车·min，反映出更多车辆到达装载环节。")

    doc.add_heading("3　等待组成与方法边界", level=1).paragraph_format.page_break_before = True
    components = ("loading_wait_truck_min", "unloading_wait_truck_min", "swap_wait_truck_min",
                  "dispatch_hold_truck_min", "planned_launch_hold_truck_min")
    table(doc, "表 5　全班等待变化的来源", ["指标（车·min）", "新方案减上一版", "新方案减方向感知参考"],
          [(name, *[signed(means[NEW][key] - means[base][key]) for base in (OLD, REF)])
           for name, key in zip(("道路等待", "装载等待", "卸载等待", "换电等待", "微批滞留",
                                 "计划开班延迟", "全班总等待"), (ROAD, *components, WAIT))],
          [6.4, 4.85, 5.0])
    rows = data[NEW]["rows"]
    def count(key):
        return sum(row["forecast_counts"].get(key, 0) for row in rows)

    doc.add_paragraph(
        "当接收车道已满且存在可观测的候车队列时，估计第一个可用车位及后续放行间隔。"
        f"放行预测采用过去 {design['history_s']/60:.0f} min 内的持续满位记录，最多保留 "
        f"{design['observations']} 个最近间隔，同时利用当前无放行持续时间修正估计。"
        "队尾在预计抵达时仍未消散的候选继续计价，并扣除上一版已考虑的短时道路等待。")
    doc.add_paragraph(
        "受影响候选更新预计到铲、装载结束和到卸载点的时刻。根据已有装载队列和在途到铲计划，"
        "将能够补上的电铲闲置和给后续车辆增加的等待计入同一秒级代价。"
        "选择性触发、批内逐车提交后重算、通行执行、任务链准入和回放审计沿用上一版。")
    doc.add_paragraph(
        f"四班次的持续满位代价在 {count('persistent_priced_legs'):,} 次候选行程评估中生效，"
        f"其中 {count('persistent_beyond_short_window'):,} 次预计到达时刻超出原 300 s 短时日历，"
        f"{count('persistent_observed_rate_legs'):,} 次使用了实际放行间隔。"
        f"回堵与供车调整共在 {count('changed_first_by_pressure_and_supply'):,} 次查询中改变首选任务。"
        "计数涵盖派车和前瞻查询。")
    one = groups[NEW][seed]["forecast_counts"]
    doc.add_paragraph(
        f"20884005 班次持续满位代价生效 {one.get('persistent_priced_legs',0):,} 次，"
        f"到铲分流与计价调整改变了 {one.get('changed_first_by_pressure_and_supply',0):,} 次查询的首选。"
        "该班次的改善发生在持续回堵尚未形成的运行轨迹上，无法单独验证放行间隔计价的收益。")
    seed03 = 20884003
    change03 = paired[OLD][seed03]
    wait071 = groups[NEW][seed03]["road_wait_071_truck_min"] - groups[OLD][seed03]["road_wait_071_truck_min"]
    wait110 = groups[NEW][seed03]["road_wait_110_truck_min"] - groups[OLD][seed03]["road_wait_110_truck_min"]
    doc.add_paragraph(
        f"20884003 对总体结果影响最大，道路等待{movement(change03[ROAD])}车·min，"
        f"其中 S00071@96 和 S00110@99 分别{movement(wait071)}、{movement(wait110)}车·min，"
        f"剥离量{movement(change03[SPOIL])} t。四班次结果支持保留上一版作为当前主方案。"
        "本轮采用既有种子比较组合效果，各项改动对重新形成的拥堵还需分开检验。")
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()

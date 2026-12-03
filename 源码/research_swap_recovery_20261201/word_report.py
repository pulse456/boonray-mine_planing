"""Render a reviewable Word report from completed paired runs."""

from pathlib import Path
import sys

from docx.shared import Cm, Pt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "research_facility_incident_20261130"))
from build_report import make_doc, table, number, interval, pvalue
from campaign import read


OUT = HERE / "SS-AMBC换电站停运与复运改进_配对实验报告.docx"
NAMES = {
    "ss_ambc": "SS-AMBC",
    "forward_r14": "前瞻 R14",
    "station_calendar": "阶段一",
    "preventive_review": "阶段二",
}
DISPLAY = ("ss_ambc", "forward_r14", "station_calendar", "preventive_review")
METRICS = ("coal_tons", "spoil_tons", "total_tons", "total_wait_truck_min")
METRIC_NAMES = ("采煤量（t）", "剥离量（t）", "总运量（t）", "总等待（车·min）")


def direction(diff, decimals=0):
    if abs(diff) < .5 * 10 ** -decimals:
        return "持平"
    return ("高 " if diff > 0 else "低 ") + number(abs(diff), decimals)


def main():
    evidence = read(HERE / "analysis.json")
    methods, tests, runs = evidence["methods"], evidence["comparisons"], evidence["rows"]
    old, r14, one, two = (methods[name] for name in DISPLAY)
    comparisons = ["station_calendar_vs_ss_ambc", "preventive_review_vs_station_calendar",
                   "preventive_review_vs_ss_ambc", "preventive_review_vs_forward_r14"]
    compare_names = ["阶段一对 SS-AMBC", "阶段二对阶段一", "阶段二对 SS-AMBC", "阶段二对前瞻 R14"]
    loss = two["fault_minus_normal"]
    old_change, r14_change = (x["fault_minus_normal"] for x in (old, r14))
    doc = make_doc()
    doc.core_properties.title = "SS-AMBC 换电站停运与复运改进配对实验"
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21.59), Cm(27.94)
    normal = doc.styles["Normal"]
    normal.paragraph_format.line_spacing = 1.32
    normal.paragraph_format.space_after = Pt(7)

    doc.add_heading("SS-AMBC 换电站停运与复运改进", 0)
    doc.add_paragraph("煤剥混合工况 · 20 个固定配对种子")
    doc.add_heading("1　结果与验收", level=1)
    b = two["fault"]
    coal_ok = b["coal_tons"] >= old["fault"]["coal_tons"]
    spoil_ok = b["spoil_tons"] >= old["fault"]["spoil_tons"]
    both = ("煤剥两类运量均守住原 SS-AMBC 的故障均值。"
            if coal_ok and spoil_ok else "煤剥两类运量未能同时守住原 SS-AMBC 的故障均值。")
    doc.add_paragraph(
        f"阶段二在故障工况下平均完成 {number(b['coal_tons'], 0)} t 采煤和 "
        f"{number(b['spoil_tons'], 0)} t 剥离，总运量为 {number(b['total_tons'], 0)} t，"
        f"总等待为 {number(b['total_wait_truck_min'])} 车·min。{both}"
        f"同班平均总运量较前瞻 R14 {direction(b['total_tons']-r14['fault']['total_tons'])} t，"
        f"总等待较前瞻 R14 {direction(b['total_wait_truck_min']-r14['fault']['total_wait_truck_min'], 1)} 车·min。"
    )
    fully = two["fully_returned"][1]
    passed = two["audits"][1]
    doc.add_paragraph(
        f"阶段一和阶段二分别有 {one['fully_returned'][1]}/20 和 {fully}/20 班次的 100 辆车全部按时返场，"
        f"分别有 {one['audits'][1]}/20 和 {passed}/20 班次同时通过独立执行审计与停运服务检查。"
        f"阶段二各班最低到站 SOC 中的最小值为 {number(two['min_fault_arrival_soc'], 3)}%，"
        f"最低返场 SOC 为 {number(two['min_fault_return_soc'], 3)}%。")
    table(doc, "表 1　故障工况的平均生产、等待及安全审计", ["方法", "采煤量（t）", "剥离量（t）", "总运量（t）",
          "总等待\n（车·min）", "最低到站\nSOC（%）", "全部返场／\n通过审计"],
          [(NAMES[name], *(number(methods[name]["fault"][k], 0 if i < 3 else 1)
                           for i, k in enumerate(METRICS)),
            number(methods[name]["min_fault_arrival_soc"], 3),
            f"{methods[name]['fully_returned'][1]}/20／{methods[name]['audits'][1]}/20") for name in DISPLAY],
          [2.35, 2.05, 2.15, 2.15, 2.55, 2.1, 2.7])
    doc.add_paragraph(
        f"阶段二较原 SS-AMBC 的总运量损失{direction(old_change['total_tons']['mean']-loss['total_tons']['mean'])} t，"
        f"等待增量{direction(loss['total_wait_truck_min']['mean']-old_change['total_wait_truck_min']['mean'], 1)} 车·min。"
        f"相对前瞻 R14，阶段二的总运量损失{direction(r14_change['total_tons']['mean']-loss['total_tons']['mean'])} t，"
        f"等待增量{direction(loss['total_wait_truck_min']['mean']-r14_change['total_wait_truck_min']['mean'], 1)} 车·min。"
        "绝对产出与故障相对损失应结合阅读，因为原 SS-AMBC 的无故障产量基线更高。")
    doc.add_heading("2　两步改动与比较口径", level=1)
    doc.add_paragraph(
        "阶段一按预计到站时刻、公开预约、满电包和工位就绪情况选站。同批车辆共享时隙日历，候选代价计入预计排队。"
        "阶段二增加运输后补能复核。预见后续换电延迟时，须有同物料、同等预期任务数的可行换电先行方案才调整候选。")
    doc.add_paragraph(
        "两阶段各跑 20 个煤剥混合故障班次，资源为 100 车、10 铲、5 站、每站 5 个周转名额。"
        "FAC_021 停运为 145–180 min，FAC_027 为 347–374 min。新规则于后者故障公开后启用，运行至第 494 min。"
        "保留常态联合波动、19% 到站及返场门槛、约 21.6% 运输规划预留和线性充电。")

    doc.add_heading("3　故障损失和等待增量", level=1).paragraph_format.page_break_before = True
    doc.add_paragraph(
        "故障损失为同一种子无故障运量减有故障运量，等待增量为有故障总等待减无故障总等待。"
        "总等待含装载、卸载、换电排队及调度等待。两阶段在无故障条件下沿用 SS-AMBC 原有决策，"
        "因此共用其无故障归档。前瞻 R14 有自己的对应无故障归档。")
    table(doc, "表 2　相对各自无故障结果的变化", ["方法", "无故障总量\n（t）", "采煤损失\n（t）", "剥离损失\n（t）",
          "总量损失\n（t）", "等待增量\n（车·min）"],
          [(NAMES[k], number(methods[k]["normal"]["total_tons"], 0),
            *[number(-methods[k]["fault_minus_normal"][field]["mean"], 0) for field in METRICS[:3]],
            number(methods[k]["fault_minus_normal"]["total_wait_truck_min"]["mean"]))
           for k in DISPLAY], [2.5, 2.65, 2.55, 2.55, 2.55, 3.2])
    comparisons_display = []
    for which in ("fault", "change"):
        for name, pair in zip(compare_names, comparisons):
            data = tests[pair][which]
            tons, wait = data["total_tons"], data["total_wait_truck_min"]
            if which == "change":
                tons = dict(tons, mean=-tons["mean"], ci95=[-tons["ci95"][1], -tons["ci95"][0]])
            comparisons_display.append((f"{'故障' if which == 'fault' else '相对变化'}／{name}",
                f"{number(tons['mean'], 0, True)}\n{interval(tons, 0)}",
                f"{number(wait['mean'], 1, True)}\n{interval(wait, 1)}",
                f"{pvalue(tons['p_holm'])} / {pvalue(wait['p_holm'])}"))
    table(doc, "表 3　同种子配对差值及 95% 区间", ["比较", "运量（t）", "等待（车·min）", "Holm 校正 p\n运量 / 等待"],
          comparisons_display, [6.0, 3.5, 3.8, 3.05])
    doc.add_paragraph(
        "差值为表列前者减后者。上半部分比较有故障班次的绝对运量与绝对等待。"
        "下半部分比较运量损失与等待增量，两项均以负差值表示故障代价减少。"
        "区间以 20 个配对班次的差值计算，所列主要比较统一进行 Holm 校正。")
    doc.add_heading("4　停运选站、复运分流与补能复核", level=1).paragraph_format.page_break_before = True
    station = "FAC_027"
    event = "swap_station_outage"
    scope = (("outage", "停运期间"), ("first_30", "复运后 30 min"), ("through_120", "停运至复运后 120 min"))
    for index, (window, label) in enumerate(scope, start=4):
        def at_site(name, key):
            return methods[name]["stations"]["fault"][window].get(station, {}).get(key, 0.)

        table(doc, f"表 4-{index - 3}　{label}的换电分流", ["方法", "故障站发车数", "故障站到达数", "故障站等待\n（车·min）", "其余站等待\n（车·min）"],
              [(NAMES[k], number(at_site(k, "departures"), 2), number(at_site(k, "arrivals"), 2),
                number(at_site(k, "waiting")),
                number(sum(site["waiting"] for name, site in methods[k]["stations"]["fault"][window].items()
                           if name != station))) for k in DISPLAY], [2.55, 2.8, 2.8, 3.5, 3.5])
    s1, s2 = (m["activity"] for m in (one, two))
    unchanged = sum(r["same_execution_as_stage_one"] for r in runs["preventive_review"])
    doc.add_paragraph(
        f"阶段一与阶段二分别提交了 {s1.get('committed_calendar_offers',0):,} 和 "
        f"{s2.get('committed_calendar_offers',0):,} 个具有显式预测时隙的换电安排。"
        f"阶段二共记录 {s2.get('preventive_rechecks',0):,} 次预防性补能候选复核，"
        f"其中 {s2.get('transport_options_retimed',0):,} 次调整运输候选，"
        f"涉及 {two['activity_run_counts'].get('transport_options_retimed',0)}/20 个班次。"
        f"实际生产、道路出发、服务预约、到站和返场轨迹与阶段一逐项一致的班次为 {unchanged}/20。")
    doc.add_paragraph(
        "各站等待按换电排队轨迹累计，发车、到达和服务开始按各自发生时刻统计。"
        "因此，停运期间的到达可以来自停运前已经承诺的发车。故障站等待下降时，需同时核对其余站等待，判断排队是否转移。")

    doc.add_heading("5　生产恢复、换电次数与结论", level=1).paragraph_format.page_break_before = True
    table(doc, "表 5　换电安排与停运后的生产恢复", ["方法", "总换电", "预防换电", "强制换电", "受影响窗口煤／剥损失（t）",
          "恢复班次", "120 min 截断\n平均恢复（min）"],
          [(NAMES[k], *(number(methods[k]["swap_counts"]["fault"][j]) for j in
                        ("swap_count", "preventive_swap_count", "forced_swap_count")),
            " / ".join(number(methods[k][event]["loss_through_120_min_after"][mat]["mean"], 0)
                       for mat in ("coal", "spoil")),
            f"{methods[k][event]['recovery']['all']['recovered']}/20",
            number(methods[k][event]["recovery"]["all"]["mean_restricted_min"]))
           for k in DISPLAY], [2.45, 1.75, 1.8, 1.8, 3.25, 1.9, 3.0])
    doc.add_paragraph(
        "生产恢复定义为复运后连续两个 15 min 窗口均达到同种子无故障相应时段运量的 90%，"
        "且无故障窗口有正产量。以第二个窗口结束时刻计为恢复时刻。"
        "120 min 内未达到判据的班次按 120 min 计入截断均值，恢复班次数另报。"
        "受影响窗口从第 347 min 开始，到复运后 120 min 结束。")
    stage2_wait = [two["fault"][k] - old["fault"][k]
                   for k in ("queue_load", "queue_dump", "queue_swap", "dispatch_hold")]
    doc.add_paragraph(
        "以原 SS-AMBC 的故障班次为参照，阶段二的平均装载排队、卸载排队、换电排队和调度等待变化分别为 "
        + "、".join(number(value, 1, True) for value in stage2_wait)
        + " 车·min。表 1 的总等待合计包含这四项。")
    material = tests["preventive_review_vs_ss_ambc"]["fault"]
    coal, spoil = (material[k] for k in METRICS[:2])
    doc.add_paragraph(
        f"阶段二相对原 SS-AMBC 的采煤配对差为 {number(coal['mean'], 0, True)} t，"
        f"95% 置信区间为 {interval(coal, 0)} t。剥离配对差为 {number(spoil['mean'], 0, True)} t，"
        f"区间为 {interval(spoil, 0)} t。")
    delta = tests["preventive_review_vs_ss_ambc"]["fault"]["total_tons"]["mean"]
    active_diff = old[event]["loss_through_120_min_after"]["all"]["mean"] - two[event]["loss_through_120_min_after"]["all"]["mean"]
    doc.add_paragraph(
        f"从停运至复运后 120 min，阶段二相对原 SS-AMBC 的平均运量差为 {number(active_diff,0,True)} t。"
        f"第 494 min 恢复原规则后，剩余班次的累计差为 {number(delta-active_diff,0,True)} t。"
        "这两个时段合计得到班次差异。")
    first_check = sum(x["pre_onset_outputs_match"] for x in runs["station_calendar"])
    second_check = sum(x["pre_onset_outputs_match"] for x in runs["preventive_review"])
    doc.add_paragraph(
        f"停运公告前，阶段一和阶段二分别有 {first_check}/20 和 {second_check}/20 个班次的生产、道路出发、"
        "已开始服务及到站记录与原 SS-AMBC 故障归档逐项一致。"
        "原煤受料点故障先于改动的启用时刻，两阶段对该事件的响应沿用原 SS-AMBC。")
    doc.add_heading("面向论文的表述", level=2)
    valid = all(two[k][1] == 20 for k in ("fully_returned", "audits"))
    if valid:
        sentence = "两阶段的安全结果依据表 1 报告，其中阶段二的 20 个班次均完成固定停车点返场并通过执行审计。"
    else:
        sentence = "阶段二的执行结果应按表 1 分别报告完整返场和审计情况。"
    doc.add_paragraph(
        "在煤剥混合场景中，针对换电站的临时停运，采用由预计到站时刻、工位预约及满电包供给共同决定的选站机制，"
        "并对运输后可能出现的补能缺口进行复核。"
        f"改进后的完整方法在固定种子下平均完成 {number(b['coal_tons'],0)} t 采煤和 "
        f"{number(b['spoil_tons'],0)} t 剥离，相对同方法无故障基准的总运量变化为 "
        f"{number(loss['total_tons']['mean'],0,True)} t，总等待变化为 "
        f"{number(loss['total_wait_truck_min']['mean'],1,True)} 车·min。{sentence}")
    doc.add_paragraph(
        "本研究使用同一矿场、固定故障位置和时段以及此前已用于比较的配对种子。"
        "不同事件持续时间、路网条件或补能供给下的迁移能力仍需独立验证。"
        "归档列出每次运行、实际资源与能源回放以及参数校验值，可按种子逐项复核。")

    doc.add_heading("附表　逐种子配对结果", level=1).paragraph_format.page_break_before = True
    prior_by_seed = {r["seed"]: r for r in runs["ss_ambc"]}
    phase1_by_seed = {r["seed"]: r for r in runs["station_calendar"]}
    detail = []
    both_held = 0
    for result in runs["preventive_review"]:
        seed, sample = result["seed"], result["fault"]
        ref = prior_by_seed[seed]["fault"]
        stage1 = phase1_by_seed[seed]["fault"]
        both_held += all(sample[k] >= ref[k] for k in METRICS[:2])
        detail.append((seed, number(sample["coal_tons"], 0), number(sample["spoil_tons"], 0),
                       number(stage1["total_tons"] - ref["total_tons"], 0, True),
                       number(sample["total_tons"] - ref["total_tons"], 0, True),
                       number(sample["total_wait_truck_min"] - ref["total_wait_truck_min"], 1, True),
                       number(sample["min_arrival_soc"], 3),
                       f"{sample['returned']}／{'通过' if sample['audit'] and sample['outage_audit'] else '未通过'}"))
    doc.add_paragraph(
        "差值均以原 SS-AMBC 同种子故障归档为基准。"
        f"阶段二有 {both_held}/20 个班次的采煤和剥离完成量均达到该种子原 SS-AMBC 的水平。")
    table(doc, "表 6　20 个种子的产量差、等待差与执行结果", ["种子", "阶段二\n采煤（t）", "阶段二\n剥离（t）",
          "阶段一\n总量差（t）", "阶段二\n总量差（t）", "阶段二等待差\n（车·min）", "最低到站\nSOC（%）", "返场数／\n审计"],
          detail, [2.35, 1.90, 1.90, 1.95, 1.95, 2.30, 1.9, 2.0])
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()

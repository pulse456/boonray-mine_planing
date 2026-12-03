"""Build the user-facing report from the frozen gate, branches and replay results."""

import json
from pathlib import Path
from statistics import mean
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "research_facility_incident_20261130"))
from build_report import make_doc, number, table

TITLE = "窄路限容下的等待—清空分支训练与配对实验"
OUT = HERE / "窄路限容_D3QN分支训练与配对实验分析报告.docx"
GROUPS = {
    "competing_with_alternative": "有竞争且可换铲",
    "competing_without_alternative": "有竞争且缺少替代",
    "incoming_without_conflict": "有近邻请求，无资源竞争",
    "no_incoming": "未预测到近邻请求",
}
METRICS = {
    "coal_tons": ("采煤量（t）", 1),
    "spoil_tons": ("剥离量（t）", 1),
    "total_tons": ("总运量（t）", 1),
    "traffic_wait_truck_min": ("道路等待", 1),
    "loading_wait_truck_min": ("装载等待", 1),
    "unloading_wait_truck_min": ("卸载等待", 1),
    "swap_wait_truck_min": ("换电等待", 1),
    "dispatch_hold_truck_min": ("微批持有", 2),
    "total_wait_truck_min": ("总等待", 1),
}


def read(filename):
    return json.loads((HERE / filename).read_text(encoding="utf-8-sig"))


def f(value, places=1, sign=False):
    return number(value, places, sign)


def p(doc, content):
    doc.add_paragraph(content)


def new_page(doc, name):
    doc.add_heading(name, 1).paragraph_format.page_break_before = True


def movement(value):
    return "增加" if value > 1e-8 else "减少" if value < -1e-8 else "持平"


def main():
    result, fit, design = (read(x) for x in ("results.json", "training_report.json", "design.json"))
    control, learned = (result[k] for k in ("selective", "branch_d3qn"))
    old, new = (dict((r["seed"], r) for r in x["rows"]) for x in (control, learned))
    seeds = design["paired"]
    assert set(old) == set(new) == set(seeds)
    metrics = list(METRICS)
    deltas = {s: {k: new[s][k] - old[s][k] for k in metrics} for s in seeds}
    averages = {k: mean(deltas[s][k] for s in seeds) for k in metrics}
    better = lambda k: sum(deltas[s][k] < 0 for s in seeds)
    both = sum(deltas[s]["traffic_wait_truck_min"] < 0 and deltas[s]["total_wait_truck_min"] < 0 for s in seeds)
    coal_spoil = sum(deltas[s]["coal_tons"] >= 0 and deltas[s]["spoil_tons"] >= 0 for s in seeds)
    accepted = all(r["audit_passed"] and r["returned"] == 100 for r in new.values())
    joint = all(averages[k] < 0 for k in ("traffic_wait_truck_min", "total_wait_truck_min"))
    continuity = all(averages[k] >= 0 for k in ("coal_tons", "spoil_tons"))
    all_targets = joint and continuity and accepted
    selected = fit["selected"]
    val = selected["validation"]

    doc = make_doc()
    doc.core_properties.title = TITLE
    doc.add_heading(TITLE, 0)
    p(doc, "煤剥混合工况 · 100辆车／10台电铲／5座换电站／每站5个周转名额")
    doc.add_heading("一、主要结果", 1)
    changes = "、".join(f"{METRICS[k][0].split('（')[0]}{movement(averages[k])} {f(abs(averages[k]))} t"
                       for k in metrics[:3])
    p(doc, f"与同版选择性触发相比，分支训练门控的班均{changes}。"
           f"道路等待{movement(averages['traffic_wait_truck_min'])} {f(abs(averages['traffic_wait_truck_min']))} 车·min，"
           f"总等待{movement(averages['total_wait_truck_min'])} {f(abs(averages['total_wait_truck_min']))} 车·min。"
           f"4个种子中有 {both} 个同时缩短道路等待与总等待，有 {coal_spoil} 个同时守住煤剥运量。")
    p(doc, f"新方法共有 {learned['replay_passes']}/4 班通过完整回放，总计 "
           f"{sum(r['returned'] for r in new.values())}/400 辆次按要求返场。"
           f"跨班最低到站 SOC 为 {f(learned['min_swap_arrival_soc'], 3)}%，"
           f"最低回场 SOC 为 {f(learned['min_home_soc'], 3)}%。"
           + ("班均道路和总等待均下降，煤剥班均运量及返场均守住。"
              if all_targets else "本轮未同时达到道路和总等待双降、煤剥班均运量守住及全车返场的全部目标。"))
    table(doc, "表1　4个配对班次的均值", ["指标", "选择性触发", "分支训练门控", "差值"], [
        (name, f(mean(old[s][k] for s in seeds), n), f(mean(new[s][k] for s in seeds), n),
         f(averages[k], n, True)) for k, (name, n) in METRICS.items()
    ], [4.2, 4.1, 4.1, 4.0])
    p(doc, "表中等待单位为车·min，差值为新方法减归档方法。总等待还计入相同的开班计划放行等待。")
    doc.add_heading("二、对象及可比性", 1)
    p(doc, "每班1,260 min。S00110@99的指定进路按每方向3辆限容，沿用方向排队版的道路日历、候选、MCF代价、"
           "批内重算和19%换电到站与返场SOC门槛。两种方法采用同一常态联合波动，保留实际道路时间±10%、"
           "道路时间点预测±5%、能耗预测±10%及装卸、换电时长±10%。比较侧只新增4个学习门控班次，"
           "选择性触发的运行及回放记录按文件散列复用。")

    new_page(doc, "三、分支训练及请求类型")
    p(doc, "每个合格单车请求从同一仿真状态分叉。一支立即清空，另一支最多等待3 s，遇新请求可提前释放。"
           "两支释放后均恢复原选择性规则并继续运行30 min。训练评分按每完成一趟增加10个车·min等价值、"
           "按总等待扣减，并对已记录的违规设高惩罚。煤剥完成趟次另列，以约束模型选择。短窗口里的完成时点与等待"
           "会受后续交通事件影响，因此分支属于同一运行内的局部证据。")
    p(doc, f"训练种子为 {'、'.join(map(str, design['training']))}，选参种子为 {design['validation'][0]}。"
           f"共采集 {fit['train_summary']['n']} 个训练分支对、{fit['validation_summary']['n']} 个选参分支对。"
           "网络采用双动作 Dueling Q 结构，用成对的有限窗回报离线拟合动作差值。向网络提供当前资源日历、"
           "候选重叠、车流方向、预计近邻请求、SOC与班次裕度。未来实测扰动只用于仿真推进。"
           "本轮没有对整班策略进行在线 Double-Q 自举。")
    p(doc, f"冻结网络采用初始化 {selected['initialization']}、第 {selected['epoch']} 轮的权重和 "
           f"{f(selected['threshold'], 2)} 的动作差阈值。选参分支中有 {val['n']} 个请求被判为等待，"
           f"对应净评分正向 {val['positive']} 个、实际成批 {val['merged']} 个。"
           f"相对清空的累计道路等待差 {f(val['totals']['road'], 2, True)} 车·min，"
           f"总等待差 {f(val['totals']['waiting'], 2, True)} 车·min。")
    rows = []
    for source, key in (("训练", "train_groups"), ("选参", "validation_groups")):
        for grp, vals in fit[key].items():
            rows.append((source, GROUPS[grp], vals["n"], vals["merged"], vals["merged_and_changed"],
                         vals["positive"], f(vals["totals"]["utility"] / vals["n"], 2, True)))
    table(doc, "表2　各类请求强制短等的分支结果", ["来源", "请求特征", "分支对", "成批", "成批且换任务",
          "净评分为正", "平均净评分差"], rows, [1.45, 4.6, 1.5, 1.3, 2.45, 2.3, 2.8])
    p(doc, "净评分差为等待支减清空支。成批且换任务表示至少有一辆合批车的首个运输分配发生改变。"
           "表2以采样点为计数单位，整班评价以种子为单位。选参种子此前用于工程核验，4个配对种子亦已查看过。")
    doc.add_heading("请求释放的判据", 2)
    train_conflict = fit["train_groups"]["competing_with_alternative"]
    val_conflict = fit["validation_groups"]["competing_with_alternative"]
    p(doc, f"近邻请求即将就绪、候选竞争同一资源且有替代电铲时，短等最有理由。"
           f"这一类在{train_conflict['n']}个训练分支中有{train_conflict['merged_and_changed']}个合批后改变了分配，"
           f"在{val_conflict['n']}个选参分支中有{val_conflict['merged_and_changed']}个。"
           "训练净收益主要集中在少数样本。选参样本中，未预测到近邻请求的8次短等没有形成合批，也没有获得正净收益。"
           "可直接补上电铲缺口、可能错过当前窄路相位或触发电量与返场保护时，宜优先清空。")

    new_page(doc, "四、逐种子结果与门控行为")
    table(doc, "表3　逐班配对差及新方法的返场与到站SOC", ["种子", "煤／剥（t）", "道路／总等待（车·min）",
          "最低到站SOC", "返场／回放"], [
        (str(s), f"{f(deltas[s]['coal_tons'], 1, True)}／{f(deltas[s]['spoil_tons'], 1, True)}",
         f"{f(deltas[s]['traffic_wait_truck_min'], 1, True)}／{f(deltas[s]['total_wait_truck_min'], 1, True)}",
         f"{f(new[s]['min_swap_arrival_soc'], 3)}%",
         f"{new[s]['returned']}/100／{'通过' if new[s]['audit_passed'] else '未通过'}") for s in seeds
    ], [2.15, 3.88, 5.5, 2.35, 2.52])
    p(doc, f"道路等待缩短 {better('traffic_wait_truck_min')}/4 班，总等待缩短 {better('total_wait_truck_min')}/4 班。"
           f"装载等待的班均变动为 {f(averages['loading_wait_truck_min'], 1, True)} 车·min，"
           f"卸载与换电等待合计变动为 {f(averages['unloading_wait_truck_min']+averages['swap_wait_truck_min'], 1, True)} 车·min。"
           "道路等待缩短的3个班次都出现装载等待增加，但降幅仍足以使其总等待下降。")
    scored = [d for s in seeds for d in new[s]["gate_decisions"]]
    actual = [d for d in scored if d["wait"]]
    table(doc, "表4　实际运行中的门控与合批", ["种子", "评分请求", "主动短等", "持有后合批", "持有后单车清空"], [
        (str(s), len(new[s]["gate_decisions"]),
         sum(d["wait"] for d in new[s]["gate_decisions"]), new[s]["merged_holds"], new[s]["held_singletons"]) for s in seeds
    ], [2.5, 3.25, 3.25, 3.35, 4.05])
    mix = "、".join(f"{GROUPS[g]}{sum(d['group']==g for d in actual)}次" for g in GROUPS
                  if any(d["group"] == g for d in actual))
    p(doc, f"4个班次共评分 {len(scored):,} 次，网络选择短等 {len(actual):,} 次，"
           f"其中 {sum(r['merged_holds'] for r in new.values()):,} 个持有批次释放时含多车。"
           + (f"触发分布为{mix}。" if mix else "本轮未观察到网络主动等待。")
           + "日志中的评分、释放和成批是不同计数，均按运行记录汇总。")
    if actual:
        n_no_near = sum(d["group"] == "no_incoming" for d in actual)
        n_merge = sum(r["merged_holds"] for r in new.values())
        p(doc, f"{100*n_no_near/len(actual):.1f}%的主动短等发生在未预测到3 s内有近邻请求时。"
               f"只有{100*n_merge/len(actual):.1f}%的等待释放时实际合批。整班改善可能与单车放行时点改变、"
               "合批后的任务重分配同时有关。当前配对设计无法分离两者的贡献。")

    new_page(doc, "五、关键窄路与采用意见")
    road_fields = ("road_wait_071_truck_min", "road_wait_110_truck_min", "spillback_to_110_truck_min")
    table(doc, "表5　关键窄路等待和回堵的配对变动（车·min）",
          ["种子", "S00071@96", "S00110@99", "向S00110@99回堵"], [
        (str(s), *(f(new[s][k]-old[s][k], 1, True) for k in road_fields)) for s in seeds
    ] + [("4班均值", *(f(mean(new[s][k]-old[s][k] for s in seeds), 1, True) for k in road_fields))],
          [3.2, 3.4, 3.4, 6.4])
    p(doc, "S00110@99方向的班均回堵由512.6降至241.8车·min。"
           "20884003、20884004和20884005的新方法运行均低于6车·min，剩余回堵主要集中在20884002。"
           "回堵是沿相邻进路统计的交通现象，与整矿道路等待有口径交叠。")
    p(doc, "20884002的回堵由129.4增至953.4车·min，S00071@96和S00110@99的等待均上升。"
           "该班装载等待虽减少432.1车·min，仍被增加的道路和卸载等待抵消。"
           "20884004则大幅减轻道路等待并追回4,350 t剥离量，同班采煤减少297 t。"
           "逐班煤剥分项因此仍是部署前的必要评价口径。")
    p(doc, "训练分支中也观察到了分配改变。以20883003开班约36.5 min的请求为例，短等使两辆剥离车进入同一批次，"
           "改变了两车的卸载去向及其中一辆的电铲。随后30 min内多完成2趟剥离，道路等待减少13.86车·min。"
           "同类请求中也有短等后净收益为负的情况。")
    doc.add_heading("采用意见", 2)
    if all_targets:
        p(doc, "可将本次门控保留为限容场景的研究候选。正式应用前宜用独立班次验证，"
               "并把检验重点放在20884002这类放行压力较大的情形。对预计不会形成竞争批次的请求，"
               "可优先清空，仅给预计会因相位或下游余位而获益的时移保留等待。"
               "后续若要判断学习贡献，应将主动合批与单车短等分别对照。")
    else:
        p(doc, "当前用于此限容场景的首选仍是同版选择性触发。分支模型有助于识别等待机会，"
               "本轮证据尚不足以用它替换现有规则。进一步比较时，应优先检查实际成批后是否改变分配，"
               "以及该变化是否在电铲到达和窄路排队上产生同向改善。")
    p(doc, "归档包含分支采样、冻结权重、四次新运行时间线、逐种子配对指标与独立回放。实验代码位于独立研究目录，"
           "正式软件沿用现有版本。")
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()

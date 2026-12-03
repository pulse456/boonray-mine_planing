"""Generate the Word report from the frozen three-pair analysis."""
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
CYCLE = HERE.parent/"research_dispatch_cycle_20261119"
sys.path.insert(0,str(CYCLE))
from report import make_document, table, n, change

DATA = json.loads((HERE/"results.json").read_text(encoding="utf8"))
OLD, NEW = DATA["single"], DATA["mcf"]
VERSION = ("逐车前瞻归档","立即清空 MCF","配对变化")


def mean_row(field, decimals=1):
    x,y = [g["means"][field] for g in (OLD,NEW)]
    return n(x,decimals), n(y,decimals), change(y-x,decimals) if round(y-x,decimals) else n(0,decimals)


def total(g, field):
    return sum(r[field] for r in g["rows"])


def minimum(g, field):
    return min(r[field] for r in g["rows"])


def main():
    doc = make_document()
    p = doc.add_paragraph
    out = HERE/"立即清空MCF与逐车前瞻调度配对分析报告.docx"
    dcoal=NEW["means"]["coal_tons"]-OLD["means"]["coal_tons"]
    dspoil=NEW["means"]["spoil_tons"]-OLD["means"]["spoil_tons"]
    road=NEW["means"]["traffic_wait_truck_min"]-OLD["means"]["traffic_wait_truck_min"]
    p("立即清空 MCF 与逐车前瞻调度配对分析","Title")
    p("煤剥混合工况  100 辆车  三个既有配对种子","Subtitle")
    p(f"立即清空 MCF 在三个配对班次中有 {total(NEW,'returned')}/300 车次按时返场，"
      f"独立回放通过 {NEW['audit']}/3 次。相对逐车前瞻归档，班均采煤量变化 {change(dcoal)} t，"
      f"剥离量变化 {change(dspoil)} t，全路网累计超额时间变化 {change(road,0)} 车·min。")
    doc.add_heading("一  对照条件与联合分配",1)
    p("用逐车前瞻完整优化版作为唯一直接对照。两组采用相同地图和同向放行规则，车辆及设施为 "
      "100 辆车、10 台电铲、5 座换电站及每站 5 个电池周转名额，班次 1,260 min。40 辆采煤车与 "
      "60 辆剥离车分别按 49.5 t 与 87 t 单趟载荷运行。沿用 20883001 至 20883003 三个既有探索种子，"
      "逐车结果取自归档，新版本各运行一次。")
    p("开班保留分批发车。模拟时钟到达同一时间戳的可派请求汇入一批并立即处理，单车请求走原有派车流程。"
      "运输候选沿用逐车版装载与卸载组合及原有评分。核验通过的候选按装载点预计服务机会进入网络，"
      "原评分作为车辆至机会的费用。换电沿用逐车版的换电触发条件和首选站点，以预计工位和满电包可用时间"
      "组织同批冲突。返场沿用原退出规则。")
    p("网络每轮对同组预计服务机会只分配一个请求，余下车辆在同一时刻重新求解。"
      "按顺序提交时，将前一辆车的已发布任务纳入资源日历，再用原候选和任务链安全条件重检。"
      "MCF 的机会层是装载或换电的近似容量表达，卸载与窄路冲突通过原代价和提交后的日历记录进入判断。")
    p("换电到站和固定停车点返场均执行 19% SOC 门槛，保留运输预留、装载前复核与班末动态证书。"
      "道路实际通行时间采用 ±10% 波动，点预测采用独立 ±5% 波动，能耗点预测采用 ±10% 波动，"
      "装载、卸载与换电服务各保留 ±10% 波动。策略仅使用已发生事件和公开预测。")
    batch_fields = ("requests","multi_requests","multi_epochs","mcf_solves","different_from_local_first","same_time_deferrals")
    batch_labels = ("全部派车请求","进入联合批的请求","多车批","MCF 求解轮次","提交时偏离当前单车首选","同刻续算的请求")
    table(doc,"表 1  实际联合分配范围","Table 1  Observed scope of joint assignment",
          ("统计项","种子 01","种子 02","种子 03"),
          [(label,*[n(r["assignment"].get(f,0),0) for r in NEW["rows"]]) for label,f in zip(batch_labels,batch_fields)])
    doc.add_page_break()

    doc.add_heading("二  产量和返场",1)
    paired = []
    for a,b in zip(OLD["rows"],NEW["rows"]):
        assert a["seed"] == b["seed"]
        paired.append((str(a["seed"])[-2:],*[
            f"{n(a[k])} → {n(b[k])}" for k in ("coal_tons","spoil_tons")],
            change(b["total_tons"]-a["total_tons"]), f"{b['returned']}/100",
            "通过" if b["audit_passed"] else "有异常"))
    table(doc,"表 2  逐种子运量与返场 t","Table 2  Paired throughput and returns by seed",
          ("种子尾号","采煤 逐车→MCF","剥离 逐车→MCF","总运量变化","MCF 返场","独立回放"),paired)
    table(doc,"表 3  班次平均运量和补能","Table 3  Mean production and swapping per shift",
          ("指标",*VERSION),
          [(label,*mean_row(k)) for label,k in [
           ("采煤量 t","coal_tons"),("剥离量 t","spoil_tons"),("总运量 t","total_tons"),
           ("完成运输 趟","completed_trips"),("换电 次","swaps"),("空驶 km","empty_km"),
           ("最后一小时剥离 趟","late_spoil"),("最后一小时采煤 趟","late_coal")]])
    table(doc,"表 4  返回停车点和补能安全结果","Table 4  Return and swapping safety indicators",
          ("指标","逐车前瞻归档","立即清空 MCF"),[
          ("返场车次",*(f"{total(g,'returned')}/300" for g in (OLD,NEW))),
          ("独立回放",*(f"{g['audit']}/3" for g in (OLD,NEW))),
          ("最迟返场距截止 min",*(n(minimum(g,"return_margin_min"),2) for g in (OLD,NEW))),
          ("最低返场 SOC",*(n(minimum(g,"min_home_soc"),2)+"%" for g in (OLD,NEW))),
          ("最低换电到站 SOC",*(n(minimum(g,"min_swap_arrival_soc"),2)+"%" for g in (OLD,NEW))),
          ("装载前取消 次",*(n(total(g,"preload_canceled"),0) for g in (OLD,NEW)))])
    p("运量按卸载完成时刻计入班次。返场要求车辆在截止前抵达固定停车点。"
      "SOC 两项取三个班次的最小观测值，最迟返场距截止时间也按最不利班次计算。")
    for paragraph in json.loads((HERE/"findings.json").read_text(encoding="utf8"))["production"]:
        p(paragraph)
    doc.add_page_break()

    doc.add_heading("三  拥堵位置和等待",1)
    table(doc,"表 5  班均累计等待和道路超额时间 车·min",
          "Table 5  Mean accumulated waiting and excess travel time in truck-minutes",
          ("指标",*VERSION),
          [(label,*mean_row(k,0)) for label,k in [
           ("装载等待","loading_wait_truck_min"),("卸载等待","unloading_wait_truck_min"),
           ("换电等待","swap_wait_truck_min"),("目标窄路延误","corridor_truck_min"),
           ("全路网超额时间","traffic_wait_truck_min"),("开班发车计划滞留","planned_launch_hold_truck_min"),
           ("累计等待与道路超额时间合计","combined_wait_truck_min")]])
    waits = [("装载","loading"),("卸载","unloading"),("换电","swapping"),("S00077@102","corridor")]
    table(doc,"表 6  单次等待或通行延误 min",
          "Table 6  Event-level waiting and corridor delay in minutes",
          ("环节","逐车 均值","MCF 均值","逐车 P95","MCF P95"),
          [(label,*[n(g["waits"][k][q],2) for q in ("mean","p95") for g in (OLD,NEW)]) for label,k in waits])
    p("设施等待从到达至服务开始。窄路以每趟在子段上登记的超额时间累计，已包含在全路网指标中。"
      "累计合计包含三类设施等待、道路超额时间和开班计划滞留。")
    notes = json.loads((HERE/"findings.json").read_text(encoding="utf8"))
    for paragraph in notes["traffic"]:
        p(paragraph)
    doc.add_heading("四  解释范围与复核",1)
    counts = [r["assignment"] for r in NEW["rows"]]
    requests = sum(x["requests"] for x in counts)
    merged = sum(x["multi_requests"] for x in counts)
    p(f"多车批占全部派车请求的 {merged/requests:.2%}，结果按班次种子配对。")
    for paragraph in notes["limits"]:
        p(paragraph)
    p("配对清单、逐次结果与检查分别见 plan.json、results.json 和 replay。")
    doc.save(out)


if __name__ == "__main__":
    main()

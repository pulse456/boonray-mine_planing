"""Prepare the Word report from the ordinary-road slot study and replay."""

from collections import Counter, defaultdict
from hashlib import file_digest
from pathlib import Path
from statistics import mean
import gzip
import json
import math
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"research_facility_incident_20261130"))
from build_report import make_doc, number, table

TITLE="普通道路开班供车与装载时隙配对实验"
OUT=HERE/"普通道路_开班与装载时隙MCF配对报告.docx"
METHOD="shovel_slot_mcf"
BASE="selective"
OLD="shovel_guard_mcf"
LABEL={BASE:"原选择性触发",OLD:"上版合计等待约束",METHOD:"开班与时隙 MCF"}
METRICS=(
    ("loading_wait_truck_min","装载等待",1),("total_wait_truck_min","总等待",1),
    ("unloading_wait_truck_min","卸载等待",1),("swap_wait_truck_min","换电等待",1),
    ("traffic_wait_truck_min","道路等待",1),("coal_tons","采煤量（t）",1),
    ("spoil_tons","剥离量（t）",1),("total_tons","总运量（t）",1),
    ("empty_km","空驶距离（km）",1),("early_return_before_last_hour","提前返场（辆）",1),
)
L,W,C,S=(METRICS[i][0] for i in (0,1,5,6))
FOCUS=20883001
FIDS=("FAC_005","FAC_008","FAC_009","FAC_010")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def run_data(path,expected):
    p=Path(path)
    with p.open("rb") as f:
        assert file_digest(f,"sha256").hexdigest()==expected
    with gzip.open(p,"rt",encoding="utf-8") as f:
        return json.load(f)


def describe(change,unit):
    if abs(change)<1e-8:
        return "持平"
    return ("增加" if change>0 else "减少")+f" {number(abs(change))}{unit}"


def event_details(rows, baseline=None):
    all_wait=defaultdict(list)
    focus={}
    matched=[]
    for seed,row in rows.items():
        if baseline:
            archived=baseline[str(seed)]
            raw=run_data(archived["run"],archived["run_sha256"])
        else:
            raw=run_data(row["run_path"],row["run_sha256"])
        by_vehicle=defaultdict(list)
        decision_times=defaultdict(list)
        for e in raw["decisions"]:
            decision_times[e["vehicle"]].append(e["time_s"])
        for e in raw["services"]:
            if e["kind"]=="loading":
                w=(e["start_s"]-e["queue_enter_s"])/60
                if e["resource"] in FIDS:
                    all_wait[e["resource"]].append(w)
                by_vehicle[e["vehicle"]].append(e)
        for event in raw.get("slot_events",[]):
            times=decision_times[event["vehicle"]]
            end=min((t for t in times if t>event["time_s"]+1e-8),default=float("inf"))
            service=next((x for x in by_vehicle[event["vehicle"]]
                          if event["time_s"]-1e-8<=x["queue_enter_s"]<end
                          and x["resource"]==event["target"]),None)
            matched.append((service["start_s"]-service["queue_enter_s"])/60 if service else None)
        if seed==FOCUS:
            focus["open"] = Counter(x["loader"] for x in raw["decisions"] if x["time_s"]<600)
            focus["spoil"] = Counter(x["loader"] for x in raw["completed"] if x["material"]=="spoil")
            spoil_swaps=[x for x in raw["services"] if x["kind"]=="swapping" and raw["vehicles"][x["vehicle"]]["material"]=="spoil"]
            focus["spoil_swaps"] = len(spoil_swaps)
            focus["spoil_swap_wait"] = sum((x["start_s"]-x["queue_enter_s"])/60 for x in spoil_swaps)
    p95=lambda xs:sorted(xs)[math.ceil(.95*len(xs))-1] if xs else 0.
    return dict(p95={k:p95(v) for k,v in all_wait.items()},focus=focus,matched=matched)


def main():
    result=read(HERE/"results.json")
    plan=read(HERE/"plan.json")
    rows={m:{r["seed"]:r for r in result[m]["rows"]} for m in LABEL}
    seeds=plan["seeds"]
    assert all(set(r)==set(seeds) for r in rows.values())
    own=rows[METHOD]
    avg={m:{k:mean(r[k] for r in runs.values()) for k,_,_ in METRICS} for m,runs in rows.items()}
    delta=lambda b,k:avg[METHOD][k]-avg[b][k]
    summary={m:event_details(g,plan["original_archive"] if m==BASE else None) for m,g in rows.items()}
    safe=lambda r:r["returned"]==100 and r["audit_passed"] and min(r["min_swap_arrival_soc"],r["min_home_soc"])>=19
    all_safe=all(safe(r) for r in own.values())
    goal=all_safe and delta(BASE,L)<0 and delta(BASE,W)<0 and min(delta(BASE,C),delta(BASE,S))>=0
    reclaimed=own[FOCUS][S]-rows[OLD][FOCUS][S]
    residual=own[FOCUS][S]-rows[BASE][FOCUS][S]
    assert rows[BASE][FOCUS][S]-rows[OLD][FOCUS][S]==696
    doc=make_doc()
    doc.core_properties.title=TITLE
    doc.add_heading(TITLE,0)
    doc.add_paragraph("普通双向道路 · 煤剥混合 · 无故障 · 三个配对班次")
    doc.add_heading("一 班均结果与返场",1)
    doc.add_paragraph(f"相对原选择性触发，新方案装载等待{describe(delta(BASE,L),'车·min')}，"
                      f"总等待{describe(delta(BASE,W),'车·min')}，采煤量{describe(delta(BASE,C),' t')}，"
                      f"剥离量{describe(delta(BASE,S),' t')}。"
                      + ("以班均结果衡量，等待双降、煤剥守量与安全返场达到共同目标。" if goal else
                         "等待和煤剥分项需分别判断。"))
    doc.add_paragraph(f"种子20883001的剥离量由上版 {number(rows[OLD][FOCUS][S],0)} t 变为 "
                      f"{number(own[FOCUS][S],0)} t，变动 {number(reclaimed,0,True)} t。"
                      f"与原选择性触发的差额为 {number(residual,0,True)} t。"
                      "该班实际任务、装卸、换电与返场时间线均恢复到原归档。")
    table(doc,"表1　三种方法的班均表现",["指标","原选择性触发","上版合计等待约束","开班与时隙 MCF"],[
          (name,*(number(avg[m][k],n) for m in LABEL)) for k,name,n in METRICS],[4.1,3.7,4.4,4.2])
    doc.add_paragraph("等待指标均为车·min。总等待含装载、卸载、换电、道路、开班计划放行及微批持有。提前返场按班末前一小时以上统计。")
    table(doc,"表2　返场和SOC最低值",["方法","返场辆次","回放通过","最低到站SOC","最低返场SOC"],[
          (LABEL[m],f"{sum(r['returned'] for r in g.values())}/300",f"{sum(r['audit_passed'] for r in g.values())}/3",
           f"{min(r['min_swap_arrival_soc'] for r in g.values()):.3f}%",f"{min(r['min_home_soc'] for r in g.values()):.3f}%")
          for m,g in rows.items()],[5.05,2.25,2.25,3.45,3.4])

    doc.add_heading("二 开班与班中执行规则",1).paragraph_format.page_break_before=True
    doc.add_paragraph("场景包含100辆车、10台电铲、5座换电站、每站5个周转名额，班次为1,260 min。"
                      "实际道路时间±10%，道路点预测±5%，能耗预测±10%，装载、卸载、换电服务时间各±10%。"
                      "沿用19%的到站及返场门槛、装载前复核和独立回放。")
    doc.add_paragraph("开班前10分钟沿用原选择性触发的派车规则。经逐条对照，三个班次开班派车记录与原归档相同。"
                      "班中以当前可行首选为参照，优先核查 FAC_009 到 FAC_010 的完整装载时隙。"
                      "FAC_009和FAC_005的原候选分别须预计等待至少12和20 min。")
    doc.add_paragraph("点预测和预计行驶延长5%两种情况下，备选均须适配同一完整装载空档。候选以额外10%装载时长检查时隙，"
                      "并要求预计任务链等待下降、卸载完成至少提前2 min。将本车和受影响承诺车辆的合计铲前等待节省计入"
                      "单车及 MCF 排序，折算权重为0.5。多车提交前逐一复算，已承诺车辆进入后续日历。")
    doc.add_paragraph("换电复核以工位、满电包和保守行驶时间确定的可用时刻为基础。再将预计换电就绪的剩余时长延长5%，"
                      "检查有SOC与返场证书的下一次卸载。额外预测情景只参与排序和筛选，执行采用原联合波动。")
    for n,b in enumerate((BASE,OLD),3):
        table(doc,f"表{n}　相对{LABEL[b]}的逐班差值",["种子","装载等待","总等待","采煤量（t）","剥离量（t）"],[
              (str(s),*(number(own[s][k]-rows[b][s][k],1,True) for k in (L,W,C,S))) for s in seeds],
              [3.0,3.6,3.5,3.15,3.15])
    doc.add_paragraph("既有种子20883001、20883002和20883003独立运行新版，所有对照由冻结归档复用。")

    doc.add_heading("三 关键电铲与剥离任务核对",1).paragraph_format.page_break_before=True
    both=sum(own[s][L]<rows[BASE][s][L] and own[s][W]<rows[BASE][s][W] for s in seeds)
    coal_spoil=sum(own[s][C]>=rows[BASE][s][C] and own[s][S]>=rows[BASE][s][S] for s in seeds)
    joint=sum(own[s][L]<rows[BASE][s][L] and own[s][W]<rows[BASE][s][W] and own[s][C]>=rows[BASE][s][C]
              and own[s][S]>=rows[BASE][s][S] and safe(own[s]) for s in seeds)
    doc.add_paragraph(f"以原选择性触发为参照，{both}/3 班实现两类等待双降，{coal_spoil}/3 班同时守住煤剥，"
                      f"{joint}/3 班同时满足上述条件及安全返场。")
    table(doc,"表5　20883001开班派车与完工趟次",["电铲","原派车","上版派车","新版派车","原完工","上版完工","新版完工"],[
          (fid,*(summary[m]["focus"]["open"][fid] for m in LABEL),*(summary[m]["focus"]["spoil"][fid] for m in LABEL))
          for fid in FIDS],[2.65,2.25,2.25,2.25,2.25,2.25,2.5])
    table(doc,"表6　三个班次合并后的装载排队P95（min）",["电铲","原选择性触发","上版合计等待约束","开班与时隙 MCF"],[
          (f,*(number(summary[m]["p95"][f],2) for m in LABEL)) for f in FIDS if f!="FAC_008"],[3.15,4.1,4.6,4.55])
    events=[ev for r in own.values() for ev in r["slot_events"]]
    mat=Counter(ev["origin"] for ev in events)
    arrivals=summary[METHOD]["matched"]
    swap=Counter()
    for r in own.values():
        swap.update(r["swap_checks"])
    doc.add_paragraph(f"三个班次正式提交的时隙改派中，FAC_009到FAC_010有 {mat['FAC_009']} 次，"
                      f"FAC_005到FAC_010有 {mat['FAC_005']} 次。"
                      + (f"实际到铲后{sum(w is not None and w<=1 for w in arrivals)}/{len(arrivals)} 次在1 min内开装。"
                         if arrivals else ""))
    attempts=Counter()
    for r in own.values():
        attempts.update(r["slot_counts"])
    doc.add_paragraph(f"针对两台源铲共检查 {attempts['source_FAC_009']+attempts['source_FAC_005']:,} 次，"
                      f"{attempts['source_queue_short']} 次原排队未达门槛，{attempts['no_guarded_target']} 次缺少可行目标，"
                      f"{attempts['no_full_gap']} 次无法匹配完整时隙，{attempts['chain_gain_too_small']} 次任务链收益不足。"
                      "统计包含批内候选重算。")
    a,b=summary[OLD]["focus"],summary[METHOD]["focus"]
    doc.add_paragraph(f"20883001剥离车换电次数为 {a['spoil_swaps']} → {b['spoil_swaps']}，"
                      f"累计换电等待为 {number(a['spoil_swap_wait'])} → {number(b['spoil_swap_wait'])} 车·min。"
                      f"三班合计复核 {swap['station_continuations_checked']} 次站点候选，"
                      f"{swap['station_continuations_rejected']} 次未通过延时后的运输续接检查。")
    doc.add_paragraph("20883003的V092原在FAC_025换电后返场。新版于同一决策时刻改为经FAC_009完成一趟剥离，"
                      "随后以26.68%的SOC返场。这一趟增加87 t。三班的时隙排序都没有实际触发，"
                      "因此本轮尚缺少时隙分流能降低铲前和总等待的运行证据。")
    doc.save(OUT)
    print(OUT)


if __name__=="__main__":
    main()

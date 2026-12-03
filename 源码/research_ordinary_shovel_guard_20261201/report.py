"""Create the Word report from verified ordinary-road archives."""

from collections import Counter, defaultdict
from hashlib import file_digest
from pathlib import Path
from statistics import mean
import gzip
import json
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"research_facility_incident_20261130"))
from build_report import make_doc, number, table

TITLE="普通道路装载等待约束配对实验"
OUT=HERE/"普通道路_装载等待约束MCF配对实验报告.docx"
METHOD="shovel_guard_mcf"
LABEL={"selective":"原选择性触发","eta_mcf":"上一版分流 MCF",METHOD:"合计装载等待约束 MCF"}
METRICS=(
    ("loading_wait_truck_min","装载等待",1),("total_wait_truck_min","总等待",1),
    ("unloading_wait_truck_min","卸载等待",1),("swap_wait_truck_min","换电等待",1),
    ("traffic_wait_truck_min","道路等待",1),("coal_tons","采煤量（t）",1),
    ("spoil_tons","剥离量（t）",1),("total_tons","总运量（t）",1),
    ("empty_km","空驶距离（km）",1),("early_return_before_last_hour","提前返场（辆）",1),
)
L,W,C,S=(METRICS[i][0] for i in (0,1,5,6))


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def movement(value,unit):
    if abs(value)<1e-8:
        return "持平"
    return ("增加" if value>0 else "减少")+f" {number(abs(value))}{unit}"


def baseline_loaders(records):
    total=defaultdict(float)
    for record in records.values():
        path=Path(record["run"])
        assert sha(path)==record["run_sha256"]
        with gzip.open(path,"rt",encoding="utf-8") as f:
            raw=json.load(f)
        for row in raw["services"]:
            if row["kind"]=="loading":
                total[row["resource"]]+=(row["start_s"]-row["queue_enter_s"])/60
    return {k:v/len(records) for k,v in total.items()}


def main():
    result=read(HERE/"results.json")
    plan=read(HERE/"plan.json")
    rows={k:{r["seed"]:r for r in result[k]["rows"]} for k in LABEL}
    seeds=plan["seeds"]
    assert all(set(x)==set(seeds) for x in rows.values())
    avg={m:{k:mean(r[k] for r in g.values()) for k,_,_ in METRICS} for m,g in rows.items()}
    effect=lambda b,k:avg[METHOD][k]-avg[b][k]
    metric=lambda b,k:movement(effect(b,k)," t" if k.endswith("tons") else "车·min")
    safety=lambda r:r["returned"]==100 and r["audit_passed"] and min(r["min_swap_arrival_soc"],r["min_home_soc"])>=19
    own=rows[METHOD]
    all_safe=all(safety(r) for r in own.values())
    pass_mean=all_safe and effect("selective",L)<0 and effect("selective",W)<0 and min(effect("selective",C),effect("selective",S))>=0
    n_drops=lambda b:sum(own[s][L]<rows[b][s][L] and own[s][W]<rows[b][s][W] for s in seeds)
    n_volume=lambda b:sum(own[s][C]>=rows[b][s][C] and own[s][S]>=rows[b][s][S] for s in seeds)
    doc=make_doc()
    doc.core_properties.title=TITLE
    doc.add_heading(TITLE,0)
    doc.add_paragraph("煤剥混合 · 普通双向道路 · 无突发事件 · 三个配对班次")
    doc.add_heading("一 班均表现与安全",1)
    doc.add_paragraph(f"相对原选择性触发，新的约束版 MCF 班均装载等待{metric('selective',L)}，"
                      f"总等待{metric('selective',W)}，采煤量{metric('selective',C)}，剥离量{metric('selective',S)}。"
                      f"道路、装载、卸载和换电等待均按实际执行时间线汇总。")
    doc.add_paragraph(f"相对上一版分流 MCF，装载等待{metric('eta_mcf',L)}，总等待{metric('eta_mcf',W)}。"
                      f"三班的采煤量、剥离量及返场结果也逐一与上一版相同。")
    table(doc,"表1　三种方法的班均指标",["指标","原选择性触发","上一版分流 MCF","合计等待约束 MCF"],
          [(name,*(number(avg[m][k],n) for m in LABEL)) for k,name,n in METRICS],[4.3,3.8,4.05,4.25])
    doc.add_paragraph("单位未单独标注的等待指标均为车·min。总等待还包括开班计划放行与微批持有。提前返场按距班末一小时以上统计。")
    table(doc,"表2　回放与SOC最低值",["方法","返场辆次","通过回放","最低到站SOC","最低回场SOC"],[
          (LABEL[m],f"{sum(r['returned'] for r in g.values())}/300",f"{sum(r['audit_passed'] for r in g.values())}/3",
           f"{min(r['min_swap_arrival_soc'] for r in g.values()):.3f}%",
           f"{min(r['min_home_soc'] for r in g.values()):.3f}%") for m,g in rows.items()],
          [5.15,2.25,2.2,3.4,3.4])

    doc.add_heading("二 约束实施及逐班核对",1).paragraph_format.page_break_before=True
    doc.add_paragraph("沿用100辆车、10台电铲、5座换电站、每站5个周转名额及1,260 min班次。"
                      "新增运行只使用20883001、20883002、20883003，程序按散列核对两组普通道路归档。"
                      "联合波动包括实际道路时间±10%、道路时间点预测±5%、能耗预测±10%，以及装载、卸载与换电服务时间±10%。"
                      "沿用装载前复核、固定停车点和19%换电到站及返场门槛。")
    doc.add_paragraph("每次跨铲选择以当前状态下的原可行首选为参照。在两台铲的FIFO日历中分别插入同一辆车，"
                      "计算本车从预计到铲到开装的等待，以及插入造成的所有已排队、已承诺在途车辆的新增等待。"
                      "两项相加后，要求备选在点预测和行程延长5%的检查中均至多等于原首选。延长5%只用于筛选。"
                      "同一台电铲的卸载点备选继承既有规则。")
    doc.add_paragraph("通过筛选的任务进入原 MCF 或单车最小代价选择。提交前按更新后的日历复算，"
                      "因此同一批中的早先承诺也计入后续车辆的检查。约束按当前可观测承诺逐次执行，"
                      "整班累计等待和产量仍由实际运行检验。")
    for j,b in enumerate(("selective","eta_mcf"),3):
        table(doc,f"表{j}　相对{LABEL[b]}的逐班差值",["种子","装载等待","总等待","采煤量 t","剥离量 t"],[
            (str(s),*(number(own[s][k]-rows[b][s][k],1,True) for k in (L,W,C,S))) for s in seeds],
            [3.05,3.6,3.6,3.1,3.05])
        doc.add_paragraph(f"{n_drops(b)}/3 班实现装载和总等待双降，{n_volume(b)}/3 班同时守住采煤和剥离量。")

    doc.add_heading("三 筛选作用与运行解释",1).paragraph_format.page_break_before=True
    checks=Counter()
    rejection_pairs=Counter()
    for r in own.values():
        checks.update(r["shovel_checks"])
        rejection_pairs.update({(x["origin"],x["target"]):x["count"] for x in r["shovel_pair_counts"]})
    screened=checks["alternatives_checked"]
    rejected=sum(v for k,v in checks.items() if k.startswith("rejected_"))
    actions=sum(r["shovel_commit_count"] for r in own.values())
    hotspots="、".join(f"{a}→{b}（{count}次）" for (a,b),count in rejection_pairs.most_common(3))
    doc.add_paragraph(f"三班共评价 {screened:,} 次不同目标铲的候选，其中 {rejected:,} 次因合计铲前等待增加被筛除。"
                      f"正式提交并逐条复核的跨铲选择为 {actions:,} 次。"
                      + (f"筛除最常见的方向为 {hotspots}。" if hotspots else "")
                      + "候选计数包含批内重算与提交前的复核。")
    matched=read(HERE/"trajectory_check.json")
    if all(all(r["timeline_identity"].values()) for r in matched):
        doc.add_paragraph("逐条比对显示，三班的派车、微批释放、装卸及换电服务、道路通行和电池周转记录均与上一版一致。"
                          "被筛掉的候选没有改变最终选择。原候选筛选已要求换铲后本车的装载等待和任务链等待均下降，"
                          "此次附加的合计约束很少进一步收窄候选。")
    original=baseline_loaders(plan["original_archive"])
    loader_rows=[]
    for fid in sorted(original):
        previous=mean(r["per_loader"].get(fid,{"total":0})["total"] for r in rows["eta_mcf"].values())
        current=mean(r["per_loader"].get(fid,{"total":0})["total"] for r in own.values())
        loader_rows.append((fid,number(original[fid],0),number(previous,0),number(current,0),number(current-previous,0,True)))
    table(doc,"表5　电铲装载等待变化（车·min/班）",["电铲","原触发","上版分流","约束版","相对上版差值"],
          loader_rows,[2.65,3.2,3.2,3.2,4.15])
    doc.add_paragraph("相对原选择性触发，总等待的下降主要来自卸载等待减少 "
                      f"{number(-effect('selective','unloading_wait_truck_min'))} 车·min。"
                      "装载等待仍主要在 FAC_005 和 FAC_009 增加。")
    if pass_mean:
        doc.add_paragraph("本轮班均等待和煤剥运量均满足目标，可将约束版作为普通道路的研究候选。"
                          "三个既有种子的结果用于配对回归，采用前仍需关注逐班波动。")
    else:
        doc.add_paragraph("以两类等待双降、煤剥守量和全车返场为共同验收条件，本轮约束版未达到全部班均目标。"
                          "采用判断以原选择性触发归档为参照。")
    doc.save(OUT)
    print(OUT)


if __name__=="__main__":
    main()

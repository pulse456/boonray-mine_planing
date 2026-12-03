"""Build the ordinary-road experiment report from verified archives."""

from collections import Counter
from pathlib import Path
from statistics import mean, median
import importlib.util

HERE=Path(__file__).resolve().parent
PREVIOUS=HERE.parent/"research_ordinary_shovel_slots_20261201"
ref=importlib.util.spec_from_file_location("previous_slot_report",PREVIOUS/"report.py")
archive_report=importlib.util.module_from_spec(ref)
ref.loader.exec_module(archive_report)
make_doc,number,table=archive_report.make_doc,archive_report.number,archive_report.table
read,describe,event_details=archive_report.read,archive_report.describe,archive_report.event_details
METRICS=archive_report.METRICS
L,W,C,S=archive_report.L,archive_report.W,archive_report.C,archive_report.S

BASE="selective"
PREV="shovel_slot_mcf"
NEW="point_demand_mcf"
LABEL={BASE:"原选择性触发",PREV:"上一版时隙 MCF",NEW:"点预测与车流 MCF"}
TITLE="普通道路到铲预测与铲前分流配对实验"
OUT=HERE/"普通道路_到铲预测与车流MCF配对分析报告.docx"


def eta_errors(rows):
    errors=[]
    for r in rows:
        raw=archive_report.run_data(r["run_path"],r["run_sha256"])
        for event in r["slot_events"]:
            v,t=event["vehicle"],event["time_s"]
            stop=min((e["time_s"] for e in raw["decisions"] if e["vehicle"]==v and e["time_s"]>t+1e-8),
                     default=float("inf"))
            arrival=next((e["queue_enter_s"] for e in raw["services"] if e["kind"]=="loading"
                          and e["vehicle"]==v and e["resource"]==event["target"] and t-1e-8<=e["queue_enter_s"]<stop),None)
            if arrival is not None:
                errors.append(tuple((event[key]-arrival)/60 for key in ("point_eta","conservative_eta")))
    return errors


def main():
    data=read(HERE/"results.json")
    plan=read(HERE/"plan.json")
    rows={m:{r["seed"]:r for r in data[m]["rows"]} for m in LABEL}
    seeds=plan["seeds"]
    assert all(set(g)==set(seeds) for g in rows.values())
    own=rows[NEW]
    avg={m:{k:mean(r[k] for r in group.values()) for k,_,_ in METRICS} for m,group in rows.items()}
    delta=lambda m,k:avg[NEW][k]-avg[m][k]
    safe=lambda r:r["returned"]==100 and r["audit_passed"] and min(r["min_swap_arrival_soc"],r["min_home_soc"])>=19
    passed=all(safe(r) for r in own.values())
    events=[e for r in own.values() for e in r["slot_events"]]
    counts=Counter()
    estimates=Counter()
    for r in own.values():
        counts.update(r["slot_counts"])
        estimates.update(r["point_checks"])
    details={m:event_details(g,plan["original_archive"] if m==BASE else None) for m,g in rows.items()}
    achieved=passed and delta(BASE,L)<0 and delta(BASE,W)<0 and min(delta(BASE,C),delta(BASE,S))>=0
    relative = lambda m,k: describe(delta(m,k)," t" if k.endswith("tons") else "车·min")

    doc=make_doc()
    doc.core_properties.title=TITLE
    doc.add_heading(TITLE,0)
    doc.add_paragraph("普通双向道路 · 无故障 · 煤剥混合 · 三个原配对种子")
    doc.add_heading("一 装载等待与生产结果",1)
    doc.add_paragraph(f"相对原选择性触发，新版的班均装载等待{relative(BASE,L)}，"
                      f"总等待{relative(BASE,W)}，采煤量{relative(BASE,C)}，剥离量{relative(BASE,S)}。"
                      f"三个班次合计执行 {len(events)} 次由时隙规则触发的FAC_010改派。")
    if achieved:
        doc.add_paragraph("在这三个班次的均值上，两类等待下降，煤剥分项及返场均达到目标。")
    else:
        doc.add_paragraph(f"相对上一版时隙MCF，装载等待{relative(PREV,L)}，总等待{relative(PREV,W)}。"
                          "本轮按整班两类等待、煤剥分项及回放分别核对。")
    table(doc,"表1　班均等待与运输指标",["指标","原选择性触发","上一版时隙 MCF","点预测与车流 MCF"],[
          (name,*(number(avg[m][k],n) for m in LABEL)) for k,name,n in METRICS],[4.0,3.9,4.1,4.4])
    doc.add_paragraph("等待单位为车·min。总等待包括装载、卸载、换电、道路、开班计划放行及微批持有。")
    table(doc,"表2　返场及SOC最低值",["方法","返场辆次","回放通过","最低到站SOC","最低返场SOC"],[
          (LABEL[m],f"{sum(r['returned'] for r in g.values())}/300",f"{sum(r['audit_passed'] for r in g.values())}/3",
           f"{min(r['min_swap_arrival_soc'] for r in g.values()):.3f}%",f"{min(r['min_home_soc'] for r in g.values()):.3f}%")
          for m,g in rows.items()],[4.9,2.2,2.2,3.6,3.5])

    doc.add_heading("二 到铲预测与公开日历",1).paragraph_format.page_break_before=True
    doc.add_paragraph("试验使用普通双向道路、100辆车、10台电铲、5座换电站和每站5个电池周转名额。"
                      "班次1,260 min。开班前10 min按原选择性触发派车，三个种子的开班记录逐条一致。"
                      "道路实现时间±10%，道路点预测±5%，能耗预测±10%，装卸及换电服务时间各±10%。")
    doc.add_paragraph("时隙日历采用点预测。以道路分段基准时长和已有道路预测扰动估计行程，"
                      "在途承诺随已进入的路段更新剩余时间，候选车和已承诺车辆使用同一口径。"
                      "装载及卸载日历同时纳入正在服务、现场排队和在途车辆。"
                      "SOC、保守行程、装载前和班末返场检查继续沿用原口径。19%门槛适用于到站及返场。")
    doc.add_paragraph("FAC_009的预计新增车流来自已观测到的卸载、换电和卸载队列。"
                      "用各出发点已发生的派车比例估计下一趟流向，把预期工作量加入等待评分。"
                      "这种潜在需求只影响预计排队，实际预约仍由已承诺车辆形成。FAC_009的12 min只用于提高排序优先级，"
                      "FAC_005仍需预计至少等待20 min。改派需匹配FAC_010完整空档，并在点预测及行程延长5%的情景下，"
                      "均能节省合计铲前等待和全链等待，并至少提前2 min卸完。")
    for n,m in enumerate((BASE,PREV),3):
        table(doc,f"表{n}　相对{LABEL[m]}的逐班差值",["种子","装载等待","总等待","采煤量（t）","剥离量（t）"],[
              (str(s),*(number(own[s][k]-rows[m][s][k],1,True) for k in (L,W,C,S))) for s in seeds],
              [2.9,3.6,3.5,3.2,3.2])
    doc.add_paragraph("只新增三个班次。原选择性触发和上一版时隙方案由归档直接配对。")

    doc.add_heading("三 改派记录及逐班核对",1).paragraph_format.page_break_before=True
    both=sum(own[s][L]<rows[BASE][s][L] and own[s][W]<rows[BASE][s][W] for s in seeds)
    coal_spoil=sum(own[s][C]>=rows[BASE][s][C] and own[s][S]>=rows[BASE][s][S] for s in seeds)
    joint=sum(own[s][L]<rows[BASE][s][L] and own[s][W]<rows[BASE][s][W] and own[s][C]>=rows[BASE][s][C]
              and own[s][S]>=rows[BASE][s][S] and safe(own[s]) for s in seeds)
    doc.add_paragraph(f"以原选择性触发为参照，三个班次中有 {both} 班同时缩短装载与总等待，"
                      f"有 {coal_spoil} 班同时保持煤剥产量，逐班同时满足两项及返场的班数为 {joint}。")
    table(doc,"表5　各班FAC_010新增改派记录",["种子","FAC_009来源","FAC_005来源","合计","总返场"],[
          (str(s),sum(e["origin"]=="FAC_009" for e in own[s]["slot_events"]),
           sum(e["origin"]=="FAC_005" for e in own[s]["slot_events"]),len(own[s]["slot_events"]),
           f"{own[s]['returned']}/100") for s in seeds],[3.25,3.4,3.4,2.9,3.45])
    waits=details[NEW]["matched"]
    if waits:
        served=[w for w in waits if w is not None]
        if served:
            doc.add_paragraph(f"改派车中有 {sum(w<=1 for w in served)}/{len(events)} 次在实际到铲后1 min内开始装载。"
                              f"已装载改派车的排队中位数为 {number(median(served),2)} min。"
                              f"由FAC_009改派且原铲预计等待低于12 min的次数为 "
                              f"{sum(e['origin']=='FAC_009' and e['source_wait_s']<720 for e in events)}。")
            errors=eta_errors(own.values())
            assert len(errors)==len(served)
            early,protected=(median(values) for values in zip(*errors))
            doc.add_paragraph(f"对{len(errors)}次已装载改派，点预测ETA减实际到铲时间的中位误差为"
                              f" {number(early,2,True)} min，原保守ETA为 {number(protected,2,True)} min。"
                              "这一对比使用实际改派样本。")
        else:
            doc.add_paragraph("实际装载记录中没有匹配到这些改派的装载事件。")
    else:
        doc.add_paragraph("三班均未出现通过全部条件并实际接入FAC_010的新改派。")
    table(doc,"表6　关键电铲装载排队P95（min）",["电铲","原选择性触发","上一版时隙 MCF","点预测与车流 MCF"],[
          (f,*(number(details[m]["p95"][f],2) for m in LABEL)) for f in ("FAC_005","FAC_009","FAC_010")],
          [3.3,4.2,4.4,4.5])
    doc.add_paragraph(f"两源铲共触发 {counts['source_FAC_009']+counts['source_FAC_005']:,} 次候选检查。"
                      f"缺少可行目标 {counts['no_guarded_target']} 次，FAC_005原铲等待不足 "
                      f"{counts['source_005_queue_short']} 次，完整空档不足 {counts['no_full_gap']} 次，"
                      f"因合计等待或整链收益不足筛除 {counts['chain_gain_too_small']} 次。计数包含批内重算。")
    doc.add_paragraph(f"FAC_009候选通过空档初检后的 {estimates['source_checks']} 次评估中，"
                      f"{estimates['source_with_prospective_demand']} 次预计会有车在本车前到铲。"
                      "结果反映整套改进在这三个既有种子上的运行表现。")
    f=20883001
    reference=rows[BASE][f]
    doc.add_paragraph(f"20883001装载等待{describe(own[f][L]-reference[L],'车·min')}，"
                      f"换电等待{describe(own[f]['swap_wait_truck_min']-reference['swap_wait_truck_min'],'车·min')}，"
                      f"剥离量{describe(own[f][S]-reference[S],' t')}。"
                      "铲前节省有一部分被补能和卸载排队抵消。")
    doc.save(OUT)
    print(OUT)


if __name__=="__main__":
    main()

"""Create the Word analysis from the paired results and the solver logs."""

from collections import Counter, defaultdict
from hashlib import file_digest
from pathlib import Path
from statistics import mean
import gzip
import json
import math
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"research_facility_incident_20261130"))
from build_report import make_doc, number, table

TITLE = "普通道路到铲分流与滚动求解配对分析"
LABEL = {"selective":"原选择性触发","eta_mcf":"到铲分流 MCF","eta_cpsat":"到铲分流 CP-SAT"}
METHODS = tuple(LABEL)
METRICS = (
    ("coal_tons","采煤量（t）",1), ("spoil_tons","剥离量（t）",1), ("total_tons","总运量（t）",1),
    ("loading_wait_truck_min","装载等待",1), ("unloading_wait_truck_min","卸载等待",1),
    ("swap_wait_truck_min","换电等待",1), ("traffic_wait_truck_min","道路等待",1),
    ("dispatch_hold_truck_min","微批持有等待",2), ("total_wait_truck_min","总等待",1),
    ("empty_km","空驶距离（km）",1), ("early_return_before_last_hour","提前返场（辆）",1),
)
LOAD, WAIT = "loading_wait_truck_min", "total_wait_truck_min"
COAL, SPOIL = "coal_tons","spoil_tons"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def numeric(value,digits=1,sign=False):
    return number(value,digits,sign)


def page(doc,title):
    doc.add_heading(title,1).paragraph_format.page_break_before=True


def text(doc,wording):
    doc.add_paragraph(wording)


def describe(value,digits=1,unit=""):
    direction = "增加" if value>1e-9 else "减少" if value<-1e-9 else "持平"
    return direction+("" if direction=="持平" else f" {numeric(abs(value),digits)}{unit}")


def event_details(file_rows, archived=None):
    times=[]
    release=[]
    queues=defaultdict(float)
    for row in file_rows:
        if archived is None:
            path, sha = Path(row["run_path"]), row["run_sha256"]
        else:
            record=archived[str(row["seed"])]
            path, sha = Path(record["run"]), record["run_sha256"]
        assert digest(path)==sha
        with gzip.open(path,"rt",encoding="utf-8") as f:
            raw=json.load(f)
        times.extend(c["milliseconds"] for c in raw.get("allocation_solve_log",[]))
        release.extend(c["milliseconds"] for c in raw.get("dispatch_release_times",[]) if c["batch_n"]>1)
        for r in raw["services"]:
            if r["kind"] in ("loading", "unloading"):
                queues[r["resource"]] += (r["start_s"]-r["queue_enter_s"])/60
    def percent(vals,p):
        return sorted(vals)[math.ceil(p*len(vals))-1] if vals else None
    return dict(n=len(times),median=percent(times,.5),p95=percent(times,.95),max=max(times,default=None),
                release_p95=percent(release,.95),queues={k:v/len(file_rows) for k,v in queues.items()})


def main():
    result=read(HERE/"results.json")
    plan=read(HERE/"plan.json")
    methods={m:result[m] for m in METHODS}
    evidence={m:event_details(methods[m]["rows"],plan["archives"] if m=="selective" else None) for m in METHODS}
    index={m:{r["seed"]:r for r in c["rows"]} for m,c in methods.items()}
    seed=plan["seeds"]
    assert all(set(i)==set(seed) for i in index.values())
    average={m:{k:mean(r[k] for r in c["rows"]) for k,_,_ in METRICS} for m,c in methods.items()}
    d=lambda m,b,k:average[m][k]-average[b][k]
    pct=lambda m,b,k:100*d(m,b,k)/average[b][k]
    safe=lambda m:all(r["audit_passed"] and r["returned"]==100 and min(r["min_swap_arrival_soc"],r["min_home_soc"])>=19
                      for r in methods[m]["rows"])
    goals=lambda m: d(m,"selective",LOAD)<0 and d(m,"selective",WAIT)<0 and min(
                      d(m,"selective",COAL),d(m,"selective",SPOIL))>=0 and safe(m)

    doc=make_doc()
    doc.core_properties.title=TITLE
    doc.add_heading(TITLE,0)
    text(doc,"煤剥混合普通双向道路 · 无突发事件 · 每种方法三个配对班次")
    doc.add_heading("一 班均表现与返场",1)
    for m in METHODS[1:]:
        text(doc,f"{LABEL[m]}相对原选择性触发，装载等待{describe(d(m,'selective',LOAD),1,'车·min')}，"
                 f"总等待{describe(d(m,'selective',WAIT),1,'车·min')}，"
                 f"采煤量{describe(d(m,'selective',COAL),1,' t')}，剥离量{describe(d(m,'selective',SPOIL),1,' t')}。"
                 +("班均达到两类等待双降及煤剥守量的要求。" if goals(m)
                   else "综合判定需结合分项运量、逐班等待及返场核对。"))
    table(doc,"表1　每个方法的班均指标",["指标","原选择性触发","到铲分流 MCF","到铲分流 CP-SAT"],[
          (name,*(numeric(average[m][k],n) for m in METHODS)) for k,name,n in METRICS
    ],[4.3,3.9,4.0,4.2])
    text(doc,"等待单位为车·min。总等待包括道路、装载、卸载、换电、微批持有及开班计划放行等待。提前返场指距班末一小时以上已返场。")
    def safety_row(m):
        rows=methods[m]["rows"]
        return (LABEL[m],f"{sum(r['returned'] for r in rows)}/300",f"{sum(r['audit_passed'] for r in rows)}/3",
                numeric(min(r["min_swap_arrival_soc"] for r in rows),3),numeric(min(r["min_home_soc"] for r in rows),3))
    table(doc,"表2　全车返场与SOC核对",["方法","返场辆次","回放合格","最低到站SOC %","最低回场SOC %"],
          [safety_row(m) for m in METHODS],[4.6,2.4,2.2,3.6,3.6])

    page(doc,"二 分流规则与配对设计")
    text(doc,"资源为100辆车、10台电铲、5座换电站、每站5个周转名额。班次1,260 min。沿用原普通道路几何、"
             "空重载能耗、开班分批和常态联合波动。道路执行时间±10%，道路点预测±5%，能耗预测±10%，"
             "装卸及换电服务时长±10%。保留19%的换电到站及固定停车点返场门槛、装载前复核和独立回放。")
    text(doc,"两种新方法沿用同一选择性释放规则、车辆状态、候选生成和同时间点重算。跨铲候选从同一物料的可行任务中产生。"
             "以已排队及在途承诺形成的FIFO预测日历为基础，计算新车预计开装、卸载及后续必要换电等待。"
             "点预测与道路延时5%的检查均须显示装载排队缩短、任务链等待至少减少30 s，并通过卸载完成时间保护。"
             "末两小时使用更严格的完成时间判据。延时检查只用于候选筛选。")
    text(doc,"分配代价沿用原任务费用，附加未来60 min内给已承诺装卸车辆增加的等待，附加项取额外等待的半权，"
             "计入前以5 min为上限。新增代价只计其他车辆的边际等待。")
    text(doc,"MCF按主要服务时隙匹配。CP-SAT在同一批候选中使用带选择变量的预测服务区间，同时约束60 min内"
             "新动作的装载、卸载及直接换电工位占用。区间基于当前预测时点，选中后逐车复核，必要时在同一时点重算。"
             "换电包沿用共同的库存日历及执行复核。单车批次走相同的最低代价规则，多车批次才比较底层求解器。"
             "两种方法均保留释放判据原有的两请求局部匹配预估。")
    table(doc,"表3　相对原选择性触发的逐班差值",["方法","种子","采煤（t）","剥离（t）",
          "装载等待","总等待"],[
          (LABEL[m],str(r["seed"]),*(numeric(r[k],1,True) for k in (COAL,SPOIL,LOAD,WAIT)))
          for m in METHODS[1:] for r in methods[m]["versus_archive"]
    ],[3.6,2.5,2.5,2.5,2.65,2.65])
    text(doc,"配对种子为20883001、20883002和20883003。已有选择性触发记录按文件散列复用，每种新方法新增3班。"
             "这三个既有种子用于回归比较，结论以逐班和班均描述为主。")

    page(doc,"三 排队变化与运量保护")
    for m in METHODS[1:]:
        pairs=methods[m]["versus_archive"]
        both=sum(r[LOAD]<0 and r[WAIT]<0 for r in pairs)
        volume=sum(r[COAL]>=0 and r[SPOIL]>=0 for r in pairs)
        all_joint=sum(r[LOAD]<0 and r[WAIT]<0 and r[COAL]>=0 and r[SPOIL]>=0
                      and index[m][r["seed"]]["audit_passed"] and index[m][r["seed"]]["returned"]==100 for r in pairs)
        text(doc,f"{LABEL[m]}在 {both}/3 班同时缩短装载与总等待，在 {volume}/3 班同时守住煤剥运量，"
                 f"所有条件同时满足的班次为 {all_joint}/3。班均装载与总等待分别变动 "
                 f"{numeric(pct(m,'selective',LOAD),2,True)}% 和 {numeric(pct(m,'selective',WAIT),2,True)}%。")
    loaders=sorted(methods["selective"]["rows"][0]["allocations"])
    def shovel_row(fid):
        def jobs(m):
            rs=methods[m]["rows"]
            return mean(r["allocations"][fid]["count"] for r in rs)
        def use(m):
            return mean(r["allocations"][fid]["util_pct"] for r in methods[m]["rows"])
        def change(m):
            return evidence[m]["queues"].get(fid,0)-evidence["selective"]["queues"][fid]
        return (fid,*(numeric(jobs(m),1) for m in METHODS),
                *(f"{numeric(use(m),1)}%" for m in METHODS),
                *(numeric(change(m),0,True) for m in METHODS[1:]))
    table(doc,"表4　各电铲班均装载趟次及岗位利用率",[
          "电铲","原趟次","MCF趟次","CP趟次","原利用","MCF利用","CP利用","MCF等待差","CP等待差"],
          [shovel_row(fid) for fid in loaders],[2.45,1.55,1.65,1.6,1.6,1.65,1.6,2.15,2.15])
    text(doc,"利用率以整班1,260 min为分母。右侧两列为相对归档的班均装载等待差，单位为车·min。")
    for m in METHODS[1:]:
        c=Counter()
        for r in methods[m]["rows"]:
            c.update({(e["src"],e["dst"]):e["count"] for e in r["diversions"]})
        flows="、".join(f"{s}→{b} {n}次" for (s,b),n in c.most_common(3))
        n=sum(r["diversion_count"] for r in methods[m]["rows"])
        text(doc,f"{LABEL[m]}有 {n} 次跨铲选择偏离当时的原候选首选"+(f"，其中主要流向为 {flows}。" if flows else "。"))
    text(doc,"表4按实际服务执行统计。某台铲的趟次变化也包括后续车辆周转改变，因此与局部改派计数的口径不同。")

    page(doc,"四 CP-SAT 计算开销与采用判断")
    def timing(m):
        rows=methods[m]["rows"]
        t=evidence[m]
        return (LABEL[m],t["n"],numeric(t["median"],2),numeric(t["p95"],2),numeric(t["max"],2),
                numeric(mean(r["solve"]["sum_ms"] for r in rows)/1000,3),numeric(t["release_p95"],2))
    table(doc,"表5　实际多车分配计算耗时",["方法","调用数","中位ms","P95 ms","最大ms",
          "班均累计s","释放端P95 ms"],[timing(m) for m in METHODS[1:]],[3.25,1.4,1.8,1.8,1.8,2.65,3.7])
    tm=Counter()
    for r in methods["eta_cpsat"]["rows"]:
        tm.update(r["solve"]["statuses"])
    stat="、".join(f"{k} {v}次" for k,v in sorted(tm.items()))
    cp_rows=methods["eta_cpsat"]["rows"]
    multi_share=100*sum(r["assignment"]["multi_epochs"] for r in cp_rows)/sum(
        r["assignment"]["release_epochs"] for r in cp_rows)
    text(doc,f"CP-SAT状态计数为 {stat}。多车批只占全部释放的 {multi_share:.1f}%。"
             "CP-SAT原生求解的单次墙钟预算为100 ms，"
             "表中单次耗时还含建模和结果读取。释放端耗时从进入多车批次的分配开始，含共用候选生成、"
             "求解、批内重算与提交，不含此前的微批持有。两组都采用3个并发班次，墙钟耗时受运行负载影响。")
    text(doc,f"CP-SAT相对到铲分流MCF，班均装载等待{describe(d('eta_cpsat','eta_mcf',LOAD),1,'车·min')}，"
             f"总等待{describe(d('eta_cpsat','eta_mcf',WAIT),1,'车·min')}，"
             f"采煤量{describe(d('eta_cpsat','eta_mcf',COAL),1,' t')}，剥离量{describe(d('eta_cpsat','eta_mcf',SPOIL),1,' t')}。")
    outlet = sum(evidence["selective"]["queues"][fid]-evidence["eta_mcf"]["queues"][fid]
                 for fid in ("FAC_022", "FAC_017"))
    text(doc,f"到铲分流MCF的卸载等待主要在FAC_022及FAC_017下降，合计减少 {numeric(outlet)} 车·min。"
             "装载等待主要在FAC_005、FAC_009和FAC_001增加。CP-SAT相对分流MCF的总等待降幅主要来自"
             f"换电等待减少 {numeric(-d('eta_cpsat','eta_mcf','swap_wait_truck_min'))} 车·min"
             f"和卸载等待减少 {numeric(-d('eta_cpsat','eta_mcf','unloading_wait_truck_min'))} 车·min。")
    if goals("eta_cpsat") and not goals("eta_mcf"):
        text(doc,"本轮班均条件仅CP-SAT同时满足。可将其保留为研究候选，逐班差异和绝对计算开销仍应纳入采用判断。")
    elif goals("eta_mcf") and not goals("eta_cpsat"):
        text(doc,"本轮班均条件仅到铲分流MCF同时满足。现有回归证据支持优先保留较轻的求解结构。")
    elif goals("eta_mcf") and goals("eta_cpsat"):
        text(doc,"两种新方法均达到班均条件。选择底层时还应看逐班煤剥守量、排队转移和计算开销。")
    else:
        text(doc,"两种新方法在本轮均未同时达到班均等待双降、煤剥守量和全车安全返场的综合要求。"
                 "建议保留原选择性触发作为当前方案。下一步可先在共用候选目标中单独约束"
                 "被改派车辆与已承诺车辆合计的铲前等待，再判断更复杂的求解器是否带来额外收益。")
    text(doc,"此比较采用一个班次口径和三个既有配对种子。CP-SAT只优化当前批次的预测资源冲突，"
             "整班产量和等待采用实际执行及独立回放记录。")
    output=HERE/"普通道路到铲分流_MCF与CP-SAT配对分析报告.docx"
    doc.save(output)
    print(output)


if __name__=="__main__":
    main()

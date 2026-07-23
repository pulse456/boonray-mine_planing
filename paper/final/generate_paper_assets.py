"""Generate publication figures and table-ready statistics from experiment JSON."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from pathlib import Path
from statistics import mean, stdev

from PIL import Image, ImageDraw, ImageFont


POLICY_LABELS = {
    "rolling": "Rolling",
    "layer11_refined": "Fixed-window MCF",
    "layer12_adaptive": "Adaptive micro-batch",
}
COLORS = {
    "rolling": "#7A8793",
    "layer11_refined": "#3A78B8",
    "layer12_adaptive": "#D67A2C",
}


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


FONT_REGULAR = Path("C:/Windows/Fonts/arial.ttf")
FONT_BOLD = Path("C:/Windows/Fonts/arialbd.ttf")


def font(size: int, bold: bool = False):
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size)


def text(draw, xy, value, size=34, bold=False, fill="#222222", anchor="la"):
    draw.text(xy, str(value), font=font(size, bold), fill=fill, anchor=anchor)


def save_image(image: Image.Image, path: Path) -> None:
    image.save(path, dpi=(300, 300), optimize=True)


def axis(draw, box, ylabel=None):
    x0, y0, x1, y1 = box
    draw.line((x0, y0, x0, y1), fill="#555555", width=3)
    draw.line((x0, y1, x1, y1), fill="#555555", width=3)
    if ylabel: text(draw, (x0-70, (y0+y1)//2), ylabel, 28, anchor="mm")


def y_ticks(draw, box, vmax, divisions=4):
    x0, y0, x1, y1 = box
    for idx in range(divisions + 1):
        value = vmax * idx / divisions
        y = y1 - (y1 - y0) * idx / divisions
        draw.line((x0 - 12, y, x0, y), fill="#555555", width=2)
        text(draw, (x0 - 20, y), f"{value:,.0f}", 34, anchor="rm")


def x_ticks(draw, box, lo, hi, divisions=4):
    x0, _y0, x1, y1 = box
    for idx in range(divisions + 1):
        value = lo + (hi - lo) * idx / divisions
        x = x0 + (x1 - x0) * idx / divisions
        draw.line((x, y1, x, y1 + 10), fill="#555555", width=2)
        text(draw, (x, y1 + 22), f"{value:,.0f}", 32, anchor="ma")


def mean_kpi(runs: list[dict], policy: str, key: str) -> float:
    return mean(r["kpi"][key] for r in runs if r["policy"] == policy)


def provenance(runs: list[dict], policy: str) -> dict[str, float]:
    items = [r for r in runs if r["policy"] == policy]
    keys = ("gps_calibrated", "inferred", "formula_fallback")
    return {
        key: mean(r["kpi"]["route_source_distance_pct"][key] for r in items)
        for key in keys
    }


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    low = math.floor(pos); high = math.ceil(pos)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def paired_diagnostic(values: list[float], baseline_mean: float, seed: int) -> dict:
    center = mean(values); sd = stdev(values); rng = random.Random(seed)
    bootstrap = [mean(rng.choices(values, k=len(values))) for _ in range(20000)]
    centered = [value - center for value in values]
    signflip = [center + mean([value * (-1 if rng.random() < 0.5 else 1) for value in centered]) for _ in range(50000)]
    return {
        "mean": center, "sd": sd, "se": sd / math.sqrt(len(values)),
        "df": len(values) - 1, "effect_pct": 100.0 * center / baseline_mean,
        "paired_dz": center / sd if sd else None,
        "positive_pairs": sum(value > 0 for value in values), "n": len(values),
        "bootstrap_ci95": [percentile(bootstrap, 0.025), percentile(bootstrap, 0.975)],
        "signflip_ci95": [percentile(signflip, 0.025), percentile(signflip, 0.975)],
    }


def audit_totals(runs: list[dict]) -> dict:
    keys = ("hard_constraint_violations", "low_soc_events", "unreturned_trucks")
    result = {key: sum(float(run["kpi"].get(key, 0)) for run in runs) for key in keys}
    result["timeline_overlap_min"] = sum(abs(float(run["kpi"].get("timeline_overlap_min", 0))) for run in runs)
    result["time_accounting_error_abs_min"] = sum(abs(float(run["kpi"].get("time_accounting_error_min", 0))) for run in runs)
    result["run_count"] = len(runs)
    return result


def create_network_figure(segments_path: Path, table_path: Path, out: Path) -> dict:
    segments_doc = load(segments_path)
    table_doc = load(table_path)
    segments = segments_doc["segments"]
    rank = {"formula_fallback": 0, "payload_state_inferred": 1,
            "reverse_direction_inferred": 1, "gps_calibrated": 2}
    best: dict[str, int] = {}
    for row in table_doc["rows"]:
        sid = row["segment_id"]
        best[sid] = max(best.get(sid, -1), rank.get(row["source"], 0))
    xs = [s["x1"] for s in segments] + [s["x2"] for s in segments]
    ys = [s["y1"] for s in segments] + [s["y2"] for s in segments]
    x0, y0 = min(xs), min(ys)
    scale_x = max(xs) - x0 or 1.0
    scale_y = max(ys) - y0 or 1.0
    palette = {0: "#8E8E8E", 1: "#65A7C9", 2: "#1769AA"}
    image = Image.new("RGB", (3000, 1900), "white")
    draw = ImageDraw.Draw(image)
    counts = {0: 0, 1: 0, 2: 0}
    for s in segments:
        level = best.get(s["segment_id"], 0)
        counts[level] += 1
        p1=(180+2600*(s["x1"]-x0)/scale_x, 1550-1250*(s["y1"]-y0)/scale_y)
        p2=(180+2600*(s["x2"]-x0)/scale_x, 1550-1250*(s["y2"]-y0)/scale_y)
        draw.line((p1,p2), fill=palette[level], width=4 if level==2 else 3)
    text(draw, (1500, 90), "Anonymized road-network support by strongest available source", 52, True, anchor="ma")
    legends=[(2,"GPS speed + task-SOC state"),(0,"Formula fallback only")]
    for idx,(level,label) in enumerate(legends):
        y=1635+idx*70; draw.line((550,y,700,y),fill=palette[level],width=14)
        text(draw,(730,y),f"{label} (n={counts[level]:,})",44,anchor="lm")
    save_image(image,out)
    return {"gps_supported_segments": counts[2], "inference_only_segments": counts[1],
            "fallback_only_segments": counts[0]}


def create_main_result_figure(validation: dict, out: Path, matched_control: dict | None = None) -> None:
    runs = validation["runs"]
    policies = list(POLICY_LABELS)
    image=Image.new("RGB",(3300,1350),"white"); draw=ImageDraw.Draw(image)
    metrics = [("total_tons", "Throughput (t)"),
               ("dispatch_hold_min", "Dispatch hold (truck-min)"),
               ("truck_queue_min", "Facility queue (truck-min)")]
    for panel,(key,title) in enumerate(metrics):
        vals = [mean_kpi(runs, p, key) for p in policies]
        left=panel*1100; box=(left+120,210,left+1020,1080); axis(draw,box)
        text(draw,(left+570,110),title,44,True,anchor="ma")
        vmax=max(vals)*1.15 or 1
        y_ticks(draw, box, vmax)
        for i,(p,val) in enumerate(zip(policies,vals)):
            cx=left+280+i*260; h=int(800*val/vmax)
            draw.rectangle((cx-75,1080-h,cx+75,1080),fill=COLORS[p])
            text(draw,(cx,1060-h),f"{val:,.0f}",38,anchor="ms")
            text(draw,(cx,1140),["Rolling","Fixed","Adaptive"][i],38,anchor="ma")
        if key == "total_tons":
            d = validation["paired_deltas"]["layer12_adaptive_vs_layer11_refined"]["total_tons"]
            text(draw, (left+570, 1235), f"Adaptive − fixed 2.1: {d['mean']:+,.0f} t [{d['ci95_low']:,.0f}, {d['ci95_high']:,.0f}]", 36, True, fill="#9A4E13", anchor="ma")
            if matched_control:
                td = matched_control["holdout"]["paired_comparisons"]["layer12_vs_tuned_fixed"]["metrics"]["total_tons"]
                selected = matched_control["screening"]["selected_window_min"]
                text(draw, (left+570, 1285), f"Adaptive − selected {selected:.3f}: {td['mean']:+,.0f} t [{td['ci95_low']:,.0f}, {td['ci95_high']:,.0f}]", 34, True, fill="#5C3B8A", anchor="ma")
    save_image(image,out)


def create_waiting_figure(validation: dict, out: Path) -> None:
    runs = validation["runs"]
    policies = list(POLICY_LABELS)
    components = [("load_queue_min", "Loading queue", "#4E79A7"),
                  ("swap_queue_min", "Swap queue", "#59A14F"),
                  ("dispatch_hold_min", "Dispatch hold", "#F28E2B")]
    image=Image.new("RGB",(3300,1500),"white"); draw=ImageDraw.Draw(image)
    box=(180,230,1900,1180); axis(draw,box)
    text(draw,(180,190),"Truck-min per shift",36,anchor="la")
    text(draw,(1040,100),"Waiting-time decomposition",44,True,anchor="ma")
    totals=[sum(mean_kpi(runs,p,k) for k,_,_ in components) for p in policies]; vmax=max(totals)*1.1
    y_ticks(draw, box, vmax)
    for i,p in enumerate(policies):
        cx=480+i*500; y=1180
        for key,label,color in components:
            val=mean_kpi(runs,p,key); h=int(850*val/vmax)
            draw.rectangle((cx-115,y-h,cx+115,y),fill=color)
            if h > 70: text(draw,(cx,y-h/2),f"{val:,.0f}",32,True,fill="white",anchor="mm")
            y-=h
        text(draw,(cx,1240),["Rolling","Fixed-window","Adaptive"][i],38,anchor="ma")
    for idx,(_,label,color) in enumerate(components):
        draw.rectangle((250+idx*500,1335,300+idx*500,1385),fill=color)
        text(draw,(320+idx*500,1360),label,36,anchor="lm")
    batch_policies = ["layer11_refined", "layer12_adaptive"]
    windows = [mean_kpi(runs, p, "mean_batch_window_min") for p in batch_policies]
    sizes = [mean_kpi(runs, p, "mean_batch_size") for p in batch_policies]
    text(draw,(2650,100),"Observed clearing behavior",44,True,anchor="ma")
    x0, x1 = 2175, 3175
    draw.rectangle((x0,260,x1,390),fill="#17365D")
    text(draw,(2320,325),"Metric",36,True,fill="white",anchor="mm")
    text(draw,(2670,325),"Fixed 2.1",36,True,fill="white",anchor="mm")
    text(draw,(3020,325),"Adaptive",36,True,fill="white",anchor="mm")
    rows=[("Realized window (min)",windows[0],windows[1]),("Batch size (requests)",sizes[0],sizes[1])]
    for idx,(label,fixed,adaptive) in enumerate(rows):
        top=390+idx*230
        draw.rectangle((x0,top,x1,top+230),fill="#EAF2F8" if idx==0 else "#F8FAFC")
        text(draw,(2320,top+115),label,36,True,anchor="mm")
        text(draw,(2670,top+115),f"{fixed:.3f}",36,anchor="mm")
        text(draw,(3020,top+115),f"{adaptive:.3f}",36,anchor="mm")
    text(draw,(2675,1000),"Values are tabulated; unlike units are not compared by height.",34,fill="#5F6B73",anchor="ma")
    save_image(image,out)


def create_ablation_figure(ablation: dict, out: Path) -> None:
    labels = []
    tons = []
    hold = []
    for name, summary in ablation["summaries"].items():
        if name == "full":
            continue
        labels.append(name.replace("no_", "Without ").replace("_", " ").title().replace("Soc", "SOC"))
        tons.append(summary["paired_vs_full"]["total_tons"])
        hold.append(summary["paired_vs_full"]["dispatch_hold_min"])
    image=Image.new("RGB",(3300,1550),"white"); draw=ImageDraw.Draw(image)
    for panel,(data,title,xlabel,color) in enumerate([
        (tons, "Throughput effect", "Difference from full adaptive policy (t)", "#4E79A7"),
        (hold, "Dispatch-hold effect", "Difference from full adaptive policy (truck-min)", "#F28E2B")]):
        means = [d["mean"] for d in data]
        lows = [d["ci95_low"] for d in data]
        highs = [d["ci95_high"] for d in data]
        left=panel*1650; box=(left+400,240,left+1550,1250); axis(draw,box)
        text(draw,(left+950,100),title,44,True,anchor="ma")
        lo=min(lows+[0]); hi=max(highs+[0]); span=hi-lo or 1
        pad = span * 0.08
        lo -= pad; hi += pad; span = hi - lo
        xzero=left+400+(0-lo)/span*1150
        draw.line((xzero,240,xzero,1250),fill="#777777",width=3)
        x_ticks(draw, box, lo, hi)
        for i,(label,m,l,h) in enumerate(zip(labels,means,lows,highs)):
            y=390+i*210; xl=left+400+(l-lo)/span*1150; xh=left+400+(h-lo)/span*1150; xm=left+400+(m-lo)/span*1150
            draw.line((xl,y,xh,y),fill=color,width=6); draw.line((xl,y-18,xl,y+18),fill=color,width=4); draw.line((xh,y-18,xh,y+18),fill=color,width=4)
            draw.ellipse((xm-12,y-12,xm+12,y+12),fill=color)
            if panel == 0:
                if label == "Without Resource Pressure":
                    text(draw, (left + 380, y - 20), "Without Resource", 36, anchor="rm")
                    text(draw, (left + 380, y + 22), "Pressure", 36, anchor="rm")
                else:
                    text(draw, (left + 380, y), label, 36, anchor="rm")
        text(draw,(left+975,1350),xlabel,38,anchor="ma")
    save_image(image,out)


def build_summary(validation: dict, ablation: dict, network: dict, matched_control: dict | None = None) -> dict:
    runs = validation["runs"]
    policies = list(POLICY_LABELS)
    main = {}
    for p in policies:
        main[p] = {
            key: mean_kpi(runs, p, key) for key in (
                "total_tons", "completed_trips", "truck_queue_min", "load_queue_min",
                "swap_queue_min", "dispatch_hold_min", "minimum_soc_pct",
                "decision_time_p50_ms", "decision_time_p95_ms")
        }
        if p != "rolling":
            main[p]["mean_batch_size"] = mean_kpi(runs, p, "mean_batch_size")
            main[p]["mean_batch_window_min"] = mean_kpi(runs, p, "mean_batch_window_min")
        main[p]["provenance_pct"] = provenance(runs, p)
    by = {(r["policy"], r["seed"]): r["kpi"] for r in runs}
    seeds = validation["protocol"]["seeds"]
    combined = [
        (by[("layer12_adaptive", seed)]["truck_queue_min"] + by[("layer12_adaptive", seed)]["dispatch_hold_min"])
        - (by[("layer11_refined", seed)]["truck_queue_min"] + by[("layer11_refined", seed)]["dispatch_hold_min"])
        for seed in seeds
    ]
    combined_mean = mean(combined); combined_sd = stdev(combined)
    # Student-t critical value for the fixed 20-seed protocol (df=19).
    half = 2.093024 * combined_sd / math.sqrt(len(combined))
    tons_diff = [
        by[("layer12_adaptive", seed)]["total_tons"] - by[("layer11_refined", seed)]["total_tons"]
        for seed in seeds
    ]
    diagnostics = {
        "throughput": paired_diagnostic(tons_diff, main["layer11_refined"]["total_tons"], 20260724),
        "combined_wait": paired_diagnostic(combined, main["layer11_refined"]["truck_queue_min"] + main["layer11_refined"]["dispatch_hold_min"], 20260725),
    }
    result = {
        "protocol": validation["protocol"],
        "main_results": main,
        "paired_deltas": validation["paired_deltas"],
        "acceptance": validation.get("acceptance", {}),
        "ablation": ablation["summaries"],
        "network_support": network,
        "statistical_diagnostics": diagnostics,
        "audit": {"main": audit_totals(validation["runs"]), "ablation": audit_totals(ablation["runs"])},
        "derived": {"layer12_vs_layer11_combined_wait_min": {
            "mean": combined_mean, "sd": combined_sd,
            "ci95_low": combined_mean-half, "ci95_high": combined_mean+half,
            "definition": "facility queue plus dispatch hold"
        }},
    }
    if matched_control is not None:
        result["matched_control"] = {
            "selected_window_min": matched_control["screening"]["selected_window_min"],
            "screening_summaries": matched_control["screening"]["summaries"],
            "holdout_summaries": matched_control["holdout"]["summaries"],
            "paired_comparisons": matched_control["holdout"]["paired_comparisons"],
            "safety_time_audits": matched_control["holdout"]["safety_time_audits"],
            "solver_backend_proof": matched_control["solver_backend_proof"],
        }
    return result


def write_csvs(summary: dict, out_dir: Path) -> None:
    with (out_dir / "main_results.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["policy", "metric", "value"])
        for p, values in summary["main_results"].items():
            for k, v in values.items():
                if isinstance(v, dict):
                    for sk, sv in v.items(): writer.writerow([p, f"{k}.{sk}", sv])
                else: writer.writerow([p, k, v])
    with (out_dir / "ablation_results.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f); writer.writerow(["variant", "summary_json"])
        for k, v in summary["ablation"].items(): writer.writerow([k, json.dumps(v)])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--ablation", type=Path, required=True)
    parser.add_argument("--segments", type=Path, required=True)
    parser.add_argument("--model-table", type=Path, required=True)
    parser.add_argument("--matched-control", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    validation, ablation = load(args.validation), load(args.ablation)
    matched_control = load(args.matched_control) if args.matched_control else None
    network = create_network_figure(args.segments, args.model_table,
                                    args.out_dir / "fig3_network_support.png")
    create_main_result_figure(validation, args.out_dir / "fig4_main_results.png", matched_control)
    create_waiting_figure(validation, args.out_dir / "fig5_waiting_and_batching.png")
    create_ablation_figure(ablation, args.out_dir / "fig6_ablation.png")
    summary = build_summary(validation, ablation, network, matched_control)
    (args.out_dir / "paper_results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csvs(summary, args.out_dir)


if __name__ == "__main__":
    main()

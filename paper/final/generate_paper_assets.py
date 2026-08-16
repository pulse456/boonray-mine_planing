"""Generate publication figures and table-ready statistics from experiment JSON."""

from __future__ import annotations

import argparse
import ast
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
    "rolling": "#7C8792",
    "layer11_refined": "#2F6B9A",
    "layer12_adaptive": "#D9772D",
}
INK = "#25313C"
MUTED = "#66717C"
GRID = "#DDE3E8"
TEAL = "#2A8C82"
PURPLE = "#76558F"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


FONT_REGULAR = Path("C:/Windows/Fonts/arial.ttf")
FONT_BOLD = Path("C:/Windows/Fonts/arialbd.ttf")


def font(size: int, bold: bool = False):
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size)


def text(draw, xy, value, size=34, bold=False, fill=INK, anchor="la"):
    draw.text(xy, str(value), font=font(size, bold), fill=fill, anchor=anchor)


def save_image(image: Image.Image, path: Path) -> None:
    image.save(path, dpi=(300, 300), optimize=True)


def axis(draw, box, ylabel=None):
    x0, y0, x1, y1 = box
    draw.line((x0, y0, x0, y1), fill="#7A858F", width=3)
    draw.line((x0, y1, x1, y1), fill="#7A858F", width=3)
    if ylabel: text(draw, (x0-70, (y0+y1)//2), ylabel, 28, anchor="mm")


def y_ticks(draw, box, vmax, divisions=4):
    x0, y0, x1, y1 = box
    for idx in range(divisions + 1):
        value = vmax * idx / divisions
        y = y1 - (y1 - y0) * idx / divisions
        if idx:
            draw.line((x0, y, x1, y), fill=GRID, width=2)
        draw.line((x0 - 10, y, x0, y), fill="#7A858F", width=2)
        text(draw, (x0 - 18, y), f"{value:,.0f}", 38, fill=MUTED, anchor="rm")


def x_ticks(draw, box, lo, hi, divisions=4, label_size=37):
    x0, _y0, x1, y1 = box
    for idx in range(divisions + 1):
        value = lo + (hi - lo) * idx / divisions
        x = x0 + (x1 - x0) * idx / divisions
        draw.line((x, y1, x, y1 + 10), fill="#7A858F", width=2)
        text(draw, (x, y1 + 22), f"{value:,.0f}", label_size, fill=MUTED, anchor="ma")


def mean_kpi(runs: list[dict], policy: str, key: str) -> float:
    return mean(r["kpi"][key] for r in runs if r["policy"] == policy)


def mean_ci95_values(values: list[float]) -> dict[str, float]:
    data = [float(value) for value in values]
    center = mean(data)
    if len(data) < 2:
        return {"mean": center, "ci95_low": center, "ci95_high": center}
    z = 1.959963984540054
    df = len(data) - 1
    critical = (
        z
        + (z**3 + z) / (4.0 * df)
        + (5.0 * z**5 + 16.0 * z**3 + 3.0 * z) / (96.0 * df**2)
        + (3.0 * z**7 + 19.0 * z**5 + 17.0 * z**3 - 15.0 * z)
        / (384.0 * df**3)
    )
    half = critical * stdev(data) / math.sqrt(len(data))
    return {
        "mean": center,
        "ci95_low": center - half,
        "ci95_high": center + half,
    }


def weak_summary(weak: dict, policy: str, mode: str = "common_safety") -> dict:
    return next(
        item for item in weak["summaries"]
        if item["policy"] == policy and item["mode"] == mode
    )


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


def _linear(value: float, low: float, high: float, start: float, end: float) -> float:
    return start + (value - low) / (high - low or 1.0) * (end - start)


def _plot_axes(draw, box, y_low, y_high, *, y_format="{value:,.0f}", divisions=4,
               tick_size=33):
    x0, y0, x1, y1 = box
    axis(draw, box)
    for idx in range(divisions + 1):
        value = y_low + (y_high - y_low) * idx / divisions
        y = _linear(value, y_low, y_high, y1, y0)
        if idx:
            draw.line((x0, y, x1, y), fill=GRID, width=2)
        draw.line((x0 - 10, y, x0, y), fill="#7A858F", width=2)
        text(draw, (x0 - 18, y), y_format.format(value=value), tick_size,
             fill=MUTED, anchor="rm")


def create_network_figure_v2(segments_path: Path, table_path: Path, out: Path) -> dict:
    """Draw the anonymized network together with the configured facilities.

    Road support comes from the paper's segment table. Pale facility footprints
    come from the same JSON used by the local map viewer. Scenario markers are
    read from ``animation_resource_layout`` in ``src/simulator.py`` so the
    figure cannot silently drift from the experiment configuration.
    """
    repo_root = Path(__file__).resolve().parents[2]
    viewer_path = repo_root / "real_mine_reconstruction/web/viewer_data.json"
    simulator_path = repo_root / "real_mine_reconstruction/src/simulator.py"
    segments_doc, table_doc = load(segments_path), load(table_path)
    viewer = load(viewer_path) if viewer_path.is_file() else {"facilities": []}
    segments = segments_doc["segments"]

    # Extract the literal return value without importing the simulator and its
    # runtime dependencies.  This keeps the plotting entry point lightweight.
    simulator_tree = ast.parse(simulator_path.read_text(encoding="utf-8"))
    resource_layout = None
    for node in simulator_tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "animation_resource_layout":
            returns = [item for item in ast.walk(node) if isinstance(item, ast.Return)]
            if returns:
                resource_layout = ast.literal_eval(returns[-1].value)
            break
    if resource_layout is None:
        raise RuntimeError(f"Could not read animation_resource_layout from {simulator_path}")

    rank = {"formula_fallback": 0, "payload_state_inferred": 1,
            "reverse_direction_inferred": 1, "gps_calibrated": 2}
    best: dict[str, int] = {}
    for row in table_doc["rows"]:
        sid = row["segment_id"]
        best[sid] = max(best.get(sid, -1), rank.get(row["source"], 0))
    counts = {0: 0, 1: 0, 2: 0}
    for segment in segments:
        counts[best.get(segment["segment_id"], 0)] += 1

    xs = [s["x1"] for s in segments] + [s["x2"] for s in segments]
    ys = [s["y1"] for s in segments] + [s["y2"] for s in segments]
    min_lon, max_lon = min(xs), max(xs)
    min_lat, max_lat = min(ys), max(ys)
    ref_lat = (min_lat + max_lat) / 2.0
    km_per_lon = 111.320 * math.cos(math.radians(ref_lat))
    km_per_lat = 111.320

    def local_xy(lon: float, lat: float) -> tuple[float, float]:
        return ((lon - min_lon) * km_per_lon, (lat - min_lat) * km_per_lat)

    local_max_x, local_max_y = local_xy(max_lon, max_lat)
    image = Image.new("RGB", (3600, 2100), "#FFFFFF")
    draw = ImageDraw.Draw(image)

    # Equal-distance map projection in a framed left panel.
    map_frame = (120, 135, 2570, 1645)
    map_pad = 92
    available_w = map_frame[2] - map_frame[0] - 2 * map_pad
    available_h = map_frame[3] - map_frame[1] - 2 * map_pad
    scale = min(available_w / max(local_max_x, 1e-6), available_h / max(local_max_y, 1e-6))
    plot_w, plot_h = local_max_x * scale, local_max_y * scale
    plot_left = map_frame[0] + (map_frame[2] - map_frame[0] - plot_w) / 2
    plot_top = map_frame[1] + (map_frame[3] - map_frame[1] - plot_h) / 2

    def project(lon: float, lat: float) -> tuple[float, float]:
        east, north = local_xy(lon, lat)
        return plot_left + east * scale, plot_top + plot_h - north * scale

    draw.rounded_rectangle(map_frame, radius=24, fill="#FBFCFD", outline="#C9D1D8", width=3)
    text(draw, (155, 78), "(a) Network support and configured facilities", 46, True, anchor="la")

    # Local-distance grid. Geographic coordinates never appear in the figure.
    grid_color = "#E7EBEF"
    for east in range(0, math.floor(local_max_x) + 1):
        gx0, gy0 = project(min_lon + east / km_per_lon, min_lat)
        _gx1, gy1 = project(min_lon + east / km_per_lon, max_lat)
        draw.line((gx0, gy0, gx0, gy1), fill=grid_color, width=2)
        text(draw, (gx0, map_frame[3] - 35), f"{east}", 25, fill=MUTED, anchor="ma")
    for north in range(0, math.floor(local_max_y) + 1):
        gx0, gy0 = project(min_lon, min_lat + north / km_per_lat)
        gx1, _gy1 = project(max_lon, min_lat + north / km_per_lat)
        draw.line((gx0, gy0, gx1, gy0), fill=grid_color, width=2)
        text(draw, (map_frame[0] + 42, gy0), f"{north}", 25, fill=MUTED, anchor="mm")
    text(draw, ((map_frame[0] + map_frame[2]) / 2, map_frame[3] - 4),
         "Local easting (km)", 27, fill=MUTED, anchor="ms")
    text(draw, (map_frame[0] + 34, map_frame[1] + 52),
         "Local northing (km)", 26, fill=MUTED, anchor="la")

    # Subtle facility land-use footprints taken from the map-viewer payload.
    footprint_style = {
        "loading_area": ("#F8E8C5", "#D4A752"),
        "loading_work_area": ("#F8E8C5", "#D4A752"),
        "dump_site": ("#F1E5DC", "#AA7856"),
        "dump_work_area": ("#F1E5DC", "#AA7856"),
        "battery_station": ("#DCEEF2", "#4E9BAA"),
        "battery_swap_position": ("#DCEEF2", "#4E9BAA"),
        "parking_lot": ("#E2EDDE", "#6C9A5A"),
    }
    plotted_footprints = 0
    for facility in viewer.get("facilities", []):
        style = footprint_style.get(facility.get("category"))
        points = facility.get("polygon") or []
        if not style or len(points) < 3:
            continue
        polygon = [project(float(point["x"]), float(point["y"])) for point in points]
        draw.polygon(polygon, fill=style[0], outline=style[1], width=2)
        plotted_footprints += 1

    # Draw lower-support roads first so calibrated segments remain visible.
    road_palette = {0: "#8C949B", 1: "#4E9CAE", 2: "#1F5A85"}
    road_width = {0: 5, 1: 6, 2: 8}
    for level in (0, 1, 2):
        for segment in segments:
            if best.get(segment["segment_id"], 0) != level:
                continue
            draw.line((project(segment["x1"], segment["y1"]),
                       project(segment["x2"], segment["y2"])),
                      fill=road_palette[level], width=road_width[level])

    def draw_marker(center, kind: str, color: str, label: str | None = None,
                    size: int = 20, target: ImageDraw.ImageDraw | None = None) -> None:
        target = target or draw
        x, y = center
        if kind == "circle":
            target.ellipse((x-size-4, y-size-4, x+size+4, y+size+4), fill="white")
            target.ellipse((x-size, y-size, x+size, y+size), fill=color, outline=INK, width=2)
        elif kind == "diamond":
            outer = [(x, y-size-5), (x+size+5, y), (x, y+size+5), (x-size-5, y)]
            inner = [(x, y-size), (x+size, y), (x, y+size), (x-size, y)]
            target.polygon(outer, fill="white")
            target.polygon(inner, fill=color, outline=INK)
        elif kind == "triangle":
            outer = [(x, y-size-6), (x+size+7, y+size+5), (x-size-7, y+size+5)]
            inner = [(x, y-size), (x+size, y+size), (x-size, y+size)]
            target.polygon(outer, fill="white")
            target.polygon(inner, fill=color, outline=INK)
        else:
            target.rounded_rectangle((x-size-4, y-size-4, x+size+4, y+size+4), radius=5, fill="white")
            target.rounded_rectangle((x-size, y-size, x+size, y+size), radius=4, fill=color, outline=INK, width=2)
        if label:
            text(target, (x, y+1), label, 22, True, fill="white", anchor="mm")

    # Configured experiment resources. Digits inside markers avoid label clutter.
    for shovel in resource_layout["shovels"]:
        draw_marker(project(shovel["x"], shovel["y"]), "circle", "#D68B2C",
                    shovel["id"][-2:], size=19)
    for station in resource_layout["stations"]:
        draw_marker(project(station["x"], station["y"]), "diamond", "#168A9A", size=17)
    for dump in (resource_layout["coal_dump"], resource_layout["spoil_dump"]):
        draw_marker(project(dump["x"], dump["y"]), "triangle", "#9A6847", size=20)
    draw_marker(project(resource_layout["parking"]["x"], resource_layout["parking"]["y"]),
                "square", "#5E9650", "P", size=19)

    # Map annotations, north arrow, and a one-kilometre scale bar.
    stations = resource_layout["stations"]
    station_center = (mean(item["x"] for item in stations), mean(item["y"] for item in stations))
    scx, scy = project(*station_center)
    draw.line((scx+26, scy+22, scx+175, scy+112), fill="#53616B", width=3)
    draw.rounded_rectangle((scx+160, scy+78, scx+430, scy+143), radius=12,
                           fill="white", outline="#AEB8C0", width=2)
    text(draw, (scx+181, scy+111), "BS1–BS5", 27, True, anchor="lm")
    nx, ny = map_frame[2] - 92, map_frame[1] + 105
    draw.line((nx, ny+65, nx, ny-25), fill=INK, width=5)
    draw.polygon([(nx, ny-45), (nx-15, ny-13), (nx+15, ny-13)], fill=INK)
    text(draw, (nx, ny-58), "N", 30, True, anchor="ma")
    bar_x, bar_y = map_frame[2] - 490, map_frame[3] - 88
    draw.line((bar_x, bar_y, bar_x+scale, bar_y), fill=INK, width=7)
    draw.line((bar_x, bar_y-13, bar_x, bar_y+13), fill=INK, width=4)
    draw.line((bar_x+scale, bar_y-13, bar_x+scale, bar_y+13), fill=INK, width=4)
    text(draw, (bar_x+scale/2, bar_y-22), "1 km", 27, True, anchor="ms")

    # Right-hand analytical panel: swap-station inset and compact metadata.
    panel = (2660, 135, 3480, 1645)
    draw.rounded_rectangle(panel, radius=24, fill="#F7F9FB", outline="#C9D1D8", width=3)
    text(draw, (2705, 78), "(b) Facility detail and evidence", 46, True, anchor="la")
    text(draw, (2720, 200), "Swap-station cluster", 34, True)
    inset = (2720, 245, 3420, 665)
    draw.rounded_rectangle(inset, radius=18, fill="white", outline="#D7DDE2", width=2)
    station_e = [(item["x"]-station_center[0]) * km_per_lon * 1000 for item in stations]
    station_n = [(item["y"]-station_center[1]) * km_per_lat * 1000 for item in stations]
    inset_pad = 78
    range_x = max(max(station_e)-min(station_e), 80.0) + 45
    range_y = max(max(station_n)-min(station_n), 80.0) + 45
    inset_scale = min((inset[2]-inset[0]-2*inset_pad)/range_x,
                      (inset[3]-inset[1]-2*inset_pad)/range_y)
    center_x, center_y = (inset[0]+inset[2])/2, (inset[1]+inset[3])/2
    for station, east, north in zip(stations, station_e, station_n):
        px, py = center_x + east*inset_scale, center_y - north*inset_scale
        draw_marker((px, py), "diamond", "#168A9A", size=18)
        label_offsets = {
            "BS1": (-38, -50), "BS2": (-78, 4), "BS3": (42, -4),
            "BS4": (42, 2), "BS5": (-45, 48),
        }
        dx, dy = label_offsets[station["id"]]
        text(draw, (px+dx, py+dy), station["id"], 25, True, anchor="mm")
    text(draw, (center_x, inset[3]-20), "Local offsets shown in metres", 24,
         fill=MUTED, anchor="ma")

    text(draw, (2720, 735), "Road-data support", 34, True)
    total_segments = sum(counts.values())
    bar = (2720, 792, 3420, 858)
    gps_width = (bar[2]-bar[0]) * counts[2] / total_segments
    draw.rounded_rectangle(bar, radius=14, fill=road_palette[0])
    draw.rounded_rectangle((bar[0], bar[1], bar[0]+gps_width, bar[3]), radius=14,
                           fill=road_palette[2])
    text(draw, (2720, 890), f"GPS-supported  {counts[2]:,}  ({100*counts[2]/total_segments:.1f}%)",
         27, True, fill=road_palette[2])
    text(draw, (2720, 932), f"Formula-only     {counts[0]:,}  ({100*counts[0]/total_segments:.1f}%)",
         27, True, fill="#596168")

    text(draw, (2720, 1010), "Configured resources", 34, True)
    resource_rows = [
        ("circle", "#D68B2C", "Excavator/loaders", len(resource_layout["shovels"])),
        ("diamond", "#168A9A", "Swap stations", len(resource_layout["stations"])),
        ("triangle", "#9A6847", "Material dumps", 2),
        ("square", "#5E9650", "Parking / return", 1),
    ]
    for index, (kind, color, label, value) in enumerate(resource_rows):
        y = 1085 + index*96
        draw_marker((2750, y), kind, color, size=15)
        text(draw, (2795, y), label, 28, anchor="lm")
        text(draw, (3400, y), value, 29, True, anchor="rm")

    # Bottom legend and the field/scenario claim boundary.
    legend_box = (120, 1715, 3480, 2035)
    draw.rounded_rectangle(legend_box, radius=24, fill="#F7F9FB", outline="#C9D1D8", width=3)
    text(draw, (170, 1775), "Road support", 30, True)
    legend_roads = [(2, "GPS speed + task-SOC allocation"),
                    (0, "Formula-only completion")]
    if counts[1]:
        legend_roads.insert(1, (1, "Same-segment inference"))
    for index, (level, label) in enumerate(legend_roads):
        x = 170 + index*830
        draw.line((x, 1840, x+155, 1840), fill=road_palette[level], width=13)
        text(draw, (x+180, 1840), f"{label} (n={counts[level]:,})", 29, anchor="lm")
    text(draw, (170, 1930),
         "Coordinates are translated to a local origin. Pale polygons are map-viewer facility footprints;",
         27, fill=MUTED)
    text(draw, (170, 1972),
         "marker roles, capacities, and the ten-loader/five-station layout are experimental scenario assumptions.",
         27, fill=MUTED)

    save_image(image, out)
    return {"gps_supported_segments": counts[2], "inference_only_segments": counts[1],
            "fallback_only_segments": counts[0], "scenario_loaders": len(resource_layout["shovels"]),
            "scenario_swap_stations": len(resource_layout["stations"]),
            "facility_footprints": plotted_footprints}


def create_network_figure_v3(segments_path: Path, table_path: Path, out: Path) -> dict:
    """Draw one integrated map with thin roads and facility-zone polygons.

    This journal version intentionally omits individual loader, dump, parking,
    and swap-station markers. Facility context is represented only by the
    larger polygons already used by the local map viewer. The key occupies the
    empty outer margin to the right of the plotted area, so it never overlaps
    road ink and needs no enclosing box of its own.
    """
    repo_root = Path(__file__).resolve().parents[2]
    viewer_path = repo_root / "real_mine_reconstruction/web/viewer_data.json"
    segments_doc, table_doc = load(segments_path), load(table_path)
    viewer = load(viewer_path) if viewer_path.is_file() else {"facilities": []}
    segments = segments_doc["segments"]

    rank = {"formula_fallback": 0, "payload_state_inferred": 1,
            "reverse_direction_inferred": 1, "gps_calibrated": 2}
    best: dict[str, int] = {}
    for row in table_doc["rows"]:
        sid = row["segment_id"]
        best[sid] = max(best.get(sid, -1), rank.get(row["source"], 0))
    counts = {0: 0, 1: 0, 2: 0}
    for segment in segments:
        counts[best.get(segment["segment_id"], 0)] += 1

    xs = [s["x1"] for s in segments] + [s["x2"] for s in segments]
    ys = [s["y1"] for s in segments] + [s["y2"] for s in segments]
    min_lon, max_lon = min(xs), max(xs)
    min_lat, max_lat = min(ys), max(ys)
    ref_lat = (min_lat + max_lat) / 2.0
    km_per_lon = 111.320 * math.cos(math.radians(ref_lat))
    km_per_lat = 111.320

    def local_xy(lon: float, lat: float) -> tuple[float, float]:
        return ((lon - min_lon) * km_per_lon, (lat - min_lat) * km_per_lat)

    local_max_x, local_max_y = local_xy(max_lon, max_lat)
    image = Image.new("RGB", (3200, 2256), "#FFFFFF")
    draw = ImageDraw.Draw(image)
    # At the manuscript's 17-cm insertion width, 67 image pixels correspond
    # to 10 pt. Clamp every label to 68 px to retain a small safety margin.
    min_word_font_px = math.ceil(10.0 * image.width / ((17.0 / 2.54) * 72.0)) + 1

    def figure_text(xy, value, size=68, bold=False, fill=INK, anchor="la"):
        text(draw, xy, value, max(size, min_word_font_px), bold, fill, anchor)

    figure_text((110, 40), "Anonymized road-network support and facility zones", 84, True)

    frame = (90, 168, 3110, 2196)
    draw.rounded_rectangle(frame, radius=24, fill="#FBFCFD", outline="#C9D1D8", width=3)

    # The left portion is an equal-distance local map. The key uses the
    # naturally empty right margin without creating a separate subplot.
    map_region = (170, 268, 2040, 2062)
    available_w = map_region[2] - map_region[0]
    available_h = map_region[3] - map_region[1]
    scale = min(available_w / max(local_max_x, 1e-6),
                available_h / max(local_max_y, 1e-6))
    plot_w, plot_h = local_max_x * scale, local_max_y * scale
    plot_left = map_region[0] + (available_w - plot_w) / 2
    plot_top = map_region[1] + (available_h - plot_h) / 2

    def project(lon: float, lat: float) -> tuple[float, float]:
        east, north = local_xy(lon, lat)
        return plot_left + east * scale, plot_top + plot_h - north * scale

    # Anonymous local grid.
    grid_color = "#E6EAEE"
    for east in range(math.floor(local_max_x) + 1):
        x, y0 = project(min_lon + east / km_per_lon, min_lat)
        _x, y1 = project(min_lon + east / km_per_lon, max_lat)
        draw.line((x, y0, x, y1), fill=grid_color, width=2)
        figure_text((x, plot_top + plot_h + 32), str(east), fill=MUTED, anchor="ma")
    for north in range(math.floor(local_max_y) + 1):
        x0, y = project(min_lon, min_lat + north / km_per_lat)
        x1, _y = project(max_lon, min_lat + north / km_per_lat)
        draw.line((x0, y, x1, y), fill=grid_color, width=2)
        figure_text((plot_left - 28, y), str(north), fill=MUTED, anchor="rm")
    figure_text(((plot_left + plot_left + plot_w) / 2, plot_top + plot_h + 103),
                "Local easting (km)", 70, fill=MUTED, anchor="ma")
    figure_text((plot_left, plot_top - 80), "Local northing (km)", 70, fill=MUTED)

    # Large facility zones only. Point facilities and identifiers are omitted.
    footprint_style = {
        "loading_area": ("#F4D596", "#C79439"),
        "loading_work_area": ("#F4D596", "#C79439"),
        "dump_site": ("#DFC5B3", "#9B6848"),
        "dump_work_area": ("#DFC5B3", "#9B6848"),
        "battery_station": ("#B9DDE4", "#398897"),
        "battery_swap_position": ("#B9DDE4", "#398897"),
        "parking_lot": ("#C9DFC1", "#5F9450"),
    }
    plotted_footprints = 0
    for facility in viewer.get("facilities", []):
        style = footprint_style.get(facility.get("category"))
        points = facility.get("polygon") or []
        if not style or len(points) < 3:
            continue
        polygon = [project(float(point["x"]), float(point["y"])) for point in points]
        draw.polygon(polygon, fill=style[0], outline=style[1], width=2)
        plotted_footprints += 1

    # Fine road strokes preserve dense topology at journal-column scale.
    road_palette = {0: "#8C949B", 1: "#4B98A8", 2: "#1F5A85"}
    road_width = {0: 2, 1: 3, 2: 3}
    for level in (0, 1, 2):
        for segment in segments:
            if best.get(segment["segment_id"], 0) != level:
                continue
            draw.line((project(segment["x1"], segment["y1"]),
                       project(segment["x2"], segment["y2"])),
                      fill=road_palette[level], width=road_width[level])

    # Scale and orientation sit in empty map corners, clear of the key column.
    nx, ny = plot_left + 66, plot_top + 158
    draw.line((nx, ny+56, nx, ny-26), fill=INK, width=4)
    draw.polygon([(nx, ny-46), (nx-14, ny-16), (nx+14, ny-16)], fill=INK)
    figure_text((nx, ny-62), "N", 72, True, anchor="ms")
    bar_x, bar_y = plot_left + plot_w - scale - 40, plot_top + plot_h - 40
    draw.line((bar_x, bar_y, bar_x+scale, bar_y), fill=INK, width=6)
    draw.line((bar_x, bar_y-12, bar_x, bar_y+12), fill=INK, width=3)
    draw.line((bar_x+scale, bar_y-12, bar_x+scale, bar_y+12), fill=INK, width=3)
    figure_text((bar_x+scale/2, bar_y-24), "1 km", 68, True, anchor="ms")

    # Single key column in the empty outer margin. Every vertical offset comes
    # from one cursor so headings and rows can never collide, and all label
    # widths are checked against key_right before drawing.
    key_left = 2150
    key_right = frame[2] - 60
    swatch_w = 132
    label_x = key_left + swatch_w + 52
    total_segments = sum(counts.values())

    road_entries = [(2, "GPS-calibrated speed"), (0, "Formula fallback")]
    if counts[1]:
        road_entries.insert(1, (1, "Same-segment inference"))
    facility_entries = [
        ("#F4D596", "#C79439", "Loading areas"),
        ("#DFC5B3", "#9B6848", "Dump areas"),
        ("#B9DDE4", "#398897", "Battery-swap areas"),
        ("#C9DFC1", "#5F9450", "Parking areas"),
    ]

    heading_h, rule_gap = 82, 34
    road_row_h, facility_row_h = 158, 112
    section_gap = 78
    key_h = (heading_h + rule_gap + len(road_entries) * road_row_h + section_gap
             + heading_h + rule_gap + len(facility_entries) * facility_row_h)
    cursor = plot_top + (plot_h - key_h) / 2

    def key_heading(title: str) -> None:
        nonlocal cursor
        figure_text((key_left, cursor), title, 72, True)
        cursor += heading_h
        draw.line((key_left, cursor, key_right, cursor), fill="#C2CAD1", width=3)
        cursor += rule_gap

    key_heading("Road-data support")
    for level, label in road_entries:
        mid = cursor + 44
        draw.line((key_left, mid, key_left + swatch_w, mid),
                  fill=road_palette[level], width=6 if level == 2 else 4)
        figure_text((label_x, mid), label, 68, True, anchor="lm")
        figure_text((label_x, mid + 74),
                    f"{counts[level]:,} segments ({100*counts[level]/total_segments:.1f}%)",
                    68, fill=MUTED, anchor="lm")
        cursor += road_row_h

    cursor += section_gap
    key_heading("Facility zones")
    for fill, outline, label in facility_entries:
        mid = cursor + facility_row_h / 2
        draw.rounded_rectangle((key_left, mid - 30, key_left + swatch_w, mid + 30),
                               radius=8, fill=fill, outline=outline, width=3)
        figure_text((label_x, mid), label, 68, anchor="lm")
        cursor += facility_row_h

    save_image(image, out)
    return {"gps_supported_segments": counts[2], "inference_only_segments": counts[1],
            "fallback_only_segments": counts[0], "facility_footprints": plotted_footprints}


def create_main_result_figure_v2(
    validation: dict,
    out: Path,
    matched_control: dict | None = None,
    zero_wait_control: dict | None = None,
    frozen_confirmation: dict | None = None,
) -> None:
    """Show the locked-protocol means and their paired seed deltas."""
    runs = validation["runs"]
    image = Image.new("RGB", (3600, 1500), "white"); draw = ImageDraw.Draw(image)

    # Panel (a): non-zero-baseline dot display of the three prespecified policies.
    text(draw, (80, 92), "(a)", 46, True)
    text(draw, (700, 100), "Locked-protocol means", 52, True, anchor="ma")
    if frozen_confirmation:
        frozen_summaries = frozen_confirmation["summaries"]
        means = [
            ("Fixed 0.050 min", frozen_summaries["fixed_0p050"]["total_tons_mean"], COLORS["layer11_refined"]),
            ("Zero-wait MCF", frozen_summaries["zero_wait"]["total_tons_mean"], TEAL),
            ("Adaptive", frozen_summaries["adaptive"]["total_tons_mean"], COLORS["layer12_adaptive"]),
        ]
    else:
        means = [("Rolling", mean_kpi(runs, "rolling", "total_tons"), COLORS["rolling"]),
                 ("Fixed 2.1 min", mean_kpi(runs, "layer11_refined", "total_tons"), COLORS["layer11_refined"]),
                 ("Adaptive", mean_kpi(runs, "layer12_adaptive", "total_tons"), COLORS["layer12_adaptive"])]
    xlo = math.floor((min(value for _, value, _ in means) - 1200) / 1000) * 1000
    xhi = math.ceil((max(value for _, value, _ in means) + 1200) / 1000) * 1000
    box_a = (390, 260, 1260, 1190); axis(draw, box_a)
    x_ticks(draw, box_a, xlo, xhi)
    for idx, (label, value, color) in enumerate(means):
        y = 430 + idx * 280
        draw.line((box_a[0], y, box_a[2], y), fill=GRID, width=2)
        x = _linear(value, xlo, xhi, box_a[0], box_a[2])
        draw.ellipse((x - 18, y - 18, x + 18, y + 18), fill=color)
        text(draw, (box_a[0] - 28, y), label, 39, True, anchor="rm")
        text(draw, (x, y - 35), f"{value:,.0f} t", 38, True, fill=color, anchor="ms")
    text(draw, ((box_a[0] + box_a[2]) / 2, 1345), "Mean transported tonnage per shift", 40, anchor="ma")

    # Panel (b): the 20 seed-wise paired differences used by each comparison.
    text(draw, (1420, 92), "(b)", 46, True)
    text(draw, (2490, 100), "Paired throughput differences", 52, True, anchor="ma")
    comparisons: list[tuple[str, list[float], dict, str]] = []
    if frozen_confirmation:
        frozen_runs = frozen_confirmation["runs"]
        frozen_adaptive = [r for r in frozen_runs if r["policy"] == "adaptive"]
        for policy, label, stat_key, color in (
            ("fixed_0p050", "Adaptive − fixed 0.050 min", "adaptive_minus_fixed_0p050", PURPLE),
            ("zero_wait", "Adaptive − zero-wait MCF", "adaptive_minus_zero_wait", TEAL),
        ):
            comparator = {r["seed"]: r for r in frozen_runs if r["policy"] == policy}
            comparisons.append((
                label,
                [r["kpi"]["total_tons"] - comparator[r["seed"]]["kpi"]["total_tons"] for r in frozen_adaptive],
                frozen_confirmation["paired_comparisons"][stat_key]["total_tons"],
                color,
            ))
    else:
        fixed_by_seed = {r["seed"]: r for r in runs if r["policy"] == "layer11_refined"}
        adaptive_runs = [r for r in runs if r["policy"] == "layer12_adaptive"]
        comparisons.append((
            "Adaptive − fixed 2.1 min",
            [r["kpi"]["total_tons"] - fixed_by_seed[r["seed"]]["kpi"]["total_tons"] for r in adaptive_runs],
            validation["paired_deltas"]["layer12_adaptive_vs_layer11_refined"]["total_tons"],
            "#A85617",
        ))
    if matched_control and not frozen_confirmation:
        holdout_runs = matched_control["holdout"]["runs"]
        selected_by_seed = {r["seed"]: r for r in holdout_runs if r["policy"] == "tuned_fixed"}
        adaptive_control_runs = [r for r in holdout_runs if r["policy"] == "layer12_adaptive"]
        comparisons.append((
            "Adaptive − selected 0.050 min",
            [r["kpi"]["total_tons"] - selected_by_seed[r["seed"]]["kpi"]["total_tons"] for r in adaptive_control_runs],
            matched_control["holdout"]["paired_comparisons"]["layer12_vs_tuned_fixed"]["metrics"]["total_tons"],
            PURPLE,
        ))
    if zero_wait_control and not frozen_confirmation:
        holdout_runs = zero_wait_control["holdout"]["runs"]
        zero_by_seed = {r["seed"]: r for r in holdout_runs if r["policy"] == "tuned_fixed"}
        adaptive_control_runs = [r for r in holdout_runs if r["policy"] == "layer12_adaptive"]
        comparisons.append((
            "Adaptive − zero-wait MCF",
            [r["kpi"]["total_tons"] - zero_by_seed[r["seed"]]["kpi"]["total_tons"] for r in adaptive_control_runs],
            zero_wait_control["holdout"]["paired_comparisons"]["layer12_vs_tuned_fixed"]["metrics"]["total_tons"],
            TEAL,
        ))
    all_values = [value for _label, values, stat, _color in comparisons for value in values + [stat["ci95_low"], stat["ci95_high"]]]
    xlo = math.floor((min(all_values) - 250) / 500) * 500
    xhi = math.ceil((max(all_values) + 250) / 500) * 500
    box_b = (1880, 260, 3460, 1190); axis(draw, box_b)
    xzero = _linear(0.0, xlo, xhi, box_b[0], box_b[2])
    draw.line((xzero, box_b[1], xzero, box_b[3]), fill="#7C8792", width=4)
    x_ticks(draw, box_b, xlo, xhi)
    for idx, (label, values, stat, color) in enumerate(comparisons):
        y = (500 + idx * 380) if frozen_confirmation else (430 + idx * 280)
        text(draw, (box_b[0] - 30, y), label, 38, True, anchor="rm")
        for point_idx, value in enumerate(values):
            x = _linear(value, xlo, xhi, box_b[0], box_b[2])
            jitter = ((point_idx % 5) - 2) * 12
            draw.ellipse((x - 9, y + jitter - 9, x + 9, y + jitter + 9), fill="#9BA5AE")
        low = _linear(stat["ci95_low"], xlo, xhi, box_b[0], box_b[2])
        high = _linear(stat["ci95_high"], xlo, xhi, box_b[0], box_b[2])
        center = _linear(stat["mean"], xlo, xhi, box_b[0], box_b[2])
        draw.line((low, y, high, y), fill=color, width=10)
        draw.line((low, y - 22, low, y + 22), fill=color, width=5)
        draw.line((high, y - 22, high, y + 22), fill=color, width=5)
        draw.ellipse((center - 18, y - 18, center + 18, y + 18), fill=color)
        text(draw, (center, y - 43), f"{stat['mean']:+,.0f} [{stat['ci95_low']:,.0f}, {stat['ci95_high']:,.0f}]", 35, True, fill=color, anchor="ms")
    text(draw, ((box_b[0] + box_b[2]) / 2, 1345), "Difference (t); positive values favor adaptive clearing", 40, anchor="ma")
    if frozen_confirmation:
        text(draw, (2490, 1410), "20 new paired seeds; both Holm-adjusted two-sided p < 0.001", 34, fill=MUTED, anchor="ma")
    save_image(image, out)


def create_waiting_figure_v2(validation: dict, out: Path, frozen_confirmation: dict | None = None) -> None:
    runs = frozen_confirmation["runs"] if frozen_confirmation else validation["runs"]
    policies = ["fixed_0p050", "zero_wait", "adaptive"] if frozen_confirmation else list(POLICY_LABELS)
    labels = ["Fixed 0.050 min", "Zero-wait", "Adaptive"] if frozen_confirmation else ["Rolling", "Fixed-window", "Adaptive"]
    def value(policy: str, key: str) -> float:
        return mean(r["kpi"][key] for r in runs if r["policy"] == policy)
    components = [("load_queue_min", "Loading queue", "#3B78A8"),
                  ("swap_queue_min", "Swap queue", "#4C9B78"),
                  ("dispatch_hold_min", "Dispatch hold", "#E1842C")]
    image = Image.new("RGB", (3400, 1500), "white"); draw = ImageDraw.Draw(image)
    box = (245, 230, 1950, 1170)
    totals = [sum(value(p, key) for key, _, _ in components) for p in policies]
    vmax = max(totals) * 1.10
    _plot_axes(draw, box, 0.0, vmax)
    text(draw, (105, 95), "(a)", 46, True)
    text(draw, (1100, 100), "Waiting-time decomposition", 52, True, anchor="ma")
    text(draw, (245, 190), "Truck-min per shift", 40, fill=MUTED)
    for idx, policy in enumerate(policies):
        center = 560 + idx * 520; y = box[3]
        for key, _label, color in components:
            component_value = value(policy, key)
            height = int((box[3] - box[1] - 25) * component_value / vmax)
            draw.rectangle((center - 116, y - height, center + 116, y), fill=color)
            if height > 72:
                text(draw, (center, y - height / 2), f"{component_value:,.0f}", 39, True, fill="white", anchor="mm")
            y -= height
        text(draw, (center, 1235), labels[idx], 41, anchor="ma")
    for idx, (_key, label, color) in enumerate(components):
        x = 310 + idx * 510
        draw.rectangle((x, 1340, x + 48, 1388), fill=color)
        text(draw, (x + 68, 1364), label, 40, anchor="lm")
    text(draw, (2070, 95), "(b)", 46, True)
    text(draw, (2730, 100), "Observed clearing behavior", 52, True, anchor="ma")
    x0, x1 = 2200, 3260
    draw.line((x0, 270, x1, 270), fill=INK, width=5)
    if frozen_confirmation:
        col_x = [2290, 2650, 2930, 3210]
        headers = ["Metric", "Fixed 0.050 min", "Zero", "Adaptive"]
        row_policies = policies
    else:
        col_x = [2380, 2760, 3120]
        headers = ["Metric", "Fixed 2.1", "Adaptive"]
        row_policies = ["layer11_refined", "layer12_adaptive"]
    header_size = 30 if frozen_confirmation else 38
    for x, header in zip(col_x, headers):
        text(draw, (x, 330), header, header_size, True, anchor="mm")
    windows = [value(p, "mean_batch_window_min") for p in row_policies]
    sizes = [value(p, "mean_batch_size") for p in row_policies]
    rows = [("Realized window (min)", windows), ("Batch size (requests)", sizes)]
    for idx, (label, row_values) in enumerate(rows):
        y = 470 + idx * 245
        draw.line((x0, y + 115, x1, y + 115), fill=GRID, width=2)
        text(draw, (col_x[0], y), label, 36, True, anchor="mm")
        for x, cell_value in zip(col_x[1:], row_values):
            text(draw, (x, y), f"{cell_value:.3f}", 40, anchor="mm")
    draw.line((x0, 830, x1, 830), fill=INK, width=5)
    text(draw, (2730, 1020), "Window: min; batch size: requests.", 38, fill=MUTED, anchor="ma")
    save_image(image, out)


def create_ablation_figure_v2(ablation: dict, out: Path) -> None:
    labels, tons, hold = [], [], []
    for name, summary in ablation["summaries"].items():
        if name == "full":
            continue
        labels.append(name.replace("no_", "Without ").replace("_", " ").title().replace("Soc", "SOC"))
        tons.append(summary["paired_vs_full"]["total_tons"])
        hold.append(summary["paired_vs_full"]["dispatch_hold_min"])
    image = Image.new("RGB", (3400, 1540), "white"); draw = ImageDraw.Draw(image)
    for panel, (data, title, xlabel, color) in enumerate([
        (tons, "Throughput effect", "Difference from full adaptive policy (t)", "#2F6B9A"),
        (hold, "Dispatch-hold effect", "Difference from full adaptive policy (truck-min)", "#D9772D")]):
        left = panel * 1700; box = (left + 430, 235, left + 1590, 1235)
        means = [d["mean"] for d in data]; lows = [d["ci95_low"] for d in data]; highs = [d["ci95_high"] for d in data]
        lo, hi = min(lows + [0]), max(highs + [0]); pad = (hi - lo or 1) * 0.09; lo -= pad; hi += pad
        axis(draw, box); xzero = _linear(0.0, lo, hi, box[0], box[2])
        draw.line((xzero, box[1], xzero, box[3]), fill="#59636B", width=4); x_ticks(draw, box, lo, hi)
        draw.rectangle((xzero - 95, box[3] + 12, xzero + 95, box[3] + 64), fill="white")
        text(draw, (xzero, box[3] + 22), "0", 37, True, fill="#59636B", anchor="ma")
        text(draw, (left + 110, 92), f"({chr(97 + panel)})", 46, True)
        text(draw, (left + 1010, 100), title, 52, True, anchor="ma")
        for idx, (label, m, low, high) in enumerate(zip(labels, means, lows, highs)):
            y = 385 + idx * 205
            xl, xh, xm = (_linear(v, lo, hi, box[0], box[2]) for v in (low, high, m))
            draw.line((xl, y, xh, y), fill=color, width=7)
            draw.line((xl, y - 18, xl, y + 18), fill=color, width=4); draw.line((xh, y - 18, xh, y + 18), fill=color, width=4)
            draw.ellipse((xm - 13, y - 13, xm + 13, y + 13), fill=color)
            if panel == 0:
                words = (label
                         .replace("Without Resource Pressure", "Without Resource\nPressure")
                         .replace("Without Endgame Shrink", "Without Endgame\nShrink")
                         .split("\n"))
                for line_idx, line in enumerate(words):
                    text(draw, (left + 405, y + (line_idx - (len(words)-1)/2) * 48), line, 40, anchor="rm")
        text(draw, (left + 1010, 1340), xlabel, 41, anchor="ma")
    save_image(image, out)


def create_active_main_result_figure_with_weak_baselines(
    active: dict,
    weak: dict,
    out: Path,
) -> None:
    """Figure 4 with an explicit non-MCF versus MCF method hierarchy."""

    image = Image.new("RGB", (3600, 2400), "white")
    draw = ImageDraw.Draw(image)
    active_runs = active["runs"]
    weak_runs = [row for row in weak["runs"] if row["mode"] == "common_safety"]
    policies = [
        ("Basic rule", "basic_rule", "weak", "#8A949D", "square"),
        ("Greedy dispatch", "greedy_dispatch", "weak", TEAL, "square"),
        ("Zero-wait MCF", "zero_wait", "active", "#5A9B91", "circle"),
        ("Fixed 0.050-min MCF", "fixed_0p050", "active", "#2F6B9A", "circle"),
        ("Analytical SS-AMBC", "adaptive_analytic", "active", "#7C8792", "circle"),
        ("Learned SS-AMBC", "adaptive_learned_active", "active", "#D9772D", "circle"),
    ]

    def production_stat(policy: str, source: str) -> dict[str, float]:
        if source == "weak":
            return weak_summary(weak, policy)["total_tons"]
        return mean_ci95_values([
            float(row["kpi"]["total_tons"])
            for row in active_runs if row["policy"] == policy
        ])

    text(draw, (90, 82), "(a)", 48, True)
    text(draw, (1800, 92), "Production across the method hierarchy", 54, True, anchor="ma")
    stats = [production_stat(policy, source) for _label, policy, source, _color, _shape in policies]
    xlo = math.floor((min(item["ci95_low"] for item in stats) - 800) / 5000) * 5000
    xhi = math.ceil((max(item["ci95_high"] for item in stats) + 800) / 5000) * 5000
    box = (920, 230, 3450, 1370)
    axis(draw, box)
    x_ticks(draw, box, xlo, xhi, divisions=6, label_size=42)
    row_y = [345, 515, 760, 930, 1100, 1270]
    draw.rectangle((70, 255, 3470, 600), outline="#C8CED4", width=3)
    draw.rectangle((70, 670, 3470, 1355), outline="#C8CED4", width=3)
    text(draw, (105, 285), "Non-MCF rule-based references", 42, True, fill=MUTED)
    text(draw, (105, 700), "Centralized MCF family", 42, True, fill=MUTED)
    for (label, _policy, _source, color, shape), stat, y in zip(policies, stats, row_y):
        draw.line((box[0], y, box[2], y), fill=GRID, width=2)
        low = _linear(stat["ci95_low"], xlo, xhi, box[0], box[2])
        high = _linear(stat["ci95_high"], xlo, xhi, box[0], box[2])
        center = _linear(stat["mean"], xlo, xhi, box[0], box[2])
        draw.line((low, y, high, y), fill=color, width=9)
        draw.line((low, y - 18, low, y + 18), fill=color, width=4)
        draw.line((high, y - 18, high, y + 18), fill=color, width=4)
        if shape == "square":
            draw.rectangle((center - 17, y - 17, center + 17, y + 17), fill=color)
        else:
            draw.ellipse((center - 18, y - 18, center + 18, y + 18), fill=color)
        text(draw, (box[0] - 38, y), label, 42, True, anchor="rm")
        text(draw, (center, y - 38), f"{stat['mean']:,.0f} t", 42, True,
             fill=color, anchor="ms")
    text(draw, ((box[0] + box[2]) / 2, 1490),
         "Mean transported tonnage per shift (95% CI)", 43, anchor="ma")

    learned_by_seed = {
        int(row["seed"]): float(row["kpi"]["total_tons"])
        for row in active_runs if row["policy"] == "adaptive_learned_active"
    }
    weak_by_policy = {
        policy: {
            int(row["seed"]): float(row["kpi"]["total_tons"])
            for row in weak_runs if row["policy"] == policy
        }
        for policy in ("basic_rule", "greedy_dispatch")
    }

    text(draw, (90, 1600), "(b)", 48, True)
    text(draw, (910, 1605), "Learned SS-AMBC versus non-MCF", 50, True, anchor="ma")
    weak_comparisons = [
        ("Learned - Basic rule", "basic_rule", "#8A949D"),
        ("Learned - Greedy", "greedy_dispatch", TEAL),
    ]
    weak_stats = []
    for label, policy, color in weak_comparisons:
        values = [
            learned_by_seed[seed] - weak_by_policy[policy][seed]
            for seed in sorted(learned_by_seed)
        ]
        weak_stats.append((label, mean_ci95_values(values), color))

    text(draw, (1840, 1600), "(c)", 48, True)
    text(draw, (2750, 1605), "Learned SS-AMBC within the MCF family", 50, True, anchor="ma")
    strong_stats = [
        ("Learned - fixed 0.050", active["paired_comparisons"]["learned_active_minus_fixed_0p050"]["total_tons"], PURPLE),
        ("Learned - zero wait", active["paired_comparisons"]["learned_active_minus_zero_wait"]["total_tons"], TEAL),
        ("Learned - analytical", active["paired_comparisons"]["learned_active_minus_analytic"]["total_tons"], "#D9772D"),
    ]

    def comparison_panel(
        panel_stats: list[tuple[str, dict[str, float], str]],
        box: tuple[int, int, int, int],
    ) -> None:
        lo = min([0.0] + [item[1]["ci95_low"] for item in panel_stats])
        hi = max([0.0] + [item[1]["ci95_high"] for item in panel_stats])
        pad = (hi - lo or 1.0) * 0.08
        lo -= pad; hi += pad
        axis(draw, box)
        x_ticks(draw, box, lo, hi, divisions=4, label_size=42)
        zero = _linear(0.0, lo, hi, box[0], box[2])
        draw.line((zero, box[1], zero, box[3]), fill="#69737C", width=4)
        spacing = (box[3] - box[1]) / (len(panel_stats) + 1)
        for idx, (label, stat, color) in enumerate(panel_stats, start=1):
            y = box[1] + spacing * idx
            low = _linear(stat["ci95_low"], lo, hi, box[0], box[2])
            high = _linear(stat["ci95_high"], lo, hi, box[0], box[2])
            center = _linear(stat["mean"], lo, hi, box[0], box[2])
            text(draw, (box[0] - 30, y), label, 42, True, anchor="rm")
            draw.line((low, y, high, y), fill=color, width=10)
            draw.line((low, y - 20, low, y + 20), fill=color, width=4)
            draw.line((high, y - 20, high, y + 20), fill=color, width=4)
            draw.ellipse((center - 17, y - 17, center + 17, y + 17), fill=color)
            text(draw, (center, y - 40),
                 f"{stat['mean']:+,.0f} [{stat['ci95_low']:,.0f}, {stat['ci95_high']:,.0f}]",
                 42, True, fill=color, anchor="ms")

    comparison_panel(weak_stats, (560, 1735, 1725, 2180))
    comparison_panel(strong_stats, (2440, 1735, 3500, 2180))
    text(draw, (1800, 2315),
         "Paired differences in t per shift; positive values favor Learned SS-AMBC. Safety outcomes are reported separately.",
         42, fill=MUTED, anchor="ma")
    save_image(image, out)


def create_active_main_result_figure(active: dict, out: Path, weak: dict | None = None) -> None:
    """Figure 4 extension for the behaviorally active learned policy."""
    if weak is not None:
        create_active_main_result_figure_with_weak_baselines(active, weak, out)
        return
    image = Image.new("RGB", (3600, 1700), "white")
    draw = ImageDraw.Draw(image)
    summaries = active["summaries"]
    runs = active["runs"]
    policies = [
        ("Fixed 0.050 min", "fixed_0p050", "#2F6B9A"),
        ("Zero wait", "zero_wait", TEAL),
        ("Analytical SS-AMBC", "adaptive_analytic", "#7C8792"),
        ("Learned SS-AMBC", "adaptive_learned_active", "#D9772D"),
    ]

    text(draw, (90, 92), "(a)", 48, True)
    text(draw, (880, 100), "Independent-test production", 54, True, anchor="ma")
    means = [summaries[policy]["total_tons_mean"] for _label, policy, _color in policies]
    xlo = math.floor((min(means) - 600) / 500) * 500
    xhi = math.ceil((max(means) + 600) / 500) * 500
    box = (650, 245, 1690, 1280)
    axis(draw, box)
    x_ticks(draw, box, xlo, xhi, label_size=42)
    for idx, (label, policy, color) in enumerate(policies):
        y = 390 + idx * 250
        draw.line((box[0], y, box[2], y), fill=GRID, width=2)
        value = summaries[policy]["total_tons_mean"]
        x = _linear(value, xlo, xhi, box[0], box[2])
        draw.ellipse((x - 19, y - 19, x + 19, y + 19), fill=color)
        text(draw, (box[0] - 32, y), label, 43, True, anchor="rm")
        text(draw, (x, y - 45), f"{value:,.0f} t", 42, True,
             fill=color, anchor="ms")
    text(draw, ((box[0] + box[2]) / 2, 1435),
         "Mean transported tonnage per shift", 44, anchor="ma")

    text(draw, (1840, 92), "(b)", 48, True)
    text(draw, (2730, 100), "Learned-policy paired differences", 54, True, anchor="ma")
    comparisons = [
        ("Learned - fixed 0.050 min", "fixed_0p050",
         "learned_active_minus_fixed_0p050", PURPLE),
        ("Learned - zero wait", "zero_wait",
         "learned_active_minus_zero_wait", TEAL),
        ("Learned - analytical", "adaptive_analytic",
         "learned_active_minus_analytic", "#D9772D"),
    ]
    learned_by_seed = {
        row["seed"]: row["kpi"]["total_tons"]
        for row in runs if row["policy"] == "adaptive_learned_active"
    }
    point_values = {}
    all_values = []
    for _label, policy, key, _color in comparisons:
        other = {
            row["seed"]: row["kpi"]["total_tons"]
            for row in runs if row["policy"] == policy
        }
        values = [learned_by_seed[seed] - other[seed] for seed in sorted(learned_by_seed)]
        point_values[key] = values
        stat = active["paired_comparisons"][key]["total_tons"]
        all_values.extend(values + [stat["ci95_low"], stat["ci95_high"]])
    xlo = math.floor((min(all_values) - 150) / 500) * 500
    xhi = math.ceil((max(all_values) + 150) / 500) * 500
    box = (2410, 245, 3480, 1280)
    axis(draw, box)
    x_ticks(draw, box, xlo, xhi, label_size=42)
    zero_x = _linear(0.0, xlo, xhi, box[0], box[2])
    draw.line((zero_x, box[1], zero_x, box[3]), fill="#69737C", width=4)
    for idx, (label, _policy, key, color) in enumerate(comparisons):
        y = 425 + idx * 340
        text(draw, (box[0] - 34, y), label, 42, True, anchor="rm")
        for point_idx, value in enumerate(point_values[key]):
            x = _linear(value, xlo, xhi, box[0], box[2])
            jitter = ((point_idx % 5) - 2) * 12
            draw.ellipse((x - 9, y + jitter - 9, x + 9, y + jitter + 9), fill="#A7AFB6")
        stat = active["paired_comparisons"][key]["total_tons"]
        low = _linear(stat["ci95_low"], xlo, xhi, box[0], box[2])
        high = _linear(stat["ci95_high"], xlo, xhi, box[0], box[2])
        center = _linear(stat["mean"], xlo, xhi, box[0], box[2])
        draw.line((low, y, high, y), fill=color, width=11)
        draw.line((low, y - 24, low, y + 24), fill=color, width=5)
        draw.line((high, y - 24, high, y + 24), fill=color, width=5)
        draw.ellipse((center - 19, y - 19, center + 19, y + 19), fill=color)
        text(draw, (center, y - 52),
             f"{stat['mean']:+,.0f} [{stat['ci95_low']:,.0f}, {stat['ci95_high']:,.0f}] t",
             42, True, fill=color, anchor="ms")
    text(draw, ((box[0] + box[2]) / 2, 1435),
         "Difference per shift (t); positive values favor learned clearing",
         43, anchor="ma")
    text(draw, (2730, 1555),
         "20 independent paired seeds; all policies passed safety and time audits",
         42, fill=MUTED, anchor="ma")
    save_image(image, out)


def create_seedwise_paired_tradeoff_figure(active: dict, out: Path) -> None:
    """Show the 20 paired learned-minus-fixed outcomes without aggregation loss."""

    image = Image.new("RGB", (3600, 2100), "white")
    draw = ImageDraw.Draw(image)
    runs = active["runs"]
    learned = {
        int(row["seed"]): row["kpi"]
        for row in runs if row["policy"] == "adaptive_learned_active"
    }
    fixed = {
        int(row["seed"]): row["kpi"]
        for row in runs if row["policy"] == "fixed_0p050"
    }
    seeds = sorted(set(learned) & set(fixed))
    metrics = [
        ("total_tons", "Transported tonnage", "Learned - fixed (t per shift)", PURPLE),
        ("batch_count", "Clearing epochs", "Learned - fixed (epochs per shift)", TEAL),
        ("decision_time_total_ms", "Cumulative decision time", "Learned - fixed (ms per shift)", "#D9772D"),
    ]

    text(draw, (1800, 78), "Seed-wise paired differences: Learned SS-AMBC versus fixed 0.050-min MCF",
         56, True, anchor="ma")
    panel_width = 1200
    for panel, (metric, title, ylabel, color) in enumerate(metrics):
        left = panel * panel_width
        values = [float(learned[seed][metric]) - float(fixed[seed][metric]) for seed in seeds]
        stat = active["paired_comparisons"][
            "learned_active_minus_fixed_0p050"
        ][metric]
        lo = min(values + [0.0, stat["ci95_low"]])
        hi = max(values + [0.0, stat["ci95_high"]])
        pad = (hi - lo or 1.0) * 0.12
        lo -= pad
        hi += pad
        box = (left + 205, 310, left + 1135, 1660)
        axis(draw, box)
        for tick_index in range(6):
            tick_value = lo + (hi - lo) * tick_index / 5
            tick_y = _linear(tick_value, lo, hi, box[3], box[1])
            if tick_index:
                draw.line((box[0], tick_y, box[2], tick_y), fill=GRID, width=2)
            draw.line((box[0] - 10, tick_y, box[0], tick_y), fill="#7A858F", width=2)
            text(draw, (box[0] - 18, tick_y), f"{tick_value:,.0f}", 38,
                 fill=MUTED, anchor="rm")
        zero_y = _linear(0.0, lo, hi, box[3], box[1])
        draw.line((box[0], zero_y, box[2], zero_y), fill="#69737C", width=4)
        text(draw, (left + 70, 185), f"({chr(97 + panel)})", 48, True)
        text(draw, ((box[0] + box[2]) / 2, 195), title, 50, True, anchor="ma")
        text(draw, ((box[0] + box[2]) / 2, 255), ylabel, 39,
             fill=MUTED, anchor="ma")
        for index, (seed, value) in enumerate(zip(seeds, values), start=1):
            x = _linear(index, 1, len(seeds), box[0], box[2])
            y = _linear(value, lo, hi, box[3], box[1])
            if index > 1:
                prev_x = _linear(index - 1, 1, len(seeds), box[0], box[2])
                prev_y = _linear(values[index - 2], lo, hi, box[3], box[1])
                draw.line((prev_x, prev_y, x, y), fill="#C9CED3", width=4)
            draw.ellipse((x - 12, y - 12, x + 12, y + 12), fill=color)
            if index in (1, 5, 10, 15, 20):
                text(draw, (x, box[3] + 26), str(index), 38, anchor="ma")
        mean_y = _linear(stat["mean"], lo, hi, box[3], box[1])
        ci_low_y = _linear(stat["ci95_low"], lo, hi, box[3], box[1])
        ci_high_y = _linear(stat["ci95_high"], lo, hi, box[3], box[1])
        draw.rectangle((box[0], min(ci_low_y, ci_high_y), box[2], max(ci_low_y, ci_high_y)),
                       outline=color, width=3)
        draw.line((box[0], mean_y, box[2], mean_y), fill=color, width=6)
        text(draw, ((box[0] + box[2]) / 2, 1765), "Paired-seed index", 41, anchor="ma")
        text(draw, ((box[0] + box[2]) / 2, 1875),
             f"Mean {stat['mean']:+,.1f}; 95% CI [{stat['ci95_low']:+,.1f}, {stat['ci95_high']:+,.1f}]",
             41, True, fill=color, anchor="ma")
    text(draw, (1800, 2020),
         "Points are common-random-number pairs; the horizontal colored line is the mean and the outlined band is its paired-t 95% CI.",
         40, fill=MUTED, anchor="ma")
    save_image(image, out)


def create_capacity_confirmation_figure(capacity: dict, out: Path) -> None:
    """Summarize the available paired capacity-confirmation cells."""

    image = Image.new("RGB", (3600, 2000), "white")
    draw = ImageDraw.Draw(image)
    cells = sorted({
        (int(row["fleet_size"]), int(row["packs_per_station"]))
        for row in capacity["summaries"] if row["profile"] == "nominal"
    })
    labels = [f"{fleet}/{packs}" for fleet, packs in cells]
    summaries = {
        (int(row["fleet_size"]), int(row["packs_per_station"]), row["policy"]): row
        for row in capacity["summaries"] if row["profile"] == "nominal"
    }
    paired = {
        (int(row["fleet_size"]), int(row["packs_per_station"])): row
        for row in capacity["paired_comparisons"] if row["profile"] == "nominal"
    }
    learned_runs = {
        (int(row["fleet_size"]), int(row["packs_per_station"]), int(row["seed"])):
            float(row["kpi"]["total_tons"])
        for row in capacity["runs"] if row["profile"] == "nominal" and row["policy"] == "learned_active"
    }
    fixed_runs = {
        (int(row["fleet_size"]), int(row["packs_per_station"]), int(row["seed"])):
            float(row["kpi"]["total_tons"])
        for row in capacity["runs"] if row["profile"] == "nominal" and row["policy"] == "fixed_0p050"
    }

    text(draw, (1800, 72), "Twenty-seed capacity confirmation", 58, True, anchor="ma")
    text(draw, (95, 155), "(a)", 48, True)
    text(draw, (900, 165), "Mean transported tonnage", 52, True, anchor="ma")
    text(draw, (900, 235), "Mean and 95% CI (kt per shift)", 40, fill=MUTED, anchor="ma")
    box = (260, 350, 1720, 1540)
    ylo, yhi = 214500.0, 218000.0
    axis(draw, box)
    for tick_index in range(8):
        value = ylo + (yhi - ylo) * tick_index / 7
        y = _linear(value, ylo, yhi, box[3], box[1])
        draw.line((box[0], y, box[2], y), fill=GRID, width=2)
        text(draw, (box[0] - 22, y), f"{value/1000:.1f}", 39, fill=MUTED, anchor="rm")
    colors = {"fixed_0p050": "#2F6B9A", "learned_active": "#D9772D"}
    offsets = {"fixed_0p050": -34, "learned_active": 34}
    for index, cell in enumerate(cells):
        center_x = _linear(index, 0, len(cells) - 1, box[0] + 120, box[2] - 120)
        text(draw, (center_x, box[3] + 28), labels[index], 42, True, anchor="ma")
        for policy in ("fixed_0p050", "learned_active"):
            row = summaries[cell + (policy,)]
            stat = row["total_tons_ci95"]
            x = center_x + offsets[policy]
            low = _linear(stat["ci95_low"], ylo, yhi, box[3], box[1])
            high = _linear(stat["ci95_high"], ylo, yhi, box[3], box[1])
            mean_y = _linear(stat["mean"], ylo, yhi, box[3], box[1])
            draw.line((x, low, x, high), fill=colors[policy], width=7)
            draw.line((x - 16, low, x + 16, low), fill=colors[policy], width=4)
            draw.line((x - 16, high, x + 16, high), fill=colors[policy], width=4)
            draw.ellipse((x - 15, mean_y - 15, x + 15, mean_y + 15), fill=colors[policy])
    text(draw, ((box[0] + box[2]) / 2, 1695), "Fleet size / packs per station", 42, anchor="ma")
    draw.line((500, 1810, 590, 1810), fill=colors["fixed_0p050"], width=8)
    text(draw, (610, 1810), "Fixed 0.050-min MCF", 40, anchor="lm")
    draw.line((1030, 1810, 1120, 1810), fill=colors["learned_active"], width=8)
    text(draw, (1140, 1810), "Learned SS-AMBC", 40, anchor="lm")

    text(draw, (1880, 155), "(b)", 48, True)
    text(draw, (2780, 165), "Seed-wise learned-minus-fixed throughput", 52, True, anchor="ma")
    text(draw, (2780, 235), "Learned - fixed (t per shift)", 40, fill=MUTED, anchor="ma")
    box = (2260, 350, 3500, 1540)
    all_deltas = []
    cell_deltas: list[list[float]] = []
    for fleet, packs in cells:
        seeds = sorted(
            seed for f, p, seed in learned_runs if f == fleet and p == packs
        )
        values = [
            learned_runs[(fleet, packs, seed)] - fixed_runs[(fleet, packs, seed)]
            for seed in seeds
        ]
        cell_deltas.append(values)
        all_deltas.extend(values)
    ylo = math.floor((min(all_deltas) - 100) / 500) * 500
    yhi = math.ceil((max(all_deltas) + 100) / 500) * 500
    axis(draw, box)
    for tick_index in range(7):
        value = ylo + (yhi - ylo) * tick_index / 6
        y = _linear(value, ylo, yhi, box[3], box[1])
        draw.line((box[0], y, box[2], y), fill=GRID, width=2)
        text(draw, (box[0] - 20, y), f"{value:,.0f}", 39, fill=MUTED, anchor="rm")
    zero_y = _linear(0.0, ylo, yhi, box[3], box[1])
    draw.line((box[0], zero_y, box[2], zero_y), fill="#65707A", width=5)
    for index, (cell, values) in enumerate(zip(cells, cell_deltas)):
        center_x = _linear(index, 0, len(cells) - 1, box[0] + 110, box[2] - 110)
        for point_index, value in enumerate(values):
            x = center_x + ((point_index % 5) - 2) * 10
            y = _linear(value, ylo, yhi, box[3], box[1])
            draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill="#AAB1B8")
        stat = paired[cell]["total_tons"]
        low = _linear(stat["ci95_low"], ylo, yhi, box[3], box[1])
        high = _linear(stat["ci95_high"], ylo, yhi, box[3], box[1])
        mean_y = _linear(stat["mean"], ylo, yhi, box[3], box[1])
        draw.line((center_x, low, center_x, high), fill=PURPLE, width=10)
        draw.line((center_x - 25, low, center_x + 25, low), fill=PURPLE, width=5)
        draw.line((center_x - 25, high, center_x + 25, high), fill=PURPLE, width=5)
        draw.ellipse((center_x - 16, mean_y - 16, center_x + 16, mean_y + 16), fill=PURPLE)
        text(draw, (center_x, box[3] + 28), labels[index], 42, True, anchor="ma")
        fixed_summary = summaries[cell + ("fixed_0p050",)]
        learned_summary = summaries[cell + ("learned_active",)]
        safety_notes = []
        if not fixed_summary["all_safe"]:
            safety_notes.append(
                f"Fixed: {fixed_summary['unsafe_run_count']}/{fixed_summary['run_count']} unsafe"
            )
        if not learned_summary["all_safe"]:
            safety_notes.append(
                f"Learned: {learned_summary['unsafe_run_count']}/{learned_summary['run_count']} unsafe"
            )
        if safety_notes:
            text(draw, (center_x, box[3] + 88), "; ".join(safety_notes), 32, True,
                 fill="#B23A3A", anchor="ma")
    text(draw, ((box[0] + box[2]) / 2, 1695), "Fleet size / packs per station", 42, anchor="ma")
    text(draw, (2780, 1835),
         "Gray points are paired seeds; purple markers show the paired mean",
         38, fill=MUTED, anchor="ma")
    text(draw, (2780, 1890),
         "and Student-t 95% CI. Positive values favor Learned SS-AMBC.",
         38, fill=MUTED, anchor="ma")
    save_image(image, out)


def write_capacity_confirmation_csv(capacity: dict, out: Path) -> None:
    paired = {
        (int(row["fleet_size"]), int(row["packs_per_station"])): row
        for row in capacity["paired_comparisons"] if row["profile"] == "nominal"
    }
    summaries = {
        (int(row["fleet_size"]), int(row["packs_per_station"]), row["policy"]): row
        for row in capacity["summaries"] if row["profile"] == "nominal"
    }
    with out.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "fleet_size", "packs_per_station", "policy", "n", "mean_tons",
            "tons_ci95_low", "tons_ci95_high", "mean_batches", "mean_decision_ms",
            "all_safe", "unsafe_runs", "all_audits_passed", "paired_delta_tons_mean",
            "paired_delta_tons_ci95_low", "paired_delta_tons_ci95_high",
        ])
        cells = sorted({
            (int(row["fleet_size"]), int(row["packs_per_station"]))
            for row in capacity["summaries"] if row["profile"] == "nominal"
        })
        for fleet, packs in cells:
            contrast = paired[(fleet, packs)]["total_tons"]
            for policy in ("fixed_0p050", "learned_active"):
                row = summaries[(fleet, packs, policy)]
                ci = row["total_tons_ci95"]
                writer.writerow([
                    fleet, packs, policy, row["run_count"], row["total_tons_mean"],
                    ci["ci95_low"], ci["ci95_high"], row["batch_count_mean"],
                    row["decision_time_total_ms_mean"], row["all_safe"],
                    row["unsafe_run_count"], row["all_audits_passed"],
                    contrast["mean"], contrast["ci95_low"], contrast["ci95_high"],
                ])


def capacity_active_view(capacity: dict, fleet: int = 100, packs: int = 5) -> dict:
    """Adapt one capacity cell to the locked active-confirmation figure schema."""

    runs = []
    for row in capacity["runs"]:
        if (
            row["profile"] == "nominal"
            and int(row["fleet_size"]) == fleet
            and int(row["packs_per_station"]) == packs
        ):
            copied = dict(row)
            if copied["policy"] == "learned_active":
                copied["policy"] = "adaptive_learned_active"
            runs.append(copied)
    contrast = next(
        row for row in capacity["paired_comparisons"]
        if row["profile"] == "nominal"
        and int(row["fleet_size"]) == fleet
        and int(row["packs_per_station"]) == packs
    )
    return {
        "runs": runs,
        "paired_comparisons": {
            "learned_active_minus_fixed_0p050": contrast,
        },
    }


def active_tradeoff_view(active: dict) -> dict:
    """Adapt the active-confirmation schema to the learned trade-off figure."""

    summaries = dict(active["summaries"])
    summaries["adaptive_learned"] = summaries["adaptive_learned_active"]
    paired = active["paired_comparisons"]
    runs = []
    for row in active["runs"]:
        copied = dict(row)
        if copied["policy"] == "adaptive_learned_active":
            copied["policy"] = "adaptive_learned"
        runs.append(copied)
    return {
        "final_summaries": summaries,
        "final_paired_comparisons": {
            "learned_minus_fixed_0p050": paired["learned_active_minus_fixed_0p050"],
            "learned_minus_zero_wait": paired["learned_active_minus_zero_wait"],
            "learned_minus_analytic": paired["learned_active_minus_analytic"],
        },
        "final_runs": runs,
    }


def create_capacity_main_result_figure(capacity: dict, out: Path) -> None:
    """Direct 100/5 confirmation of throughput and computation trade-offs."""

    image = Image.new("RGB", (3600, 1900), "white")
    draw = ImageDraw.Draw(image)
    cell = (100, 5)
    summaries = {
        row["policy"]: row for row in capacity["summaries"]
        if row["profile"] == "nominal"
        and int(row["fleet_size"]) == cell[0]
        and int(row["packs_per_station"]) == cell[1]
    }
    contrast = next(
        row for row in capacity["paired_comparisons"]
        if row["profile"] == "nominal"
        and int(row["fleet_size"]) == cell[0]
        and int(row["packs_per_station"]) == cell[1]
    )
    fixed_runs = {
        int(row["seed"]): row["kpi"] for row in capacity["runs"]
        if row["profile"] == "nominal" and int(row["fleet_size"]) == 100
        and int(row["packs_per_station"]) == 5 and row["policy"] == "fixed_0p050"
    }
    learned_runs = {
        int(row["seed"]): row["kpi"] for row in capacity["runs"]
        if row["profile"] == "nominal" and int(row["fleet_size"]) == 100
        and int(row["packs_per_station"]) == 5 and row["policy"] == "learned_active"
    }
    seeds = sorted(set(fixed_runs) & set(learned_runs))

    text(draw, (1800, 70), "Independent 100-truck confirmation", 58, True, anchor="ma")
    text(draw, (1800, 140), "Five full-battery packs per station; 20 paired seeds", 41,
         fill=MUTED, anchor="ma")

    # (a) Mean throughput and marginal confidence intervals.
    text(draw, (80, 230), "(a)", 48, True)
    text(draw, (760, 240), "Mean transported tonnage", 51, True, anchor="ma")
    box = (560, 420, 1340, 1400)
    xlo, xhi = 214500.0, 217300.0
    axis(draw, box)
    x_ticks(draw, box, xlo, xhi, divisions=4, label_size=40)
    policies = [
        ("Fixed 0.050-min MCF", "fixed_0p050", "#2F6B9A"),
        ("Learned SS-AMBC", "learned_active", "#D9772D"),
    ]
    for index, (label, policy, color) in enumerate(policies):
        y = 690 + index * 430
        stat = summaries[policy]["total_tons_ci95"]
        low = _linear(stat["ci95_low"], xlo, xhi, box[0], box[2])
        high = _linear(stat["ci95_high"], xlo, xhi, box[0], box[2])
        center = _linear(stat["mean"], xlo, xhi, box[0], box[2])
        draw.line((box[0], y, box[2], y), fill=GRID, width=2)
        draw.line((low, y, high, y), fill=color, width=10)
        draw.line((low, y - 22, low, y + 22), fill=color, width=5)
        draw.line((high, y - 22, high, y + 22), fill=color, width=5)
        draw.ellipse((center - 19, y - 19, center + 19, y + 19), fill=color)
        text(draw, (box[0] - 35, y), label, 40, True, anchor="rm")
        text(draw, (center, y - 48), f"{stat['mean']:,.0f} t", 42, True,
             fill=color, anchor="ms")
    text(draw, ((box[0] + box[2]) / 2, 1540), "Tonnage per shift (95% CI)", 42, anchor="ma")

    # (b) Every paired throughput difference.
    text(draw, (1450, 230), "(b)", 48, True)
    text(draw, (2110, 240), "Seed-wise paired throughput difference", 51, True, anchor="ma")
    values = [
        float(learned_runs[seed]["total_tons"]) - float(fixed_runs[seed]["total_tons"])
        for seed in seeds
    ]
    stat = contrast["total_tons"]
    xlo = math.floor((min(values) - 150) / 500) * 500
    xhi = math.ceil((max(values) + 150) / 500) * 500
    box = (1600, 420, 2580, 1400)
    axis(draw, box)
    x_ticks(draw, box, xlo, xhi, divisions=5, label_size=40)
    zero = _linear(0.0, xlo, xhi, box[0], box[2])
    draw.line((zero, box[1], zero, box[3]), fill="#69737C", width=4)
    y = 930
    for index, value in enumerate(values):
        x = _linear(value, xlo, xhi, box[0], box[2])
        jitter = ((index % 5) - 2) * 28
        draw.ellipse((x - 10, y + jitter - 10, x + 10, y + jitter + 10), fill="#A7AFB6")
    low = _linear(stat["ci95_low"], xlo, xhi, box[0], box[2])
    high = _linear(stat["ci95_high"], xlo, xhi, box[0], box[2])
    center = _linear(stat["mean"], xlo, xhi, box[0], box[2])
    draw.line((low, y, high, y), fill=PURPLE, width=12)
    draw.line((low, y - 28, low, y + 28), fill=PURPLE, width=5)
    draw.line((high, y - 28, high, y + 28), fill=PURPLE, width=5)
    draw.ellipse((center - 20, y - 20, center + 20, y + 20), fill=PURPLE)
    text(draw, (center, y - 85),
         f"{stat['mean']:+,.0f} [{stat['ci95_low']:+,.0f}, {stat['ci95_high']:+,.0f}] t",
         43, True, fill=PURPLE, anchor="ms")
    text(draw, ((box[0] + box[2]) / 2, 1540),
         "Learned - fixed (t per shift)", 42, anchor="ma")

    # (c) Relative computation footprint.
    text(draw, (2700, 230), "(c)", 48, True)
    text(draw, (3140, 240), "Computation footprint", 51, True, anchor="ma")
    box = (2940, 420, 3500, 1400)
    axis(draw, box)
    xlo, xhi = 55.0, 110.0
    x_ticks(draw, box, xlo, xhi, divisions=5, label_size=39)
    draw.line((_linear(100, xlo, xhi, box[0], box[2]), box[1],
               _linear(100, xlo, xhi, box[0], box[2]), box[3]), fill="#69737C", width=4)
    fixed = summaries["fixed_0p050"]
    learned = summaries["learned_active"]
    ratios = [
        ("Clearing epochs", 100 * learned["batch_count_mean"] / fixed["batch_count_mean"], "#2F6B9A"),
        ("Cumulative decision time", 100 * learned["decision_time_total_ms_mean"] / fixed["decision_time_total_ms_mean"], "#D9772D"),
        ("Measured wall time", 100 * learned["elapsed_sec_mean"] / fixed["elapsed_sec_mean"], TEAL),
    ]
    for index, (label, value, color) in enumerate(ratios):
        y = 650 + index * 300
        x = _linear(value, xlo, xhi, box[0], box[2])
        draw.line((box[0], y, box[2], y), fill=GRID, width=2)
        draw.ellipse((x - 17, y - 17, x + 17, y + 17), fill=color)
        text(draw, (box[0] - 25, y), label, 40, True, anchor="rm")
        text(draw, (x + 24, y), f"{value:.1f}", 40, True, fill=color, anchor="lm")
    text(draw, ((box[0] + box[2]) / 2, 1525), "Fixed MCF = 100", 39, True, anchor="ma")
    text(draw, ((box[0] + box[2]) / 2, 1580), "Lower uses less computation", 37, anchor="ma")

    text(draw, (1800, 1765),
         "Learned SS-AMBC increased mean throughput by 390 t (+0.181%), while using 34.4% fewer clearing epochs; the throughput CI includes zero.",
         42, True, fill=INK, anchor="ma")
    text(draw, (1800, 1830),
         "All 40 policy runs at 100/5 passed the configured safety and independent time audits.",
         40, fill=MUTED, anchor="ma")
    save_image(image, out)


def create_capacity_waiting_figure(capacity: dict, out: Path) -> None:
    """Waiting decomposition and clearing behavior for the confirmed 100/5 cell."""

    image = Image.new("RGB", (3600, 1900), "white")
    draw = ImageDraw.Draw(image)
    summaries = {
        row["policy"]: row for row in capacity["summaries"]
        if row["profile"] == "nominal" and int(row["fleet_size"]) == 100
        and int(row["packs_per_station"]) == 5
    }
    fixed = summaries["fixed_0p050"]
    learned = summaries["learned_active"]
    text(draw, (1800, 70), "Waiting and clearing behavior at 100 trucks / 5 packs per station",
         57, True, anchor="ma")

    # (a) Stacked waiting components.
    text(draw, (80, 185), "(a)", 48, True)
    text(draw, (940, 195), "Waiting-time decomposition", 52, True, anchor="ma")
    box = (250, 360, 1770, 1450)
    ymax = 40000.0
    axis(draw, box)
    y_ticks(draw, box, ymax, divisions=4)
    components = [
        ("load_queue_min_mean", "Loading queue", "#3E7FAE"),
        ("swap_queue_min_mean", "Swap queue", "#4D9D79"),
        ("dispatch_hold_min_mean", "Dispatch hold", "#D9772D"),
    ]
    for index, (label, row) in enumerate((("Fixed 0.050-min MCF", fixed), ("Learned SS-AMBC", learned))):
        x0 = 520 + index * 720
        x1 = x0 + 330
        bottom = box[3]
        for key, _component_label, color in components:
            value = float(row[key])
            height = (box[3] - box[1]) * value / ymax
            top = bottom - height
            draw.rectangle((x0, top, x1, bottom), fill=color)
            if value > 1000:
                text(draw, ((x0 + x1) / 2, (top + bottom) / 2), f"{value:,.0f}", 41,
                     True, fill="white", anchor="mm")
            bottom = top
        text(draw, ((x0 + x1) / 2, box[3] + 36), label, 42, True, anchor="ma")
        text(draw, ((x0 + x1) / 2, bottom - 35),
             f"Hold {row['dispatch_hold_min_mean']:.1f}", 37, True,
             fill="#D9772D", anchor="ms")
    legend_x = 410
    for _key, label, color in components:
        draw.rectangle((legend_x, 1640, legend_x + 40, 1680), fill=color)
        text(draw, (legend_x + 55, 1660), label, 39, anchor="lm")
        legend_x += 420

    # (b) Clearing and compute table.
    text(draw, (1900, 185), "(b)", 48, True)
    text(draw, (2780, 195), "Clearing and computation metrics", 52, True, anchor="ma")
    xcols = [2050, 2800, 3230, 3510]
    text(draw, (xcols[0], 390), "Metric", 42, True)
    text(draw, (xcols[1], 390), "Fixed", 42, True, anchor="ma")
    text(draw, (xcols[2], 390), "Learned", 42, True, anchor="ma")
    text(draw, (xcols[3], 390), "Change", 42, True, anchor="ra")
    draw.line((2020, 450, 3540, 450), fill=INK, width=5)
    table_rows = [
        ("Mean batch size", fixed["mean_batch_size_mean"], learned["mean_batch_size_mean"], "{:.2f}"),
        ("Mean window (min)", fixed["mean_batch_window_min_mean"], learned["mean_batch_window_min_mean"], "{:.3f}"),
        ("Clearing epochs", fixed["batch_count_mean"], learned["batch_count_mean"], "{:,.0f}"),
        ("Decision time (ms)", fixed["decision_time_total_ms_mean"], learned["decision_time_total_ms_mean"], "{:,.0f}"),
        ("p95 per epoch (ms)", fixed["decision_time_p95_ms_mean"], learned["decision_time_p95_ms_mean"], "{:.2f}"),
        ("Measured wall time (s)", fixed["elapsed_sec_mean"], learned["elapsed_sec_mean"], "{:.2f}"),
    ]
    for index, (label, a, b, fmt) in enumerate(table_rows):
        y = 570 + index * 170
        text(draw, (xcols[0], y), label, 40, True)
        text(draw, (xcols[1], y), fmt.format(a), 40, anchor="ma")
        text(draw, (xcols[2], y), fmt.format(b), 40, anchor="ma")
        change = 100 * (b - a) / a if a else 0.0
        text(draw, (xcols[3], y), f"{change:+.1f}%", 40, True,
             fill=TEAL if change < 0 else "#B35D1E", anchor="ra")
        draw.line((2020, y + 85, 3540, y + 85), fill=GRID, width=2)
    text(draw, (2780, 1660),
         "Fewer clearing epochs do not imply lower per-epoch latency; both metrics are reported.",
         39, fill=MUTED, anchor="ma")
    save_image(image, out)


def create_active_waiting_figure_with_weak_baselines(
    active: dict,
    weak: dict,
    out: Path,
) -> None:
    """Figure 5 with weak-baseline queues and MCF-only clearing metrics."""

    image = Image.new("RGB", (3600, 2050), "white")
    draw = ImageDraw.Draw(image)
    summaries = active["summaries"]
    weak_summaries = {
        policy: weak_summary(weak, policy)
        for policy in ("basic_rule", "greedy_dispatch")
    }
    policies = [
        (("Basic", "rule"), "basic_rule", "weak"),
        (("Greedy", "dispatch"), "greedy_dispatch", "weak"),
        (("Zero-wait", "MCF"), "zero_wait", "active"),
        (("Fixed", "0.050 MCF"), "fixed_0p050", "active"),
        (("Analytical", "SS-AMBC"), "adaptive_analytic", "active"),
        (("Learned", "SS-AMBC"), "adaptive_learned_active", "active"),
    ]
    components = [
        ("load_queue_min", "Loading queue", "#3B78A8"),
        ("swap_queue_min", "Swap queue", "#4C9B78"),
        ("dispatch_hold_min", "Dispatch hold", "#E1842C"),
    ]

    def component_value(policy: str, source: str, key: str) -> float:
        if source == "weak":
            return float(weak_summaries[policy][key]["mean"])
        return float(summaries[policy][f"{key}_mean"])

    text(draw, (90, 92), "(a)", 48, True)
    text(draw, (1110, 100), "Waiting-time decomposition", 54, True, anchor="ma")
    box = (220, 250, 2170, 1420)
    totals = [
        sum(component_value(policy, source, key) for key, _label, _color in components)
        for _labels, policy, source in policies
    ]
    vmax = math.ceil(max(totals) * 1.10 / 5000) * 5000
    _plot_axes(draw, box, 0.0, vmax, divisions=5, tick_size=42)
    text(draw, (220, 205), "Truck-min per shift", 43, fill=MUTED)
    centers = [390, 710, 1030, 1350, 1670, 1990]
    for center, (labels, policy, source) in zip(centers, policies):
        y = box[3]
        for key, _label, color in components:
            value = component_value(policy, source, key)
            height = int((box[3] - box[1] - 20) * value / vmax)
            draw.rectangle((center - 82, y - height, center + 82, y), fill=color)
            if height > 95:
                text(draw, (center, y - height / 2), f"{value:,.0f}",
                     42, True, fill="white", anchor="mm")
            y -= height
        for line_index, label in enumerate(labels):
            text(draw, (center, 1495 + line_index * 50), label, 42, True, anchor="ma")
    for idx, (_key, label, color) in enumerate(components):
        x = 250 + idx * 615
        draw.rectangle((x, 1650, x + 52, 1702), fill=color)
        text(draw, (x + 72, 1676), label, 42, anchor="lm")
    text(draw, (550, 1790), "Non-MCF rule-based", 42, True, fill=MUTED, anchor="ma")
    text(draw, (550, 1840), "references", 42, True, fill=MUTED, anchor="ma")
    text(draw, (1500, 1815), "Centralized MCF family", 42, True, fill=MUTED, anchor="ma")
    draw.line((300, 1745, 800, 1745), fill="#89939C", width=4)
    draw.line((900, 1745, 2100, 1745), fill="#89939C", width=4)

    text(draw, (2290, 92), "(b)", 48, True)
    text(draw, (2940, 100), "Clearing behavior within the MCF family", 50, True, anchor="ma")
    table_left, table_right = 2260, 3535
    metric_x = table_left + 240
    col_x = [table_left + 610, table_left + 825, table_left + 1040, table_left + 1240]
    headers = ["Fixed", "Zero", "Analyt.", "Learned"]
    draw.line((table_left, 220, table_right, 220), fill=INK, width=5)
    text(draw, (metric_x, 290), "Metric", 43, True, anchor="mm")
    for x, label in zip(col_x, headers):
        text(draw, (x, 290), label, 42, True, anchor="mm")
    mcf_policies = ["fixed_0p050", "zero_wait", "adaptive_analytic", "adaptive_learned_active"]
    table_rows = [
        ("Mean batch size", "mean_batch_size_mean", "{:.2f}"),
        ("Mean window (min)", "mean_batch_window_min_mean", "{:.3f}"),
        ("Clearing epochs", "batch_count_mean", "{:,.0f}"),
        ("Decision time (ms)", "decision_time_total_ms_mean", "{:,.0f}"),
        ("p95 per epoch (ms)", "decision_time_p95_ms_mean", "{:.2f}"),
    ]
    for row_idx, (label, key, fmt) in enumerate(table_rows):
        y = 475 + row_idx * 220
        draw.line((table_left, y + 88, table_right, y + 88), fill=GRID, width=3)
        text(draw, (metric_x, y), label, 42, True, anchor="mm")
        for x, policy in zip(col_x, mcf_policies):
            text(draw, (x, y), fmt.format(summaries[policy][key]), 42, anchor="mm")
    draw.line((table_left, 1455, table_right, 1455), fill=INK, width=5)
    text(draw, ((table_left + table_right) / 2, 1605),
         "Basic and Greedy make immediate per-truck decisions;",
         42, fill=MUTED, anchor="ma")
    text(draw, ((table_left + table_right) / 2, 1665),
         "batch size and clearing epochs are therefore not applicable.",
         42, fill=MUTED, anchor="ma")
    text(draw, ((table_left + table_right) / 2, 1795),
         "Learned SS-AMBC uses 34% fewer epochs than fixed 0.050 min.",
         43, True, fill="#A85617", anchor="ma")
    save_image(image, out)


def create_active_waiting_figure(active: dict, out: Path, weak: dict | None = None) -> None:
    """Figure 5 extension for waiting transfer and clearing computation."""
    if weak is not None:
        create_active_waiting_figure_with_weak_baselines(active, weak, out)
        return
    image = Image.new("RGB", (3600, 1800), "white")
    draw = ImageDraw.Draw(image)
    summaries = active["summaries"]
    policies = [
        ("Fixed 0.050", "fixed_0p050"),
        ("Zero wait", "zero_wait"),
        ("Analytical SS-AMBC", "adaptive_analytic"),
        ("Learned SS-AMBC", "adaptive_learned_active"),
    ]
    components = [
        ("load_queue_min_mean", "Loading queue", "#3B78A8"),
        ("swap_queue_min_mean", "Swap queue", "#4C9B78"),
        ("dispatch_hold_min_mean", "Dispatch hold", "#E1842C"),
    ]

    text(draw, (90, 92), "(a)", 48, True)
    text(draw, (1000, 100), "Waiting-time decomposition", 54, True, anchor="ma")
    box = (260, 250, 1980, 1320)
    totals = [
        sum(summaries[policy][key] for key, _label, _color in components)
        for _policy_label, policy in policies
    ]
    vmax = math.ceil(max(totals) * 1.10 / 5000) * 5000
    _plot_axes(draw, box, 0.0, vmax, divisions=5, tick_size=42)
    text(draw, (260, 205), "Truck-min per shift", 43, fill=MUTED)
    for idx, (policy_label, policy) in enumerate(policies):
        center = 470 + idx * 430
        y = box[3]
        for key, _label, color in components:
            value = summaries[policy][key]
            height = int((box[3] - box[1] - 20) * value / vmax)
            draw.rectangle((center - 105, y - height, center + 105, y), fill=color)
            if height > 85:
                text(draw, (center, y - height / 2), f"{value:,.0f}",
                     42, True, fill="white", anchor="mm")
            y -= height
        text(draw, (center, 1390), policy_label, 42, True, anchor="ma")
    for idx, (_key, label, color) in enumerate(components):
        x = 300 + idx * 530
        draw.rectangle((x, 1515, x + 52, 1567), fill=color)
        text(draw, (x + 72, 1541), label, 42, anchor="lm")

    text(draw, (2100, 92), "(b)", 48, True)
    text(draw, (2820, 100), "Observed clearing behavior", 54, True, anchor="ma")
    table_left, table_right = 2180, 3510
    header_y = 280
    metric_x = table_left + 260
    col_x = [table_left + 650, table_left + 875, table_left + 1100, table_left + 1320]
    headers = ["Fixed", "Zero", "Analyt.", "Learned"]
    draw.line((table_left, 220, table_right, 220), fill=INK, width=5)
    text(draw, (metric_x, header_y), "Metric", 43, True, anchor="mm")
    for x, label in zip(col_x, headers):
        text(draw, (x, header_y), label, 42, True, anchor="mm")
    table_rows = [
        ("Mean batch size", "mean_batch_size_mean", "{:.2f}"),
        ("Mean window (min)", "mean_batch_window_min_mean", "{:.3f}"),
        ("Clearing epochs", "batch_count_mean", "{:,.0f}"),
        ("Decision time (ms)", "decision_time_total_ms_mean", "{:,.0f}"),
        ("p95 per epoch (ms)", "decision_time_p95_ms_mean", "{:.2f}"),
    ]
    for row_idx, (label, key, fmt) in enumerate(table_rows):
        y = 455 + row_idx * 205
        draw.line((table_left, y + 82, table_right, y + 82), fill=GRID, width=3)
        text(draw, (metric_x, y), label, 42, True, anchor="mm")
        for x, (_policy_label, policy) in zip(col_x, policies):
            text(draw, (x, y), fmt.format(summaries[policy][key]), 42, anchor="mm")
    draw.line((table_left, 1357, table_right, 1357), fill=INK, width=5)
    text(draw, ((table_left + table_right) / 2, 1510),
         "Learned SS-AMBC uses 34% fewer epochs than fixed 0.050 min.",
         43, True, fill="#A85617", anchor="ma")
    text(draw, ((table_left + table_right) / 2, 1590),
         "Queue reductions at swap stations are partly transferred to loading queues.",
         42, fill=MUTED, anchor="ma")
    save_image(image, out)


def create_active_ablation_figure(ablation: dict, out: Path) -> None:
    """Figure 6: learned-feature and clearing-safety-shield ablation."""
    image = Image.new("RGB", (3600, 2500), "white")
    draw = ImageDraw.Draw(image)
    summaries = ablation["summaries"]
    features = [
        ("Marginal holding cost", "no_marginal_hold"),
        ("Arrival gap", "no_arrival_gap"),
        ("Resource pressure", "no_resource_pressure"),
        ("Batch underfill", "no_underfill"),
        ("SOC margin", "no_soc_margin"),
        ("Remaining shift", "no_remaining_shift"),
        ("All context features", "no_context_features"),
    ]

    def forest_panel(left: int, metric: str, title: str, xlabel: str, color: str) -> None:
        stats = [summaries[key]["paired_vs_full"][metric] for _label, key in features]
        lo = min([0.0] + [item["ci95_low"] for item in stats])
        hi = max([0.0] + [item["ci95_high"] for item in stats])
        pad = (hi - lo or 1.0) * 0.08
        lo -= pad; hi += pad
        box = (left + 590, 260, left + 1730, 1390)
        axis(draw, box)
        x_ticks(draw, box, lo, hi, divisions=3 if metric == "batch_count" else 4,
                label_size=42)
        zero = _linear(0.0, lo, hi, box[0], box[2])
        draw.line((zero, box[1], zero, box[3]), fill="#69737C", width=4)
        text(draw, (left + 90, 92), "(a)" if left == 0 else "(b)", 48, True)
        text(draw, (left + 1000, 100), title, 53, True, anchor="ma")
        for idx, ((label, _key), stat) in enumerate(zip(features, stats)):
            y = 390 + idx * 145
            low = _linear(stat["ci95_low"], lo, hi, box[0], box[2])
            high = _linear(stat["ci95_high"], lo, hi, box[0], box[2])
            center = _linear(stat["mean"], lo, hi, box[0], box[2])
            draw.line((low, y, high, y), fill=color, width=9)
            draw.line((low, y - 20, low, y + 20), fill=color, width=4)
            draw.line((high, y - 20, high, y + 20), fill=color, width=4)
            draw.ellipse((center - 16, y - 16, center + 16, y + 16), fill=color)
            if left == 0:
                text(draw, (box[0] - 28, y), label, 42, True, anchor="rm")
            text(draw, (center, y - 38), f"{stat['mean']:+,.0f}",
                 42, True, fill=color, anchor="ms")
        text(draw, ((box[0] + box[2]) / 2, 1535), xlabel, 43, anchor="ma")

    forest_panel(0, "total_tons", "Feature removal: production",
                 "Difference from full learned policy (t)", "#2F6B9A")
    forest_panel(1800, "batch_count", "Feature removal: clearing load",
                 "Difference in clearing epochs", "#D9772D")

    text(draw, (90, 1665), "(c)", 48, True)
    text(draw, (190, 1668), "Clearing-safety-shield ablation", 51, True)
    guards = [
        ("Return feasibility", "no_return_guard"),
        ("SOC urgency", "no_soc_urgency_guard"),
        ("Endgame shrink", "no_endgame_guard"),
        ("Entire clearing shield", "no_clearing_shield"),
    ]
    col_x = [930, 1610, 2290, 3050]
    headers = ["Guard removed", "Production change", "Hold change", "Unsafe / audit failures"]
    draw.line((620, 1760, 3490, 1760), fill=INK, width=5)
    for x, header in zip(col_x, headers):
        text(draw, (x, 1840), header, 42, True, anchor="mm")
    for idx, (label, key) in enumerate(guards):
        y = 2010 + idx * 90
        item = summaries[key]
        tons = item["paired_vs_full"]["total_tons"]["mean"]
        hold = item["paired_vs_full"]["dispatch_hold_min"]["mean"]
        failures = f"{item['unsafe_run_count']} / {item['audit_failure_count']}"
        fill = "#A33A32" if item["unsafe_run_count"] else INK
        text(draw, (col_x[0], y), label, 42, True, anchor="mm")
        text(draw, (col_x[1], y), f"{tons:+,.0f} t", 42, fill=INK, anchor="mm")
        text(draw, (col_x[2], y), f"{hold:+.1f} truck-min", 42, fill=INK, anchor="mm")
        text(draw, (col_x[3], y), failures, 42, True, fill=fill, anchor="mm")
        draw.line((620, y + 38, 3490, y + 38), fill=GRID, width=2)
    draw.line((620, 2360, 3490, 2360), fill=INK, width=5)
    text(draw, (1800, 2430),
         "Guard ablation affects only clearing-time guards; assignment-level SOC and action masks remain enabled.",
         42, fill=MUTED, anchor="ma")
    save_image(image, out)


def optimization_headroom(matched_control: dict) -> dict:
    runs = matched_control["holdout"]["runs"]
    by = {(run["policy"], run["seed"]): run["kpi"] for run in runs}
    seeds = sorted({run["seed"] for run in runs})
    differences, envelope, tuned, adaptive = [], [], [], []
    for seed in seeds:
        tuned_value = by[("tuned_fixed", seed)]["total_tons"]
        adaptive_value = by[("layer12_adaptive", seed)]["total_tons"]
        tuned.append(tuned_value); adaptive.append(adaptive_value)
        differences.append(adaptive_value - tuned_value)
        envelope.append(max(tuned_value, adaptive_value))
    return {
        "seeds": seeds,
        "adaptive_minus_selected_tons": differences,
        "adaptive_wins": sum(value > 0 for value in differences),
        "selected_wins": sum(value < 0 for value in differences),
        "ties": sum(value == 0 for value in differences),
        "best_of_two_mean_tons": mean(envelope),
        "best_of_two_gain_vs_selected_tons": mean(envelope) - mean(tuned),
        "best_of_two_gain_vs_adaptive_tons": mean(envelope) - mean(adaptive),
        "selected_mean_regret_tons": mean(e - v for e, v in zip(envelope, tuned)),
        "adaptive_mean_regret_tons": mean(e - v for e, v in zip(envelope, adaptive)),
        "adaptive_max_regret_tons": max(e - v for e, v in zip(envelope, adaptive)),
    }


def create_window_sensitivity_figure(matched_control: dict, out: Path) -> None:
    summaries = matched_control["screening"]["summaries"]
    items = sorted((float(label.split("_")[1]), values) for label, values in summaries.items())
    windows = [item[0] for item in items]
    tons = [item[1]["total_tons_mean"] for item in items]
    queues = [item[1]["truck_queue_min_mean"] for item in items]
    combined = [item[1]["truck_queue_min_mean"] + item[1]["dispatch_hold_min_mean"] for item in items]
    selected = matched_control["screening"]["selected_window_min"]
    headroom = optimization_headroom(matched_control)
    image = Image.new("RGB", (3600, 1460), "white"); draw = ImageDraw.Draw(image)
    panels = [(180, 1120), (1350, 2290), (2520, 3460)]
    # (a) Throughput response.
    box = (panels[0][0] + 160, 230, panels[0][1], 1110)
    ylo, yhi = min(tons) - 180, max(tons) + 180
    _plot_axes(draw, box, ylo, yhi)
    text(draw, (panels[0][0], 90), "(a)", 46, True); text(draw, ((box[0]+box[2])/2, 100), "Development throughput", 50, True, anchor="ma")
    points = []
    for x, y in zip(windows, tons):
        px, py = _linear(x, 0, 2.1, box[0], box[2]), _linear(y, ylo, yhi, box[3], box[1]); points.append((px, py))
    draw.line(points, fill="#2F6B9A", width=7, joint="curve")
    for px, py in points: draw.ellipse((px-10,py-10,px+10,py+10),fill="#2F6B9A")
    xs = _linear(selected, 0, 2.1, box[0], box[2]); draw.line((xs,box[1],xs,box[3]),fill="#D9772D",width=4)
    text(draw, (xs+12, box[1]+18), "selected 0.050", 36, True, fill="#A85617")
    # (b) Physical and combined waiting response.
    box = (panels[1][0] + 190, 230, panels[1][1], 1110); ylo, yhi = min(queues) - 1000, max(combined) + 1000
    _plot_axes(draw, box, ylo, yhi)
    text(draw, (panels[1][0], 90), "(b)", 46, True); text(draw, ((box[0]+box[2])/2, 100), "Waiting response", 50, True, anchor="ma")
    for values, color, label in [(queues, TEAL, "Facility queue"), (combined, PURPLE, "Queue + hold")]:
        pts = [(_linear(x,0,2.1,box[0],box[2]), _linear(y,ylo,yhi,box[3],box[1])) for x,y in zip(windows,values)]
        draw.line(pts,fill=color,width=7,joint="curve")
        for px,py in pts: draw.ellipse((px-9,py-9,px+9,py+9),fill=color)
        line_y = 1190 if label == "Facility queue" else 1245
        line_x = box[0] + (40 if label == "Facility queue" else 400)
        draw.line((line_x,line_y,line_x+90,line_y),fill=color,width=8); text(draw,(line_x+110,line_y),label,36,anchor="lm")
    # (c) Holdout paired differences.
    box = (panels[2][0] + 155, 230, panels[2][1], 1110); diffs = headroom["adaptive_minus_selected_tons"]
    ylo, yhi = min(diffs) - 300, max(diffs) + 300
    _plot_axes(draw, box, ylo, yhi)
    text(draw, (panels[2][0], 90), "(c)", 46, True); text(draw, ((box[0]+box[2])/2, 100), "Holdout paired difference", 50, True, anchor="ma")
    zero_y = _linear(0,ylo,yhi,box[3],box[1]); draw.line((box[0],zero_y,box[2],zero_y),fill="#8C959D",width=3)
    for idx, value in enumerate(diffs, 1):
        px = _linear(idx,1,len(diffs),box[0]+20,box[2]-20); py = _linear(value,ylo,yhi,box[3],box[1])
        color = "#2A8C82" if value > 0 else "#D9772D"
        draw.ellipse((px-11,py-11,px+11,py+11),fill=color)
    text(draw, ((box[0]+box[2])/2, 1195), "Seed index", 38, anchor="ma")
    text(draw, ((box[0]+box[2])/2, 1260), f"Adaptive wins {headroom['adaptive_wins']}/20; selector gain = {headroom['best_of_two_gain_vs_selected_tons']:.0f} t", 36, fill=MUTED, anchor="ma")
    for box in [(panels[0][0] + 160,230,panels[0][1],1110),(panels[1][0]+190,230,panels[1][1],1110)]:
        for idx, tick in enumerate((0.0,0.5,1.0,1.5,2.0)):
            x = _linear(tick,0,2.1,box[0],box[2]); draw.line((x,box[3],x,box[3]+10),fill="#7A858F",width=2); text(draw,(x,box[3]+24),f"{tick:.1f}",35,fill=MUTED,anchor="ma")
        text(draw,((box[0]+box[2])/2,1350),"Nominal fixed horizon (min)",38,anchor="ma")
    save_image(image, out)


def create_learned_tradeoff_figure(learned: dict, out: Path) -> None:
    """Show the learned policy's paired accuracy and computation trade-off."""
    image = Image.new("RGB", (3600, 1700), "white")
    draw = ImageDraw.Draw(image)
    summaries = learned["final_summaries"]
    paired = learned["final_paired_comparisons"]
    runs = learned["final_runs"]

    # (a) Paired production differences on the independent 20-seed test set.
    text(draw, (90, 92), "(a)", 48, True)
    text(draw, (880, 100), "Paired production difference", 54, True, anchor="ma")
    comparisons = [
        ("Learned - fixed 0.050 min", "fixed_0p050", "learned_minus_fixed_0p050", PURPLE),
        ("Learned - zero wait", "zero_wait", "learned_minus_zero_wait", TEAL),
        ("Learned - analytical", "adaptive_analytic", "learned_minus_analytic", "#D9772D"),
    ]
    learned_by_seed = {
        row["seed"]: row["kpi"]["total_tons"]
        for row in runs if row["policy"] == "adaptive_learned"
    }
    comparator_by_policy = {
        policy: {
            row["seed"]: row["kpi"]["total_tons"]
            for row in runs if row["policy"] == policy
        }
        for _label, policy, _key, _color in comparisons
    }
    all_values: list[float] = []
    paired_points: dict[str, list[float]] = {}
    for _label, policy, key, _color in comparisons:
        values = [
            learned_by_seed[seed] - comparator_by_policy[policy][seed]
            for seed in sorted(learned_by_seed)
        ]
        paired_points[key] = values
        stat = paired[key]["total_tons"]
        all_values.extend(values + [stat["ci95_low"], stat["ci95_high"]])
    xlo = math.floor((min(all_values) - 150) / 500) * 500
    xhi = math.ceil((max(all_values) + 150) / 500) * 500
    box = (760, 250, 1710, 1260)
    axis(draw, box)
    x_ticks(draw, box, xlo, xhi, label_size=42)
    zero_x = _linear(0.0, xlo, xhi, box[0], box[2])
    draw.line((zero_x, box[1], zero_x, box[3]), fill="#69737C", width=4)
    for idx, (label, _policy, key, color) in enumerate(comparisons):
        y = 440 + idx * 330
        stat = paired[key]["total_tons"]
        text(draw, (box[0] - 34, y), label, 43, True, anchor="rm")
        for point_idx, value in enumerate(paired_points[key]):
            x = _linear(value, xlo, xhi, box[0], box[2])
            jitter = ((point_idx % 5) - 2) * 12
            draw.ellipse((x - 9, y + jitter - 9, x + 9, y + jitter + 9), fill="#A7AFB6")
        low = _linear(stat["ci95_low"], xlo, xhi, box[0], box[2])
        high = _linear(stat["ci95_high"], xlo, xhi, box[0], box[2])
        center = _linear(stat["mean"], xlo, xhi, box[0], box[2])
        draw.line((low, y, high, y), fill=color, width=11)
        draw.line((low, y - 24, low, y + 24), fill=color, width=5)
        draw.line((high, y - 24, high, y + 24), fill=color, width=5)
        draw.ellipse((center - 19, y - 19, center + 19, y + 19), fill=color)
        text(
            draw,
            (center, y - 51),
            f"{stat['mean']:+,.0f} [{stat['ci95_low']:,.0f}, {stat['ci95_high']:,.0f}] t",
            42,
            True,
            fill=color,
            anchor="ms",
        )
    text(draw, ((box[0] + box[2]) / 2, 1420),
         "Difference per shift (t); positive values favor learned clearing",
         43, anchor="ma")

    # (b) Normalize complementary computation measures to the fixed baseline.
    text(draw, (1840, 92), "(b)", 48, True)
    text(draw, (2730, 100), "Computation footprint", 54, True, anchor="ma")
    policy_rows = [
        ("Fixed 0.050 min", "fixed_0p050"),
        ("Zero wait", "zero_wait"),
        ("Analytical SS-AMBC", "adaptive_analytic"),
        ("Learned SS-AMBC", "adaptive_learned"),
    ]
    metrics = [
        ("Clearing epochs", "batch_count_mean", "#2F6B9A", "circle"),
        ("Cumulative decision time", "decision_time_total_ms_mean", "#D9772D", "square"),
        ("Measured wall time", "elapsed_sec_mean", TEAL, "diamond"),
    ]
    normalized: dict[tuple[str, str], float] = {}
    for _metric_label, key, _color, _shape in metrics:
        baseline = summaries["fixed_0p050"][key]
        for _policy_label, policy in policy_rows:
            normalized[(policy, key)] = 100.0 * summaries[policy][key] / baseline
    box = (2290, 250, 3480, 1260)
    axis(draw, box)
    for tick in (0, 25, 50, 75, 100, 125):
        x = _linear(tick, 0, 125, box[0], box[2])
        if tick:
            draw.line((x, box[1], x, box[3]), fill=GRID, width=2)
        draw.line((x, box[3], x, box[3] + 11), fill="#7A858F", width=2)
        text(draw, (x, box[3] + 26), f"{tick}", 42, fill=MUTED, anchor="ma")
    fixed_x = _linear(100.0, 0, 125, box[0], box[2])
    draw.line((fixed_x, box[1], fixed_x, box[3]), fill="#69737C", width=4)
    for row_idx, (policy_label, policy) in enumerate(policy_rows):
        y = 390 + row_idx * 245
        text(draw, (box[0] - 30, y), policy_label, 43, True, anchor="rm")
        draw.line((box[0], y + 92, box[2], y + 92), fill=GRID, width=2)
        for metric_idx, (_label, key, color, shape) in enumerate(metrics):
            value = normalized[(policy, key)]
            x = _linear(value, 0, 125, box[0], box[2])
            yy = y + (metric_idx - 1) * 54
            if shape == "circle":
                draw.ellipse((x - 15, yy - 15, x + 15, yy + 15), fill=color)
            elif shape == "square":
                draw.rectangle((x - 14, yy - 14, x + 14, yy + 14), fill=color)
            else:
                draw.polygon([(x, yy - 18), (x + 18, yy), (x, yy + 18), (x - 18, yy)], fill=color)
            text(draw, (x + 25, yy), f"{value:.0f}", 42, True, fill=color, anchor="lm")
    legend_y = 1450
    for idx, (label, _key, color, shape) in enumerate(metrics):
        x = 1940 + idx * 535
        if shape == "circle":
            draw.ellipse((x - 14, legend_y - 14, x + 14, legend_y + 14), fill=color)
        elif shape == "square":
            draw.rectangle((x - 13, legend_y - 13, x + 13, legend_y + 13), fill=color)
        else:
            draw.polygon([(x, legend_y - 17), (x + 17, legend_y),
                          (x, legend_y + 17), (x - 17, legend_y)], fill=color)
        text(draw, (x + 28, legend_y), label, 42, anchor="lm")
    text(draw, ((box[0] + box[2]) / 2, 1540),
         "Fixed 0.050 min = 100; lower values indicate less computation",
         43, fill=MUTED, anchor="ma")
    save_image(image, out)


def create_capacity_frontier_figure(capacity: dict, out: Path) -> None:
    """Plot production saturation and hard-constraint feasibility boundaries."""
    image = Image.new("RGB", (3600, 1800), "white")
    draw = ImageDraw.Draw(image)
    summaries = capacity["summaries"]
    fleets = capacity["protocol"]["fleet_sizes"]
    policy_style = {
        "fixed_0p050": ("Fixed 0.050 min", "#2F6B9A", "circle"),
        "adaptive_learned": ("Learned SS-AMBC", "#D9772D", "diamond"),
    }
    all_plot_values = [
        row["total_tons_mean"] for row in summaries
        if row["packs_per_station"] in {5, 8}
        and row["policy"] in policy_style
    ]
    ylo = math.floor((min(all_plot_values) - 2500) / 5000) * 5000
    yhi = math.ceil((max(all_plot_values) + 1500) / 5000) * 5000

    for panel, packs in enumerate((5, 8)):
        left = panel * 1780
        text(draw, (left + 90, 92), f"({chr(97 + panel)})", 48, True)
        text(draw, (left + 940, 100),
             f"Production saturation: {packs} packs per station",
             53, True, anchor="ma")
        box = (left + 360, 245, left + 1690, 1130)
        _plot_axes(draw, box, ylo, yhi, divisions=5, tick_size=42)
        for fleet in fleets:
            x = _linear(fleet, min(fleets), max(fleets), box[0], box[2])
            draw.line((x, box[3], x, box[3] + 11), fill="#7A858F", width=2)
            text(draw, (x, box[3] + 26), str(fleet), 42, fill=MUTED, anchor="ma")
        for policy, (label, color, shape) in policy_style.items():
            rows = sorted(
                (row for row in summaries
                 if row["policy"] == policy and row["packs_per_station"] == packs),
                key=lambda row: row["fleet_size"],
            )
            contiguous: list[tuple[float, float]] = []
            for row in rows:
                x = _linear(row["fleet_size"], min(fleets), max(fleets), box[0], box[2])
                y = _linear(row["total_tons_mean"], ylo, yhi, box[3], box[1])
                if row["all_safe"]:
                    contiguous.append((x, y))
                else:
                    if len(contiguous) > 1:
                        draw.line(contiguous, fill=color, width=7, joint="curve")
                    contiguous = []
                    draw.ellipse((x - 16, y - 16, x + 16, y + 16), outline="#8A9299", width=5)
                    draw.line((x - 12, y - 12, x + 12, y + 12), fill="#8A9299", width=4)
                    draw.line((x - 12, y + 12, x + 12, y - 12), fill="#8A9299", width=4)
            if len(contiguous) > 1:
                draw.line(contiguous, fill=color, width=7, joint="curve")
            for row in rows:
                if not row["all_safe"]:
                    continue
                x = _linear(row["fleet_size"], min(fleets), max(fleets), box[0], box[2])
                y = _linear(row["total_tons_mean"], ylo, yhi, box[3], box[1])
                if shape == "circle":
                    draw.ellipse((x - 14, y - 14, x + 14, y + 14), fill=color)
                else:
                    draw.polygon([(x, y - 18), (x + 18, y),
                                  (x, y + 18), (x - 18, y)], fill=color)
        text(draw, ((box[0] + box[2]) / 2, 1245), "Fleet size (trucks)", 44, anchor="ma")
        text(draw, (box[0], 195), "Mean production (t/shift)", 43, fill=MUTED)
        legend_y = 1335
        for idx, (_policy, (label, color, shape)) in enumerate(policy_style.items()):
            x = left + 210 + idx * 620
            draw.line((x, legend_y, x + 90, legend_y), fill=color, width=8)
            marker_x = x + 48
            if shape == "circle":
                draw.ellipse((marker_x - 13, legend_y - 13,
                              marker_x + 13, legend_y + 13), fill=color)
            else:
                draw.polygon([(marker_x, legend_y - 16),
                              (marker_x + 16, legend_y),
                              (marker_x, legend_y + 16),
                              (marker_x - 16, legend_y)], fill=color)
            text(draw, (x + 115, legend_y), label, 42, anchor="lm")
        if packs == 5:
            x = left + 1460
            draw.ellipse((x - 15, legend_y - 15, x + 15, legend_y + 15),
                         outline="#8A9299", width=4)
            draw.line((x - 11, legend_y - 11, x + 11, legend_y + 11),
                      fill="#8A9299", width=4)
            draw.line((x - 11, legend_y + 11, x + 11, legend_y - 11),
                      fill="#8A9299", width=4)
            text(draw, (x + 28, legend_y), "Violation", 42, anchor="lm")

    # (c) Compact feasibility map across all three policies and three seeds.
    text(draw, (90, 1490), "(c)", 48, True)
    text(draw, (520, 1498), "Hard-constraint feasibility", 50, True, anchor="ma")
    grid_left, grid_top = 1120, 1440
    cell_w, cell_h = 310, 92
    state_style = {
        "all": ("#DDEFE9", "#2A7A66", "All"),
        "mixed": ("#F8E8C7", "#A66A13", "Mixed"),
        "none": ("#E9EDEF", "#6C757D", "None"),
    }
    text(draw, (grid_left - 210, grid_top - 50), "Packs", 42, True, anchor="mm")
    for col, fleet in enumerate(fleets):
        text(draw, (grid_left + col * cell_w + cell_w / 2, grid_top - 50),
             str(fleet), 42, True, anchor="mm")
    for row_idx, packs in enumerate((3, 5, 8)):
        y = grid_top + row_idx * cell_h
        text(draw, (grid_left - 210, y + cell_h / 2), str(packs), 43, True, anchor="mm")
        for col, fleet in enumerate(fleets):
            cells = [
                row for row in summaries
                if row["fleet_size"] == fleet and row["packs_per_station"] == packs
            ]
            safe_count = sum(row["all_safe"] for row in cells)
            state = "all" if safe_count == len(cells) else "none" if safe_count == 0 else "mixed"
            fill, outline, label = state_style[state]
            x = grid_left + col * cell_w
            draw.rectangle((x + 5, y + 5, x + cell_w - 5, y + cell_h - 5),
                           fill=fill, outline=outline, width=3)
            text(draw, (x + cell_w / 2, y + cell_h / 2), label, 42, True,
                 fill=outline, anchor="mm")
    legend_x = 3060
    for idx, (state, (fill, outline, label)) in enumerate(state_style.items()):
        y = 1465 + idx * 92
        draw.rectangle((legend_x, y, legend_x + 70, y + 54), fill=fill, outline=outline, width=3)
        legend_label = {
            "all": "All policies safe",
            "mixed": "Mixed by policy",
            "none": "No policy all-safe",
        }[state]
        text(draw, (legend_x + 90, y + 27), legend_label, 42, anchor="lm")
    save_image(image, out)


def build_summary(validation: dict, ablation: dict, network: dict,
                  matched_control: dict | None = None,
                  zero_wait_control: dict | None = None,
                  frozen_confirmation: dict | None = None) -> dict:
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
        result["optimization_headroom"] = optimization_headroom(matched_control)
        result["model_complexity_examples"] = {
            "feature_count": 12,
            "logistic_selector_parameters": 13,
            "mlp_12_32_16_1_parameters": 961,
            "hidden_backbone_12_64_64_32_parameters": 7072,
            "value_network_12_64_64_32_1_parameters": 7105,
            "interpretation": "Illustrative parameter counts; these learned models were not trained or benchmarked in this study."
        }
    if zero_wait_control is not None:
        result["zero_wait_control"] = {
            "window_min": 0.0,
            "holdout_summary": zero_wait_control["holdout"]["summaries"]["tuned_fixed"],
            "paired_vs_adaptive": zero_wait_control["holdout"]["paired_comparisons"]["layer12_vs_tuned_fixed"],
            "safety_time_audit": zero_wait_control["holdout"]["safety_time_audits"]["tuned_fixed"],
            "config_hash": zero_wait_control["config_hashes"]["validation_controls"]["tuned_fixed"],
            "solver_backend_proof": zero_wait_control["solver_backend_proof"],
        }
        if matched_control is not None:
            selected = {
                run["seed"]: run["kpi"]
                for run in matched_control["holdout"]["runs"]
                if run["policy"] == "tuned_fixed"
            }
            zero = {
                run["seed"]: run["kpi"]
                for run in zero_wait_control["holdout"]["runs"]
                if run["policy"] == "tuned_fixed"
            }
            direct = [selected[seed]["total_tons"] - zero[seed]["total_tons"] for seed in sorted(selected)]
            direct_mean, direct_sd = mean(direct), stdev(direct)
            direct_half = 2.093024 * direct_sd / math.sqrt(len(direct))
            result["zero_wait_control"]["fixed_0p050_minus_zero_wait"] = {
                "mean": direct_mean,
                "sd": direct_sd,
                "ci95_low": direct_mean - direct_half,
                "ci95_high": direct_mean + direct_half,
                "status": "post-analysis descriptive paired contrast",
            }
    if frozen_confirmation is not None:
        result["frozen_control_confirmation"] = {
            "protocol": frozen_confirmation["protocol"],
            "protocol_sha256": frozen_confirmation["protocol_sha256"],
            "summaries": frozen_confirmation["summaries"],
            "paired_comparisons": frozen_confirmation["paired_comparisons"],
            "frozen_contrast_inference": frozen_confirmation["frozen_contrast_inference"],
            "precision_check": frozen_confirmation["precision_check"],
            "robust_confirmation_diagnostics": frozen_confirmation.get("robust_confirmation_diagnostics", {}),
            "execution_manifest": frozen_confirmation.get("execution_manifest", {}),
            "repair_diagnostics": frozen_confirmation.get("repair_diagnostics", {}),
            "independent_audit": frozen_confirmation["independent_audit"],
            "solver_backend_proof": frozen_confirmation["solver_backend_proof"],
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
    parser.add_argument("--zero-wait-control", type=Path)
    parser.add_argument("--frozen-confirmation", type=Path)
    parser.add_argument("--learned-clearing", type=Path)
    parser.add_argument("--capacity-pareto", type=Path)
    parser.add_argument("--learned-active-confirmation", type=Path)
    parser.add_argument("--learned-active-ablation", type=Path)
    parser.add_argument("--weak-baselines", type=Path)
    parser.add_argument("--capacity-confirmation", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    validation, ablation = load(args.validation), load(args.ablation)
    matched_control = load(args.matched_control) if args.matched_control else None
    zero_wait_control = load(args.zero_wait_control) if args.zero_wait_control else None
    frozen_confirmation = load(args.frozen_confirmation) if args.frozen_confirmation else None
    learned_clearing = load(args.learned_clearing) if args.learned_clearing else None
    capacity_pareto = load(args.capacity_pareto) if args.capacity_pareto else None
    active_confirmation = load(args.learned_active_confirmation) if args.learned_active_confirmation else None
    active_ablation = load(args.learned_active_ablation) if args.learned_active_ablation else None
    weak_baselines = load(args.weak_baselines) if args.weak_baselines else None
    capacity_confirmation = load(args.capacity_confirmation) if args.capacity_confirmation else None
    same_seed_replay = bool(
        active_confirmation is not None
        and weak_baselines is not None
        and set(active_confirmation["protocol"]["test_seeds"])
        == set(weak_baselines["protocol"]["seeds"])
    )
    network = create_network_figure_v3(args.segments, args.model_table,
                                       args.out_dir / "fig3_network_support.png")
    if same_seed_replay:
        create_active_main_result_figure(
            active_confirmation,
            args.out_dir / "fig4_main_results.png",
        )
        create_active_main_result_figure(
            active_confirmation,
            args.out_dir / "fig4_main_results_with_weak_baselines.png",
            weak_baselines,
        )
        create_active_waiting_figure(
            active_confirmation,
            args.out_dir / "fig5_waiting_and_batching.png",
        )
        create_active_waiting_figure(
            active_confirmation,
            args.out_dir / "fig5_waiting_and_batching_with_weak_baselines.png",
            weak_baselines,
        )
        create_seedwise_paired_tradeoff_figure(
            active_confirmation,
            args.out_dir / "fig10_seedwise_paired_differences.png",
        )
    elif capacity_confirmation is not None:
        for name in (
            "fig4_main_results.png",
            "fig4_main_results_with_weak_baselines.png",
            "fig8_learned_tradeoff.png",
        ):
            create_capacity_main_result_figure(
                capacity_confirmation,
                args.out_dir / name,
            )
        for name in (
            "fig5_waiting_and_batching.png",
            "fig5_waiting_and_batching_with_weak_baselines.png",
        ):
            create_capacity_waiting_figure(
                capacity_confirmation,
                args.out_dir / name,
            )
        create_seedwise_paired_tradeoff_figure(
            capacity_active_view(capacity_confirmation),
            args.out_dir / "fig10_seedwise_paired_differences.png",
        )
    elif active_confirmation is not None:
        if weak_baselines is not None:
            create_active_main_result_figure(
                active_confirmation,
                args.out_dir / "fig4_main_results_with_weak_baselines.png",
                weak_baselines,
            )
            create_active_waiting_figure(
                active_confirmation,
                args.out_dir / "fig5_waiting_and_batching_with_weak_baselines.png",
                weak_baselines,
            )
        else:
            create_active_main_result_figure(active_confirmation, args.out_dir / "fig4_main_results.png")
            create_active_waiting_figure(active_confirmation, args.out_dir / "fig5_waiting_and_batching.png")
        create_seedwise_paired_tradeoff_figure(
            active_confirmation,
            args.out_dir / "fig10_seedwise_paired_differences.png",
        )
    else:
        create_main_result_figure_v2(
            validation,
            args.out_dir / "fig4_main_results.png",
            matched_control,
            zero_wait_control,
            frozen_confirmation,
        )
        create_waiting_figure_v2(validation, args.out_dir / "fig5_waiting_and_batching.png", frozen_confirmation)
    if active_ablation is not None:
        create_active_ablation_figure(active_ablation, args.out_dir / "fig6_ablation.png")
    else:
        create_ablation_figure_v2(ablation, args.out_dir / "fig6_ablation.png")
    if matched_control is not None:
        create_window_sensitivity_figure(matched_control, args.out_dir / "fig7_window_sensitivity.png")
    if same_seed_replay:
        create_learned_tradeoff_figure(
            active_tradeoff_view(active_confirmation),
            args.out_dir / "fig8_learned_tradeoff.png",
        )
    elif learned_clearing is not None and capacity_confirmation is None:
        create_learned_tradeoff_figure(
            learned_clearing,
            args.out_dir / "fig8_learned_tradeoff.png",
        )
    if capacity_pareto is not None:
        create_capacity_frontier_figure(
            capacity_pareto,
            args.out_dir / "fig9_capacity_frontier.png",
        )
    if capacity_confirmation is not None:
        create_capacity_confirmation_figure(
            capacity_confirmation,
            args.out_dir / "fig11_capacity_confirmation.png",
        )
        create_capacity_confirmation_figure(
            capacity_confirmation,
            args.out_dir / "fig9_capacity_frontier.png",
        )
        write_capacity_confirmation_csv(
            capacity_confirmation,
            args.out_dir / "capacity_confirmation_summary.csv",
        )
    summary = build_summary(validation, ablation, network, matched_control, zero_wait_control, frozen_confirmation)
    if learned_clearing is not None:
        summary["learned_clearing_extension"] = {
            "protocol": learned_clearing["protocol"],
            "selected_config_hash": learned_clearing["selected_config_hash"],
            "final_summaries": learned_clearing["final_summaries"],
            "final_paired_comparisons": learned_clearing["final_paired_comparisons"],
            "all_final_runs_safe": learned_clearing["all_final_runs_safe"],
            "all_final_audits_passed": learned_clearing["all_final_audits_passed"],
        }
    if capacity_pareto is not None:
        summary["capacity_extension"] = {
            "protocol": capacity_pareto["protocol"],
            "summaries": capacity_pareto["summaries"],
            "saturation_knees": capacity_pareto["saturation_knees"],
            "feasibility_boundaries": capacity_pareto["feasibility_boundaries"],
            "pareto_frontier": capacity_pareto["pareto_frontier"],
        }
    if active_confirmation is not None:
        summary["learned_active_confirmation"] = {
            "protocol": active_confirmation["protocol"],
            "selected_candidate": active_confirmation["selection_audit"]["selected_candidate"],
            "summaries": active_confirmation["summaries"],
            "paired_comparisons": active_confirmation["paired_comparisons"],
            "all_runs_safe": active_confirmation["all_runs_safe"],
            "all_audits_passed": active_confirmation["all_audits_passed"],
        }
    if active_ablation is not None:
        summary["learned_active_ablation"] = {
            "protocol": active_ablation["protocol"],
            "summaries": active_ablation["summaries"],
            "all_full_runs_safe": active_ablation["all_full_runs_safe"],
            "all_full_audits_passed": active_ablation["all_full_audits_passed"],
        }
    if weak_baselines is not None:
        summary["non_mcf_weak_baselines"] = {
            "protocol": weak_baselines["protocol"],
            "summaries": weak_baselines["summaries"],
            "paired_common_safety": weak_baselines["paired_common_safety"],
            "all_common_safety_audits_passed": weak_baselines[
                "all_common_safety_audits_passed"
            ],
        }
    if capacity_confirmation is not None:
        summary["capacity_confirmation"] = {
            "protocol": capacity_confirmation["protocol"],
            "summaries": capacity_confirmation["summaries"],
            "paired_comparisons": capacity_confirmation["paired_comparisons"],
            "all_runs_safe": capacity_confirmation["all_runs_safe"],
            "all_audits_passed": capacity_confirmation["all_audits_passed"],
        }
    (args.out_dir / "paper_results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csvs(summary, args.out_dir)


if __name__ == "__main__":
    main()

"""Plot a transparent exploratory scan of fixed versus learned seed groups."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from statistics import mean, stdev

from PIL import Image, ImageDraw

from generate_paper_assets import (
    GRID,
    INK,
    MUTED,
    PURPLE,
    TEAL,
    _linear,
    axis,
    save_image,
    text,
    x_ticks,
)


def ci95(values: list[float]) -> dict[str, float]:
    center = mean(values)
    if len(values) < 2:
        return {"mean": center, "ci95_low": center, "ci95_high": center}
    sd = stdev(values)
    z = 1.959963984540054
    df = len(values) - 1
    critical = (
        z
        + (z**3 + z) / (4.0 * df)
        + (5.0 * z**5 + 16.0 * z**3 + 3.0 * z) / (96.0 * df**2)
        + (3.0 * z**7 + 19.0 * z**5 + 17.0 * z**3 - 15.0 * z)
        / (384.0 * df**3)
    )
    half = critical * sd / math.sqrt(len(values))
    return {"mean": center, "ci95_low": center - half, "ci95_high": center + half}


def group_rows(scan: dict, group_size: int) -> tuple[list[dict], list[dict]]:
    runs = [
        row for row in scan["runs"]
        if row["profile"] == "nominal"
        and int(row["fleet_size"]) == 100
        and int(row["packs_per_station"]) == 5
    ]
    by = {(row["policy"], int(row["seed"])): row for row in runs}
    seeds = sorted({int(row["seed"]) for row in runs})
    if len(seeds) % group_size:
        raise ValueError("seed count must be divisible by group size")
    groups = []
    for start in range(0, len(seeds), group_size):
        block = seeds[start : start + group_size]
        fixed = [float(by[("fixed_0p050", seed)]["kpi"]["total_tons"]) for seed in block]
        learned = [float(by[("learned_active", seed)]["kpi"]["total_tons"]) for seed in block]
        delta = [b - a for a, b in zip(fixed, learned)]
        groups.append(
            {
                "group": f"G{len(groups) + 1}",
                "seed_start": block[0],
                "seed_end": block[-1],
                "seeds": block,
                "fixed": ci95(fixed),
                "learned": ci95(learned),
                "delta": ci95(delta),
                "learned_all_safe": all(by[("learned_active", seed)]["safe"] for seed in block),
                "fixed_all_safe": all(by[("fixed_0p050", seed)]["safe"] for seed in block),
            }
        )
    points = [
        {
            "index": index,
            "seed": seed,
            "fixed": float(by[("fixed_0p050", seed)]["kpi"]["total_tons"]),
            "learned": float(by[("learned_active", seed)]["kpi"]["total_tons"]),
        }
        for index, seed in enumerate(seeds, start=1)
    ]
    return groups, points


def create_figure(scan: dict, out: Path, group_size: int = 20) -> tuple[list[dict], list[dict]]:
    groups, points = group_rows(scan, group_size)
    best_group = max(groups, key=lambda row: row["learned"]["mean"])
    best_point = max(points, key=lambda row: row["learned"])
    image = Image.new("RGB", (4000, 2400), "white")
    draw = ImageDraw.Draw(image)
    blue, orange = "#2F6B9A", "#D9772D"
    text(draw, (2000, 75), "Exploratory seed-group sensitivity", 60, True, anchor="ma")
    text(draw, (2000, 145),
         "Five non-overlapping groups of 20 deterministic paired seeds; 100 trucks and 5 packs per station",
         42, fill=MUTED, anchor="ma")

    # (a) Group means for both policies.
    text(draw, (80, 230), "(a)", 50, True)
    text(draw, (1080, 240), "Mean production by seed group", 54, True, anchor="ma")
    box = (250, 420, 1980, 1500)
    stats = [row[key] for row in groups for key in ("fixed", "learned")]
    ylo = math.floor((min(s["ci95_low"] for s in stats) - 200) / 500) * 500
    yhi = math.ceil((max(s["ci95_high"] for s in stats) + 200) / 500) * 500
    axis(draw, box)
    for tick in range(6):
        value = ylo + (yhi - ylo) * tick / 5
        y = _linear(value, ylo, yhi, box[3], box[1])
        draw.line((box[0], y, box[2], y), fill=GRID, width=2)
        text(draw, (box[0] - 18, y), f"{value/1000:.1f}", 40, fill=MUTED, anchor="rm")
    for index, row in enumerate(groups):
        center_x = _linear(index, 0, len(groups) - 1, box[0] + 130, box[2] - 130)
        for offset, key, color, shape in ((-32, "fixed", blue, "circle"), (32, "learned", orange, "diamond")):
            stat = row[key]
            x = center_x + offset
            low = _linear(stat["ci95_low"], ylo, yhi, box[3], box[1])
            high = _linear(stat["ci95_high"], ylo, yhi, box[3], box[1])
            center = _linear(stat["mean"], ylo, yhi, box[3], box[1])
            draw.line((x, low, x, high), fill=color, width=8)
            draw.line((x - 16, low, x + 16, low), fill=color, width=4)
            draw.line((x - 16, high, x + 16, high), fill=color, width=4)
            if shape == "circle":
                draw.ellipse((x - 15, center - 15, x + 15, center + 15), fill=color)
            else:
                draw.polygon([(x, center - 19), (x + 19, center), (x, center + 19), (x - 19, center)], fill=color)
        text(draw, (center_x, box[3] + 30), row["group"], 42, True, anchor="ma")
        if row is best_group:
            text(draw, (center_x, box[3] + 86), "highest learned mean", 35, True,
                 fill=orange, anchor="ma")
    text(draw, ((box[0] + box[2]) / 2, 1640), "Seed group", 42, anchor="ma")
    draw.ellipse((560, 1770, 590, 1800), fill=blue)
    text(draw, (610, 1785), "Fixed 0.050-min MCF", 40, anchor="lm")
    draw.polygon([(1120, 1766), (1139, 1785), (1120, 1804), (1101, 1785)], fill=orange)
    text(draw, (1160, 1785), "Learned SS-AMBC", 40, anchor="lm")

    # (b) Paired group effects.
    text(draw, (2100, 230), "(b)", 50, True)
    text(draw, (3000, 240), "Learned-minus-fixed paired effect", 54, True, anchor="ma")
    all_delta = [value for row in groups for value in (row["delta"]["ci95_low"], row["delta"]["ci95_high"], 0.0)]
    xlo = math.floor((min(all_delta) - 100) / 250) * 250
    xhi = math.ceil((max(all_delta) + 100) / 250) * 250
    box = (2700, 420, 3850, 1500)
    axis(draw, box)
    x_ticks(draw, box, xlo, xhi, divisions=5, label_size=40)
    zero = _linear(0.0, xlo, xhi, box[0], box[2])
    draw.line((zero, box[1], zero, box[3]), fill="#69737C", width=4)
    for index, row in enumerate(groups):
        y = 560 + index * 195
        stat = row["delta"]
        low = _linear(stat["ci95_low"], xlo, xhi, box[0], box[2])
        high = _linear(stat["ci95_high"], xlo, xhi, box[0], box[2])
        center = _linear(stat["mean"], xlo, xhi, box[0], box[2])
        text(draw, (box[0] - 30, y), row["group"], 42, True, anchor="rm")
        draw.line((low, y, high, y), fill=PURPLE, width=10)
        draw.line((low, y - 21, low, y + 21), fill=PURPLE, width=5)
        draw.line((high, y - 21, high, y + 21), fill=PURPLE, width=5)
        draw.ellipse((center - 17, y - 17, center + 17, y + 17), fill=PURPLE)
        text(draw, (center, y - 42), f"{stat['mean']:+,.0f}", 38, True,
             fill=PURPLE, anchor="ms")
    text(draw, ((box[0] + box[2]) / 2, 1640), "Difference (t per shift)", 42, anchor="ma")

    # (c) Full learned series makes selection visible.
    text(draw, (80, 1940), "(c)", 50, True)
    text(draw, (2000, 1950), "All 100 learned-policy outcomes", 52, True, anchor="ma")
    box = (360, 2050, 3800, 2280)
    values = [row["learned"] for row in points]
    ylo = min(values) - 100
    yhi = max(values) + 100
    axis(draw, box)
    last = None
    for row in points:
        x = _linear(row["index"], 1, len(points), box[0], box[2])
        y = _linear(row["learned"], ylo, yhi, box[3], box[1])
        if last is not None:
            draw.line((last[0], last[1], x, y), fill="#C8CED4", width=3)
        draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=orange)
        last = (x, y)
    max_x = _linear(best_point["index"], 1, len(points), box[0], box[2])
    max_y = _linear(best_point["learned"], ylo, yhi, box[3], box[1])
    draw.ellipse((max_x - 14, max_y - 14, max_x + 14, max_y + 14), outline=INK, width=5)
    text(draw, (max_x, max_y - 28), f"seed {best_point['seed']}: {best_point['learned']:,.0f} t",
         36, True, anchor="ms")
    text(draw, (2000, 2335),
         "Exploratory scan only: the highlighted group and seed were selected after observing all outcomes.",
         40, True, fill="#A85617", anchor="ma")
    save_image(image, out)
    return groups, points


def write_csv(groups: list[dict], out: Path) -> None:
    with out.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "group", "seed_start", "seed_end", "fixed_mean_t", "learned_mean_t",
            "learned_minus_fixed_mean_t", "delta_ci95_low", "delta_ci95_high",
            "fixed_all_safe", "learned_all_safe",
        ])
        for row in groups:
            writer.writerow([
                row["group"], row["seed_start"], row["seed_end"],
                row["fixed"]["mean"], row["learned"]["mean"], row["delta"]["mean"],
                row["delta"]["ci95_low"], row["delta"]["ci95_high"],
                row["fixed_all_safe"], row["learned_all_safe"],
            ])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--group-size", type=int, default=20)
    args = parser.parse_args()
    scan = json.loads(args.input.read_text(encoding="utf-8"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    groups, _points = create_figure(scan, args.output, args.group_size)
    write_csv(groups, args.csv)


if __name__ == "__main__":
    main()

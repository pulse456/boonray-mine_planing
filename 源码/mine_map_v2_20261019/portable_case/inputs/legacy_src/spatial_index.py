"""Lightweight spatial index for map matching GPS points to road segments."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

M_PER_DEG_LAT = 111_320.0


def m_per_deg_lon(lat: float) -> float:
    return M_PER_DEG_LAT * math.cos(math.radians(lat))


def to_xy(lon: float, lat: float, ref_lat: float) -> tuple[float, float]:
    return lon * m_per_deg_lon(ref_lat), lat * M_PER_DEG_LAT


@dataclass(frozen=True)
class IndexedSegment:
    idx: int
    segment_id: str
    lane_uid: str | None
    x1: float
    y1: float
    x2: float
    y2: float
    z1: float
    z2: float
    distance_m: float
    grade_ab_pct: float
    grade_ba_pct: float
    speed_limit: float | int | None
    temp_road: bool | None
    raw: dict


class SegmentSpatialIndex:
    def __init__(self, segments: list[dict], grid_size_m: float = 60.0, search_radius_m: float = 60.0):
        self.grid_size_m = float(grid_size_m)
        self.search_radius_m = float(search_radius_m)
        self.ref_lat = self._mean_lat(segments)
        self.segments = [self._index_segment(idx, seg) for idx, seg in enumerate(segments)]
        self.cells: dict[tuple[int, int], list[int]] = defaultdict(list)
        self._build()

    @staticmethod
    def _mean_lat(segments: list[dict]) -> float:
        total = 0.0
        count = 0
        for seg in segments:
            total += float(seg["y1"]) + float(seg["y2"])
            count += 2
        return total / max(1, count)

    def _index_segment(self, idx: int, seg: dict) -> IndexedSegment:
        x1, y1 = to_xy(float(seg["x1"]), float(seg["y1"]), self.ref_lat)
        x2, y2 = to_xy(float(seg["x2"]), float(seg["y2"]), self.ref_lat)
        return IndexedSegment(
            idx=idx,
            segment_id=str(seg["segment_id"]),
            lane_uid=seg.get("lane_uid"),
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            z1=float(seg.get("z1", 0.0) or 0.0),
            z2=float(seg.get("z2", 0.0) or 0.0),
            distance_m=float(seg.get("distance_m", 0.0) or 0.0),
            grade_ab_pct=float(seg.get("grade_ab_pct", 0.0) or 0.0),
            grade_ba_pct=float(seg.get("grade_ba_pct", 0.0) or 0.0),
            speed_limit=seg.get("speed_limit"),
            temp_road=seg.get("temp_road"),
            raw=seg,
        )

    def _cell(self, x: float, y: float) -> tuple[int, int]:
        return math.floor(x / self.grid_size_m), math.floor(y / self.grid_size_m)

    def _build(self) -> None:
        pad = self.search_radius_m
        for seg in self.segments:
            min_x = min(seg.x1, seg.x2) - pad
            max_x = max(seg.x1, seg.x2) + pad
            min_y = min(seg.y1, seg.y2) - pad
            max_y = max(seg.y1, seg.y2) + pad
            c1 = self._cell(min_x, min_y)
            c2 = self._cell(max_x, max_y)
            for cx in range(c1[0], c2[0] + 1):
                for cy in range(c1[1], c2[1] + 1):
                    self.cells[(cx, cy)].append(seg.idx)

    def candidate_indices(self, lon: float, lat: float) -> list[int]:
        x, y = to_xy(lon, lat, self.ref_lat)
        cx, cy = self._cell(x, y)
        radius_cells = max(1, math.ceil(self.search_radius_m / self.grid_size_m))
        seen = set()
        candidates: list[int] = []
        for ix in range(cx - radius_cells, cx + radius_cells + 1):
            for iy in range(cy - radius_cells, cy + radius_cells + 1):
                for idx in self.cells.get((ix, iy), []):
                    if idx not in seen:
                        seen.add(idx)
                        candidates.append(idx)
        return candidates

    def nearest(self, lon: float, lat: float, max_distance_m: float) -> tuple[IndexedSegment | None, float | None, float | None]:
        x, y = to_xy(lon, lat, self.ref_lat)
        best: IndexedSegment | None = None
        best_dist: float | None = None
        best_ratio: float | None = None
        for idx in self.candidate_indices(lon, lat):
            seg = self.segments[idx]
            dist, ratio = point_to_segment_distance_xy(x, y, seg)
            if best_dist is None or dist < best_dist:
                best = seg
                best_dist = dist
                best_ratio = ratio
        if best_dist is not None and best_dist <= max_distance_m:
            return best, best_dist, best_ratio
        return None, best_dist, best_ratio


def point_to_segment_distance_xy(px: float, py: float, seg: IndexedSegment) -> tuple[float, float]:
    vx = seg.x2 - seg.x1
    vy = seg.y2 - seg.y1
    wx = px - seg.x1
    wy = py - seg.y1
    denom = vx * vx + vy * vy
    ratio = 0.0 if denom == 0 else max(0.0, min(1.0, (wx * vx + wy * vy) / denom))
    cx = seg.x1 + ratio * vx
    cy = seg.y1 + ratio * vy
    return math.hypot(px - cx, py - cy), ratio


def direction_from_motion(prev_msg: dict | None, msg: dict, seg: IndexedSegment, ref_lat: float, min_motion_m: float = 0.2) -> str:
    if not prev_msg:
        return "unknown"
    px, py = to_xy(float(prev_msg["longitude"]), float(prev_msg["latitude"]), ref_lat)
    cx, cy = to_xy(float(msg["longitude"]), float(msg["latitude"]), ref_lat)
    mx = cx - px
    my = cy - py
    if math.hypot(mx, my) < min_motion_m:
        return "unknown"
    sx = seg.x2 - seg.x1
    sy = seg.y2 - seg.y1
    return "ab" if (mx * sx + my * sy) >= 0 else "ba"

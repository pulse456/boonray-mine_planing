"""Real road-network route queries for the policy comparison simulator."""

from __future__ import annotations

import heapq
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.energy_model import query_speed_energy
from src.stream_json import load_json


@dataclass(frozen=True)
class Edge:
    to_node: str
    segment_id: str
    direction: str
    distance_m: float
    travel_time_min: float
    soc_delta_pct: float
    from_xy: tuple[float, float]
    to_xy: tuple[float, float]
    connector: bool = False
    source: str = "unknown"
    confidence: str = "unknown"


@dataclass
class Route:
    from_id: str
    to_id: str
    truck_type: str
    payload_state: str
    travel_time_min: float
    soc_delta_pct: float
    distance_m: float
    points: list[tuple[float, float]]
    segment_ids: list[str]
    source_distance_m: dict[str, float]
    base_travel_time_min: float | None = None
    road_delay_min: float = 0.0
    road_overlap_equivalent: float = 0.0
    road_congestion_factor: float = 1.0


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1 = a
    lon2, lat2 = b
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


class RealRouteNetwork:
    def __init__(self, task_root: Path, connector_radius_m: float = 18.0):
        self.task_root = task_root
        self.connector_radius_m = connector_radius_m
        self.segments = load_json(task_root / "outputs" / "real_road_segments.json")["segments"]
        self.bounds = load_json(task_root / "web" / "viewer_data.json")["bounds"]
        self.nodes: dict[str, tuple[float, float]] = {}
        self.adj: dict[tuple[str, str, str], list[Edge]] = {}
        self.resource_nodes: dict[str, str] = {}
        self.route_cache: dict[tuple[str, str, str, str], Route] = {}
        self.diverse_route_cache: dict[
            tuple[str, str, str, str, int], tuple[Route, ...]
        ] = {}
        self.resource_topology_connector_count = 0
        self._build()

    def node_key(self, x: float, y: float) -> str:
        # Around this latitude, 5 decimals is roughly 0.8-1.1 m. It preserves
        # road geometry while joining segment endpoints that should coincide.
        return f"{round(x, 5):.5f},{round(y, 5):.5f}"

    def add_node(self, x: float, y: float) -> str:
        key = self.node_key(x, y)
        self.nodes.setdefault(key, (round(x, 7), round(y, 7)))
        return key

    def _append_edge(self, truck_type: str, payload: str, from_node: str, edge: Edge) -> None:
        self.adj.setdefault((truck_type, payload, from_node), []).append(edge)

    def _build(self) -> None:
        for segment in self.segments:
            a = self.add_node(segment["x1"], segment["y1"])
            b = self.add_node(segment["x2"], segment["y2"])
            for truck_type in ["dn145", "dn105"]:
                for payload in ["empty", "loaded"]:
                    for direction, from_node, to_node, from_xy, to_xy in [
                        ("ab", a, b, (segment["x1"], segment["y1"]), (segment["x2"], segment["y2"])),
                        ("ba", b, a, (segment["x2"], segment["y2"]), (segment["x1"], segment["y1"])),
                    ]:
                        result = query_speed_energy(truck_type, payload, segment, direction)
                        edge = Edge(
                            to_node=to_node,
                            segment_id=segment["segment_id"],
                            direction=direction,
                            distance_m=float(result.distance_m),
                            travel_time_min=float(result.travel_time_min),
                            soc_delta_pct=float(result.soc_delta_pct),
                            from_xy=(float(from_xy[0]), float(from_xy[1])),
                            to_xy=(float(to_xy[0]), float(to_xy[1])),
                            source=result.source,
                            confidence=result.confidence,
                        )
                        self._append_edge(truck_type, payload, from_node, edge)
        self._add_resource_topology_connectors()
        self._add_nearby_connectors()

    def _add_resource_topology_connectors(self) -> None:
        """Honor explicit successor links only when GPS also observes the lane pair."""
        lane_path = self.task_root / "outputs" / "real_lanes.json"
        if not lane_path.exists():
            return
        if os.environ.get("BOONRAY_DISABLE_GPS_TOPOLOGY") == "1":
            return
        topology_override = os.environ.get("BOONRAY_GPS_TOPOLOGY_PATH")
        topology_path = (
            Path(topology_override).resolve()
            if topology_override
            else self.task_root / "outputs" / "gps_observed_topology.json"
        )
        if not topology_path.exists():
            return
        observed_by_lane_pair: dict[tuple[str, str], int] = {}
        topology = load_json(topology_path)
        for item in topology.get("observed_transitions", []):
            key = (str(item.get("from_lane_uid")), str(item.get("to_lane_uid")))
            observed_by_lane_pair[key] = (
                observed_by_lane_pair.get(key, 0) + int(item.get("count", 0))
            )
        lanes = load_json(lane_path).get("lanes", [])
        by_lane_segments: dict[str, list[dict[str, Any]]] = {}
        for segment in self.segments:
            by_lane_segments.setdefault(str(segment.get("lane_uid")), []).append(segment)
        terminal_nodes: dict[str, tuple[str, str]] = {}
        for lane_uid, segments in by_lane_segments.items():
            ordered = sorted(segments, key=lambda item: str(item["segment_id"]))
            terminal_nodes[lane_uid] = (
                self.node_key(float(ordered[0]["x1"]), float(ordered[0]["y1"])),
                self.node_key(float(ordered[-1]["x2"]), float(ordered[-1]["y2"])),
            )

        added_pairs: set[tuple[str, str]] = set()
        for lane in lanes:
            lane_uid = str(lane.get("uid"))
            terminals = terminal_nodes.get(lane_uid)
            if not terminals:
                continue
            _, lane_end = terminals
            for successor_uid in lane.get("successor_uid") or []:
                successor_uid = str(successor_uid)
                if observed_by_lane_pair.get((lane_uid, successor_uid), 0) < 20:
                    continue
                successor = terminal_nodes.get(successor_uid)
                if not successor:
                    continue
                successor_start, _ = successor
                if lane_end == successor_start:
                    continue
                gap = haversine_m(self.nodes[lane_end], self.nodes[successor_start])
                # Below the normal connector radius the geometric stitcher
                # already handles the link. Larger gaps need explicit resource
                # topology evidence; very large gaps are rejected as suspect.
                if gap <= self.connector_radius_m or gap > 60.0:
                    continue
                pair = (lane_end, successor_start)
                if pair in added_pairs:
                    continue
                added_pairs.add(pair)
                self.resource_topology_connector_count += 1
                travel = gap / 1000.0 / 12.0 * 60.0
                for truck_type in ["dn145", "dn105"]:
                    for payload in ["empty", "loaded"]:
                        soc = gap / 1000.0 * (0.72 if payload == "empty" else 3.15)
                        for from_node, to_node, direction in [
                            (lane_end, successor_start, "ab"),
                            (successor_start, lane_end, "ba"),
                        ]:
                            self._append_edge(
                                truck_type,
                                payload,
                                from_node,
                                Edge(
                                    to_node,
                                    "resource_topology_connector",
                                    direction,
                                    gap,
                                    travel,
                                    soc,
                                    self.nodes[from_node],
                                    self.nodes[to_node],
                                    True,
                                    "resource_successor_topology",
                                    "high",
                                ),
                            )

    def _bucket_key(self, xy: tuple[float, float], meters: float) -> tuple[int, int]:
        lon, lat = xy
        lat_step = meters / 111320.0
        lon_step = meters / (111320.0 * max(0.1, math.cos(math.radians(lat))))
        return (int(lon / lon_step), int(lat / lat_step))

    def _add_nearby_connectors(self) -> None:
        bucket_size = self.connector_radius_m
        buckets: dict[tuple[int, int], list[str]] = {}
        for node, xy in self.nodes.items():
            buckets.setdefault(self._bucket_key(xy, bucket_size), []).append(node)

        connector_pairs: set[tuple[str, str]] = set()
        for node, xy in self.nodes.items():
            bx, by = self._bucket_key(xy, bucket_size)
            for dx in [-1, 0, 1]:
                for dy in [-1, 0, 1]:
                    for other in buckets.get((bx + dx, by + dy), []):
                        if node >= other:
                            continue
                        dist = haversine_m(xy, self.nodes[other])
                        if 0.2 < dist <= self.connector_radius_m:
                            connector_pairs.add((node, other))

        for a, b in connector_pairs:
            ax, ay = self.nodes[a]
            bx, by = self.nodes[b]
            dist = haversine_m((ax, ay), (bx, by))
            # Very short connector between almost-touching lane endpoints.
            # It represents intersection/topology stitching, not mine haulage.
            travel = dist / 1000.0 / 12.0 * 60.0
            for truck_type in ["dn145", "dn105"]:
                for payload in ["empty", "loaded"]:
                    soc = dist / 1000.0 * (0.72 if payload == "empty" else 3.15)
                    self._append_edge(
                        truck_type,
                        payload,
                        a,
                        Edge(
                            b,
                            "connector",
                            "ab",
                            dist,
                            travel,
                            soc,
                            (ax, ay),
                            (bx, by),
                            True,
                            "connector_assumption",
                            "low",
                        ),
                    )
                    self._append_edge(
                        truck_type,
                        payload,
                        b,
                        Edge(
                            a,
                            "connector",
                            "ba",
                            dist,
                            travel,
                            soc,
                            (bx, by),
                            (ax, ay),
                            True,
                            "connector_assumption",
                            "low",
                        ),
                    )

    def nearest_node(self, x: float, y: float) -> str:
        target = (x, y)
        return min(self.nodes, key=lambda node: haversine_m(target, self.nodes[node]))

    def bind_resources(self, resources: dict[str, Any]) -> dict[str, str]:
        all_resources = [
            resources["parking"],
            resources["coal_dump"],
            resources["spoil_dump"],
            *resources["shovels"],
            *resources["stations"],
        ]
        self.resource_nodes = {
            item["id"]: self.nearest_node(float(item["x"]), float(item["y"]))
            for item in all_resources
        }
        return dict(self.resource_nodes)

    def shortest_route(self, from_id: str, to_id: str, truck_type: str, payload_state: str) -> Route:
        key = (from_id, to_id, truck_type, payload_state)
        if key in self.route_cache:
            return self.route_cache[key]
        if from_id not in self.resource_nodes or to_id not in self.resource_nodes:
            raise KeyError(f"resource not bound: {from_id} -> {to_id}")
        source = self.resource_nodes[from_id]
        target = self.resource_nodes[to_id]
        route = self._dijkstra(source, target, from_id, to_id, truck_type, payload_state)
        self.route_cache[key] = route
        return route

    def diverse_routes(
        self,
        from_id: str,
        to_id: str,
        truck_type: str,
        payload_state: str,
        k: int = 3,
    ) -> tuple[Route, ...]:
        """Return short, topologically distinct routes for hierarchical RL.

        The reconstructed mine graph contains many sub-metre connector
        alternatives.  A literal k-shortest enumeration therefore returns
        visually identical paths.  Repeatedly penalising physical road
        segments produces the shortest useful alternatives while retaining a
        1.5x detour bound.
        """

        if k < 1:
            raise ValueError("k must be positive")
        key = (from_id, to_id, truck_type, payload_state, int(k))
        cached = self.diverse_route_cache.get(key)
        if cached is not None:
            return cached
        if from_id not in self.resource_nodes or to_id not in self.resource_nodes:
            raise KeyError(f"resource not bound: {from_id} -> {to_id}")
        source = self.resource_nodes[from_id]
        target = self.resource_nodes[to_id]
        shortest = self.shortest_route(from_id, to_id, truck_type, payload_state)
        routes = [shortest]
        signatures = {tuple(shortest.segment_ids)}
        segment_penalties: dict[str, int] = {
            segment_id: 1 for segment_id in shortest.segment_ids
        }
        for _attempt in range(max(6, k * 4)):
            edges = self._penalized_dijkstra_edges(
                source,
                target,
                truck_type,
                payload_state,
                segment_penalties,
            )
            route = self._route_from_edges(
                edges,
                source,
                target,
                from_id,
                to_id,
                truck_type,
                payload_state,
            )
            for segment_id in route.segment_ids:
                segment_penalties[segment_id] = (
                    segment_penalties.get(segment_id, 0) + 1
                )
            signature = tuple(route.segment_ids)
            if signature in signatures:
                continue
            if route.travel_time_min > shortest.travel_time_min * 1.5 + 1e-9:
                continue
            signatures.add(signature)
            routes.append(route)
            if len(routes) >= k:
                break
        routes.sort(key=lambda item: item.travel_time_min)
        result = tuple(routes[:k])
        self.diverse_route_cache[key] = result
        return result

    def _penalized_dijkstra_edges(
        self,
        source: str,
        target: str,
        truck_type: str,
        payload_state: str,
        segment_penalties: dict[str, int],
    ) -> list[Edge]:
        heap: list[tuple[float, str]] = [(0.0, source)]
        best = {source: 0.0}
        prev: dict[str, tuple[str, Edge]] = {}
        while heap:
            cost, node = heapq.heappop(heap)
            if node == target:
                break
            if cost > best.get(node, float("inf")):
                continue
            for edge in self.adj.get((truck_type, payload_state, node), []):
                penalty = segment_penalties.get(edge.segment_id, 0)
                next_cost = cost + edge.travel_time_min * (1.0 + penalty)
                if next_cost < best.get(edge.to_node, float("inf")):
                    best[edge.to_node] = next_cost
                    prev[edge.to_node] = (node, edge)
                    heapq.heappush(heap, (next_cost, edge.to_node))
        if target not in best:
            raise RuntimeError("no penalized alternative path on real road network")
        edges: list[Edge] = []
        node = target
        while node != source:
            parent, edge = prev[node]
            edges.append(edge)
            node = parent
        edges.reverse()
        return edges

    def _route_from_edges(
        self,
        edges: list[Edge],
        source: str,
        target: str,
        from_id: str,
        to_id: str,
        truck_type: str,
        payload_state: str,
    ) -> Route:
        points: list[tuple[float, float]] = []
        for edge in edges:
            if not points:
                points.append(edge.from_xy)
            points.append(edge.to_xy)
        if not points:
            points = [self.nodes[source], self.nodes[target]]
        return Route(
            from_id=from_id,
            to_id=to_id,
            truck_type=truck_type,
            payload_state=payload_state,
            travel_time_min=round(sum(edge.travel_time_min for edge in edges), 5),
            soc_delta_pct=round(sum(edge.soc_delta_pct for edge in edges), 5),
            distance_m=round(sum(edge.distance_m for edge in edges), 3),
            points=points,
            segment_ids=[edge.segment_id for edge in edges if not edge.connector],
            source_distance_m={
                edge_source: round(
                    sum(
                        edge.distance_m
                        for edge in edges
                        if edge.source == edge_source
                    ),
                    3,
                )
                for edge_source in sorted({edge.source for edge in edges})
            },
        )

    def _dijkstra(self, source: str, target: str, from_id: str, to_id: str, truck_type: str, payload_state: str) -> Route:
        heap: list[tuple[float, str]] = [(0.0, source)]
        best = {source: 0.0}
        prev: dict[str, tuple[str, Edge]] = {}
        while heap:
            cost, node = heapq.heappop(heap)
            if node == target:
                break
            if cost > best.get(node, float("inf")):
                continue
            for edge in self.adj.get((truck_type, payload_state, node), []):
                next_cost = cost + edge.travel_time_min
                if next_cost < best.get(edge.to_node, float("inf")):
                    best[edge.to_node] = next_cost
                    prev[edge.to_node] = (node, edge)
                    heapq.heappush(heap, (next_cost, edge.to_node))
        if target not in best:
            raise RuntimeError(f"no path on real road network: {from_id} -> {to_id}")

        edges: list[Edge] = []
        node = target
        while node != source:
            parent, edge = prev[node]
            edges.append(edge)
            node = parent
        edges.reverse()

        route = self._route_from_edges(
            edges,
            source,
            target,
            from_id,
            to_id,
            truck_type,
            payload_state,
        )
        return route

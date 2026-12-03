"""Independent replay checks for serialized mine-haul simulation logs.

The checker deliberately consumes exported records rather than simulator
objects or admission predicates.  It reconstructs truck SOC from routes,
checks truck/resource timelines, replays the configured station inventory,
and verifies shift-end return state.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping
from joint_fields import route_factor, service_factor
from types import SimpleNamespace


TRAVEL_PAYLOAD = {
    "to_loader": "empty",
    "loaded_haul": "loaded",
    "to_swap": "empty",
    "returning": "empty",
}


def audit_serialized_log(
    log: Mapping[str, Any],
    route_network: Any,
    *,
    transport_reserve_soc_pct: float,
    swap_arrival_soc_pct: float,
    tolerance: float = 0.01,
) -> dict[str, Any]:
    """Replay one completed log without calling simulator feasibility code."""

    violations: list[dict[str, Any]] = []
    margins = {
        "minimum_soc_pct": float("inf"),
        "minimum_transport_reserve_margin_pct": float("inf"),
        "minimum_swap_arrival_margin_pct": float("inf"),
        "minimum_return_margin_pct": float("inf"),
        "minimum_resource_gap_min": float("inf"),
        "minimum_pack_ready_margin_min": float("inf"),
    }
    shift_min = float(log["shift_min"])
    scenario = dict(log["scenario"])
    travel_factor = float(scenario.get("travel_time_factor", 1.0))
    true_soh_pct = float(scenario.get("true_soh_pct", 100.0))
    if not 0.0 < true_soh_pct <= 100.0:
        raise ValueError("true_soh_pct must be in (0, 100]")
    energy_factor = float(scenario.get("energy_factor", 1.0)) * 100.0 / true_soh_pct
    congestion_enabled = bool(scenario.get("road_congestion_enabled", False))
    max_congestion_delay_pct = float(
        scenario.get("road_congestion_max_delay_pct", 0.0)
    )
    packs_per_station = int(scenario.get("battery_packs_per_station", 5))
    if packs_per_station <= 0:
        raise ValueError("battery_packs_per_station must be positive")

    traces_by_truck: dict[str, list[dict[str, Any]]] = defaultdict(list)
    swap_arrival_soc = {}
    for raw in log["trace_segments"]:
        segment = dict(raw)
        traces_by_truck[str(segment["truck_id"])].append(segment)
        if scenario.get('joint_noise_version') and segment['state'] in ('loading','dumping','swapping'):
            state = segment['state']
            kind = {'loading':'loading','dumping':'unloading','swapping':'swapping'}[state]
            rid = str(segment['target_id'])
            if state == 'loading':
                nominal = float(scenario['service_baselines'][rid])
            elif state == 'dumping':
                nominal = (3. if segment['material']=='coal' else 2.3)*float(scenario['dump_time_factor'])
            else:
                nominal = float(scenario['swap_service_minutes'])
            amplitude = scenario[{'loading':'loading_time_variation_pct','dumping':'unloading_time_variation_pct','swapping':'swap_time_variation_pct'}[state]]
            expected = nominal*service_factor(int(scenario['joint_seed']),kind,rid,int(segment['service_ordinal']),amplitude)
            if abs(float(segment['end'])-float(segment['start'])-expected) > .003:
                violations.append({'kind':'service_duration_reconstruction_mismatch','truck_id':segment['truck_id'],'state':state})

    for truck_id, initial in log["initial_trucks"].items():
        truck_type = str(initial["truck_type"])
        soc = float(initial["soc_pct"])
        location = str(initial["location_id"])
        margins["minimum_soc_pct"] = min(margins["minimum_soc_pct"], soc)
        previous_end = 0.0
        for segment in sorted(
            traces_by_truck.get(truck_id, []),
            # Python's stable sort retains recorded transition order for ties.
            # Alphabetical state order reverses zero-duration moves between
            # co-located logical facilities (queue/swap can precede to_swap).
            key=lambda item: (float(item["start"]), float(item["end"])),
        ):
            start = float(segment["start"])
            end = float(segment["end"])
            state = str(segment["state"])
            start_location = str(segment["from"])
            end_location = str(segment["to"])
            if start + tolerance < previous_end:
                violations.append({"kind": "truck_overlap", "truck_id": truck_id, "start": start, "previous_end": previous_end})
            if end < start - tolerance:
                violations.append({"kind": "nonpositive_trace", "truck_id": truck_id, "state": state})
            if end > shift_min + tolerance:
                violations.append({"kind": "trace_beyond_shift", "truck_id": truck_id, "state": state, "end": end})
            if start_location != location:
                violations.append({"kind": "location_discontinuity", "truck_id": truck_id, "expected": location, "actual": start_location, "state": state})

            payload_state = TRAVEL_PAYLOAD.get(state)
            if payload_state is not None:
                shortest = route_network.shortest_route(
                    start_location,
                    end_location,
                    truck_type,
                    payload_state,
                )
                declared_segments = tuple(segment.get("segment_ids") or ())
                route = shortest
                if declared_segments and declared_segments != tuple(shortest.segment_ids):
                    candidates = route_network.diverse_routes(
                        start_location,
                        end_location,
                        truck_type,
                        payload_state,
                        k=3,
                    )
                    matched = next(
                        (
                            item
                            for item in candidates
                            if tuple(item.segment_ids) == declared_segments
                        ),
                        None,
                    )
                    if matched is None:
                        violations.append(
                            {
                                "kind": "unknown_route_segments",
                                "truck_id": truck_id,
                                "state": state,
                                "segment_ids": list(declared_segments),
                            }
                        )
                    else:
                        route = matched
                base_duration = float(route.travel_time_min) * travel_factor
                reported_base = segment.get("base_travel_time_min")
                if (
                    reported_base is not None
                    and abs(float(reported_base) - base_duration) > 0.02
                ):
                    violations.append(
                        {
                            "kind": "route_base_duration_mismatch",
                            "truck_id": truck_id,
                            "state": state,
                            "reported": float(reported_base),
                            "reconstructed": base_duration,
                        }
                    )
                road_delay = float(segment.get("road_delay_min") or 0.0)
                expected_duration = base_duration + road_delay
                if scenario.get('joint_noise_version'):
                    departure = float(segment['travel_departure_min'])
                    expected_duration = base_duration * route_factor(int(scenario['joint_seed']), route, 'execution_travel', scenario, departure)
                    predicted_energy = float(route.soc_delta_pct) * route_factor(int(scenario['joint_seed']), route, 'energy_forecast', scenario)
                    if abs(float(segment['planned_soc_delta_pct'])-predicted_energy) > .02:
                        violations.append({'kind':'forecast_energy_reconstruction_mismatch','truck_id':truck_id,'state':state})
                if road_delay < -tolerance:
                    violations.append({
                        "kind": "negative_road_delay",
                        "truck_id": truck_id,
                        "state": state,
                        "road_delay_min": road_delay,
                    })
                if not congestion_enabled and road_delay > tolerance:
                    violations.append({
                        "kind": "unexpected_road_delay",
                        "truck_id": truck_id,
                        "state": state,
                        "road_delay_min": road_delay,
                    })
                if road_delay > base_duration * max_congestion_delay_pct + tolerance:
                    violations.append({
                        "kind": "road_delay_above_configured_bound",
                        "truck_id": truck_id,
                        "state": state,
                        "road_delay_min": road_delay,
                    })
                if abs((end - start) - expected_duration) > 0.02:
                    violations.append({
                        "kind": "route_duration_mismatch",
                        "truck_id": truck_id,
                        "state": state,
                        "observed": end - start,
                        "expected": expected_duration,
                    })
                soc -= float(route.soc_delta_pct) * energy_factor
                reported_realized = segment.get("realized_soc_delta_pct")
                if (
                    reported_realized is not None
                    and abs(float(reported_realized) - float(route.soc_delta_pct) * energy_factor) > 0.02
                ):
                    violations.append(
                        {
                            "kind": "realized_soc_delta_mismatch",
                            "truck_id": truck_id,
                            "state": state,
                            "reported": float(reported_realized),
                            "reconstructed": float(route.soc_delta_pct) * energy_factor,
                        }
                    )
                margins["minimum_soc_pct"] = min(margins["minimum_soc_pct"], soc)
                if state == "loaded_haul":
                    margins["minimum_transport_reserve_margin_pct"] = min(
                        margins["minimum_transport_reserve_margin_pct"],
                        soc - transport_reserve_soc_pct,
                    )
                elif state == "to_swap":
                    margins["minimum_swap_arrival_margin_pct"] = min(
                        margins["minimum_swap_arrival_margin_pct"],
                        soc - swap_arrival_soc_pct,
                    )
                elif state == "returning":
                    margins["minimum_return_margin_pct"] = min(
                        margins["minimum_return_margin_pct"],
                        soc - swap_arrival_soc_pct,
                    )
            if state == "swapping":
                swap_arrival_soc[(truck_id,str(segment['target_id']),round(start,3))]=soc
                soc = 100.0
            location = end_location
            previous_end = max(previous_end, end)

        final = log["final_trucks"][truck_id]
        if str(final["location_id"]) != str(initial["home_parking_id"]):
            violations.append({"kind": "not_returned", "truck_id": truck_id, "location": final["location_id"]})
        if location != str(final["location_id"]):
            violations.append({"kind": "final_location_mismatch", "truck_id": truck_id, "replayed": location, "reported": final["location_id"]})
        if abs(soc - float(final["soc_pct"])) > 0.02:
            violations.append({"kind": "final_soc_mismatch", "truck_id": truck_id, "replayed": soc, "reported": final["soc_pct"]})

    reservations_by_resource: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for raw in log["reservations"]:
        reservations_by_resource[str(raw["resource_id"])].append(dict(raw))
    for resource_id, items in reservations_by_resource.items():
        previous_end = None
        for item in sorted(items, key=lambda value: (float(value["start"]), float(value["end"]), str(value["truck_id"]))):
            start = float(item["start"])
            end = float(item["end"])
            if previous_end is not None:
                gap = start - previous_end
                margins["minimum_resource_gap_min"] = min(margins["minimum_resource_gap_min"], gap)
                if gap < -tolerance:
                    violations.append({"kind": "resource_overlap", "resource_id": resource_id, "gap_min": gap})
            previous_end = max(previous_end or end, end)
            expected_state = {"loading":"loading","unloading":"dumping","battery_swap":"swapping"}[item["kind"]]
            match = any(
                segment["truck_id"] == item["truck_id"]
                and segment["state"] == expected_state
                and segment.get("target_id") == resource_id
                and abs(float(segment["start"]) - start) <= tolerance
                and abs(float(segment["end"]) - end) <= tolerance
                for segment in traces_by_truck.get(str(item["truck_id"]), [])
            )
            if not match:
                violations.append({"kind": "reservation_trace_mismatch", "resource_id": resource_id, "truck_id": item["truck_id"]})

    swaps_by_station: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for segment in log["trace_segments"]:
        if segment["state"] == "swapping":
            swaps_by_station[str(segment["target_id"])].append(dict(segment))
    for station_id, swaps in swaps_by_station.items():
        pack_ready = [0.0] * packs_per_station
        for segment in sorted(swaps, key=lambda item: (float(item["start"]), str(item["truck_id"]))):
            start = float(segment["start"])
            pack_index = min(range(len(pack_ready)), key=pack_ready.__getitem__)
            ready_margin = start - pack_ready[pack_index]
            margins["minimum_pack_ready_margin_min"] = min(
                margins["minimum_pack_ready_margin_min"], ready_margin
            )
            if ready_margin < -tolerance:
                violations.append({"kind": "pack_inventory_shortfall", "station_id": station_id, "truck_id": segment["truck_id"], "margin_min": ready_margin})
            if scenario.get('charging_model')=='linear_deficit_after_swap_completion':
                observed_soc=swap_arrival_soc[(str(segment['truck_id']),station_id,round(start,3))]
                reference=float(scenario['charge_reference_soc_pct']);minutes=float(scenario['charge_reference_minutes'])
                expected_charge=minutes*max(0.,100.-observed_soc)/(100.-reference)
                expected_ready=float(segment['end'])+expected_charge
                pack_ready[pack_index]=expected_ready
                entries=[e for e in log.get('charging_events',[]) if e['truck_id']==segment['truck_id'] and e['station_id']==station_id and abs(e['service_start']-start)<=.002]
                if len(entries)!=1:
                    violations.append({'kind':'charging_event_missing_or_duplicate','truck_id':segment['truck_id'],'station_id':station_id})
                else:
                    e=entries[0]
                    if any(abs(float(e[key])-value)>.02 for key,value in [('arrival_soc_pct',observed_soc),('charge_minutes',expected_charge),('charge_start',float(segment['end'])),('ready_at',expected_ready)]):
                        violations.append({'kind':'charging_reconstruction_mismatch','truck_id':segment['truck_id'],'station_id':station_id})
            else:
                pack_ready[pack_index] = start + 60.0

    completed_dumps = sum(
        1
        for segment in log["trace_segments"]
        if segment["state"] == "dumping" and float(segment["end"]) <= shift_min + tolerance
    )
    completed_swaps = sum(
        1
        for segment in log["trace_segments"]
        if segment["state"] == "swapping" and float(segment["end"]) <= shift_min + tolerance
    )
    scheduled_swaps=sum(segment['state']=='swapping' for segment in log['trace_segments'])
    if scenario.get('charging_model')=='linear_deficit_after_swap_completion' and len(log.get('charging_events',[]))!=scheduled_swaps:
        violations.append({'kind':'charging_event_count_mismatch','charges':len(log.get('charging_events',[])),'scheduled_swaps':scheduled_swaps})
    if completed_dumps != len(log["production_events"]):
        violations.append({"kind": "production_event_count_mismatch", "traces": completed_dumps, "events": len(log["production_events"])})
    if completed_swaps != len(log["swap_events"]):
        violations.append({"kind": "swap_event_count_mismatch", "traces": completed_swaps, "events": len(log["swap_events"])})
    if log["hard_constraint_events"]:
        violations.append({"kind": "simulator_hard_constraint_events", "count": len(log["hard_constraint_events"])})

    for key in ['minimum_soc_pct','minimum_transport_reserve_margin_pct','minimum_swap_arrival_margin_pct','minimum_return_margin_pct']:
        if margins[key] < -tolerance:
            violations.append({'kind':'soc_safety_margin_shortfall','margin':key,'value':margins[key]})
    for event in log['production_events']:
        facility=route_network.facilities.get(event['dump_id'])
        valid_type='coal_unload' if event['material']=='coal' else 'spoil_dump'
        if facility is None or facility['type']!=valid_type:
            violations.append({'kind':'material_destination_mismatch','truck_id':event['truck_id']})
    for key, value in list(margins.items()):
        if value == float("inf"):
            margins[key] = None
        else:
            margins[key] = round(float(value), 6)
    return {
        "passed": not violations,
        "violation_count": len(violations),
        "violations": violations,
        "margins": margins,
        "trace_count": len(log["trace_segments"]),
        "reservation_count": len(log["reservations"]),
        "production_event_count": len(log["production_events"]),
        "swap_event_count": len(log["swap_events"]),
        "return_event_count": len(log["return_events"]),
    }

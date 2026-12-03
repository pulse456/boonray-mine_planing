"""Incident-gated public station calendars for the frozen SS-AMBC dispatcher."""

from collections import Counter

from consistent_dispatch import ConsistentDecoder
from fair_dispatch import clone


RECOVERY_MIN = 120.


def offered_slots(station_state, now, count, travel_ready, service, recharge):
    """Unique bay/pack starts, including a conservative bound for returned packs."""
    packs, bay = list(station_state[0]), station_state[1]
    starts = []
    for _ in range(count):
        pack = min(range(len(packs)), key=packs.__getitem__)
        start = max(now, bay, packs[pack], travel_ready)
        starts.append(start)
        bay = start + service
        packs[pack] = bay + recharge
    return starts


class StationDecoder(ConsistentDecoder):
    def action(self, action, loc, soc, at, home, state, commit=False):
        if action[0] != "swap" or not self.forced_first or self.forced_first[0] != action:
            return super().action(action, loc, soc, at, home, state, commit)
        planned = clone(state)
        planned[1][action[1]][1] = max(planned[1][action[1]][1], self.forced_first[1])
        value = super().action(action, loc, soc, at, home, planned, commit)
        if value is not None and commit:
            state[:] = planned
        return value


def policy(parent, preventive):
    class SwapRecovery(parent):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.recovery_counts = Counter()
            self.recovery_changes = []
            self.station_slots = {}

        def active(self):
            return self.base.observed_swap_recovery() is not None

        def planner(self, trucks, now):
            decoder = super().planner(trucks, now)
            if not self.active():
                return decoder
            # The base snapshot already includes public forecasts of inbound
            # swaps. Use its resulting calendars without counting them twice.
            return StationDecoder(decoder.s, decoder.intervals)

        def clear_batch(self, trucks, now):
            if not self.active():
                return super().clear_batch(trucks, now)
            self.recovery_counts["active_batches"] += 1
            eligible = [truck for truck in trucks if truck.soc < self.config.preventive_swap_soc]
            self.station_slots = {}
            if len(eligible) > 1:
                decoder = self.planner(trucks, now)
                for sid, calendar in decoder.s.stations.items():
                    travel_ready = min(now + decoder.s.route(t.loc_id, sid, "empty")[0]
                                       for t in eligible)
                    self.station_slots[sid] = offered_slots(
                        calendar, now, len(eligible), travel_ready, decoder.s.swap_minutes,
                        decoder.s.charge(19.))
            try:
                return super().clear_batch(trucks, now)
            finally:
                self.station_slots = {}

        def chain_value(self, chain, now):
            value = super().chain_value(chain, now)
            if self.active() and chain and chain[0]["kind"] == "swap":
                # Explicit first-swap delay in truck-minutes. This is a
                # secondary time cost under the unchanged production credit.
                value -= chain[0]["queue"]
            return value

        def options(self, truck, now, batch_size, decoder, full_exit=False):
            choices = super().options(truck, now, batch_size, decoder, full_exit)
            if not self.active():
                return choices
            raw = self._variants.get(truck.truck_id)
            if not raw or not any(o.get("first_action", (None,))[0] == "swap" for o in raw):
                return choices
            # A shared station offer is one start, not multiple copies of
            # the same earliest time. Sequential execution still revalidates.
            non_swaps = [o for o in raw if o["kind"] != "swap"]
            swaps = [o for o in raw if o["kind"] == "swap"]
            offers = []
            if self.station_slots:
                stations = {o["station"].station_id: o for o in swaps}
                for sid, option in stations.items():
                    for index, at in enumerate(self.station_slots[sid]):
                        value = self.evaluate(decoder, truck, option["first_action"], now, slot_start=at)
                        if value and (value["predicted_productions"] or truck.soc < self.config.force_swap_soc):
                            offers.append(dict(option, **value, task_id=f"swap:{sid}#{index}"))
                if offers:
                    self.recovery_counts["calendar_offers"] += len(offers)
                    swaps = offers
                else:
                    self.recovery_counts["calendar_fallbacks"] += 1
            if preventive:
                non_swaps = self.review_after_haul(truck, now, decoder, non_swaps, swaps)
            new = non_swaps + swaps
            self._variants[truck.truck_id] = new
            grouped = {}
            for option in new:
                key = (option["kind"], option["task_id"])
                if key not in grouped or option["cost"] < grouped[key]["cost"]:
                    grouped[key] = option
            return list(grouped.values())

        def review_after_haul(self, truck, now, decoder, transport, swaps):
            if truck.soc < self.config.force_swap_soc:
                return transport
            # Review one leading transport candidate for each material, then
            # check equivalent alternatives for the same load/dump chain.
            material = {o["shovel"].material for o in transport if o["kind"] == "transport"}
            retained = {id(o) for o in transport}
            for mat in sorted(material):
                actions = [o for o in transport if o["kind"] == "transport"
                           and o["shovel"].material == mat]
                best = min(actions, key=lambda o: (o["cost"], o["task_id"]))
                first = best["first"]
                chain = best["planned_chain"]
                needs_swap = (first["soc"] < self.config.force_swap_soc
                              or (len(chain) > 1 and chain[1]["kind"] == "swap"))
                if not needs_swap:
                    continue
                equivalent = []
                for option in swaps:
                    work = [leg for leg in option["planned_chain"] if leg["tons"]]
                    if (work and self.shovel_by_id[work[0]["action"][1]].material == mat
                            and option["predicted_productions"] >= best["predicted_productions"]
                            and work[-1]["finish"] <= now + RECOVERY_MIN):
                        equivalent.append((option, work[-1]["finish"]))
                if not equivalent:
                    continue
                self.recovery_counts["preventive_rechecks"] += 1
                earliest, finish = min(equivalent, key=lambda pair: (pair[1], pair[0]["cost"]))
                later = self.swap_after_haul(decoder, first, truck)
                # If the next haul leaves only a delayed/no feasible swap,
                # require the already-checked swap-first chain to recover the
                # same production by the time the delayed swap completes.
                if later is None or finish < later - 1e-9:
                    action = best["first_action"]
                    for option in actions:
                        if option["first_action"] == action:
                            retained.remove(id(option))
                    self.recovery_counts["transport_options_retimed"] += 1
                    self.recovery_changes.append(dict(
                        time=now, truck=truck.truck_id, material=mat,
                        reviewed_transport=action, later_swap_finish=later,
                        earlier_swap_station=earliest["station"].station_id, swap_first_production_finish=finish,
                    ))
            return [o for o in transport if id(o) in retained]

        def swap_after_haul(self, decoder, first, truck):
            forecasts = []
            state = decoder.clone()
            for sid in decoder.s.stations:
                swap = decoder.action(("swap", sid), first["loc"], first["soc"], first["finish"],
                                      truck.home_parking_id, state)
                if swap is not None:
                    forecasts.append(swap["finish"])
            return min(forecasts, default=None)

        def execute_assignment(self, truck, assignment, now):
            active = self.active()
            super().execute_assignment(truck, assignment, now)
            if active and assignment["kind"] == "swap":
                booked = self.base.pending_swap_arrivals.get(truck.truck_id)
                if booked:
                    station = booked["station"].station_id
                    self.recovery_counts["committed_swap_" + station] += 1
                    if assignment.get("slot_start") is not None:
                        self.recovery_counts["committed_calendar_offers"] += 1

    return SwapRecovery

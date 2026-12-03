"""Read-only instrumentation and a single immediate-clear switch for frozen B."""
from collections import Counter
from causal_dispatch import EnhancedD3QN


class InstrumentedB(EnhancedD3QN):
    disable_trigger = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.observations = Counter()
        self._costs = {}

    def effective_window(self, batch_start):
        return 0.0 if self.disable_trigger else super().effective_window(batch_start)

    def transport_bid(self, truck, shovel, now, duplicate_idx):
        before = dict(self.price_diagnostics)
        bid = super().transport_bid(truck, shovel, now, duplicate_idx)
        if bid is not None:
            credit = self.price_diagnostics['starvation_credit_min'] - before['starvation_credit_min']
            pressure = self.price_diagnostics['external_pressure_min'] - before['external_pressure_min']
            delta = -self.config.alpha * credit + self.config.beta * pressure
            self._costs[(truck.truck_id, bid['task_id'])] = (bid['cost'] - delta, bid['cost'])
            self.observations['transport_candidates'] += 1
            self.observations['nonzero_transport_corrections'] += abs(delta) > 1e-10
        return bid

    def swap_bid(self, truck, station, now, slot_idx=0):
        bid = super().swap_bid(truck, station, now, slot_idx)
        if bid is not None:
            ready, _ = self.base.public_station_state(station)
            delta = self.config.beta * self.base.swap_service_time * sum(t > now for t in ready) / max(1, len(ready))
            self._costs[(truck.truck_id, bid['task_id'])] = (bid['cost'] - delta, bid['cost'])
            self.observations['swap_candidates'] += 1
            self.observations['nonzero_swap_corrections'] += abs(delta) > 1e-10
        return bid

    def bids_for_truck(self, truck, now, batch_size):
        options = super().bids_for_truck(truck, now, batch_size)
        if options:
            original = min(options, key=lambda b: self._costs.get((truck.truck_id, b['task_id']), (b['cost'], b['cost']))[0])
            revised = min(options, key=lambda b: b['cost'])
            self.observations['candidate_sets'] += 1
            self.observations['retained_set_best_task_changed'] += original['task_id'] != revised['task_id']
        return options

    def run(self):
        kpi = super().run()
        kpi['ablation_diagnostics'] = dict(self.observations)
        kpi['b_price_diagnostics'] = dict(self.price_diagnostics)
        for key in ['d3qn_wait_count', 'd3qn_clear_count', 'd3qn_override_count', 'd3qn_q_count']:
            kpi[key] = getattr(self, key, 0)
        kpi['adaptive_close_reasons'] = dict(self.adaptive_close_reasons)
        return kpi


class ImmediatePricedB(InstrumentedB):
    disable_trigger = True

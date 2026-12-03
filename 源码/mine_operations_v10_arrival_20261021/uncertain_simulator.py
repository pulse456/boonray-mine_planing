"""Time uncertainty only; no energy perturbation and no new return guard."""
from dataclasses import replace
from travel_uncertainty import forecast_factor, execution_factor


class UncertainTravelMixin:
    def apply_road_congestion(self, route, start, *, commit=False, truck_id=None):
        if self.scenario.get('road_congestion_enabled', False):
            raise ValueError('This frozen experiment does not combine traffic capacity with travel noise')
        nominal = super().apply_road_congestion(route, start, commit=commit, truck_id=truck_id)
        prediction = nominal.travel_time_min * forecast_factor(self.seed, route, start, self.scenario)
        if commit:
            realized = nominal.travel_time_min * execution_factor(self.seed, route, start, self.scenario)
            # Existing execution reservation is private. Keep its true time consistent.
            item = self.road_travel_reservations[-1]
            item.update(end=float(start+realized), forecast_travel_time_min=prediction,
                        realized_time_perturbation_min=realized-nominal.travel_time_min)
            answer = replace(nominal, travel_time_min=realized)
            answer.forecast_travel_time_min = prediction
            answer.travel_departure_min = float(start)
            answer.realized_time_perturbation_min = realized-nominal.travel_time_min
            return answer
        return replace(nominal, travel_time_min=prediction)

    def add_trace(self, truck, start, end, start_id, end_id, state, material=None, target_id=None, route=None):
        before = len(self.trace_segments)
        super().add_trace(truck, start, end, start_id, end_id, state, material, target_id, route)
        if len(self.trace_segments) > before and route is not None:
            self.trace_segments[-1].update(
                travel_departure_min=float(start),
                forecast_travel_time_min=getattr(route, 'forecast_travel_time_min', None),
                realized_time_perturbation_min=getattr(route, 'realized_time_perturbation_min', 0.0))

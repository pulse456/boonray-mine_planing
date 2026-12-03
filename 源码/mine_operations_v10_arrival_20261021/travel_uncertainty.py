"""Reproducible scenario travel fields. No feedback from execution to forecast."""
import hashlib
import json
import math


def factor(seed, origin, target, truck_type, payload, depart, amplitude, bucket_min, field):
    if field not in ('forecast', 'execution'):
        raise ValueError('Unknown travel field')
    if not 0 <= amplitude < 1 or bucket_min <= 0:
        raise ValueError('Invalid travel-error scenario')
    key = [int(seed), field, str(origin), str(target), str(truck_type), str(payload),
           math.floor(float(depart) / bucket_min)]
    digest = hashlib.sha256(json.dumps(key, separators=(',', ':')).encode()).digest()
    u = (int.from_bytes(digest[:8], 'big') + 0.5) / (2**64)
    return 1 + amplitude * (2*u - 1)


def forecast_factor(seed, route, depart, scenario):
    return factor(seed, route.from_id, route.to_id, route.truck_type, route.payload_state, depart,
                  scenario.get('forecast_time_error_fraction', 0.05),
                  scenario.get('travel_field_bucket_min', 5.0), 'forecast')


def execution_factor(seed, route, depart, scenario):
    return factor(seed, route.from_id, route.to_id, route.truck_type, route.payload_state, depart,
                  scenario.get('execution_time_variation_fraction', 0.05),
                  scenario.get('travel_field_bucket_min', 5.0), 'execution')

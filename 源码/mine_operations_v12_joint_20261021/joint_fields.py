"""Stateless scenario fields; no execution draws in planning functions."""
import hashlib
import json
import math

SPEC = {
    'joint_noise_version': 'joint-routine.v1',
    'execution_travel_fraction': .10,
    'forecast_travel_fraction': .05,
    'energy_forecast_fraction': .10,
    'loading_time_variation_pct': .10,
    'unloading_time_variation_pct': .10,
    'swap_time_variation_pct': .10,
    'travel_field_bucket_min': 5.,
    'soc_observation_error_pct': 0.,
    'charging_time_variation_pct': 0.,
    'risk_events': [],
}


def uniform(seed, namespace, *identity):
    value = json.dumps([int(seed), namespace, *identity], separators=(',', ':'))
    n = int.from_bytes(hashlib.sha256(value.encode()).digest()[:8], 'big')
    return (n + .5) / 2**64


def route_factor(seed, route, field, scenario, depart=0.):
    identity = [route.from_id, route.to_id, route.truck_type, route.payload_state]
    if field != 'energy_forecast':
        identity += [math.floor(depart / scenario['travel_field_bucket_min'])]
    amplitude = scenario[field + '_fraction']
    return 1 + amplitude * (2 * uniform(seed, field, *identity) - 1)


def service_factor(seed, kind, resource_id, ordinal, amplitude=.10):
    # Inverse triangular CDF with mode at the baseline; common resource stream.
    u = uniform(seed, 'service:' + kind, resource_id, int(ordinal))
    x = math.sqrt(2*u) - 1 if u < .5 else 1 - math.sqrt(2*(1-u))
    return 1 + amplitude*x

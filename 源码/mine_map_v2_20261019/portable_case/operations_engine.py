"""Sidecar operating-scenario engine. Existing simulator source remains untouched."""
from pathlib import Path
from types import SimpleNamespace
from dataclasses import asdict
import sys, json, os, hashlib, time, math
from collections import defaultdict
W = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
REPO = W.parent
TASK = W / 'model_runtime' if getattr(sys, 'frozen', False) else W / 'runtime'
sys.path.insert(0, str(TASK))
from src import simulator as legacy
from src.centralized_dispatcher import CentralizedMinCostFlowDispatcher, CentralizedDispatchConfig, LearnedAdaptiveBatchDispatcher, LearnedBatchConfig
from src.real_route_network import RealRouteNetwork
from src.independent_audit import audit_serialized_log

def hash_payload(p):
    return hashlib.sha256(json.dumps(p, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()

class OperationsSimulator(legacy.SmallScaleSimulator):

    @property
    def planning_energy_factor(self):
        return float(self.scenario.get('energy_factor', 1))

    @property
    def realized_energy_factor(self):
        return float(self.scenario.get('executed_energy_factor', self.scenario.get('energy_factor', 1)))

    @property
    def realized_to_planned_soc_ratio(self):
        return 1.0

    def realized_soc_delta(self, planned_soc_delta_pct):
        return float(planned_soc_delta_pct) * self.realized_energy_factor / self.planning_energy_factor

    def dispatch_truck(self, truck, now):
        if self.policy != 'basic':
            return super().dispatch_truck(truck, now)
        if now >= self.shift_min or self.apply_pending_truck_risk_event(truck, now) > now:
            return
        truck.state = legacy.TruckState.WAITING_DISPATCH.value
        self.build_dispatch_snapshot(now)
        reserve = float(self.scenario.get('transport_reserve_soc_pct', 21.5808))
        self.build_action_mask(truck, now, safety_soc=reserve)
        self.kpi['dispatch_count'] += 1
        should_swap, reason = self.basic_should_swap(truck, now)
        if should_swap:
            station = self.choose_station_basic(truck)
            if self.swap_action_feasible(truck, station, now, 19.0):
                self.schedule_swap(truck, now, station, reason)
            else:
                self.schedule_safe_exit(truck, now)
        else:
            shovel = self.choose_shovel_basic(truck)
            if self.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, shovel, now, safety_soc=reserve, home_parking_id=truck.home_parking_id) is not None:
                self.schedule_production(truck, now, shovel)
            else:
                self.schedule_safe_exit(truck, now)
FACADE = SimpleNamespace(**{k: v for k, v in vars(legacy).items() if not k.startswith('__')})
FACADE.SmallScaleSimulator = OperationsSimulator

class OperatingEngine:

    def __init__(self, table=None):
        self.table = Path(table or W / 'model/query_joint_shrinkage_100.json').resolve()
        self.network = RealRouteNetwork(TASK, table=self.table)
        self.network.bind_resources(legacy.RESOURCE_LAYOUT)
        self.summary = json.loads((W / 'inputs/task_type_summary.json').read_text(encoding='utf8'))
        self.fixed = json.loads((TASK / 'configs/layer11_refined_loading_objective.json').read_text(encoding='utf8'))
        self.fixed['batch_window_min'] = 0.05
        self.learned = json.loads((TASK / 'configs/layer12_learned_active.json').read_text(encoding='utf8'))
        self.table_hash = hash_payload({'table': hashlib.sha256(self.table.read_bytes()).hexdigest(), 'mine': hashlib.sha256((W / 'model/mine.json').read_bytes()).hexdigest(), 'defaults': hashlib.sha256((W / 'model/scenario_defaults.json').read_bytes()).hexdigest(), 'runtime': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((W / 'runtime/src').glob('*.py'))}, 'fixed': self.fixed, 'learned': self.learned})

    def run(self, policy, *, seed=20271441, truck_count=100, shovel_count=10, station_count=5, battery_packs_per_station=5, shift_min=1260, energy_factor=1, executed_energy_factor=None, include_log=False):
        if policy not in {'basic', 'fixed_0p050', 'ss_ambc'}:
            raise ValueError('Unknown operating policy')
        if truck_count <= 0 or not 1 <= shovel_count <= 10 or (not 1 <= station_count <= 5) or (battery_packs_per_station <= 0) or (shift_min <= 0):
            raise ValueError('Resource counts or shift duration outside supported range')
        if energy_factor <= 0 or (executed_energy_factor is not None and executed_energy_factor <= 0):
            raise ValueError('Energy multipliers must be positive')
        scenario = {'name': 'expanded-mine-frozen-transfer', 'scenario_version': 'expanded-mine-v2-20261019', 'energy_factor': energy_factor, 'executed_energy_factor': executed_energy_factor if executed_energy_factor is not None else energy_factor, 'loading_time_variation_pct': 0.1, 'hard_constraints': True, 'require_shift_end_return': True, 'swap_arrival_safety_soc_pct': 19.0, 'endgame_direct_return_horizon_min': 90.0, 'battery_packs_per_station': battery_packs_per_station, 'shovel_count': shovel_count, 'station_count': station_count, 'ideal_execution_guard': False, 'transport_reserve_soc_pct': 21.5808}
        began = time.perf_counter()
        if policy == 'basic':
            engine = OperationsSimulator('basic', self.summary, self.network, seed=seed, scenario=scenario, truck_count=truck_count, shift_min=shift_min)
            dispatcher = engine
            reserve = 21.5808
        else:
            config = self.fixed if policy == 'fixed_0p050' else self.learned
            cls = CentralizedMinCostFlowDispatcher if policy == 'fixed_0p050' else LearnedAdaptiveBatchDispatcher
            cfg = CentralizedDispatchConfig.from_mapping(config) if policy == 'fixed_0p050' else LearnedBatchConfig.from_mapping(config)
            dispatcher = cls(FACADE, self.summary, self.network, seed=seed, scenario=scenario, truck_count=truck_count, config=cfg)
            engine = dispatcher.base
            engine.shift_min = float(shift_min)
            reserve = cfg.safety_soc
        initial = {tid: {'truck_type': t.truck_type, 'location_id': t.loc_id, 'soc_pct': float(t.soc), 'home_parking_id': t.home_parking_id} for tid, t in engine.trucks.items()}
        kpi = dispatcher.run()
        log = {'shift_min': float(engine.shift_min), 'scenario': dict(engine.scenario), 'initial_trucks': initial, 'final_trucks': {tid: {'truck_type': t.truck_type, 'location_id': t.loc_id, 'soc_pct': float(t.soc), 'state': t.state} for tid, t in engine.trucks.items()}, 'trace_segments': engine.trace_segments, 'reservations': engine.reservations, 'road_travel_reservations': engine.road_travel_reservations, 'production_events': engine.production_events, 'swap_events': engine.swap_events, 'return_events': engine.return_events, 'hard_constraint_events': engine.hard_constraint_events}
        log['scenario']['energy_factor'] = scenario['executed_energy_factor']
        audit = audit_serialized_log(log, self.network, transport_reserve_soc_pct=reserve, swap_arrival_soc_pct=19.0)
        soc = defaultdict(float)
        distance = defaultdict(float)
        empty_km = 0.0
        loaded_km = 0.0
        for tr in engine.trace_segments:
            if tr['state'] not in {'to_loader', 'loaded_haul', 'to_swap', 'returning'}:
                continue
            span = float(tr['end']) - float(tr['start'])
            fraction = max(0, min(float(engine.shift_min), float(tr['end'])) - float(tr['start'])) / max(span, 1e-09)
            fraction = min(1, fraction)
            typ = tr['truck_type']
            delta = float(tr.get('realized_soc_delta_pct') or 0) * fraction
            soc[typ] += delta
            payload = 'loaded' if tr['state'] == 'loaded_haul' else 'empty'
            route = self.network.shortest_route(tr['from'], tr['to'], typ, payload)
            km = route.distance_m / 1000 * fraction
            distance[typ] += km
            if payload == 'loaded':
                loaded_km += km
            else:
                empty_km += km
        energy = sum((soc[t] * {'dn145': 850.0, 'dn105': 620.0}[t] / 100 for t in soc))

        def public(value):
            if isinstance(value, dict):
                return {k: public(v) for k, v in value.items() if 'soh' not in k.lower() and 'health' not in k.lower()}
            if isinstance(value, list):
                return [public(v) for v in value]
            return value
        public_kpi = public(kpi)
        for key in ('false_feasible_candidates', 'false_infeasible_candidates'):
            public_kpi.pop(key, None)
        public_kpi.update({'soc_consumed_pct_by_type': dict(soc), 'distance_km_by_type': dict(distance), 'empty_distance_km': empty_km, 'loaded_distance_km': loaded_km, 'equivalent_energy_kwh_assumed': energy, 'equivalent_kwh_per_t': energy / kpi['total_tons'] if kpi['total_tons'] else None, 'shovel_count': shovel_count, 'station_count': station_count, 'battery_packs_per_station': battery_packs_per_station, 'energy_measurement_status': 'capacity-converted scenario estimate', 'empty_distance_ratio': empty_km / max(1e-09, empty_km + loaded_km)})
        parameters = {'policy': policy, 'seed': seed, 'truck_count': truck_count, 'shovel_count': shovel_count, 'station_count': station_count, 'battery_packs_per_station': battery_packs_per_station, 'shift_min': shift_min, 'energy_factor': energy_factor, 'executed_energy_factor': scenario['executed_energy_factor']}
        result = {'schema': 'operating-result.v1', 'parameters': parameters, 'model_sha256': self.table_hash, 'parameters_sha256': hash_payload(parameters), 'kpi': public_kpi, 'audit': audit, 'elapsed_seconds': time.perf_counter() - began, 'information_condition': 'committed event calendar visible; no future-real-consumption precheck'}
        if include_log:
            result['replay_log'] = log
        return result

def operating_cost(result, params):
    """Explicit omitted fields, mutually exclusive electricity/service accounting."""
    k = result['kpi']
    p = result['parameters']
    items = {}
    omitted = []
    bundled = bool(params.get('swap_fee_includes_energy', False))
    specs = {'energy_price_per_kwh': k['equivalent_energy_kwh_assumed'], 'vehicle_fee_per_hour': p['truck_count'] * p['shift_min'] / 60, 'swap_service_fee_per_event': k['swap_count'], 'maintenance_fee_per_km': sum(k['distance_km_by_type'].values()), 'shovel_fee_per_hour': p['shovel_count'] * p['shift_min'] / 60, 'station_fee_per_hour': p['station_count'] * p['shift_min'] / 60}
    for key, units in specs.items():
        price = params.get(key)
        if key == 'energy_price_per_kwh' and bundled:
            omitted.append('electricity already included in service fee')
            continue
        if price is None:
            omitted.append(key)
            continue
        price = float(price)
        if not math.isfinite(price) or price < 0:
            raise ValueError('Cost parameters must be finite and nonnegative')
        items[key] = price * units
    total = sum(items.values())
    tons = k['total_tons']
    revenue = params.get('revenue_per_t')
    if revenue is not None and (not math.isfinite(float(revenue)) or float(revenue) < 0):
        raise ValueError('Revenue must be finite and nonnegative')
    return {'components': items, 'omitted': omitted, 'total_accounted_cost': total if items else None, 'accounted_cost_per_t': total / tons if items and tons else None, 'conditional_net_revenue': float(revenue) * tons - total if revenue is not None and items else None, 'currency_or_unit': params.get('currency_or_unit', 'parameterized units'), 'empirical_enterprise_cost': False, 'energy_basis': 'nominal-capacity conversion, not electric metering'}
if __name__ == '__main__':
    e = OperatingEngine()
    r = e.run('fixed_0p050', seed=20271441)
    (W / 'results/smoke_operating.json').write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps({'tons': r['kpi']['total_tons'], 'audit': r['audit'], 'elapsed': r['elapsed_seconds']}, ensure_ascii=False))

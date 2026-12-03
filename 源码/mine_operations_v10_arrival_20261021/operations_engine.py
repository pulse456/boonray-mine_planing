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
from src.hrl_sota_dispatcher import ZhaoHRLTriggerMCFDispatcher,ZhaoHRLTriggerConfig
from charging_simulator import ChargingMixin
from src.rh_alns_dispatcher import RHALNSDispatcher
from causal_simulator import CausalPlanningMixin
from causal_dispatch import ClockedFixed, ClockedSS, ClockedD3QN, EnhancedD3QN, EnhancedConfig
from uncertain_simulator import UncertainTravelMixin
from arrival_dispatch import ArrivalLookaheadMCF

def hash_payload(p):
    return hashlib.sha256(json.dumps(p, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()

class LegacyFacadeSimulator(legacy.SmallScaleSimulator):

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
class OperationsSimulator(UncertainTravelMixin,CausalPlanningMixin,ChargingMixin,LegacyFacadeSimulator):
    pass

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
        self.d3qn=json.loads((TASK/'configs/zhao_hrl_d3qn_mcf.json').read_text(encoding='utf8'))
        self.table_hash = hash_payload({'table': hashlib.sha256(self.table.read_bytes()).hexdigest(), 'mine': hashlib.sha256((W / 'model/mine.json').read_bytes()).hexdigest(), 'defaults': hashlib.sha256((W / 'model/scenario_defaults.json').read_bytes()).hexdigest(), 'runtime': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((TASK / 'src').glob('*.py'))}, 'engine':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'charging':{p:hashlib.sha256((W/p).read_bytes()).hexdigest() for p in ['charging.py','charging_simulator.py']},'fixed': self.fixed, 'learned': self.learned,'d3qn':self.d3qn})

        self.table_hash = hash_payload({'core':self.table_hash,'shovel_profiles':hashlib.sha256((W/'model/shovel_profiles.json').read_bytes()).hexdigest()})
        self.table_hash = hash_payload({'core':self.table_hash,'rh_alns':hashlib.sha256((TASK/'configs/rh_alns.json').read_bytes()).hexdigest(),'summary':hashlib.sha256((W/'inputs/task_type_summary.json').read_bytes()).hexdigest()})
        self.table_hash = hash_payload({'parent':self.table_hash, 'causal':{name:hashlib.sha256((W/name).read_bytes()).hexdigest() for name in ['causal_simulator.py','causal_dispatch.py']}})
        self.table_hash = hash_payload({'core':self.table_hash,'arrival_modules':{name:hashlib.sha256((W/name).read_bytes()).hexdigest() for name in ['uncertain_simulator.py','travel_uncertainty.py','arrival_dispatch.py']}})

    def run(self, policy, *, seed=20271441, truck_count=100, shovel_count=10, station_count=5, battery_packs_per_station=5, shift_min=1260, energy_factor=1, executed_energy_factor=None, include_log=False,charge_reference_soc_pct=0.,charge_reference_minutes=75.,vehicle_mix_dn145=1., config_override=None, training_agent=None):
        if policy not in {'basic', 'fixed_0p050', 'ss_ambc','d3qn_mcf','d3qn_retrained','ss_d3qn_a','ss_d3qn_b','arrival_lookahead_mcf'}:
            raise ValueError('Unknown operating policy')
        if truck_count <= 0 or not 1 <= shovel_count <= 10 or (not 1 <= station_count <= 5) or (battery_packs_per_station <= 0) or (shift_min <= 0):
            raise ValueError('Resource counts or shift duration outside supported range')
        if energy_factor <= 0 or (executed_energy_factor is not None and executed_energy_factor <= 0):
            raise ValueError('Energy multipliers must be positive')
        from charging import charging_minutes
        charging_minutes(50,reference_soc_pct=charge_reference_soc_pct,reference_minutes=charge_reference_minutes)
        if vehicle_mix_dn145!=1.:raise ValueError('This study is the user-confirmed homogeneous 800-kWh DN145 scenario; mixed compatible inventory is not assumed')
        scenario = {'name': 'expanded-mine-linear-charging', 'scenario_version': 'operations-v3-20261020', 'energy_factor': energy_factor, 'executed_energy_factor': executed_energy_factor if executed_energy_factor is not None else energy_factor, 'loading_time_variation_pct': 0.1, 'hard_constraints': True, 'require_shift_end_return': True, 'swap_arrival_safety_soc_pct': 19.0,'return_reserve_soc_pct':19., 'endgame_direct_return_horizon_min': 90.0, 'battery_packs_per_station': battery_packs_per_station, 'shovel_count': shovel_count, 'station_count': station_count, 'ideal_execution_guard': False, 'transport_reserve_soc_pct': 21.5808,'charging_model':'linear_deficit_after_swap_completion','charge_reference_soc_pct':charge_reference_soc_pct,'charge_reference_minutes':charge_reference_minutes,'charging_evidence':'explicit scenario assumption; not measured charging curve'}
        began = time.perf_counter()
        scenario.update(vehicle_mix_dn145=vehicle_mix_dn145,nominal_battery_capacity_kwh=800.,reference_charging_power_kw=640.,swap_service_minutes=6.,charging_parallelism='one independent reference charging channel per turnover slot; no station aggregate power cap')
        scenario.update(travel_uncertainty_enabled=True,forecast_time_error_fraction=.05,execution_time_variation_fraction=.05,travel_field_bucket_min=5.,travel_field_seed=seed,time_uncertainty_evidence='explicit scenario assumptions, not calibrated GPS errors; independent forecast and execution fields',return_time_guard_repaired=False)
        if policy == 'basic':
            engine = OperationsSimulator('basic', self.summary, self.network, seed=seed, scenario=scenario, truck_count=truck_count, shift_min=shift_min)
            dispatcher = engine
            reserve = 21.5808
        else:
            config = dict(self.fixed if policy in {'fixed_0p050','arrival_lookahead_mcf'} else self.learned if policy=='ss_ambc' else self.d3qn)
            if policy=='arrival_lookahead_mcf':config['batch_window_min']=0.
            if policy in {'d3qn_retrained','ss_d3qn_a','ss_d3qn_b'} and config_override is None:
                selected = W/'configs'/f'{policy}.json'
                if not selected.exists():
                    raise ValueError('Train/select this policy before running it')
                config_override=json.loads(selected.read_text(encoding='utf8'))
            if config_override is not None:config.update(config_override)
            cls = ArrivalLookaheadMCF if policy=='arrival_lookahead_mcf' else ClockedFixed if policy=='fixed_0p050' else ClockedSS if policy=='ss_ambc' else EnhancedD3QN if policy.startswith('ss_d3qn') else ClockedD3QN
            cfg = CentralizedDispatchConfig.from_mapping(config) if policy in {'fixed_0p050','arrival_lookahead_mcf'} else LearnedBatchConfig.from_mapping(config) if policy=='ss_ambc' else EnhancedConfig.from_mapping(config)
            extra={'training_agent':training_agent} if policy not in {'fixed_0p050','ss_ambc','arrival_lookahead_mcf'} else {}
            dispatcher = cls(FACADE, self.summary, self.network, seed=seed, scenario=scenario, truck_count=truck_count, config=cfg, **extra)
            engine = dispatcher.base
            engine.shift_min = float(shift_min)
            reserve = cfg.safety_soc
        engine.scenario.update(name='spoil-only-arrival-uncertainty', material_scope='spoil_only', scenario_version='operations-v10-arrival-20261021',parallel_shovel_configuration=str(shovel_count),information_boundary='forecast arrival field and public commitments only; execution travel field is not a planner input')
        initial = {tid: {'truck_type': t.truck_type, 'location_id': t.loc_id, 'soc_pct': float(t.soc), 'home_parking_id': t.home_parking_id} for tid, t in engine.trucks.items()}
        kpi = dispatcher.run()
        log = {'shift_min': float(engine.shift_min), 'scenario': dict(engine.scenario), 'initial_trucks': initial, 'final_trucks': {tid: {'truck_type': t.truck_type, 'location_id': t.loc_id, 'soc_pct': float(t.soc), 'state': t.state} for tid, t in engine.trucks.items()}, 'trace_segments': engine.trace_segments, 'reservations': engine.reservations, 'road_travel_reservations': engine.road_travel_reservations, 'production_events': engine.production_events, 'swap_events': engine.swap_events, 'return_events': engine.return_events, 'hard_constraint_events': engine.hard_constraint_events}
        log['scenario']['energy_factor'] = scenario['executed_energy_factor']
        log['charging_events']=engine.charging_events
        log['swap_arrival_events']=engine.swap_arrival_events
        audit = audit_serialized_log(log, self.network, transport_reserve_soc_pct=reserve, swap_arrival_soc_pct=19.0)
        physical_violations=[v for v in audit['violations'] if v['kind']!='soc_safety_margin_shortfall' or v.get('margin')=='minimum_soc_pct']
        if audit['margins']['minimum_soc_pct'] is not None and audit['margins']['minimum_soc_pct']<=0:
            physical_violations.append({'kind':'soc_not_strictly_positive','value':audit['margins']['minimum_soc_pct']})
        physical_audit={'passed':not physical_violations,'violations':physical_violations,'criterion':'strictly positive SOC, resource/inventory/timeline consistency and complete fixed-home return; 19/21.5808% operating margins reported separately'}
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
        energy = sum((soc[t] * 800.0 / 100 for t in soc))

        def public(value):
            if isinstance(value, dict):
                return {k: public(v) for k, v in value.items() if 'soh' not in k.lower() and 'health' not in k.lower()}
            if isinstance(value, list):
                return [public(v) for v in value]
            return value
        public_kpi = public(kpi)
        if hasattr(dispatcher,'arrival_diagnostics'):public_kpi['arrival_diagnostics']=dispatcher.arrival_diagnostics
        travel_traces=[s for s in log['trace_segments'] if s.get('forecast_travel_time_min') is not None and s.get('base_travel_time_min',0)>1e-8]
        errors=[(s['end']-s['start']-s['forecast_travel_time_min'])/s['base_travel_time_min'] for s in travel_traces]
        public_kpi['travel_error_summary']={'count':len(errors),'signed_relative_mean_pct':100*sum(errors)/max(1,len(errors)),
            'relative_mae_pct':100*sum(abs(v) for v in errors)/max(1,len(errors)),
            'relative_rmse_pct':100*math.sqrt(sum(v*v for v in errors)/max(1,len(errors))),
            'field':'forecast and realization independent +/-5% nominal travel, 5-min route buckets'}
        if hasattr(dispatcher, 'flow_profiles'):
            fp = dispatcher.flow_profiles
            public_kpi['mcf_profile'] = {'calls':len(fp),
                'mean_batch_size':sum(x['batch_size'] for x in fp)/max(1,len(fp)),
                'single_vehicle_fraction':sum(x['batch_size']==1 for x in fp)/max(1,len(fp)),
                'mean_candidate_edges':sum(x['candidate_edges'] for x in fp)/max(1,len(fp)),
                'max_graph_nodes':max((x.get('graph_nodes',0) for x in fp),default=0),
                'max_graph_arcs':max((x.get('graph_arcs',0) for x in fp),default=0),
                'mean_candidate_ms':sum(x['candidate_ms'] for x in fp)/max(1,len(fp)),
                'mean_solve_ms':sum(x.get('solve_ms',0) for x in fp)/max(1,len(fp)),
                'mean_clear_ms':sum(x['total_ms'] for x in fp)/max(1,len(fp)),
                'nonoptimal_calls':sum(not x.get('optimal',False) for x in fp)}
        if hasattr(dispatcher,'price_diagnostics'):public_kpi['price_diagnostics']=dispatcher.price_diagnostics
        for key in ('false_feasible_candidates', 'false_infeasible_candidates'):
            public_kpi.pop(key, None)
        public_kpi.update({'soc_consumed_pct_by_type': dict(soc), 'distance_km_by_type': dict(distance), 'empty_distance_km': empty_km, 'loaded_distance_km': loaded_km, 'equivalent_energy_kwh_assumed': energy, 'equivalent_kwh_per_t': energy / kpi['total_tons'] if kpi['total_tons'] else None, 'shovel_count': shovel_count, 'station_count': station_count, 'battery_packs_per_station': battery_packs_per_station, 'energy_measurement_status': 'capacity-converted scenario estimate', 'empty_distance_ratio': empty_km / max(1e-09, empty_km + loaded_km)})
        public_kpi['charging_minutes_mean']=sum(e['charge_minutes'] for e in engine.charging_events)/max(1,len(engine.charging_events))
        arrivals=[e['soc_pct'] for e in engine.swap_arrival_events]
        public_kpi['swap_arrival_soc_mean_pct']=sum(arrivals)/len(arrivals) if arrivals else None
        public_kpi['swap_arrival_soc_min_pct']=min(arrivals) if arrivals else None
        import numpy as np
        public_kpi['swap_arrival_soc_p05_pct']=float(np.quantile(arrivals,.05)) if arrivals else None
        public_kpi['swap_arrival_soc_p01_pct']=float(np.quantile(arrivals,.01)) if arrivals else None
        public_kpi['swap_arrival_below19_fraction']=sum(v<19 for v in arrivals)/len(arrivals) if arrivals else None
        public_kpi['nonpositive_swap_arrivals']=sum(v<=0 for v in arrivals)
        public_kpi['swap_arrival_count']=len(arrivals)
        public_kpi['charging_slot_utilization_pct']=100*sum(max(0,min(engine.shift_min,e['ready_at'])-e['charge_start']) for e in engine.charging_events)/(engine.shift_min*station_count*battery_packs_per_station)
        parameters = {'policy': policy, 'seed': seed, 'truck_count': truck_count, 'shovel_count': shovel_count, 'station_count': station_count, 'battery_packs_per_station': battery_packs_per_station, 'shift_min': shift_min, 'energy_factor': energy_factor, 'executed_energy_factor': scenario['executed_energy_factor'],'charge_reference_soc_pct':charge_reference_soc_pct,'charge_reference_minutes':charge_reference_minutes}
        parameters.update(vehicle_mix_dn145=vehicle_mix_dn145,nominal_battery_capacity_kwh=800.,swap_service_minutes=6.,reference_charging_power_kw=640.,policy_config_sha256=hash_payload(config) if policy!='basic' else None)
        result = {'schema': 'operating-result.v3', 'parameters': parameters, 'model_sha256': self.table_hash, 'parameters_sha256': hash_payload(parameters), 'kpi': public_kpi, 'audit': audit,'physical_audit':physical_audit, 'elapsed_seconds': time.perf_counter() - began, 'information_condition': 'committed event calendar visible; returned SOC observed at swap-arrival event, pending arrivals forecast from planned demand only; no future-real-consumption precheck'}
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

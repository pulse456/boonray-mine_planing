"""Small, masked Dueling Double-DQN that selects operational actions directly.

No MCF call and no MCF-cost ranking/pruning is used. The inherited dispatcher
is used only for common execution rechecks, reservations and KPI accounting.
"""
import copy
import heapq
import random
import time
from collections import Counter, deque
import numpy as np
import torch
from torch import nn
from causal_dispatch import ClockedFixed

ACTIVE_AGENT = None
ACTIVE_WEIGHTS = None
TRAINING_SEED = None
LAST_CATALOG = None
FEATURES_PER_ACTION = 14
GLOBAL_FEATURES = 10


class DuelingNetwork(nn.Module):
    def __init__(self, size, actions):
        super().__init__()
        self.shared = nn.Sequential(nn.Linear(size, 64), nn.ReLU(), nn.Linear(64, 64), nn.ReLU())
        self.value = nn.Linear(64, 1)
        self.advantage = nn.Linear(64, actions)

    def forward(self, x):
        h = self.shared(x)
        a = self.advantage(h)
        return self.value(h) + a - a.mean(dim=1, keepdim=True)


def masked_argmax(values, masks):
    return values.masked_fill(~masks, -1e9).argmax(dim=1)


class Agent:
    def __init__(self, size, actions, seed, weights=None):
        torch.set_num_threads(1)
        torch.manual_seed(seed)
        self.rng = random.Random(seed)
        self.online = DuelingNetwork(size, actions)
        if weights:
            self.online.load_state_dict({k: torch.tensor(v, dtype=torch.float32) for k, v in weights['weights'].items()})
        self.target = copy.deepcopy(self.online)
        self.optimizer = torch.optim.Adam(self.online.parameters(), lr=3e-4)
        self.replay = deque(maxlen=20000)
        self.steps = 0
        self.updates = 0
        self.previous = None
        self.losses = []
        self.actions = actions
        self.size = size

    def epsilon(self):
        return max(.03, .5 * (.03/.5)**min(1., self.steps/24000))

    def act(self, state, mask, train):
        if train and self.rng.random() < self.epsilon():
            action = int(self.rng.choice(np.flatnonzero(mask).tolist()))
        else:
            with torch.no_grad():
                q = self.online(torch.as_tensor(state).reshape(1, -1))
                action = int(masked_argmax(q, torch.as_tensor(mask).reshape(1, -1))[0])
        if train:
            self.steps += 1
        return action

    def settle(self, state, mask, objective, done=False):
        if self.previous is not None:
            s, a, old = self.previous
            self.replay.append((s.astype(np.float16), a, objective-old,
                                state.astype(np.float16), mask.copy(), done))
            if self.steps % 4 == 0 or done:
                self.learn()
        self.previous = None

    def learn(self):
        if len(self.replay) < 64:
            return
        batch = self.rng.sample(list(self.replay), 64)
        states = torch.tensor(np.stack([x[0] for x in batch]).astype(np.float32))
        actions = torch.tensor([x[1] for x in batch], dtype=torch.long)
        rewards = torch.tensor([x[2] for x in batch], dtype=torch.float32)
        next_states = torch.tensor(np.stack([x[3] for x in batch]).astype(np.float32))
        masks = torch.tensor(np.stack([x[4] for x in batch]))
        dones = torch.tensor([x[5] for x in batch], dtype=torch.float32)
        chosen = self.online(states).gather(1, actions[:, None]).squeeze(1)
        with torch.no_grad():
            selected = masked_argmax(self.online(next_states), masks)
            qnext = self.target(next_states).gather(1, selected[:, None]).squeeze(1)
            target = rewards + .999 * (1-dones) * qnext
        loss = nn.functional.smooth_l1_loss(chosen, target)
        self.optimizer.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(self.online.parameters(), 10.)
        self.optimizer.step()
        with torch.no_grad():
            for t, o in zip(self.target.parameters(), self.online.parameters()):
                t.mul_(.99).add_(o, alpha=.01)
        self.updates += 1
        self.losses.append(float(loss.detach()))

    def export(self, catalog):
        return {'schema': 'direct-masked-d3qn.v1', 'state_size': self.size,
                'action_count': self.actions, 'action_catalog': catalog,
                'steps': self.steps, 'updates': self.updates, 'epsilon': self.epsilon(),
                'weights': {k: v.detach().cpu().tolist() for k, v in self.online.state_dict().items()}}


class DirectDispatcher(ClockedFixed):
    def __init__(self, *args, **kwargs):
        global ACTIVE_AGENT, LAST_CATALOG
        super().__init__(*args, **kwargs)
        self.catalog = []
        for s in self.base.shovels:
            for d in self.base.dump_servers[s.material]:
                self.catalog.append({'kind': 'transport', 'shovel': s.shovel_id, 'dump': d.resource_id})
        self.catalog += [{'kind': 'swap', 'station': s.station_id} for s in self.base.stations]
        self.catalog += [{'kind': 'wait'}, {'kind': 'return'}]
        LAST_CATALOG = copy.deepcopy(self.catalog)
        self.station_by_id = {s.station_id: s for s in self.base.stations}
        self.training = TRAINING_SEED is not None
        size = GLOBAL_FEATURES + FEATURES_PER_ACTION*len(self.catalog)
        if self.training:
            if ACTIVE_AGENT is None:
                ACTIVE_AGENT = Agent(size, len(self.catalog), TRAINING_SEED)
            self.agent = ACTIVE_AGENT
        else:
            if ACTIVE_WEIGHTS is None:
                raise ValueError('Direct-action inference requires explicitly selected weights')
            assert ACTIVE_WEIGHTS['action_catalog'] == self.catalog
            self.agent = Agent(size, len(self.catalog), 0, ACTIVE_WEIGHTS)
        self.consecutive_waits = Counter()
        self.action_counts = Counter()
        self.masked_actions = 0
        self.decision_count = 0
        self.mcf_calls = 0

    def clear_batch(self, *args, **kwargs):
        raise AssertionError('Direct-action D3QN must not use MCF or batch assignment')

    def objective(self, now):
        tons, queue = self.base.observable_totals(now)
        return tons/1000 - .001*queue - 1000*self.base.kpi['hard_constraint_violations']

    def choices(self, truck, now):
        base = self.base
        options = [None]*len(self.catalog)
        feature_rows = []
        has_transport = False
        for i, spec in enumerate(self.catalog):
            kind = spec['kind']
            feat = [0., float(kind=='transport'), float(kind=='swap'), float(kind=='wait'),
                    float(kind=='return'), 0., 0., 0., 0., 0., 0., 0., 0., 0.]
            if kind == 'transport':
                shovel = self.shovel_by_id[spec['shovel']]
                e = base.estimate_cycle(truck.loc_id, truck.truck_type, truck.soc, shovel, now,
                      safety_soc=self.config.safety_soc, home_parking_id=truck.home_parking_id,
                      dump_id_override=spec['dump'])
                if e is not None:
                    options[i] = {'kind': kind, 'task_id': f"direct:{i}", 'shovel': shovel,
                                  'dump_id': spec['dump'], 'cost': 0.}
                    has_transport = True
                    empty = base.route(truck.loc_id, shovel.shovel_id, truck.truck_type, 'empty')
                    feat[5:] = [e['cycle_time']/120, e['load_wait']/60, e['dump_wait']/60,
                                e['soc_need']/100, e['remaining_soc']/100,
                                (base.shift_min-e['return_finish'])/base.shift_min,
                                (base.forecast_finish(shovel.shovel_id, now)-now)/60,
                                float(shovel.material=='coal'), empty.travel_time_min/60]
            elif kind == 'swap':
                station = self.station_by_id[spec['station']]
                # Replenishment is a choice, not the old force/preventive SOC rule.
                if truck.soc < 99. and base.swap_action_feasible(truck, station, now, 19.):
                    with base.bounded_planning():
                        route = base.apply_road_congestion(base.route(truck.loc_id, station.station_id, truck.truck_type, 'empty'), now)
                    wait = base.predicted_station_wait(station, now+route.travel_time_min)
                    options[i] = {'kind': kind, 'task_id': f"direct:{i}", 'station': station, 'cost': 0.}
                    feat[5] = (route.travel_time_min+wait+base.swap_service_time)/120
                    feat[7] = wait/60
                    feat[8] = route.soc_delta_pct/100
                    feat[9] = (truck.soc-route.soc_delta_pct)/100
                    feat[11] = wait/60
                    feat[13] = route.travel_time_min/60
            feature_rows.append(feat)
        # Home return is an end-of-work action: same business boundary as the
        # existing dispatcher, not a free early-termination shortcut at time 0.
        if now >= base.shift_min-90 or not has_transport:
            direct = self.return_bid(truck, now)
            if direct is not None:
                options[-1] = direct
                feature_rows[-1][5] = direct['cost']/120
        # At most two consecutive one-minute deferrals at an observed request.
        if self.consecutive_waits[truck.truck_id] < 2 and now+1 < base.shift_min:
            if self.waiting_preserves_return([(now, truck.truck_id)], now, 1.):
                options[-2] = {'kind': 'wait', 'task_id': 'direct:wait', 'cost': 0.}
                feature_rows[-2][5] = 1/120
        mask = np.asarray([o is not None for o in options], dtype=bool)
        for i, valid in enumerate(mask):
            feature_rows[i][0] = float(valid)
        tons, queue = base.observable_totals(now)
        load = [max(0, base.forecast_finish(s.shovel_id, now)-now) for s in base.shovels]
        waits = [base.predicted_station_wait(s, now) for s in base.stations]
        g = [now/base.shift_min, truck.soc/100, self.consecutive_waits[truck.truck_id]/2,
             tons/200000, queue/max(1, len(base.trucks)*base.shift_min),
             float(np.mean(load))/60, max(load, default=0)/60,
             float(np.mean(waits))/60, max(waits, default=0)/60,
             len(base.public_commitments)/len(base.trucks)]
        state = np.clip(np.asarray(g+sum(feature_rows, []), dtype=np.float32), -5., 5.)
        self.masked_actions += int((~mask).sum())
        return state, mask, options

    def run(self):
        base = self.base
        for tid in base.trucks:
            base.push(0., tid)
        if self.training:
            assert self.agent.previous is None
        while base.events:
            now = base.events[0][0]
            if now > base.shift_min:
                break
            self.current_time = now
            base.observed_time = now
            ready = []
            while base.events and base.events[0][0] <= now+1e-10:
                at, seq, tid = heapq.heappop(base.events)
                if base.handle_internal_event(tid, at):
                    continue
                base.release_observed_completion(tid, at)
                if base.apply_pending_truck_risk_event(base.trucks[tid], at) > at:
                    continue
                ready.append(base.trucks[tid])
            # Observed simultaneous requests are processed by the same fixed
            # SOC/identity order, updating public reservations after each act.
            for truck in sorted(ready, key=lambda t: (t.soc, t.truck_id)):
                base.kpi['dispatch_count'] += 1
                started = time.perf_counter()
                state, mask, options = self.choices(truck, now)
                if not mask.any():
                    base.record_hard_constraint_violation(truck, now, 'direct_no_safe_action')
                    continue
                objective = self.objective(now)
                if self.training:
                    self.agent.settle(state, mask, objective)
                index = self.agent.act(state, mask, self.training)
                assert mask[index]
                if self.training:
                    self.agent.previous = (state.copy(), index, objective)
                self.decision_count += 1
                option = options[index]
                self.action_counts[option['kind']] += 1
                base.decision_elapsed_ms.append((time.perf_counter()-started)*1000)
                if option['kind'] == 'wait':
                    self.consecutive_waits[truck.truck_id] += 1
                    base.add_trace(truck, now, now+1, truck.loc_id, truck.loc_id, 'dispatch_hold', None, truck.loc_id)
                    base.push(now+1, truck.truck_id)
                else:
                    self.consecutive_waits[truck.truck_id] = 0
                    self.execute_assignment(truck, option, now)
        self.current_time = base.shift_min
        kpi = base.finish()
        if self.training:
            self.agent.settle(np.zeros(self.agent.size, dtype=np.float32),
                              np.ones(self.agent.actions, dtype=bool), self.objective(base.shift_min), done=True)
        kpi.update(batch_count=0, assignment_count=self.assignment_count,
                   transport_assignments=self.transport_assignments,
                   post_assignment_repairs=self.post_assignment_repairs,
                   direct_action_counts=dict(self.action_counts), direct_decisions=self.decision_count,
                   direct_masked_action_entries=self.masked_actions,
                   direct_action_count=len(self.catalog), direct_state_size=self.agent.size,
                   mcf_solver_calls=0, mean_batch_size=1., mean_batch_window_min=0.)
        return kpi

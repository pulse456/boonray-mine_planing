"""Zhao-style hierarchical-RL trigger adapted to mine micro-batch clearing.

The source IJPR method uses an upper dueling Double-DQN agent to decide
whether to trigger rescheduling and a lower PPO-guided heuristic to construct
a surgical subschedule.  For a fair release-timing comparison in this project,
only the homologous upper trigger is transferred.  The lower level is the same
safety-screened minimum-cost-flow assignment used by every centralized policy.

Action semantics are ``0 = wait for the observed next request`` and
``1 = clear the current pending batch``.  Deterministic return, SOC-urgency,
endgame, and maximum-window guards remain outside the learned trigger.
"""

from __future__ import annotations

import copy
import math
import random
from collections import deque
from dataclasses import asdict, dataclass
from typing import Any, Iterable

import numpy as np

from src.centralized_dispatcher import (
    CentralizedMinCostFlowDispatcher,
    OpportunityCostAdaptiveBatchDispatcher,
    OpportunityCostBatchConfig,
    batch_decision_time,
)

try:  # Training requires torch; frozen inference below only requires NumPy.
    import torch
    from torch import nn
except Exception:  # pragma: no cover - exercised only in minimal runtimes.
    torch = None
    nn = None


STATE_NAMES = (
    "batch_fraction",
    "mean_soc",
    "minimum_soc",
    "forced_swap_fraction",
    "marginal_hold",
    "arrival_gap",
    "shovel_wait_mean",
    "shovel_wait_max",
    "station_wait_mean",
    "station_wait_max",
    "remaining_shift",
    "production_progress",
)


def _tuple_float(value: Any) -> tuple[float, ...]:
    if value is None:
        return ()
    return tuple(float(item) for item in value)


@dataclass(frozen=True)
class ZhaoHRLTriggerConfig(OpportunityCostBatchConfig):
    """Frozen D3QN trigger plus the common centralized-dispatch parameters."""

    name: str = "zhao_hrl_d3qn_mcf"
    d3qn_state_size: int = len(STATE_NAMES)
    d3qn_hidden_size: int = 16
    d3qn_w1: tuple[float, ...] = ()
    d3qn_b1: tuple[float, ...] = ()
    d3qn_w2: tuple[float, ...] = ()
    d3qn_b2: tuple[float, ...] = ()
    d3qn_value_w: tuple[float, ...] = ()
    d3qn_value_b: tuple[float, ...] = ()
    d3qn_advantage_w: tuple[float, ...] = ()
    d3qn_advantage_b: tuple[float, ...] = ()
    d3qn_use_return_guard: bool = True
    d3qn_use_soc_urgency_guard: bool = True
    d3qn_use_endgame_guard: bool = True
    d3qn_reschedule_cost: float = 0.020
    d3qn_hold_cost_weight: float = 0.010
    d3qn_tons_reward_weight: float = 1.0
    d3qn_queue_cost_weight: float = 0.001
    d3qn_hard_violation_cost: float = 1000.0
    d3qn_source_doi: str = "10.1080/00207543.2024.2361449"
    d3qn_adaptation: str = (
        "upper D3QN trigger transferred; lower PPO scheduler replaced by the "
        "shared safety-screened MCF for a controlled release-timing comparison"
    )

    @classmethod
    def from_mapping(cls, payload: dict[str, Any] | None) -> "ZhaoHRLTriggerConfig":
        if payload is None:
            return cls()
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in payload.items() if key in allowed}
        for key in (
            "d3qn_w1",
            "d3qn_b1",
            "d3qn_w2",
            "d3qn_b2",
            "d3qn_value_w",
            "d3qn_value_b",
            "d3qn_advantage_w",
            "d3qn_advantage_b",
        ):
            if key in values:
                values[key] = _tuple_float(values[key])
        return cls(**values)

    @property
    def network_ready(self) -> bool:
        h = self.d3qn_hidden_size
        s = self.d3qn_state_size
        return (
            len(self.d3qn_w1) == h * s
            and len(self.d3qn_b1) == h
            and len(self.d3qn_w2) == h * h
            and len(self.d3qn_b2) == h
            and len(self.d3qn_value_w) == h
            and len(self.d3qn_value_b) == 1
            and len(self.d3qn_advantage_w) == 2 * h
            and len(self.d3qn_advantage_b) == 2
        )


class ZhaoHRLTriggerMCFDispatcher(OpportunityCostAdaptiveBatchDispatcher):
    """Dueling Double-DQN clear/wait trigger over the unchanged MCF layer."""

    name = "zhao_hrl_d3qn_mcf"

    def __init__(
        self,
        policy_mod,
        task_summary: dict[str, Any],
        route_network,
        seed: int | None = None,
        scenario: dict[str, Any] | None = None,
        truck_count: int = 20,
        config: ZhaoHRLTriggerConfig | dict[str, Any] | None = None,
        training_agent: "D3QNAgent | None" = None,
    ):
        hrl_config = (
            config
            if isinstance(config, ZhaoHRLTriggerConfig)
            else ZhaoHRLTriggerConfig.from_mapping(config)
        )
        super().__init__(
            policy_mod,
            task_summary,
            route_network,
            seed=seed,
            scenario=scenario,
            truck_count=truck_count,
            config=hrl_config,
        )
        self.config = hrl_config
        self.training_agent = training_agent
        self.d3qn_wait_count = 0
        self.d3qn_clear_count = 0
        self.d3qn_override_count = 0
        self.d3qn_q_margin_sum = 0.0
        self.d3qn_q_count = 0
        self.d3qn_state_count = 0

    def _station_waits(self, now: float) -> list[float]:
        waits = []
        for station in self.base.stations:
            pack_ready = min(station.full_battery_ready)
            waits.append(
                max(0.0, max(station.service_available_at, pack_ready) - now)
            )
        return waits

    def state_vector(
        self,
        batch: list[tuple[float, str]],
        candidate_time: float,
    ) -> np.ndarray:
        """Fixed-dimensional aggregate state, following Zhao et al.'s design."""

        cfg = self.config
        current = batch_decision_time(batch)
        gap = max(0.0, candidate_time - current)
        marginal_hold = gap * len(batch)
        socs = [float(self.base.trucks[item_id].soc) for _time, item_id in batch]
        shovel_waits = [
            max(0.0, float(shovel.available_at) - candidate_time)
            for shovel in self.base.shovels
        ]
        station_waits = self._station_waits(candidate_time)
        force_threshold = cfg.force_swap_soc + cfg.urgent_soc_margin_pct
        total_tons = float(self.base.kpi.get("total_tons", 0.0))
        vector = np.asarray(
            [
                min(1.0, len(batch) / max(1.0, float(cfg.max_batch_size))),
                min(1.2, sum(socs) / max(1, len(socs)) / 100.0),
                min(1.2, min(socs) / 100.0),
                sum(soc <= force_threshold for soc in socs) / max(1, len(socs)),
                min(2.0, marginal_hold / 2.0),
                min(2.0, gap / max(0.05, cfg.batch_window_min)),
                min(2.0, (sum(shovel_waits) / max(1, len(shovel_waits))) / 20.0),
                min(2.0, max(shovel_waits, default=0.0) / 40.0),
                min(2.0, (sum(station_waits) / max(1, len(station_waits))) / 20.0),
                min(2.0, max(station_waits, default=0.0) / 40.0),
                max(0.0, min(1.0, (self.base.shift_min - current) / self.base.shift_min)),
                min(1.5, total_tons / 216000.0),
            ],
            dtype=np.float32,
        )
        self.d3qn_state_count += 1
        return vector

    def q_values(self, state: np.ndarray) -> np.ndarray:
        cfg = self.config
        if not cfg.network_ready:
            return np.asarray([0.0, 0.0], dtype=np.float32)
        h, s = cfg.d3qn_hidden_size, cfg.d3qn_state_size
        x = np.asarray(state, dtype=np.float32).reshape(s)
        w1 = np.asarray(cfg.d3qn_w1, dtype=np.float32).reshape(h, s)
        b1 = np.asarray(cfg.d3qn_b1, dtype=np.float32)
        w2 = np.asarray(cfg.d3qn_w2, dtype=np.float32).reshape(h, h)
        b2 = np.asarray(cfg.d3qn_b2, dtype=np.float32)
        z1 = np.maximum(0.0, w1 @ x + b1)
        z2 = np.maximum(0.0, w2 @ z1 + b2)
        value = float(np.asarray(cfg.d3qn_value_w, dtype=np.float32) @ z2)
        value += float(cfg.d3qn_value_b[0])
        advantage = (
            np.asarray(cfg.d3qn_advantage_w, dtype=np.float32).reshape(2, h) @ z2
            + np.asarray(cfg.d3qn_advantage_b, dtype=np.float32)
        )
        return value + advantage - float(advantage.mean())

    def objective_value(self) -> float:
        cfg = self.config
        kpi = self.base.kpi
        return (
            cfg.d3qn_tons_reward_weight * float(kpi.get("total_tons", 0.0)) / 1000.0
            - cfg.d3qn_queue_cost_weight * float(kpi.get("truck_queue_min", 0.0))
            - cfg.d3qn_hard_violation_cost
            * float(kpi.get("hard_constraint_violations", 0.0))
        )

    def _settle_previous(self, next_state: np.ndarray) -> None:
        if self.training_agent is not None:
            self.training_agent.begin_decision(next_state, self.objective_value())

    def _commit_training_action(
        self,
        state: np.ndarray,
        action: int,
        immediate_reward: float,
    ) -> None:
        if self.training_agent is not None:
            self.training_agent.commit_action(
                state,
                action,
                immediate_reward,
                self.objective_value(),
            )

    def _forced_clear(self, reason: str) -> tuple[bool, str]:
        self.d3qn_override_count += 1
        self._record_close(reason)
        return False, reason

    def can_include_batch_candidate(
        self,
        batch: list[tuple[float, str]],
        candidate_time: float,
        candidate_truck_id: str,
        batch_start: float,
    ) -> tuple[bool, str]:
        state = self.state_vector(batch, candidate_time)
        self._settle_previous(state)

        if self.config.d3qn_use_return_guard:
            parent_ok, parent_reason = (
                CentralizedMinCostFlowDispatcher.can_include_batch_candidate(
                    self,
                    batch,
                    candidate_time,
                    candidate_truck_id,
                    batch_start,
                )
            )
            if not parent_ok:
                return self._forced_clear(parent_reason)

        permitted_window = (
            self.effective_window(batch_start)
            if self.config.d3qn_use_endgame_guard
            else self.config.batch_window_min
        )
        if candidate_time - batch_start > permitted_window + 1e-9:
            return self._forced_clear("d3qn_window_limit")

        current = batch_decision_time(batch)
        gap = max(0.0, candidate_time - current)
        if gap <= 1e-12:
            self.adaptive_include_count += 1
            return True, "simultaneous_arrival"

        urgent = any(
            self.base.trucks[item_id].soc
            <= self.config.force_swap_soc + self.config.urgent_soc_margin_pct
            for _time, item_id in batch
        )
        if (
            self.config.d3qn_use_soc_urgency_guard
            and urgent
            and gap > self.config.urgent_max_wait_min
        ):
            return self._forced_clear("d3qn_soc_urgency")

        if self.training_agent is not None:
            action = self.training_agent.act(state, explore=True)
            q = self.training_agent.online_q(state)
        else:
            q = self.q_values(state)
            action = int(np.argmax(q)) if self.config.network_ready else 1
        self.d3qn_q_margin_sum += float(q[1] - q[0])
        self.d3qn_q_count += 1

        marginal_hold = gap * len(batch)
        if action == 0:
            immediate = -self.config.d3qn_hold_cost_weight * marginal_hold
            self._commit_training_action(state, action, immediate)
            self.d3qn_wait_count += 1
            self.adaptive_include_count += 1
            return True, "d3qn_wait"

        immediate = -self.config.d3qn_reschedule_cost
        self._commit_training_action(state, action, immediate)
        self.d3qn_clear_count += 1
        self.adaptive_hold_avoided_truck_min += marginal_hold
        self._record_close("d3qn_clear")
        return False, "d3qn_clear"

    def run(self) -> dict[str, Any]:
        kpi = super().run()
        if self.training_agent is not None:
            self.training_agent.finish_episode(self.objective_value())
        kpi["d3qn_wait_count"] = self.d3qn_wait_count
        kpi["d3qn_clear_count"] = self.d3qn_clear_count
        kpi["d3qn_override_count"] = self.d3qn_override_count
        kpi["d3qn_q_margin_mean"] = round(
            self.d3qn_q_margin_sum / max(1, self.d3qn_q_count), 6
        )
        kpi["d3qn_state_count"] = self.d3qn_state_count
        if self.training_agent is not None:
            kpi["d3qn_training_steps"] = self.training_agent.training_steps
            kpi["d3qn_epsilon"] = round(self.training_agent.epsilon, 8)
        return kpi


if nn is not None:

    class DuelingQNetwork(nn.Module):
        """Two 16-unit hidden layers, matching the IJPR upper agent."""

        def __init__(self, state_size: int = len(STATE_NAMES), hidden_size: int = 16):
            super().__init__()
            self.shared1 = nn.Linear(state_size, hidden_size)
            self.shared2 = nn.Linear(hidden_size, hidden_size)
            self.value = nn.Linear(hidden_size, 1)
            self.advantage = nn.Linear(hidden_size, 2)

        def forward(self, state):
            hidden = torch.relu(self.shared1(state))
            hidden = torch.relu(self.shared2(hidden))
            value = self.value(hidden)
            advantage = self.advantage(hidden)
            return value + advantage - advantage.mean(dim=1, keepdim=True)

else:  # pragma: no cover
    DuelingQNetwork = None


class D3QNAgent:
    """Dueling Double-DQN learner with replay and an EMA target network."""

    def __init__(
        self,
        *,
        seed: int,
        state_size: int = len(STATE_NAMES),
        hidden_size: int = 16,
        gamma: float = 0.99,
        learning_rate: float = 1e-2,
        target_ema_decay: float = 5e-3,
        epsilon_start: float = 1.0,
        epsilon_end: float = 1e-2,
        epsilon_decay_steps: int = 12000,
        replay_capacity: int = 50000,
        batch_size: int = 64,
    ):
        if torch is None or DuelingQNetwork is None:
            raise RuntimeError("PyTorch is required to train the D3QN baseline")
        torch.manual_seed(seed)
        random.seed(seed)
        np.random.seed(seed % (2**32 - 1))
        torch.set_num_threads(1)
        self.rng = random.Random(seed)
        self.online = DuelingQNetwork(state_size, hidden_size)
        self.target = copy.deepcopy(self.online)
        self.optimizer = torch.optim.Adam(
            self.online.parameters(), learning_rate
        )
        self.gamma = float(gamma)
        self.target_ema_decay = float(target_ema_decay)
        self.epsilon_start = float(epsilon_start)
        self.epsilon_end = float(epsilon_end)
        self.epsilon_decay_steps = max(1, int(epsilon_decay_steps))
        self.epsilon = self.epsilon_start
        self.replay = deque(maxlen=int(replay_capacity))
        self.batch_size = int(batch_size)
        self.action_steps = 0
        self.training_steps = 0
        self.pending: dict[str, Any] | None = None
        self.loss_history: list[float] = []

    def online_q(self, state: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            tensor = torch.as_tensor(state, dtype=torch.float32).reshape(1, -1)
            return self.online(tensor).squeeze(0).cpu().numpy()

    def act(self, state: np.ndarray, *, explore: bool) -> int:
        if explore and self.rng.random() < self.epsilon:
            action = self.rng.randrange(2)
        else:
            action = int(np.argmax(self.online_q(state)))
        self.action_steps += 1
        fraction = min(1.0, self.action_steps / self.epsilon_decay_steps)
        self.epsilon = self.epsilon_start * math.exp(
            math.log(self.epsilon_end / self.epsilon_start) * fraction
        )
        return action

    def begin_decision(self, next_state: np.ndarray, objective_value: float) -> None:
        if self.pending is None:
            return
        reward = (
            float(self.pending["immediate_reward"])
            + float(objective_value)
            - float(self.pending["objective_value"])
        )
        self.observe(
            self.pending["state"],
            self.pending["action"],
            reward,
            next_state,
            False,
        )
        self.pending = None
        self.learn()

    def commit_action(
        self,
        state: np.ndarray,
        action: int,
        immediate_reward: float,
        objective_value: float,
    ) -> None:
        self.pending = {
            "state": np.asarray(state, dtype=np.float32).copy(),
            "action": int(action),
            "immediate_reward": float(immediate_reward),
            "objective_value": float(objective_value),
        }

    def finish_episode(self, objective_value: float) -> None:
        if self.pending is None:
            return
        reward = (
            float(self.pending["immediate_reward"])
            + float(objective_value)
            - float(self.pending["objective_value"])
        )
        terminal = np.zeros(int(self.online.shared1.in_features), dtype=np.float32)
        self.observe(
            self.pending["state"],
            self.pending["action"],
            reward,
            terminal,
            True,
        )
        self.pending = None
        for _ in range(4):
            self.learn()

    def observe(
        self,
        state: np.ndarray,
        action: int,
        reward: float,
        next_state: np.ndarray,
        done: bool,
    ) -> None:
        self.replay.append(
            (
                np.asarray(state, dtype=np.float32).copy(),
                int(action),
                float(reward),
                np.asarray(next_state, dtype=np.float32).copy(),
                bool(done),
            )
        )

    def learn(self) -> float | None:
        if len(self.replay) < self.batch_size:
            return None
        batch = self.rng.sample(list(self.replay), self.batch_size)
        states = torch.as_tensor(np.stack([row[0] for row in batch]))
        actions = torch.as_tensor([row[1] for row in batch], dtype=torch.long)
        rewards = torch.as_tensor([row[2] for row in batch], dtype=torch.float32)
        next_states = torch.as_tensor(np.stack([row[3] for row in batch]))
        dones = torch.as_tensor([row[4] for row in batch], dtype=torch.float32)

        q_selected = self.online(states).gather(1, actions[:, None]).squeeze(1)
        with torch.no_grad():
            next_actions = self.online(next_states).argmax(dim=1)
            next_q = self.target(next_states).gather(
                1, next_actions[:, None]
            ).squeeze(1)
            target = rewards + self.gamma * (1.0 - dones) * next_q
        loss = torch.nn.functional.mse_loss(q_selected, target)
        self.optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(self.online.parameters(), 10.0)
        self.optimizer.step()

        # The source paper writes theta_T <- mu*theta_T + (1-mu)*theta.
        mu = self.target_ema_decay
        with torch.no_grad():
            for target_param, online_param in zip(
                self.target.parameters(), self.online.parameters()
            ):
                target_param.mul_(mu).add_(online_param, alpha=1.0 - mu)
        self.training_steps += 1
        value = float(loss.detach().cpu())
        self.loss_history.append(value)
        return value

    def export_config(self, base: dict[str, Any]) -> dict[str, Any]:
        state = self.online.state_dict()
        payload = dict(base)
        payload.update(
            {
                "name": "zhao_hrl_d3qn_mcf",
                "d3qn_state_size": int(self.online.shared1.in_features),
                "d3qn_hidden_size": int(self.online.shared1.out_features),
                "d3qn_w1": state["shared1.weight"].detach().cpu().reshape(-1).tolist(),
                "d3qn_b1": state["shared1.bias"].detach().cpu().tolist(),
                "d3qn_w2": state["shared2.weight"].detach().cpu().reshape(-1).tolist(),
                "d3qn_b2": state["shared2.bias"].detach().cpu().tolist(),
                "d3qn_value_w": state["value.weight"].detach().cpu().reshape(-1).tolist(),
                "d3qn_value_b": state["value.bias"].detach().cpu().tolist(),
                "d3qn_advantage_w": state["advantage.weight"].detach().cpu().reshape(-1).tolist(),
                "d3qn_advantage_b": state["advantage.bias"].detach().cpu().tolist(),
                "d3qn_training_steps": self.training_steps,
                "d3qn_final_epsilon": self.epsilon,
                "d3qn_loss_tail_mean": (
                    float(np.mean(self.loss_history[-500:]))
                    if self.loss_history
                    else None
                ),
            }
        )
        return payload


def normalized_config_payload(config: ZhaoHRLTriggerConfig) -> dict[str, Any]:
    return asdict(config)

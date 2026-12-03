"""Adapted hierarchical multi-agent DDQN for open-pit BEV dispatching.

Based on Zhao et al. (2025), DOI 10.1080/23249935.2025.2522360.
All trucks share a lower destination selector and an upper three-route
selector.  SOC, swap feasibility, and shift return remain an external shield.
"""

from __future__ import annotations

import copy
import hashlib
import heapq
import math
import random
import time
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from src.centralized_dispatcher import (
    CentralizedDispatchConfig,
    CentralizedMinCostFlowDispatcher,
)

try:
    import torch
    from torch import nn
except Exception:  # pragma: no cover
    torch = None
    nn = None


TASK_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DOI = "10.1080/23249935.2025.2522360"
LOWER_STATE_SIZE = 49  # 4 * (10 loading + 2 dumping) + time; I=0 here.
LOWER_ACTION_SIZE = 10
UPPER_STATE_SIZE = 11  # origin, destination, and 3 x (time, q_route, n_route).
UPPER_ACTION_SIZE = 3


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class ZhaoMiningHMARLConfig(CentralizedDispatchConfig):
    name: str = "zhao_mining_hmarl_safe"
    # Match the locked proposed-policy reserve so the comparison uses one
    # common feasibility envelope and schedule_return's 19% arrival guard.
    safety_soc: float = 21.5808
    model_path: str = ""
    model_sha256: str = ""
    lower_state_size: int = LOWER_STATE_SIZE
    lower_action_size: int = LOWER_ACTION_SIZE
    upper_state_size: int = UPPER_STATE_SIZE
    upper_action_size: int = UPPER_ACTION_SIZE
    hidden_size: int = 256
    hidden_layers: int = 4  # Four hidden + output = five FC layers.
    target_total_tons: float = 216000.0
    lower_wait_alpha: float = 0.02
    lower_congestion_penalty: float = -0.5
    lower_terminal_weight: float = 1.0
    lower_active_load_prior_weight: float = 1.0
    lower_completion_prior_weight: float = 0.0
    ddqn_gamma: float = 0.9
    ddqn_learning_rate: float = 1e-4
    ddqn_replay_capacity: int = 1000000
    ddqn_batch_size: int = 512
    ddqn_target_update_frequency: int = 500
    ddqn_update_frequency: int = 4
    ddqn_warmup_transitions: int = 1000
    epsilon_initial: float = 0.5
    epsilon_final: float = 0.01
    epsilon_plateau_steps: int = 1000000
    epsilon_decay_steps: int = 1000000
    route_count: int = 3
    source_doi: str = SOURCE_DOI
    adaptation: str = (
        "shared lower destination and upper route DDQNs retained; source FIFO "
        "intersection vector omitted because the common official scenario has "
        "road congestion disabled; three topologically distinct short routes "
        "used to avoid connector-only duplicates; deterministic BEV safety "
        "shield added; fixed material dumps collapse loaded-destination choice; "
        "a capacity-normalized prior exposes the source dispatched-AMT and "
        "completion-ratio signals under the reduced training budget"
    )

    @classmethod
    def from_mapping(
        cls, payload: Mapping[str, Any] | None
    ) -> "ZhaoMiningHMARLConfig":
        if payload is None:
            return cls()
        allowed = set(cls.__dataclass_fields__)
        return cls(**{key: value for key, value in payload.items() if key in allowed})


if nn is not None:

    class ZhaoMiningQNetwork(nn.Module):
        """Five fully-connected layers with sigmoid output, as reported."""

        def __init__(
            self,
            state_size: int,
            action_size: int,
            hidden_size: int = 256,
            hidden_layers: int = 4,
        ):
            super().__init__()
            layers: list[nn.Module] = []
            width = state_size
            for _ in range(hidden_layers):
                layers.extend((nn.Linear(width, hidden_size), nn.ReLU()))
                width = hidden_size
            layers.extend((nn.Linear(width, action_size), nn.Sigmoid()))
            self.model = nn.Sequential(*layers)

        def forward(self, state):
            return self.model(state)

else:  # pragma: no cover
    ZhaoMiningQNetwork = None


class SharedDDQNLevelAgent:
    """Shared-policy DDQN learner used by all AMT agents at one level."""

    def __init__(
        self,
        *,
        seed: int,
        state_size: int,
        action_size: int,
        hidden_size: int = 256,
        hidden_layers: int = 4,
        gamma: float = 0.9,
        learning_rate: float = 1e-4,
        replay_capacity: int = 1000000,
        batch_size: int = 512,
        target_update_frequency: int = 500,
        update_frequency: int = 4,
        warmup_transitions: int = 1000,
        epsilon_initial: float = 0.5,
        epsilon_final: float = 0.01,
        epsilon_plateau_steps: int = 1000000,
        epsilon_decay_steps: int = 1000000,
    ):
        if torch is None or ZhaoMiningQNetwork is None:
            raise RuntimeError("PyTorch is required for HMARL training")
        torch.manual_seed(seed)
        self.rng = random.Random(seed)
        self.online = ZhaoMiningQNetwork(
            state_size, action_size, hidden_size, hidden_layers
        )
        self.target = copy.deepcopy(self.online)
        self.target.eval()
        self.optimizer = torch.optim.Adam(
            self.online.parameters(), lr=float(learning_rate)
        )
        self.state_size = int(state_size)
        self.action_size = int(action_size)
        self.gamma = float(gamma)
        self.replay = deque(maxlen=int(replay_capacity))
        self.batch_size = int(batch_size)
        self.target_update_frequency = int(target_update_frequency)
        self.update_frequency = max(1, int(update_frequency))
        self.warmup_transitions = max(self.batch_size, int(warmup_transitions))
        self.epsilon_initial = float(epsilon_initial)
        self.epsilon_final = float(epsilon_final)
        self.epsilon_plateau_steps = int(epsilon_plateau_steps)
        self.epsilon_decay_steps = max(1, int(epsilon_decay_steps))
        self.epsilon = self.epsilon_initial
        self.action_steps = 0
        self.observed_transitions = 0
        self.training_steps = 0
        self.target_updates = 0
        self.loss_history: list[float] = []

    def q_values(self, state: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            tensor = torch.as_tensor(state, dtype=torch.float32).reshape(1, -1)
            return self.online(tensor).squeeze(0).cpu().numpy()

    def act(
        self,
        state: np.ndarray,
        mask: np.ndarray,
        *,
        explore: bool,
        action_bias: np.ndarray | None = None,
    ) -> int:
        allowed = np.flatnonzero(np.asarray(mask, dtype=bool))
        if allowed.size == 0:
            raise ValueError("HMARL level received an empty action mask")
        if explore and self.rng.random() < self.epsilon:
            action = int(self.rng.choice(allowed.tolist()))
        else:
            q = self.q_values(state)
            if action_bias is not None:
                q = q + np.asarray(action_bias, dtype=np.float32)
            action = int(np.argmax(np.where(mask, q, -np.inf)))
        self.action_steps += 1
        after_plateau = max(0, self.action_steps - self.epsilon_plateau_steps)
        fraction = min(1.0, after_plateau / self.epsilon_decay_steps)
        self.epsilon = (
            self.epsilon_initial
            + (self.epsilon_final - self.epsilon_initial) * fraction
        )
        return action

    def observe(
        self,
        state: np.ndarray,
        action: int,
        reward: float,
        next_state: np.ndarray,
        next_mask: np.ndarray,
        done: bool,
    ) -> None:
        self.replay.append(
            (
                np.asarray(state, dtype=np.float32).copy(),
                int(action),
                float(reward),
                np.asarray(next_state, dtype=np.float32).copy(),
                np.asarray(next_mask, dtype=np.bool_).copy(),
                bool(done),
            )
        )
        self.observed_transitions += 1
        if (
            len(self.replay) >= self.warmup_transitions
            and self.observed_transitions % self.update_frequency == 0
        ):
            self.learn()

    def learn(self) -> float:
        batch = self.rng.sample(self.replay, self.batch_size)
        states = torch.as_tensor(np.stack([row[0] for row in batch]))
        actions = torch.as_tensor([row[1] for row in batch], dtype=torch.long)
        rewards = torch.as_tensor([row[2] for row in batch], dtype=torch.float32)
        next_states = torch.as_tensor(np.stack([row[3] for row in batch]))
        next_masks = torch.as_tensor(np.stack([row[4] for row in batch]))
        dones = torch.as_tensor([row[5] for row in batch], dtype=torch.bool)
        selected = self.online(states).gather(1, actions[:, None]).squeeze(1)
        with torch.no_grad():
            online_next = self.online(next_states).masked_fill(~next_masks, -1e9)
            next_actions = online_next.argmax(dim=1)
            target_next = self.target(next_states).gather(
                1, next_actions[:, None]
            ).squeeze(1)
            bootstrap = (~dones & next_masks.any(dim=1)).float()
            targets = rewards + self.gamma * bootstrap * target_next
        loss = torch.nn.functional.mse_loss(selected, targets)
        self.optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(self.online.parameters(), 10.0)
        self.optimizer.step()
        self.training_steps += 1
        if self.training_steps % self.target_update_frequency == 0:
            self.target.load_state_dict(self.online.state_dict())
            self.target_updates += 1
        value = float(loss.detach().cpu())
        self.loss_history.append(value)
        return value


class ZhaoMiningHMARLTrainingAgent:
    def __init__(self, *, seed: int, config: ZhaoMiningHMARLConfig):
        kwargs = {
            "hidden_size": config.hidden_size,
            "hidden_layers": config.hidden_layers,
            "gamma": config.ddqn_gamma,
            "learning_rate": config.ddqn_learning_rate,
            "replay_capacity": config.ddqn_replay_capacity,
            "batch_size": config.ddqn_batch_size,
            "target_update_frequency": config.ddqn_target_update_frequency,
            "update_frequency": config.ddqn_update_frequency,
            "warmup_transitions": config.ddqn_warmup_transitions,
            "epsilon_initial": config.epsilon_initial,
            "epsilon_final": config.epsilon_final,
            "epsilon_plateau_steps": config.epsilon_plateau_steps,
            "epsilon_decay_steps": config.epsilon_decay_steps,
        }
        self.lower = SharedDDQNLevelAgent(
            seed=seed,
            state_size=config.lower_state_size,
            action_size=config.lower_action_size,
            **kwargs,
        )
        self.upper = SharedDDQNLevelAgent(
            seed=seed + 100003,
            state_size=config.upper_state_size,
            action_size=config.upper_action_size,
            **kwargs,
        )

    def save(self, path: Path, metadata: Mapping[str, Any]) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        torch.save(
            {
                "lower_state_dict": self.lower.online.state_dict(),
                "upper_state_dict": self.upper.online.state_dict(),
                "metadata": dict(metadata),
            },
            path,
        )
        return file_sha256(path)


class ZhaoMiningHMARLDispatcher(CentralizedMinCostFlowDispatcher):
    """Sequential shared-policy hierarchical dispatcher with BEV shield."""

    name = "zhao_mining_hmarl_safe"

    def __init__(
        self,
        policy_mod,
        task_summary: dict[str, Any],
        route_network,
        seed: int | None = None,
        scenario: dict[str, Any] | None = None,
        truck_count: int = 20,
        config: ZhaoMiningHMARLConfig | Mapping[str, Any] | None = None,
        training_agent: ZhaoMiningHMARLTrainingAgent | None = None,
    ):
        cfg = (
            config
            if isinstance(config, ZhaoMiningHMARLConfig)
            else ZhaoMiningHMARLConfig.from_mapping(config)
        )
        super().__init__(
            policy_mod,
            task_summary,
            route_network,
            seed=seed,
            scenario=scenario,
            truck_count=truck_count,
            config=cfg,
        )
        self.config = cfg
        self.training_agent = training_agent
        self.shovels_ordered = sorted(self.base.shovels, key=lambda item: item.shovel_id)
        if len(self.shovels_ordered) != cfg.lower_action_size:
            raise ValueError("HMARL lower action size does not match shovel count")
        self.lower_network = None
        self.upper_network = None
        if training_agent is None:
            self.lower_network, self.upper_network = self._load_frozen_networks()
        self.max_payload = max(
            float(item["payload_t"]) for item in self.policy_mod.TRUCK_TYPES.values()
        )
        representative_type = sorted(self.policy_mod.TRUCK_TYPES)[0]
        cycles = []
        for shovel in self.shovels_ordered:
            dump_id = "COAL_DUMP" if shovel.material == "coal" else "SPOIL_DUMP"
            cycles.append(
                self.base.route(dump_id, shovel.shovel_id, representative_type, "empty").travel_time_min
                + shovel.loading_min
                + self.base.route(shovel.shovel_id, dump_id, representative_type, "loaded").travel_time_min
                + self.base.unload_time(shovel.material)
            )
        rates = 1.0 / np.maximum(1e-6, np.asarray(cycles))
        self.loader_targets = rates / rates.sum() * cfg.target_total_tons
        self.dump_targets = np.asarray(
            [
                self.loader_targets[
                    [item.material == material for item in self.shovels_ordered]
                ].sum()
                for material in ("coal", "spoil")
            ]
        )
        self.assigned_lower: dict[str, int] = {}
        self.assigned_route: dict[str, tuple[int, int, frozenset[str]]] = {}
        self.lower_counts = np.zeros(cfg.lower_action_size, dtype=np.int64)
        self.route_counts = np.zeros(
            (cfg.lower_action_size, cfg.upper_action_size), dtype=np.int64
        )
        self.loader_completed = np.zeros(cfg.lower_action_size, dtype=np.float64)
        self.dump_completed = np.zeros(2, dtype=np.float64)
        self.completion_heap: list[tuple[float, int, int, float, int, str]] = []
        self.completion_seq = 0
        self.completed_by_truck: dict[str, float] = {
            truck_id: 0.0 for truck_id in self.base.trucks
        }
        self.recent_travel: dict[tuple[str, str], deque[float]] = {}
        self.recent_service: dict[str, deque[float]] = {}
        self.pending_lower: dict[str, dict[str, Any]] = {}
        self.pending_upper: dict[str, dict[str, Any]] = {}
        self.lower_action_counts = [0] * cfg.lower_action_size
        self.upper_action_counts = [0] * cfg.upper_action_size
        self.lower_q_evaluations = 0
        self.upper_q_evaluations = 0
        self.lower_decisions = 0
        self.upper_decisions = 0
        self.action_mask_evaluations = 0
        self.route_feasibility_evaluations = 0
        self.shield_count = 0
        self.lower_reward_sum = 0.0
        self.upper_reward_sum = 0.0
        self.lower_transition_count = 0
        self.upper_transition_count = 0

    def _model_file(self) -> Path:
        raw = Path(self.config.model_path)
        return raw if raw.is_absolute() else TASK_ROOT / raw

    def _load_frozen_networks(self):
        if torch is None or ZhaoMiningQNetwork is None:
            raise RuntimeError("PyTorch is required for HMARL inference")
        path = self._model_file()
        if not path.is_file():
            raise FileNotFoundError(f"HMARL model not found: {path}")
        if self.config.model_sha256 and file_sha256(path) != self.config.model_sha256:
            raise ValueError("HMARL model SHA-256 does not match config")
        payload = torch.load(path, map_location="cpu", weights_only=True)
        lower = ZhaoMiningQNetwork(
            self.config.lower_state_size,
            self.config.lower_action_size,
            self.config.hidden_size,
            self.config.hidden_layers,
        )
        upper = ZhaoMiningQNetwork(
            self.config.upper_state_size,
            self.config.upper_action_size,
            self.config.hidden_size,
            self.config.hidden_layers,
        )
        lower.load_state_dict(payload["lower_state_dict"])
        upper.load_state_dict(payload["upper_state_dict"])
        lower.eval()
        upper.eval()
        return lower, upper

    def _release_assignment(self, truck_id: str) -> None:
        action = self.assigned_lower.pop(truck_id, None)
        if action is not None:
            self.lower_counts[action] = max(0, self.lower_counts[action] - 1)
        route = self.assigned_route.pop(truck_id, None)
        if route is not None:
            action, index, _segments = route
            self.route_counts[action, index] = max(
                0, self.route_counts[action, index] - 1
            )

    def _refresh_completions(self, now: float) -> None:
        while self.completion_heap and self.completion_heap[0][0] <= now + 1e-9:
            _finish, _seq, action, payload, dump_index, truck_id = heapq.heappop(
                self.completion_heap
            )
            self.loader_completed[action] += payload
            self.dump_completed[dump_index] += payload
            self.completed_by_truck[truck_id] += payload

    def production_mask(self, truck, now: float) -> np.ndarray:
        self.action_mask_evaluations += 1
        return np.asarray(
            [
                self.base.estimate_cycle(
                    truck.loc_id,
                    truck.truck_type,
                    truck.soc,
                    shovel,
                    now,
                    safety_soc=self.config.safety_soc,
                )
                is not None
                for shovel in self.shovels_ordered
            ],
            dtype=np.bool_,
        )

    def _travel_estimate(self, origin: str, destination: str, truck_type: str) -> float:
        history = self.recent_travel.get((origin, destination))
        if history:
            return float(sum(history) / len(history))
        payload = "loaded" if origin.startswith("EX") else "empty"
        return self.base.route(origin, destination, truck_type, payload).travel_time_min

    def lower_state(self, truck, now: float) -> np.ndarray:
        self._refresh_completions(now)
        values: list[float] = [max(0.0, min(1.0, now / self.base.shift_min))]
        for index, shovel in enumerate(self.shovels_ordered):
            travel = self._travel_estimate(
                truck.loc_id, shovel.shovel_id, truck.truck_type
            )
            service_history = self.recent_service.get(shovel.shovel_id)
            service = (
                sum(service_history) / len(service_history)
                if service_history
                else shovel.loading_min
            )
            completion = self.loader_completed[index] / max(
                1.0, self.loader_targets[index]
            )
            values.extend(
                (
                    min(2.0, travel / 30.0),
                    min(2.0, service / 10.0),
                    min(2.0, completion),
                    self.lower_counts[index] / max(1.0, len(self.base.trucks)),
                )
            )
        # The two dumping sites remain observable although their actions are
        # masked for an empty truck in this single-cycle simulator.
        for dump_index, (dump_id, material) in enumerate(
            (("COAL_DUMP", "coal"), ("SPOIL_DUMP", "spoil"))
        ):
            travel = self._travel_estimate(truck.loc_id, dump_id, truck.truck_type)
            completion = self.dump_completed[dump_index] / max(
                1.0, self.dump_targets[dump_index]
            )
            dispatched = sum(
                int(self.lower_counts[index])
                for index, item in enumerate(self.shovels_ordered)
                if item.material == material
            )
            values.extend(
                (
                    min(2.0, travel / 30.0),
                    min(2.0, self.base.unload_time(material) / 10.0),
                    min(2.0, completion),
                    dispatched / max(1.0, len(self.base.trucks)),
                )
            )
        vector = np.asarray(values, dtype=np.float32)
        if vector.shape != (self.config.lower_state_size,):
            raise RuntimeError(f"lower state shape mismatch: {vector.shape}")
        return vector

    def _route_pairs(self, truck, shovel) -> tuple[list[tuple[Any, Any]], np.ndarray]:
        dump_id = "COAL_DUMP" if shovel.material == "coal" else "SPOIL_DUMP"
        empty = self.base.route_candidates(
            truck.loc_id,
            shovel.shovel_id,
            truck.truck_type,
            "empty",
            self.config.route_count,
        )
        loaded = self.base.route_candidates(
            shovel.shovel_id,
            dump_id,
            truck.truck_type,
            "loaded",
            self.config.route_count,
        )
        count = min(len(empty), len(loaded), self.config.route_count)
        pairs = [(empty[index], loaded[index]) for index in range(count)]
        mask = np.zeros(self.config.upper_action_size, dtype=np.bool_)
        mask[:count] = True
        return pairs, mask

    def _active_route_overlap(self, segments: frozenset[str]) -> float:
        if not segments:
            return 0.0
        overlap = 0.0
        for _action, _route, active in self.assigned_route.values():
            overlap += len(segments.intersection(active)) / max(1, len(segments))
        return overlap / max(1.0, len(self.base.trucks))

    def upper_state(
        self,
        truck,
        lower_action: int,
        route_pairs: list[tuple[Any, Any]],
    ) -> np.ndarray:
        origin_code = {
            "PARK": 0.0,
            "COAL_DUMP": 0.5,
            "SPOIL_DUMP": 1.0,
        }.get(truck.loc_id, 0.25)
        values: list[float] = [
            origin_code,
            lower_action / max(1, self.config.lower_action_size - 1),
        ]
        for index in range(self.config.upper_action_size):
            if index >= len(route_pairs):
                values.extend((0.0, 0.0, 0.0))
                continue
            empty, loaded = route_pairs[index]
            segments = frozenset((*empty.segment_ids, *loaded.segment_ids))
            values.extend(
                (
                    min(2.0, (empty.travel_time_min + loaded.travel_time_min) / 60.0),
                    self.route_counts[lower_action, index]
                    / max(1.0, len(self.base.trucks)),
                    min(2.0, self._active_route_overlap(segments)),
                )
            )
        vector = np.asarray(values, dtype=np.float32)
        if vector.shape != (self.config.upper_state_size,):
            raise RuntimeError(f"upper state shape mismatch: {vector.shape}")
        return vector

    def _route_feasible(self, truck, shovel, now: float, pair) -> bool:
        self.route_feasibility_evaluations += 1
        raw_empty, raw_loaded = pair
        empty = self.base.apply_road_congestion(raw_empty, now)
        loading = shovel.loading_min
        if self.base.hard_constraints_enabled and self.base.return_required:
            loading *= 1.0 + max(
                0.0, float(self.base.scenario.get("loading_time_variation_pct", 0.0))
            )
        arrival = now + empty.travel_time_min
        start = self.base.resource_service_start(
            shovel.shovel_id, max(arrival, shovel.available_at), loading
        )
        finish_load = start + loading
        loaded = self.base.apply_road_congestion(raw_loaded, finish_load)
        finish = finish_load + loaded.travel_time_min + self.base.unload_time(
            shovel.material
        )
        remaining_soc = truck.soc - empty.soc_delta_pct - loaded.soc_delta_pct
        if remaining_soc < self.config.safety_soc:
            return False
        if not self.base.hard_constraints_enabled:
            return True
        dump_id = "COAL_DUMP" if shovel.material == "coal" else "SPOIL_DUMP"
        if (
            self.base.return_required
            and self.base.shift_min - finish
            <= float(
                self.base.scenario.get("endgame_direct_return_horizon_min", 90.0)
            )
        ):
            return_plan = self.base.direct_return_feasible(
                dump_id,
                truck.truck_type,
                remaining_soc,
                finish,
                self.config.safety_soc,
            )
        else:
            return_plan = self.base.return_plan(
                dump_id,
                truck.truck_type,
                remaining_soc,
                finish,
                self.config.safety_soc,
            )
        return return_plan is not None

    def _q_values(self, level: str, state: np.ndarray) -> np.ndarray:
        if level == "lower":
            self.lower_q_evaluations += 1
            if self.training_agent is not None:
                return self.training_agent.lower.q_values(state)
            network = self.lower_network
        else:
            self.upper_q_evaluations += 1
            if self.training_agent is not None:
                return self.training_agent.upper.q_values(state)
            network = self.upper_network
        with torch.no_grad():
            tensor = torch.as_tensor(state, dtype=torch.float32).reshape(1, -1)
            return network(tensor).squeeze(0).cpu().numpy()

    def _lower_action_bias(self) -> np.ndarray:
        desired_share = self.loader_targets / max(1.0, float(self.loader_targets.sum()))
        expected_active = np.maximum(
            1.0, desired_share * max(1.0, len(self.base.trucks))
        )
        active_pressure = self.lower_counts / expected_active
        completion = self.loader_completed / np.maximum(1.0, self.loader_targets)
        return np.asarray(
            -self.config.lower_active_load_prior_weight * active_pressure
            -self.config.lower_completion_prior_weight * completion,
            dtype=np.float32,
        )

    def _choose(self, level: str, state: np.ndarray, mask: np.ndarray) -> int:
        if level == "lower":
            self.lower_decisions += 1
            agent = self.training_agent.lower if self.training_agent else None
        else:
            self.upper_decisions += 1
            agent = self.training_agent.upper if self.training_agent else None
        if agent is not None:
            # act() performs its own Q evaluation only on exploitation.
            bias = self._lower_action_bias() if level == "lower" else None
            return agent.act(state, mask, explore=True, action_bias=bias)
        q = self._q_values(level, state)
        if level == "lower":
            q = q + self._lower_action_bias()
        return int(np.argmax(np.where(mask, q, -np.inf)))

    def _settle_lower(
        self,
        truck,
        next_state: np.ndarray,
        next_mask: np.ndarray,
        *,
        done: bool,
    ) -> None:
        pending = self.pending_lower.pop(truck.truck_id, None)
        if pending is None:
            return
        self.recent_travel.setdefault(
            pending["travel_key"], deque(maxlen=20)
        ).append(float(pending["travel_min"]))
        self.recent_service.setdefault(
            pending["shovel_id"], deque(maxlen=20)
        ).append(float(pending["service_min"]))
        if self.training_agent is None:
            return
        reward = math.exp(-self.config.lower_wait_alpha * pending["wait_min"])
        if pending["max_congested"]:
            reward += self.config.lower_congestion_penalty
        if done:
            ratios = np.concatenate(
                (
                    self.loader_completed / np.maximum(1.0, self.loader_targets),
                    self.dump_completed / np.maximum(1.0, self.dump_targets),
                )
            )
            lam = min(1.0, float(ratios.min()))
            target_share = self.config.target_total_tons / max(1, len(self.base.trucks))
            reward += (
                self.config.lower_terminal_weight
                * lam
                * self.completed_by_truck[truck.truck_id]
                / max(1.0, target_share)
            )
        self.training_agent.lower.observe(
            pending["state"],
            pending["action"],
            reward,
            next_state,
            next_mask,
            done,
        )
        self.lower_reward_sum += reward
        self.lower_transition_count += 1

    def _settle_upper(
        self,
        truck,
        next_state: np.ndarray,
        next_mask: np.ndarray,
        *,
        done: bool,
    ) -> None:
        pending = self.pending_upper.pop(truck.truck_id, None)
        if pending is None or self.training_agent is None:
            return
        reward = pending["average_energy"] / max(1e-6, pending["actual_energy"]) - 0.5
        self.training_agent.upper.observe(
            pending["state"],
            pending["action"],
            reward,
            next_state,
            next_mask,
            done,
        )
        self.upper_reward_sum += reward
        self.upper_transition_count += 1

    def _shield(self, truck, now: float, *, direct_return: bool = False) -> None:
        self.shield_count += 1
        self.batch_count += 1
        option = self.return_bid(truck, now) if direct_return else None
        if option is None:
            option = self.fallback_option(truck, now)
        self.execute_assignment(truck, option, now)

    def dispatch_one(self, truck, now: float) -> None:
        self._release_assignment(truck.truck_id)
        lower_state = self.lower_state(truck, now)
        lower_mask = self.production_mask(truck, now)
        self._settle_lower(truck, lower_state, lower_mask, done=False)
        self.base.build_dispatch_snapshot(now)
        self.base.build_action_mask(truck, now, safety_soc=self.config.safety_soc)
        self.base.kpi["dispatch_count"] += 1
        if truck.soc < self.config.force_swap_soc:
            self._settle_upper(
                truck,
                np.zeros(self.config.upper_state_size, dtype=np.float32),
                np.zeros(self.config.upper_action_size, dtype=np.bool_),
                done=False,
            )
            self._shield(truck, now)
            return
        if not bool(lower_mask.any()):
            self._settle_upper(
                truck,
                np.zeros(self.config.upper_state_size, dtype=np.float32),
                np.zeros(self.config.upper_action_size, dtype=np.bool_),
                done=False,
            )
            self._shield(truck, now, direct_return=True)
            return

        lower_action = self._choose("lower", lower_state, lower_mask)
        shovel = self.shovels_ordered[lower_action]
        route_pairs, upper_mask = self._route_pairs(truck, shovel)
        for index, pair in enumerate(route_pairs):
            if not self._route_feasible(truck, shovel, now, pair):
                upper_mask[index] = False
        upper_state = self.upper_state(truck, lower_action, route_pairs)
        self._settle_upper(truck, upper_state, upper_mask, done=False)
        if not bool(upper_mask.any()):
            self._shield(truck, now)
            return
        upper_action = self._choose("upper", upper_state, upper_mask)
        empty_route, loaded_route = route_pairs[upper_action]
        before_queue = float(truck.queue_min)
        before_events = len(self.base.production_events)
        before_trace = len(self.base.trace_segments)
        max_count = int(self.lower_counts.max()) if self.lower_counts.size else 0
        was_max = max_count > 0 and int(self.lower_counts[lower_action]) == max_count
        self.batch_count += 1
        self.assignment_count += 1
        self.transport_assignments += 1
        self.base.schedule_production(
            truck,
            now,
            shovel,
            empty_route_override=empty_route,
            loaded_route_override=loaded_route,
        )
        self.base.event_pool.add(
            time_min=now,
            event_type="dispatch_assignment",
            entity_type="truck",
            entity_id=truck.truck_id,
            batch_id=f"batch-{self.batch_count}",
            soc_pct=truck.soc,
            data={
                "kind": "transport",
                "task_id": shovel.shovel_id,
                "route_index": upper_action,
            },
        )
        self.lower_counts[lower_action] += 1
        self.route_counts[lower_action, upper_action] += 1
        segments = frozenset((*empty_route.segment_ids, *loaded_route.segment_ids))
        self.assigned_lower[truck.truck_id] = lower_action
        self.assigned_route[truck.truck_id] = (
            lower_action,
            upper_action,
            segments,
        )
        self.lower_action_counts[lower_action] += 1
        self.upper_action_counts[upper_action] += 1
        actual_energy = empty_route.soc_delta_pct + loaded_route.soc_delta_pct
        average_energy = float(
            np.mean(
                [
                    pair[0].soc_delta_pct + pair[1].soc_delta_pct
                    for index, pair in enumerate(route_pairs)
                    if upper_mask[index]
                ]
            )
        )
        new_trace = self.base.trace_segments[before_trace:]
        loading_segments = [
            item
            for item in new_trace
            if item.get("state") == "loading"
            and item.get("target_id") == shovel.shovel_id
        ]
        service_min = (
            float(loading_segments[-1]["end"])
            - float(loading_segments[-1]["start"])
            if loading_segments
            else float(shovel.loading_min)
        )
        self.pending_lower[truck.truck_id] = {
            "state": lower_state.copy(),
            "action": lower_action,
            "wait_min": max(0.0, float(truck.queue_min) - before_queue),
            "max_congested": was_max,
            "travel_key": (empty_route.from_id, empty_route.to_id),
            "travel_min": float(empty_route.travel_time_min),
            "shovel_id": shovel.shovel_id,
            "service_min": service_min,
        }
        if self.training_agent is not None:
            self.pending_upper[truck.truck_id] = {
                "state": upper_state.copy(),
                "action": upper_action,
                "average_energy": average_energy,
                "actual_energy": actual_energy,
            }
        if len(self.base.production_events) > before_events:
            event = self.base.production_events[-1]
            self.completion_seq += 1
            heapq.heappush(
                self.completion_heap,
                (
                    float(event["time"]),
                    self.completion_seq,
                    lower_action,
                    float(event["payload_t"]),
                    0 if event["material"] == "coal" else 1,
                    truck.truck_id,
                ),
            )

    def run(self) -> dict[str, Any]:
        for truck_id in self.base.trucks:
            self.base.push(0.0, truck_id)
        while self.base.events:
            now, _seq, truck_id = heapq.heappop(self.base.events)
            if now > self.base.shift_min:
                break
            truck = self.base.trucks[truck_id]
            if self.base.apply_pending_truck_risk_event(truck, now) > now:
                continue
            started = time.perf_counter()
            self.dispatch_one(truck, now)
            self.base.decision_elapsed_ms.append(
                (time.perf_counter() - started) * 1000.0
            )
        self._refresh_completions(self.base.shift_min)
        if self.training_agent is not None:
            zero_lower = np.zeros(self.config.lower_state_size, dtype=np.float32)
            zero_lower_mask = np.zeros(self.config.lower_action_size, dtype=np.bool_)
            zero_upper = np.zeros(self.config.upper_state_size, dtype=np.float32)
            zero_upper_mask = np.zeros(self.config.upper_action_size, dtype=np.bool_)
            for truck_id in list(self.pending_lower):
                truck = self.base.trucks[truck_id]
                self._settle_lower(
                    truck, zero_lower, zero_lower_mask, done=True
                )
            for truck_id in list(self.pending_upper):
                truck = self.base.trucks[truck_id]
                self._settle_upper(
                    truck, zero_upper, zero_upper_mask, done=True
                )
        kpi = self.base.finish()
        kpi.update(
            {
                "batch_count": self.batch_count,
                "assignment_count": self.assignment_count,
                "transport_assignments": self.transport_assignments,
                "forced_swap_assignments": self.forced_swap_assignments,
                "post_assignment_rechecks": self.post_assignment_rechecks,
                "post_assignment_repairs": self.post_assignment_repairs,
                "post_assignment_repair_breakdown": dict(
                    sorted(self.post_assignment_repair_breakdown.items())
                ),
                "mean_batch_size": 1.0,
                "mean_batch_window_min": 0.0,
                "hmarl_lower_action_counts": dict(
                    zip(
                        [item.shovel_id for item in self.shovels_ordered],
                        self.lower_action_counts,
                    )
                ),
                "hmarl_upper_action_counts": dict(
                    zip(
                        [f"route_{index}" for index in range(self.config.upper_action_size)],
                        self.upper_action_counts,
                    )
                ),
                "hmarl_lower_decisions": self.lower_decisions,
                "hmarl_upper_decisions": self.upper_decisions,
                "hmarl_lower_q_evaluations": self.lower_q_evaluations,
                "hmarl_upper_q_evaluations": self.upper_q_evaluations,
                "hmarl_action_mask_evaluations": self.action_mask_evaluations,
                "hmarl_route_feasibility_evaluations": self.route_feasibility_evaluations,
                "hmarl_shield_count": self.shield_count,
                "hmarl_lower_reward_mean": round(
                    self.lower_reward_sum / max(1, self.lower_transition_count), 6
                ),
                "hmarl_upper_reward_mean": round(
                    self.upper_reward_sum / max(1, self.upper_transition_count), 6
                ),
                "hmarl_lower_transition_count": self.lower_transition_count,
                "hmarl_upper_transition_count": self.upper_transition_count,
                "dispatch_config": asdict(self.config),
            }
        )
        if self.training_agent is not None:
            kpi.update(
                {
                    "hmarl_lower_training_steps": self.training_agent.lower.training_steps,
                    "hmarl_upper_training_steps": self.training_agent.upper.training_steps,
                    "hmarl_lower_target_updates": self.training_agent.lower.target_updates,
                    "hmarl_upper_target_updates": self.training_agent.upper.target_updates,
                    "hmarl_lower_epsilon": round(self.training_agent.lower.epsilon, 8),
                    "hmarl_upper_epsilon": round(self.training_agent.upper.epsilon, 8),
                }
            )
        return kpi

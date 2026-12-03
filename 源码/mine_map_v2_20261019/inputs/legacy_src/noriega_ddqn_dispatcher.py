"""Noriega-style DDQN for sequential open-pit truck dispatching.

The source method assigns one truck at a time to a loader-destination path.
This implementation preserves that decision layer, its fixed-dimensional
state construction, six-by-600 feed-forward Q network, Double-DQN update,
uniform replay, epsilon-greedy exploration, and hard target updates.

The source study concerns diesel trucks.  Battery swapping and shift-end
return therefore remain an external deterministic safety shield.  The DDQN
chooses only among production paths; it never overrides SOC or return masks.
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
except Exception:  # pragma: no cover - frozen runtime without PyTorch.
    torch = None
    nn = None


TASK_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DOI = "10.1016/j.cor.2024.106815"
DEFAULT_STATE_SIZE = 68  # 3P + 3N + 3M + 2, with P=N=10 and M=2.
DEFAULT_ACTION_SIZE = 10


@dataclass(frozen=True)
class NoriegaDDQNConfig(CentralizedDispatchConfig):
    name: str = "noriega_ddqn_safe"
    model_path: str = ""
    model_sha256: str = ""
    state_size: int = DEFAULT_STATE_SIZE
    action_size: int = DEFAULT_ACTION_SIZE
    hidden_size: int = 600
    hidden_layers: int = 6
    target_total_tons: float = 216000.0
    reward_loader_shortfall_weight: float = 1.0
    reward_destination_shortfall_weight: float = 1.0
    reward_goal: float = 100.0
    ddqn_gamma: float = 0.99
    ddqn_learning_rate: float = 2.5e-6
    ddqn_replay_capacity: int = 200000
    ddqn_batch_size: int = 32
    ddqn_target_update_frequency: int = 25000
    ddqn_update_frequency: int = 1
    ddqn_warmup_transitions: int = 2000
    ddqn_source_doi: str = SOURCE_DOI
    adaptation: str = (
        "source DDQN production-path dispatcher retained; deterministic SOC, "
        "battery-swap, feasibility, and shift-return shield added for BEV safety; "
        "ore-grade reward omitted because the study system has no grade variable"
    )

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any] | None) -> "NoriegaDDQNConfig":
        if payload is None:
            return cls()
        allowed = set(cls.__dataclass_fields__)
        return cls(**{key: value for key, value in payload.items() if key in allowed})


if nn is not None:

    class NoriegaQNetwork(nn.Module):
        """Six 600-unit ReLU hidden layers, matching the source case study."""

        def __init__(
            self,
            state_size: int = DEFAULT_STATE_SIZE,
            action_size: int = DEFAULT_ACTION_SIZE,
            hidden_size: int = 600,
            hidden_layers: int = 6,
        ):
            super().__init__()
            layers: list[nn.Module] = []
            width = state_size
            for _ in range(hidden_layers):
                layers.append(nn.Linear(width, hidden_size))
                layers.append(nn.ReLU())
                width = hidden_size
            layers.append(nn.Linear(width, action_size))
            self.model = nn.Sequential(*layers)

        def forward(self, state):
            return self.model(state)

else:  # pragma: no cover
    NoriegaQNetwork = None


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class NoriegaDDQNAgent:
    """Double-DQN learner with the hyperparameters reported by Noriega et al."""

    def __init__(
        self,
        *,
        seed: int,
        state_size: int = DEFAULT_STATE_SIZE,
        action_size: int = DEFAULT_ACTION_SIZE,
        hidden_size: int = 600,
        hidden_layers: int = 6,
        gamma: float = 0.99,
        learning_rate: float = 2.5e-6,
        replay_capacity: int = 200000,
        batch_size: int = 32,
        target_update_frequency: int = 25000,
        update_frequency: int = 4,
        warmup_transitions: int = 2000,
        epsilon_start: float = 1.0,
        epsilon_end: float = 0.01,
        epsilon_decay_steps: int = 300000,
    ):
        if torch is None or NoriegaQNetwork is None:
            raise RuntimeError("PyTorch is required to train the Noriega DDQN")
        torch.manual_seed(seed)
        np.random.seed(seed % (2**32 - 1))
        random.seed(seed)
        torch.set_num_threads(2)
        self.rng = random.Random(seed)
        self.online = NoriegaQNetwork(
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
        self.epsilon_start = float(epsilon_start)
        self.epsilon_end = float(epsilon_end)
        self.epsilon_decay_steps = max(1, int(epsilon_decay_steps))
        self.epsilon = self.epsilon_start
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
        action_mask: np.ndarray,
        *,
        explore: bool,
    ) -> int:
        allowed = np.flatnonzero(np.asarray(action_mask, dtype=bool))
        if allowed.size == 0:
            raise ValueError("DDQN cannot act with an empty production mask")
        effective_epsilon = (
            1.0 if len(self.replay) < self.warmup_transitions else self.epsilon
        )
        if explore and self.rng.random() < effective_epsilon:
            action = int(self.rng.choice(allowed.tolist()))
        else:
            q = self.q_values(state)
            masked = np.where(action_mask, q, -np.inf)
            action = int(np.argmax(masked))
        self.action_steps += 1
        decay_steps = max(0, self.action_steps - self.warmup_transitions)
        fraction = min(1.0, decay_steps / self.epsilon_decay_steps)
        self.epsilon = self.epsilon_start * math.exp(
            math.log(self.epsilon_end / self.epsilon_start) * fraction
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
            and len(self.replay) >= self.batch_size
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
            has_action = next_masks.any(dim=1)
            bootstrap = (~dones & has_action).float()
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

    def save(self, path: Path, metadata: Mapping[str, Any]) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        torch.save(
            {
                "state_dict": self.online.state_dict(),
                "metadata": dict(metadata),
            },
            path,
        )
        return file_sha256(path)


class NoriegaSequentialDDQNDispatcher(CentralizedMinCostFlowDispatcher):
    """One-truck-at-a-time production-path DDQN with an external BEV shield."""

    name = "noriega_ddqn_safe"

    def __init__(
        self,
        policy_mod,
        task_summary: dict[str, Any],
        route_network,
        seed: int | None = None,
        scenario: dict[str, Any] | None = None,
        truck_count: int = 20,
        config: NoriegaDDQNConfig | Mapping[str, Any] | None = None,
        training_agent: NoriegaDDQNAgent | None = None,
    ):
        ddqn_config = (
            config
            if isinstance(config, NoriegaDDQNConfig)
            else NoriegaDDQNConfig.from_mapping(config)
        )
        super().__init__(
            policy_mod,
            task_summary,
            route_network,
            seed=seed,
            scenario=scenario,
            truck_count=truck_count,
            config=ddqn_config,
        )
        self.config = ddqn_config
        self.training_agent = training_agent
        self.shovels_ordered = sorted(
            self.base.shovels, key=lambda item: item.shovel_id
        )
        if len(self.shovels_ordered) != self.config.action_size:
            raise ValueError(
                f"action_size={self.config.action_size} but mine has "
                f"{len(self.shovels_ordered)} shovels"
            )
        self.action_index = {
            shovel.shovel_id: index
            for index, shovel in enumerate(self.shovels_ordered)
        }
        self.max_payload = max(
            float(item["payload_t"])
            for item in self.policy_mod.TRUCK_TYPES.values()
        )
        self.total_fleet_capacity = sum(
            float(self.policy_mod.TRUCK_TYPES[truck.truck_type]["payload_t"])
            for truck in self.base.trucks.values()
        )
        representative_truck_type = sorted(self.policy_mod.TRUCK_TYPES)[0]
        # The source mine supplies tactical tph targets for every loader.  This
        # mine has only an aggregate tonnage objective, so construct the missing
        # per-loader plan from its uncongested cycle capacity.  This retains the
        # source reward semantics without imposing equal targets on paths whose
        # haul distances differ substantially.
        uncongested_cycle_min = []
        for shovel in self.shovels_ordered:
            dump_id = "COAL_DUMP" if shovel.material == "coal" else "SPOIL_DUMP"
            empty_min = self.base.route(
                dump_id,
                shovel.shovel_id,
                representative_truck_type,
                "empty",
            ).travel_time_min
            loaded_min = self.base.route(
                shovel.shovel_id,
                dump_id,
                representative_truck_type,
                "loaded",
            ).travel_time_min
            uncongested_cycle_min.append(
                empty_min
                + shovel.loading_min
                + loaded_min
                + self.base.unload_time(shovel.material)
            )
        rates = 1.0 / np.maximum(1e-6, np.asarray(uncongested_cycle_min))
        self.loader_targets = (
            rates / rates.sum() * float(self.config.target_total_tons)
        )
        self.destination_targets = np.asarray(
            [
                self.loader_targets[
                    [s.material == material for s in self.shovels_ordered]
                ].sum()
                for material in ("coal", "spoil")
            ],
            dtype=np.float64,
        )
        path_distances = []
        for shovel in self.shovels_ordered:
            dump_id = "COAL_DUMP" if shovel.material == "coal" else "SPOIL_DUMP"
            path_distances.append(
                float(
                    self.base.route(
                        shovel.shovel_id,
                        dump_id,
                        representative_truck_type,
                        "loaded",
                    ).distance_m
                )
            )
        max_path_distance = max(1.0, max(path_distances))
        self.normalized_path_distances = np.asarray(
            [distance / max_path_distance for distance in path_distances],
            dtype=np.float64,
        )
        self.path_assigned_capacity = np.zeros(
            self.config.action_size, dtype=np.float64
        )
        self.active_action_by_truck: dict[str, int] = {}
        self.completion_heap: list[tuple[float, int, int, float, int]] = []
        self.completion_seq = 0
        self.loader_completed_tons = np.zeros(
            self.config.action_size, dtype=np.float64
        )
        self.destination_completed_tons = np.zeros(2, dtype=np.float64)
        self.pending: dict[str, dict[str, Any]] = {}
        self.network = None
        if self.training_agent is None:
            self.network = self._load_frozen_network()
        self.ddqn_action_counts = [0] * self.config.action_size
        self.ddqn_shield_count = 0
        self.ddqn_transport_count = 0
        self.ddqn_q_margin_sum = 0.0
        self.ddqn_q_count = 0
        self.ddqn_reward_sum = 0.0
        self.ddqn_transition_count = 0
        self.goal_reward_awarded = False

    def _model_file(self) -> Path:
        raw = Path(self.config.model_path)
        return raw if raw.is_absolute() else TASK_ROOT / raw

    def _load_frozen_network(self):
        if torch is None or NoriegaQNetwork is None:
            raise RuntimeError("PyTorch is required for frozen DDQN inference")
        path = self._model_file()
        if not path.is_file():
            raise FileNotFoundError(f"Noriega DDQN model not found: {path}")
        observed = file_sha256(path)
        if self.config.model_sha256 and observed != self.config.model_sha256:
            raise ValueError("Noriega DDQN model SHA-256 does not match config")
        payload = torch.load(path, map_location="cpu", weights_only=True)
        network = NoriegaQNetwork(
            self.config.state_size,
            self.config.action_size,
            self.config.hidden_size,
            self.config.hidden_layers,
        )
        network.load_state_dict(payload["state_dict"])
        network.eval()
        torch.set_num_threads(1)
        return network

    def _release_previous_path(self, truck) -> None:
        action = self.active_action_by_truck.pop(truck.truck_id, None)
        if action is None:
            return
        capacity = float(
            self.policy_mod.TRUCK_TYPES[truck.truck_type]["payload_t"]
        )
        self.path_assigned_capacity[action] = max(
            0.0, self.path_assigned_capacity[action] - capacity
        )

    def _refresh_completions(self, now: float) -> None:
        while self.completion_heap and self.completion_heap[0][0] <= now + 1e-9:
            _finish, _seq, action, payload, destination = heapq.heappop(
                self.completion_heap
            )
            self.loader_completed_tons[action] += payload
            self.destination_completed_tons[destination] += payload

    def _record_scheduled_completion(self, action: int, before: int) -> None:
        if len(self.base.production_events) <= before:
            return
        event = self.base.production_events[-1]
        destination = 0 if event["material"] == "coal" else 1
        self.completion_seq += 1
        heapq.heappush(
            self.completion_heap,
            (
                float(event["time"]),
                self.completion_seq,
                action,
                float(event["payload_t"]),
                destination,
            ),
        )

    def production_mask(self, truck, now: float) -> np.ndarray:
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

    def state_vector(self, truck, now: float) -> np.ndarray:
        """Source state layout: cap, 3P path, 3N loader, 3M dump, time."""

        self._refresh_completions(now)
        capacity = float(
            self.policy_mod.TRUCK_TYPES[truck.truck_type]["payload_t"]
        )
        state: list[float] = [capacity / self.max_payload]
        for index, shovel in enumerate(self.shovels_ordered):
            assigned = self.path_assigned_capacity[index] / max(
                1.0, self.total_fleet_capacity
            )
            metal = assigned if shovel.material == "coal" else 0.0
            state.extend(
                (
                    float(self.normalized_path_distances[index]),
                    min(2.0, assigned),
                    min(2.0, metal),
                )
            )
        elapsed_fraction = max(1e-6, min(1.0, now / self.base.shift_min))
        for index, shovel in enumerate(self.shovels_ordered):
            target = max(1.0, float(self.loader_targets[index]))
            completed = float(self.loader_completed_tons[index])
            progress = completed / target
            target_tph = target / (self.base.shift_min / 60.0)
            realized_tph = completed / max(now / 60.0, 1.0 / 60.0)
            productivity = realized_tph / max(1e-6, target_tph)
            grade = 1.0 if shovel.material == "coal" else 0.0
            state.extend((min(2.0, progress), min(2.0, productivity), grade))
        for destination in range(2):
            target = max(1.0, float(self.destination_targets[destination]))
            completed = float(self.destination_completed_tons[destination])
            progress = completed / target
            target_tph = target / (self.base.shift_min / 60.0)
            realized_tph = completed / max(now / 60.0, 1.0 / 60.0)
            productivity = realized_tph / max(1e-6, target_tph)
            quality_ratio = 1.0  # Material compatibility is enforced by action definition.
            state.extend((min(2.0, progress), min(2.0, productivity), quality_ratio))
        state.append(elapsed_fraction)
        vector = np.asarray(state, dtype=np.float32)
        if vector.shape != (self.config.state_size,):
            raise RuntimeError(
                f"state shape {vector.shape} != ({self.config.state_size},)"
            )
        return vector

    def _profile(self, now: float) -> tuple[float, float, bool, bool]:
        """Return source Eq. (1) productivity shortfalls and target flags."""

        elapsed_hours = max(now / 60.0, 1.0 / 60.0)
        shift_hours = self.base.shift_min / 60.0
        loader_target_tph = self.loader_targets / shift_hours
        destination_target_tph = self.destination_targets / shift_hours
        loader_productivity = self.loader_completed_tons / elapsed_hours
        destination_productivity = self.destination_completed_tons / elapsed_hours
        loader_ratios = loader_productivity / np.maximum(1e-6, loader_target_tph)
        destination_ratios = destination_productivity / np.maximum(
            1e-6, destination_target_tph
        )
        loader_shortfall = np.maximum(0.0, 1.0 - loader_ratios)
        destination_shortfall = np.maximum(0.0, 1.0 - destination_ratios)
        loader_met = bool(np.all(loader_ratios >= 1.0))
        destination_met = bool(np.all(destination_ratios >= 1.0))
        return (
            float(loader_shortfall.sum()),
            float(destination_shortfall.sum()),
            loader_met,
            destination_met,
        )

    def transition_reward(self, truck, now: float, pending: Mapping[str, Any]) -> float:
        self._refresh_completions(now)
        capacity_ratio = float(pending["capacity_ratio"])
        loader_shortfall, destination_shortfall, loader_met, destination_met = (
            self._profile(now)
        )
        # The quality flag is one because coal/spoil compatibility is a hard
        # path constraint; no ore-grade variable exists in the study system.
        reward = capacity_ratio * (
            float(loader_met) + float(destination_met) + 1.0
        )
        reward -= self.config.reward_loader_shortfall_weight * loader_shortfall
        reward -= (
            self.config.reward_destination_shortfall_weight
            * destination_shortfall
        )
        if (
            not self.goal_reward_awarded
            and bool(np.all(self.loader_completed_tons >= self.loader_targets))
            and bool(
                np.all(
                    self.destination_completed_tons >= self.destination_targets
                )
            )
        ):
            reward += self.config.reward_goal
            self.goal_reward_awarded = True
        return float(reward)

    def _settle_training_transition(
        self,
        truck,
        now: float,
        next_state: np.ndarray,
        next_mask: np.ndarray,
        *,
        done: bool,
    ) -> None:
        pending = self.pending.pop(truck.truck_id, None)
        if pending is None or self.training_agent is None:
            return
        reward = self.transition_reward(truck, now, pending)
        self.training_agent.observe(
            pending["state"],
            pending["action"],
            reward,
            next_state,
            next_mask,
            done,
        )
        self.ddqn_reward_sum += reward
        self.ddqn_transition_count += 1

    def _frozen_q(self, state: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            tensor = torch.as_tensor(state, dtype=torch.float32).reshape(1, -1)
            return self.network(tensor).squeeze(0).cpu().numpy()

    def choose_action(
        self, state: np.ndarray, mask: np.ndarray
    ) -> tuple[int, np.ndarray]:
        if self.training_agent is not None:
            q = self.training_agent.q_values(state)
            action = self.training_agent.act(state, mask, explore=True)
        else:
            q = self._frozen_q(state)
            action = int(np.argmax(np.where(mask, q, -np.inf)))
        allowed_q = np.sort(q[mask])
        if allowed_q.size >= 2:
            self.ddqn_q_margin_sum += float(allowed_q[-1] - allowed_q[-2])
            self.ddqn_q_count += 1
        return action, q

    def _shield_assignment(
        self, truck, now: float, *, prefer_direct_return: bool = False
    ) -> None:
        self.ddqn_shield_count += 1
        self.batch_count += 1
        assignment = self.return_bid(truck, now) if prefer_direct_return else None
        if assignment is None:
            assignment = self.fallback_option(truck, now)
        self.execute_assignment(truck, assignment, now)

    def dispatch_one(self, truck, now: float) -> None:
        self._release_previous_path(truck)
        state = self.state_vector(truck, now)
        mask = self.production_mask(truck, now)
        self._settle_training_transition(
            truck, now, state, mask, done=False
        )
        self.base.build_dispatch_snapshot(now)
        self.base.build_action_mask(truck, now, safety_soc=self.config.safety_soc)
        self.base.kpi["dispatch_count"] += 1

        if not bool(mask.any()):
            self._shield_assignment(truck, now, prefer_direct_return=True)
            return
        if truck.soc < self.config.force_swap_soc:
            self._shield_assignment(truck, now)
            return

        action, _q = self.choose_action(state, mask)
        shovel = self.shovels_ordered[action]
        self.batch_count += 1
        self.ddqn_action_counts[action] += 1
        self.ddqn_transport_count += 1
        capacity = float(
            self.policy_mod.TRUCK_TYPES[truck.truck_type]["payload_t"]
        )
        self.path_assigned_capacity[action] += capacity
        self.active_action_by_truck[truck.truck_id] = action
        if self.training_agent is not None:
            self.pending[truck.truck_id] = {
                "state": state.copy(),
                "action": action,
                "capacity_ratio": capacity / self.max_payload,
            }
        before = len(self.base.production_events)
        assignment = {
            "kind": "transport",
            "task_id": shovel.shovel_id,
            "shovel": shovel,
            "cost": 0.0,
        }
        self.execute_assignment(truck, assignment, now)
        self._record_scheduled_completion(action, before)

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
        terminal_state = np.zeros(self.config.state_size, dtype=np.float32)
        terminal_mask = np.zeros(self.config.action_size, dtype=np.bool_)
        if self.training_agent is not None:
            for truck_id in list(self.pending):
                truck = self.base.trucks[truck_id]
                self._settle_training_transition(
                    truck,
                    self.base.shift_min,
                    terminal_state,
                    terminal_mask,
                    done=True,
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
                "ddqn_action_counts": dict(
                    zip(
                        [shovel.shovel_id for shovel in self.shovels_ordered],
                        self.ddqn_action_counts,
                    )
                ),
                "ddqn_transport_count": self.ddqn_transport_count,
                "ddqn_shield_count": self.ddqn_shield_count,
                "ddqn_q_margin_mean": round(
                    self.ddqn_q_margin_sum / max(1, self.ddqn_q_count), 6
                ),
                "ddqn_reward_mean": round(
                    self.ddqn_reward_sum / max(1, self.ddqn_transition_count), 6
                ),
                "ddqn_transition_count": self.ddqn_transition_count,
                "dispatch_config": asdict(self.config),
            }
        )
        if self.training_agent is not None:
            kpi.update(
                {
                    "ddqn_training_steps": self.training_agent.training_steps,
                    "ddqn_action_steps": self.training_agent.action_steps,
                    "ddqn_target_updates": self.training_agent.target_updates,
                    "ddqn_epsilon": round(self.training_agent.epsilon, 8),
                    "ddqn_loss_tail_mean": round(
                        float(np.mean(self.training_agent.loss_history[-500:]))
                        if self.training_agent.loss_history
                        else 0.0,
                        8,
                    ),
                }
            )
        return kpi

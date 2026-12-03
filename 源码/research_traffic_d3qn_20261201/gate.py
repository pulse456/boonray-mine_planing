"""Branch-trained WAIT/CLEAR dispatch gate on the existing phase-aware MCF."""

from copy import deepcopy
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / "research_traffic_phase_20261201"
sys.path.insert(0, str(PARENT))
from phase_dispatch import PhaseDispatch, PARAM, FOCUS
from selective import competing, LOOKAHEAD
from immediate import assign, TICK_EPS
from microbatch import BATCH_CAP, SETTINGS, STEP, WINDOW

ROLLOUT_MIN = 30
LOAD_REWARD = 10.
FEATURES = (
    "probability_next_in_probe", "probability_next_before_cap", "nearby_requests",
    "same_material_nearby", "predicted_incoming_time", "same_loader_slot", "shared_narrow_block",
    "opposing_narrow_movements", "available_loader_alternatives", "incoming_loader_alternatives",
    "joint_assignment_gain_seconds", "current_loader_wait_seconds", "current_road_wait_seconds",
    "missable_direction_window", "near_loader_supply_gap", "current_plan_transport",
    "receiving_storage_fill", "queued_phase_requests", "remaining_hold_s", "soc",
    "remaining_shift_min", "coal_request", "oldest_hold_s",
)


def interval(a, b, start, end):
    return max(0., min(b, end) - max(a, start))


def branch_metrics(sim, start, end):
    road = 0.
    for row in sim.engine.history:
        road += interval(row["free_exit_s"], row["exit_s"] if row["exit_s"] is not None else end, start, end)
        origin = row["request_s"] if row["upstream_road"] is None else row["reserved_s"]
        road += interval(origin, row["entry_s"], start, end)
    for pending in sim.engine.pending:
        vehicle = sim.engine.vehicles[pending["vid"]]
        if vehicle["current"] is None:
            road += interval(vehicle["start"], end, start, end)
    facility = sum(interval(r["queue_enter_s"], r["start_s"], start, end) for r in sim.svc_log)
    facility += sum(interval(ready, end, start, end) for s in sim.services.values() for _, ready in s["queue"])
    facility += sum(interval(r["enter_s"], r["end_s"], start, end) for r in sim.canceled_loading)
    dispatch = sum(interval(h["ready_s"], h["release_s"], start, end) for h in sim.hold_events)
    dispatch += sum(interval(ready, end, start, end) for ready in sim.pending_dispatch.values())
    done = {material: sum(r["material"] == material and start < r["time_s"] <= end for r in sim.completed)
            for material in ("coal", "spoil")}
    waiting = (road + facility + dispatch) / 60
    return dict(road=road / 60, facility=facility / 60, dispatch=dispatch / 60, waiting=waiting,
                coal=done["coal"], spoil=done["spoil"], violations=len(sim.violations),
                utility=LOAD_REWARD * sum(done.values()) - waiting - 1e4 * len(sim.violations))


class BranchGate(PhaseDispatch):
    def __init__(self, *args, collection=False, model=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.collection = collection
        self.model = model
        self.logged_branches = []
        self.gate_decisions = []
        self.last_probe = -float("inf")
        self.quota = {}
        self.fork_action = None
        self.fork_release = False
        self.fork_focus = None

    def safe_step(self, vid, t):
        deadline = min(self.T, self.pending_dispatch[vid] + WINDOW)
        if deadline <= t + TICK_EPS:
            return 0., "window_cap"
        if self.observed_vehicle(vid, t)["soc"] <= self.gate.urgency:
            return 0., "urgent_soc"
        self.prepare_public_calendars()
        # Keep the incumbent admission check over its entire review window.
        guard_end = min(deadline, t + LOOKAHEAD)
        v = self.observed_vehicle(vid, guard_end)
        if not self.exit_options(v["node"], v["soc"], guard_end, v, SETTINGS["dynamic_min_pad_s"]):
            return 0., "return_guard"
        return min(deadline, t + STEP), None

    def near(self, t, end):
        return sorted((row for material in ("coal", "spoil") for row in self.near_ready(t, end, material)),
                      key=lambda x: (-x[0], x[1], x[2]["id"]))

    def path_conflicts(self, v, choice, until):
        if choice.key[0] != "transport":
            return ()
        _, lid, did = choice.key
        a, b = (self.net.fac[fid]["node_id"] for fid in (lid, did))
        uses = []
        for source, dest, load, at in ((v["node"], a, 0., until), (a, b, v["q"], choice.row[7])):
            _, times, spans = self.route_blocks(source, dest, load)
            uses.extend((block, direction, at + times[lo], times[hi + 1] - times[lo])
                        for block, direction, lo, hi in spans)
        return uses

    def state(self, vid, t, end, near):
        v = self.observed_vehicle(vid, t)
        horizon = min(self.T, self.pending_dispatch[vid] + WINDOW)
        longer = self.near(t, horizon)
        firsts = self.options_for(v, t)
        first = firsts[0]
        uses = self.path_conflicts(v, first, t)
        transport = first.key[0] == "transport"
        fit = float(transport and first.start - first.row[3] < end - t)
        own_wait = first.start - first.row[3] if transport else 0.
        road_wait = first.row[8] if transport else 0.
        slot = self.phase_initial
        # Features for a current same-direction phase that would expire during the next probe.
        miss = any(block == FOCUS and di == slot[0] and eta <= slot[2] <= eta + end - t
                   for block, di, eta, _ in uses)
        shared_loader = shared_block = opposed = False
        joint_gain = 0.
        other_options = 0
        for probability, due, incoming in near[:2]:
            other = self.options_for(incoming, due)
            other_options = max(other_options, len({c.resource for c in other if c.key[0] == "transport"}))
            clash = competing(first, other[0])
            shared_loader |= clash
            for block, direction, eta, span in uses:
                for b2, d2, e2, s2 in self.path_conflicts(incoming, other[0], due):
                    if block == b2 and max(eta, e2) < min(eta + span, e2 + s2):
                        shared_block = True
                        opposed |= direction != d2
            both = assign({vid: self.options_for(self.observed_vehicle(vid, due), due), incoming["id"]: other}, self.T)
            if len(both) == 2:
                sequential = first.cost + min(c.cost + (max(0., first.start + first.duration - c.start)
                                                        if competing(c, first) else 0.) for c in other)
                expected = probability * (sequential - sum(c.cost for c in both.values()) - due + t)
                joint_gain = max(joint_gain, expected)
        fill = max((len(self.engine.occupancy.get((road, di), ())) / self.engine.roads[road].capacity_per_direction
                    for road, di in (("S00110@99:T4","ba"), ("S00110@99:T0","ab"))), default=0.)
        if not near:
            kind = "no_incoming"
        elif shared_loader or shared_block:
            kind = "competing_with_alternative" if max(other_options, len({x.resource for x in firsts
                        if x.key[0] == "transport"})) > 1 else "competing_without_alternative"
        else:
            kind = "incoming_without_conflict"
        features = [
            max((p for p, _, _ in near), default=0.), max((p for p, _, _ in longer), default=0.),
            len(near), any(v["material"] == y["material"] for _, _, y in near),
            min((s-t for _, s, _ in near), default=STEP), shared_loader, shared_block, opposed,
            len({c.resource for c in firsts if c.key[0] == "transport"}), other_options, joint_gain,
            own_wait, road_wait, miss, fit, transport, fill, len(self.phase_forecast),
            horizon-t, v["soc"], (self.T-t)/60, v["material"] == "coal", t-self.pending_dispatch[vid],
        ]
        return list(map(float, features)), kind

    def fork(self):
        # Immutable map and geometry caches can be shared. Only future routing
        # commitments and active physical records cross the branch boundary.
        active = {k: v for k, v in self.engine.vehicles.items() if v["finish"] is None}
        queued_arrivals = {c[1] for c in self.callbacks.values() if c[0] == "arrive"}
        trips = {k: v for k, v in self.trips.items() if k in active or k in queued_arrivals or k in self.public_trips}
        memo = {id(self.net): self.net, id(self.model): None,
                id(self.engine.vehicles): deepcopy(active), id(self.trips): deepcopy(trips)}
        for name in ("svc_log", "soc_log", "pack_log", "decisions", "completed", "arrival_soc", "guard_log",
                     "phase_samples", "pressure_rows", "batch_log", "releases", "hold_events", "wait_estimates",
                     "logged_branches", "gate_decisions", "canceled_loading", "violations"):
            memo[id(getattr(self,name))] = []
        memo[id(self.engine.history)] = []
        memo[id(self.engine.entries)] = []
        twin = deepcopy(self, memo)
        twin.collection = False
        twin.model = None
        twin.engine.history.extend(item["record"] for pool in twin.engine.occupancy.values() for item in pool.values())
        twin.svc_log.extend(s["active"] for s in twin.services.values() if s["active"] is not None)
        # Full-shift independent audit runs on the evaluated policy, not on
        # intentionally truncated branches that omit the identical prefix.
        twin.engine.audit = lambda: {}
        return twin

    def external(self, t, kind, key):
        if self.callbacks[key][0] == "training_branch":
            _, vid, action, after_wait = self.callbacks.pop(key)
            self.fork_focus = vid
            if action == "CLEAR":
                self.release_short([vid], t, "branch_clear")
            else:
                self.fork_release = True
                self.request_review(after_wait)
        else:
            super().external(t, kind, key)

    def collect(self, vid, t, end, features, group):
        ending = min(t + ROLLOUT_MIN*60, self.T)
        branches = {}
        for action in ("CLEAR", "WAIT"):
            twin = self.fork()
            twin.schedule(t, ("training_branch", vid, action, end))
            twin.engine.run(max_time_s=ending)
            result = branch_metrics(twin, t, ending)
            released = next((r for r in twin.releases if vid in r["vids"]), None)
            result["batch"] = released["vids"] if released else []
            result["hold_s"] = released["time_s"] - t if released else None
            result["first_tasks"] = {}
            for row in twin.decisions:
                result["first_tasks"].setdefault(row["vehicle"], (row["loader"], row["unload"]))
            branches[action] = result
            for name in ("route_profile", "route_blocks", "corridor_profile"):
                getattr(type(self), name).cache_clear()
        wait, clear = branches["WAIT"], branches["CLEAR"]
        changed = any(wait["first_tasks"].get(other) != clear["first_tasks"].get(other)
                      for other in wait["batch"])
        self.logged_branches.append(dict(seed=self.seed, time_s=t, vehicle=vid, group=group, features=features,
                                         net_wait=wait["utility"]-clear["utility"], changed=changed, **branches))

    def score(self, features):
        model = self.model
        x = np.clip((np.asarray(features) - model["mean"]) / model["scale"], -8., 8.)
        x = np.maximum(0., x @ model["w1"] + model["b1"])
        x = np.maximum(0., x @ model["w2"] + model["b2"])
        advantage = x @ model["wa"] + model["ba"]
        return float((advantage[1] - advantage[0]) * model["unit"])

    def review(self, t):
        if self.fork_release:
            self.fork_release = False
            accounts = list(self.pending_dispatch)[:BATCH_CAP]
            # New request arrival or the same protected three-second step.
            self.release_short(accounts, t, "branch_wait")
            return
        if not self.collection and self.model is None:
            return super().review(t)
        accounts = list(self.pending_dispatch)[:BATCH_CAP]
        if not accounts:
            return
        vid = accounts[0]
        if len(accounts) > 1:
            return self.release_short(accounts, t, "ready_cohort") if self.model else super().review(t)
        end, reason = self.safe_step(vid, t)
        if reason:
            return self.release_short(accounts, t, reason) if self.model else super().review(t)
        near = self.near(t, end)
        if self.collection:
            section = min(3, int(4*t/self.T))
            cluster = "near" if near else "no_incoming"
            key = section, cluster
            limit = 6 if near else 2
            if (t + 10*60 < self.T and t-self.last_probe >= 90. and self.quota.get(key, 0) < limit):
                self.last_probe = t
                self.quota[key] = self.quota.get(key, 0) + 1
                features, group = self.state(vid, t, end, near)
                self.collect(vid, t, end, features, group)
            return super().review(t)
        features, group = self.state(vid, t, end, near)
        q = self.score(features)
        wait = q > self.model["threshold"]
        self.gate_decisions.append(dict(time_s=t, vehicle=vid, group=group, q_gain=q, wait=wait,
                                        next_probability=features[0]))
        if wait:
            self.gate_counts["learned_wait_review"] += 1
            self.request_review(end)
        else:
            self.release_short(accounts, t, "learned_clear")

"""Apply a separate combined loader-wait constraint before MCF assignment."""

from bisect import bisect_right
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "research_ordinary_eta_cpsat_20261201"
sys.path.insert(0, str(PREVIOUS))
from dispatch import ArrivalDispatch, ETA_SHIFT_FRACTION, insertion_delay

TOLERANCE_S = 1e-8


def waiting_components(calendar, eta, duration):
    """Return new waiting and the incremental waiting of all committed jobs."""
    position = bisect_right(calendar["etas"], eta)
    previous_end = (calendar["finishes"][position-1] if position else calendar["initial_cursor"])
    return max(0., previous_end-eta), insertion_delay(calendar, eta, duration, float("inf"))


def differences(original, alternate):
    return tuple(sum(after)-sum(before) for before, after in zip(original,alternate,strict=True))


class ShovelGuardDispatch(ArrivalDispatch):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, solver="eta_mcf", **kwargs)
        self.shovel_checks = Counter()
        self.shovel_pair_counts = Counter()
        self.shovel_commit_evidence = []

    def shovel_profile(self, choice, now):
        eta = choice.row[3]
        calendar = self.calendar_cache[choice.key[1]]
        return (
            waiting_components(calendar, eta, choice.duration),
            waiting_components(calendar, eta + (eta-now)*ETA_SHIFT_FRACTION, choice.duration),
        )

    def shared_choices(self, vid, t):
        options, rejected, incumbent = super().shared_choices(vid,t)
        if incumbent.key[0] != "transport":
            return options,rejected,incumbent
        original = incumbent.key[1]
        baseline = self.shovel_profile(incumbent,t)
        outcomes = {}
        eligible = []
        for choice in options:
            loader = choice.key[1]
            if loader == original:
                eligible.append(choice)
                continue
            if loader not in outcomes:
                nominal,late = differences(baseline,self.shovel_profile(choice,t))
                allowed = max(nominal,late) <= TOLERANCE_S
                outcomes[loader] = allowed
                self.shovel_checks["alternatives_checked"] += 1
                if not allowed:
                    reason = "both" if min(nominal,late) > TOLERANCE_S else (
                        "nominal" if nominal > TOLERANCE_S else "delayed")
                    self.shovel_checks[f"rejected_{reason}"] += 1
                    self.shovel_pair_counts[original,loader] += 1
            if outcomes[loader]:
                eligible.append(choice)
        assert eligible
        return eligible,rejected,incumbent

    def protected_commit(self, choice, rejected, incumbent, t):
        evidence = None
        if choice.key[0] == "transport" and choice.key[1] != incumbent.key[1]:
            original = self.shovel_profile(incumbent,t)
            alternate = self.shovel_profile(choice,t)
            nominal,late = differences(original,alternate)
            assert max(nominal,late) <= TOLERANCE_S
            evidence = dict(vehicle=choice.vid,time_s=t,material=self.v[choice.vid]["material"],
                            origin=incumbent.key[1],target=choice.key[1],unload=choice.key[2],
                            original=original,alternate=alternate,delta_nominal_s=nominal,delta_delayed_s=late)
        super().protected_commit(choice,rejected,incumbent,t)
        if evidence is not None:
            self.shovel_commit_evidence.append(evidence)

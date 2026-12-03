"""Deploy precisely the bounded WAIT action measured in the two-way forks."""

from gate import BATCH_CAP, BranchGate


class FrozenGate(BranchGate):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.held_request = None

    def review(self, t):
        if self.held_request is not None:
            previously_held = self.held_request
            self.held_request = None
            if previously_held in self.pending_dispatch:
                self.release_short(list(self.pending_dispatch)[:BATCH_CAP], t, "learned_wait_release")
                return
        previous = len(self.gate_decisions)
        super().review(t)
        if len(self.gate_decisions) > previous and self.gate_decisions[-1]["wait"]:
            self.held_request = self.gate_decisions[-1]["vehicle"]

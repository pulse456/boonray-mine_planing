"""Frozen 2x2 diagnostic: planning package and release configuration.

No training, no physical model changes, and no hidden future observations.
"""
from pathlib import Path
import importlib.util
import sys
from collections import Counter

ROOT = Path('D:/boonray_codex_worktrees/5931/boonray')
FILE = ROOT/'mine_operations_v27_memo_refine_20261023/tuned_dispatch.py'
spec = importlib.util.spec_from_file_location('v28_frozen_preview_source', FILE)
source = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = source
spec.loader.exec_module(source)
from causal_dispatch import EnhancedD3QN

ACTIVE = {}


class ReleaseDiagnostic:
    def __init__(self, *args, **kwargs):
        self.diagnostic_spec = dict(ACTIVE)
        self.q_diagnostic = Counter()
        self.q_samples = []
        self.raw_margin_min = float('inf')
        self.raw_margin_max = float('-inf')
        super().__init__(*args, **kwargs)

    def effective_window(self, start):
        if self.diagnostic_spec['release'] == 'spoil':
            # Same effective-window function as the archived S1 deployment,
            # irrespective of whether the allocation package is switched on.
            return EnhancedD3QN.effective_window(self, start)
        cap = self.config.batch_window_min
        return min(cap, .15+(cap-.15)*min(1, max(0, (self.base.shift_min-start)/120)))

    def q_values(self, state):
        values = super().q_values(state)
        bias = self.tune['cohort_bonus'] if self._cohort else 0.
        # Counterfactual raw network classification is observational only.
        # It does not change the Q values used by the frozen gate.
        margin = float(values[1]-values[0]+bias)
        self.raw_margin_min = min(self.raw_margin_min, margin)
        self.raw_margin_max = max(self.raw_margin_max, margin)
        self.q_diagnostic['evaluated'] += 1
        self.q_diagnostic['raw_clear'] += int(margin > 0)
        self.q_diagnostic['raw_wait_or_tie'] += int(margin <= 0)
        self.q_diagnostic['biased_clear'] += int(values[1] > values[0])
        self.q_diagnostic['biased_wait_or_tie'] += int(values[1] <= values[0])
        self.q_diagnostic['raw_clear_changed_to_wait_by_bias'] += int(margin > 0 and values[1] <= values[0])
        self.q_diagnostic['raw_margin_sum'] += margin
        self.q_diagnostic['cohort_active'] += int(bool(self._cohort))
        if len(self.q_samples) < 64:
            self.q_samples.append(dict(time=float(self.current_time), raw_clear_minus_wait=margin,
                applied_wait_bias=bias, q_wait=float(values[0]), q_clear=float(values[1]),
                observed_features=[float(x) for x in state]))
        return values

    def run(self):
        kpi = super().run()
        n = self.q_diagnostic['evaluated']
        kpi['simplification_diagnostic'] = dict(self.diagnostic_spec,
            q_summary=dict(self.q_diagnostic),
            raw_margin_min=self.raw_margin_min if n else None,
            raw_margin_max=self.raw_margin_max if n else None,
            raw_margin_mean=self.q_diagnostic['raw_margin_sum']/n if n else None,
            first_observable_gate_samples=self.q_samples)
        return kpi


def policy(method):
    global ACTIVE
    ACTIVE = dict(method)
    parameters = dict(preview_cycles=2 if method['planning']=='full' else 0,
        cohort_bonus=.5 if method['release']=='mixed' else 0.,
        early_credit=2000. if method['planning']=='full' else 1000., coal_credit=0.)
    if method.get('verify_score', False):
        parameters['verify_equivalent_score'] = True
    parent = source.policy(parameters)
    return type('FrozenSpillDiagnostic', (ReleaseDiagnostic, parent), {})

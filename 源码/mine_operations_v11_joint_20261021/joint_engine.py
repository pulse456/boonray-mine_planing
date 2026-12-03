"""Case-local frozen engine with a versioned joint-noise simulator adapter."""
from pathlib import Path
import hashlib
import frozen_engine as frozen
from joint_simulator import JointNoiseMixin
from joint_fields import SPEC

class JointSimulator(JointNoiseMixin, frozen.OperationsSimulator):
    pass

frozen.OperationsSimulator = JointSimulator
frozen.FACADE.SmallScaleSimulator = JointSimulator

class OperatingEngine(frozen.OperatingEngine):
    def __init__(self):
        super().__init__()
        root = Path(__file__).resolve().parent
        self.table_hash = frozen.hash_payload({'parent': self.table_hash, 'noise': SPEC,
            'sources': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in sorted(root.glob('joint_*.py'))}})

    def run(self, *args, **kwargs):
        result = super().run(*args, **kwargs)
        result['joint_noise_spec'] = SPEC
        result['information_condition'] = ('Point route forecasts and declared bounded service/return commitments; '
            'no future execution draws, exact current SOC, no faults, deterministic SOC-dependent charging.')
        return result

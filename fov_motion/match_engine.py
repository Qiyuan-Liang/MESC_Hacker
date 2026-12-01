"""Hardware-independent, bounded Match FOV state machine with injected services.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
This module opens no driver. The supplied rig must own one serialized controller,
validated optical calibration, pinned illumination and accepted runtime limits.
No retry, automatic rollback, homing, zeroing or illumination changes are made.
"""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class MatchSettings:
    initial_half_range_um: float = 12.
    initial_step_um: float = 4.
    max_iterations: int = 5
    tolerance_um: float = 1.
    limits_xyz_um: tuple = (2.,2.,20.)
    max_external_restarts: int = 2

    def validate(self):
        a=np.asarray([self.initial_half_range_um,self.initial_step_um,self.tolerance_um,*self.limits_xyz_um],float)
        if a.shape!=(6,) or not np.isfinite(a).all() or np.any(a<=0):raise ValueError('Finite positive geometry/limits required')
        if self.initial_half_range_um>self.limits_xyz_um[2]:raise ValueError('Initial Z search exceeds approved runtime travel')
        intervals=2*self.initial_half_range_um/self.initial_step_um
        if self.initial_step_um>self.initial_half_range_um or abs(intervals-round(intervals))>1e-7:raise ValueError('Z range needs an integer number of intervals and at least three planes')
        if isinstance(self.max_iterations,bool) or int(self.max_iterations)!=self.max_iterations or not 1<=self.max_iterations<=20:
            raise ValueError('Use 1–20 iterations')
        if isinstance(self.max_external_restarts,bool) or not isinstance(self.max_external_restarts,int) or not 0<=self.max_external_restarts<=2:raise ValueError('Use zero to two external-move restarts')


def run_match(rig,reference,matcher,settings=None,report=None,cancel=None):
    """Run bounded alignment with matcher-selected refinement and typed recovery."""
    from .iteration_runner import run_iterations
    return run_iterations(rig,reference,matcher,settings or MatchSettings(),report,cancel)

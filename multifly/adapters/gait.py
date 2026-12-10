"""Load FlyGym's recorded straight-step gait into a backend-agnostic cycle.

Only this adapter touches ``PreprogrammedSteps`` (and therefore FlyGym);
the controller receives plain arrays.
"""

from __future__ import annotations

import numpy as np

from multifly.controllers.straight_walk import GaitCycle

#: Alternating tripod: LF, LH, RM swing together; LM, RF, RH are half a
#: cycle later.  This mirrors the phase biases used by FlyGym's CPG.
_TRIPOD_PHASE_OFFSETS = np.array([0.0, np.pi, 0.0, np.pi, 0.0, np.pi])


def load_gait_cycle(
    *,
    samples: int = 720,
    frequency_hz: float = 12.0,
) -> GaitCycle:
    """Sample ``PreprogrammedSteps`` over one cycle.

    Parameters
    ----------
    samples:
        Number of phase samples in ``[0, 2*pi)``. More samples make the
        linear interpolation in the controller closer to the original
        cubic spline at negligible cost.
    frequency_hz:
        Cycle frequency used by the controller, normally 12 Hz.
    """

    from flygym.examples.common import PreprogrammedSteps

    if samples < 2:
        raise ValueError("samples must be at least 2")

    steps = PreprogrammedSteps()
    legs = tuple(steps.legs)
    phases = np.linspace(0.0, 2 * np.pi, samples, endpoint=False, dtype=np.float64)

    joint_angles = np.empty((len(legs), 7, samples), dtype=np.float64)
    neutral_pos = np.empty((len(legs), 7), dtype=np.float64)
    for leg_idx, leg in enumerate(legs):
        joint_angles[leg_idx] = steps.get_joint_angles(leg, phases, magnitude=1.0)
        neutral_pos[leg_idx] = np.ravel(steps.neutral_pos[leg])

    swing_start = np.array([steps.swing_period[leg][0] for leg in legs], dtype=np.float64)
    swing_end = np.array([steps.swing_period[leg][1] for leg in legs], dtype=np.float64)

    return GaitCycle(
        legs=legs,
        phases=phases,
        neutral_pos=neutral_pos,
        joint_angles=joint_angles,
        swing_start=swing_start,
        swing_end=swing_end,
        phase_offsets=_TRIPOD_PHASE_OFFSETS.copy(),
        frequency_hz=frequency_hz,
    )

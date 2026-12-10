"""M0 gait controller: replay one preprogrammed straight step cycle.

This module is deliberately backend-agnostic. The sampled gait (joint angles
over one cycle) is loaded from FlyGym by ``multifly.adapters.gait`` and
injected as an immutable :class:`~multifly.core.gait.GaitCycle`, so the
controller here only needs NumPy.
"""

from __future__ import annotations

import numpy as np

from multifly.core.contracts import FlyAction, FlyObservation, SteeringCommand
from multifly.core.gait import GaitCycle

TWO_PI = 2 * np.pi


class StraightWalkController:
    """Walk forward by sampling a fixed gait cycle.

    The controller never turns and ignores the observation. Turning is the
    job of a :class:`~multifly.core.contracts.SteeringPolicy` in later
    milestones; M0 exercises the physics, multi-fly wiring and viewer.
    """

    def __init__(
        self,
        gait: GaitCycle,
        *,
        timestep: float,
        phase_offset: float = 0.0,
    ) -> None:
        if timestep <= 0:
            raise ValueError("timestep must be positive")
        self._gait = gait
        self._timestep = timestep
        self._phase_offset = float(phase_offset) % TWO_PI
        self._phase = self._phase_offset

    @property
    def phase(self) -> float:
        """Current base phase in ``[0, 2*pi)``."""

        return self._phase

    def reset(self, *, seed: int | None = None) -> None:
        del seed
        self._phase = self._phase_offset

    def act(
        self,
        obs: FlyObservation,
        command: SteeringCommand | None = None,
    ) -> FlyAction:
        del obs, command
        gait = self._gait
        self._phase = (self._phase + TWO_PI * gait.frequency_hz * self._timestep) % TWO_PI

        joints = np.empty((6, 7), dtype=np.float64)
        adhesion = np.empty((6,), dtype=np.int8)
        for leg_idx in range(6):
            phase = (self._phase + gait.phase_offsets[leg_idx]) % TWO_PI
            joints[leg_idx] = sample_leg(gait, leg_idx, phase)
            in_swing = gait.swing_start[leg_idx] < phase < gait.swing_end[leg_idx]
            adhesion[leg_idx] = 0 if in_swing else 1

        return FlyAction(joints=joints.ravel(), adhesion=adhesion)


def sample_leg(gait: GaitCycle, leg_idx: int, phase: float) -> np.ndarray:
    """Linearly interpolate one leg's magnitude-1 joint angles at ``phase``."""

    n_samples = gait.phases.size
    x = (phase % TWO_PI) / TWO_PI * n_samples
    i0 = int(np.floor(x)) % n_samples
    i1 = (i0 + 1) % n_samples
    frac = x - np.floor(x)
    return (
        gait.joint_angles[leg_idx, :, i0] * (1.0 - frac) + gait.joint_angles[leg_idx, :, i1] * frac
    )

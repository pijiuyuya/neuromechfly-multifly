"""M0 gait controller: replay one preprogrammed straight step cycle.

This module is deliberately backend-agnostic. The sampled gait (joint angles
over one cycle) is loaded from FlyGym by ``multifly.adapters.gait`` and
injected as an immutable :class:`GaitCycle`, so the controller here only
needs NumPy.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from multifly.core.contracts import FlyAction, FlyObservation, SteeringCommand

TWO_PI = 2 * np.pi


@dataclass(frozen=True)
class GaitCycle:
    """One full preprogrammed step cycle, sampled at ``phases``.

    Attributes
    ----------
    legs:
        Six leg names in FlyGym order ``LF, LM, LH, RF, RM, RH``.
    phases:
        Sample phases in radians, shape ``(n_samples,)``, covering
        ``[0, 2*pi)`` without repeating the endpoint.
    neutral_pos:
        Rest pose in radians, shape ``(6, 7)``. The official FlyGym step
        data defines the wave at ``magnitude=1`` as
        ``neutral_pos + 1 * (wave - neutral_pos)``; any other magnitude can
        be reconstructed from the same samples.
    joint_angles:
        Joint angles in radians at ``magnitude=1``, shape
        ``(6, 7, n_samples)``. The seven DoFs per leg follow ``Coxa,
        Coxa_roll, Coxa_yaw, Femur, Femur_roll, Tibia, Tarsus1``.
    swing_start, swing_end:
        Per-leg swing window in radians, shape ``(6,)``. A leg is in swing
        (adhesion off) when ``swing_start < phase < swing_end``.
    phase_offsets:
        Per-leg phase offset in radians, shape ``(6,)``. The default is a
        tripod split: legs 0, 2, 4 at phase 0 and legs 1, 3, 5 at phase pi.
    frequency_hz:
        Cycle frequency in Hz.
    """

    legs: tuple[str, ...]
    phases: np.ndarray
    neutral_pos: np.ndarray
    joint_angles: np.ndarray
    swing_start: np.ndarray
    swing_end: np.ndarray
    phase_offsets: np.ndarray
    frequency_hz: float = 12.0

    def __post_init__(self) -> None:
        legs = tuple(self.legs)
        if len(legs) != 6:
            raise ValueError(f"expected 6 legs, got {len(legs)}")
        object.__setattr__(self, "legs", legs)

        phases = np.array(self.phases, dtype=np.float64, copy=True)
        neutral = np.array(self.neutral_pos, dtype=np.float64, copy=True)
        angles = np.array(self.joint_angles, dtype=np.float64, copy=True)
        start = np.array(self.swing_start, dtype=np.float64, copy=True)
        end = np.array(self.swing_end, dtype=np.float64, copy=True)
        offsets = np.array(self.phase_offsets, dtype=np.float64, copy=True)

        if phases.ndim != 1 or phases.size < 2:
            raise ValueError(f"phases must be 1-D with at least 2 samples, got {phases.shape}")
        if neutral.shape != (6, 7):
            raise ValueError(f"neutral_pos must have shape (6, 7), got {neutral.shape}")
        if angles.shape != (6, 7, phases.size):
            raise ValueError(
                f"joint_angles must have shape (6, 7, {phases.size}), got {angles.shape}"
            )
        for name, arr in (
            ("swing_start", start),
            ("swing_end", end),
            ("phase_offsets", offsets),
        ):
            if arr.shape != (6,):
                raise ValueError(f"{name} must have shape (6,), got {arr.shape}")
        for name, arr in (
            ("phases", phases),
            ("neutral_pos", neutral),
            ("joint_angles", angles),
            ("swing_start", start),
            ("swing_end", end),
            ("phase_offsets", offsets),
        ):
            if not np.all(np.isfinite(arr)):
                raise ValueError(f"{name} contains NaN or infinity")
        if not np.all(start < end):
            raise ValueError("swing_start must be smaller than swing_end for every leg")
        if not self.frequency_hz > 0:
            raise ValueError("frequency_hz must be positive")

        for arr in (phases, neutral, angles, start, end, offsets):
            arr.setflags(write=False)
        object.__setattr__(self, "phases", phases)
        object.__setattr__(self, "neutral_pos", neutral)
        object.__setattr__(self, "joint_angles", angles)
        object.__setattr__(self, "swing_start", start)
        object.__setattr__(self, "swing_end", end)
        object.__setattr__(self, "phase_offsets", offsets)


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

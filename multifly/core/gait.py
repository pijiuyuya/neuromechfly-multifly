"""Backend-agnostic sampled gait cycle shared by adapters and controllers.

``GaitCycle`` is pure data (NumPy arrays plus validation), so it lives in
``core``: the FlyGym adapter produces it and the controllers consume it.
Keeping it here means the adapter never has to import a concrete controller.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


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

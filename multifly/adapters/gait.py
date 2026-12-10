"""Load the vendored FlyGym single-step gait into a backend-agnostic cycle.

The data comes from the official FlyGym v2.1.0 locomotion example and is
shipped as a pickle-free ``.npz`` (provenance: ``assets/README.md``). Only
this adapter touches SciPy and the asset; controllers receive plain arrays.
"""

from __future__ import annotations

from importlib.resources import files

import numpy as np
from scipy.interpolate import CubicSpline

from multifly.controllers.straight_walk import GaitCycle

_LEGS = ("lf", "lm", "lh", "rf", "rm", "rh")

#: Alternating tripod: LF, LH, RM swing together; LM, RF, RH are half a
#: cycle later.  This mirrors the phase biases used by FlyGym's CPG.
_TRIPOD_PHASE_OFFSETS = np.array([0.0, np.pi, 0.0, np.pi, 0.0, np.pi])

#: Committed gait asset; see ``assets/README.md`` for provenance and hashes.
_ASSET = "single_steps_v2.npz"


def _load_asset() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return ``(phase_grid, joint_angles, swing_fraction)`` from the package."""

    resource = files("multifly.adapters").joinpath("assets", _ASSET)
    with resource.open("rb") as fh, np.load(fh, allow_pickle=False) as data:
        phase = np.asarray(data["phase"], dtype=np.float64)
        angles = np.asarray(data["joint_angles"], dtype=np.float64)
        swing_fraction = np.asarray(data["swing_fraction"], dtype=np.float64)

    if angles.ndim != 3 or angles.shape[:2] != (len(_LEGS), 7):
        raise RuntimeError(f"gait asset: joint_angles has shape {angles.shape}, expected (6, 7, n)")
    if phase.ndim != 1 or phase.size != angles.shape[2]:
        raise RuntimeError(
            f"gait asset: phase has shape {phase.shape} but joint_angles has {angles.shape}"
        )
    if swing_fraction.shape != (len(_LEGS),):
        raise RuntimeError(
            f"gait asset: swing_fraction has shape {swing_fraction.shape}, expected (6,)"
        )
    if not np.all(np.diff(phase) > 0):
        raise RuntimeError("gait asset: phase must be strictly increasing")
    if not np.all(np.isfinite(angles)) or not np.all(np.isfinite(swing_fraction)):
        raise RuntimeError("gait asset: non-finite values")
    if not np.all((swing_fraction > 0.0) & (swing_fraction < 1.0)):
        raise RuntimeError("gait asset: swing_fraction must be in (0, 1)")
    if not np.allclose(angles[:, :, 0], angles[:, :, -1], rtol=0.0, atol=1e-12):
        raise RuntimeError("gait asset: first and last samples must match for a periodic spline")

    return phase, angles, swing_fraction


def load_gait_cycle(
    *,
    samples: int = 720,
    frequency_hz: float = 12.0,
) -> GaitCycle:
    """Build the periodic 12 Hz tripod cycle used by the controllers.

    The recorded step is fitted with one periodic cubic spline per leg
    (identical to FlyGym's ``PreprogrammedSteps``) and resampled onto a
    uniform phase grid. 720 samples keep the controller's linear
    interpolation within a few 1e-4 rad of the spline.

    Parameters
    ----------
    samples:
        Number of phase samples in ``[0, 2*pi)``. Must be at least 2.
    frequency_hz:
        Cycle frequency used by the controller, normally 12 Hz.
    """

    if samples < 2:
        raise ValueError("samples must be at least 2")

    phase_grid, angles, swing_fraction = _load_asset()
    phases = np.linspace(0.0, 2 * np.pi, samples, endpoint=False, dtype=np.float64)

    joint_angles = np.empty((len(_LEGS), 7, samples), dtype=np.float64)
    neutral_pos = np.empty((len(_LEGS), 7), dtype=np.float64)
    for leg_idx in range(len(_LEGS)):
        spline = CubicSpline(phase_grid, angles[leg_idx], axis=1, bc_type="periodic")
        joint_angles[leg_idx] = spline(phases)
        neutral_pos[leg_idx] = spline(np.pi)

    return GaitCycle(
        legs=_LEGS,
        phases=phases,
        neutral_pos=neutral_pos,
        joint_angles=joint_angles,
        swing_start=np.zeros(len(_LEGS), dtype=np.float64),
        swing_end=2 * np.pi * swing_fraction,
        phase_offsets=_TRIPOD_PHASE_OFFSETS.copy(),
        frequency_hz=frequency_hz,
    )

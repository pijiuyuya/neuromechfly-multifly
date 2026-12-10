"""Turning controller: descending-nerve drive -> CPG -> joint actions.

This ports the control law of FlyGym's ``HybridTurningNMF``
(``flygym/examples/turning_controller.py``, Apache-2.0) without its
single-fly simulation wrapper and without contact corrections:

* the 2-D drive sets each side's CPG amplitude and frequency sign;
* a six-oscillator :class:`~multifly.controllers.cpg.CPGNetwork` advances;
* each leg's joint angles are reconstructed from the sampled magnitude-1
  gait and the CPG magnitude;
* adhesion follows the swing window.

Retraction/stumbling corrections and the +pi/4 swing extension are left out
for M1. A spike against the official controller on flat ground showed the
corrections decay to zero in steady state (see ADR-0002).
"""

from __future__ import annotations

import numpy as np

from multifly.controllers.cpg import CPGNetwork
from multifly.controllers.straight_walk import TWO_PI, sample_leg
from multifly.core.contracts import FlyAction, FlyObservation, SteeringCommand
from multifly.core.gait import GaitCycle

#: Tripod phase biases, identical to FlyGym's ``_tripod_phase_biases``.
TRIPOD_PHASE_BIASES = np.pi * np.array(
    [
        [0, 1, 0, 1, 0, 1],
        [1, 0, 1, 0, 1, 0],
        [0, 1, 0, 1, 0, 1],
        [1, 0, 1, 0, 1, 0],
        [0, 1, 0, 1, 0, 1],
        [1, 0, 1, 0, 1, 0],
    ],
    dtype=np.float64,
)

#: Coupling weights, identical to FlyGym's ``_tripod_coupling_weights``.
TRIPOD_COUPLING_WEIGHTS = (TRIPOD_PHASE_BIASES > 0).astype(np.float64) * 10.0

#: Command used when the loop has no steering policy attached.
NEUTRAL_COMMAND = SteeringCommand(left=1.0, right=1.0)

_N_LEGS = 6


class TurningController:
    """Walk and turn from a 2-D left/right descending-nerve drive.

    Parameters
    ----------
    gait:
        Sampled magnitude-1 step cycle and rest pose.
    timestep:
        Physics timestep in seconds; the CPG advances one step per call.
    intrinsic_freq_hz:
        Base cycle frequency. A non-positive side of the command reverses
        the sign for that side, as in FlyGym.
    convergence_coef:
        Rate at which CPG magnitudes approach their commanded amplitudes.
    seed:
        Initial seed for the CPG phases. The loop overrides it through
        :meth:`reset` with a per-fly derived seed.
    """

    def __init__(
        self,
        gait: GaitCycle,
        *,
        timestep: float,
        intrinsic_freq_hz: float = 12.0,
        convergence_coef: float = 20.0,
        seed: int | None = 0,
    ) -> None:
        if timestep <= 0:
            raise ValueError("timestep must be positive")
        if not np.isfinite(intrinsic_freq_hz):
            raise ValueError("intrinsic_freq_hz must be finite")
        if not np.isfinite(convergence_coef) or convergence_coef < 0:
            raise ValueError("convergence_coef must be finite and non-negative")

        self._gait = gait
        self._timestep = float(timestep)
        self._intrinsic_freq_hz = float(intrinsic_freq_hz)
        self._cpg = CPGNetwork(
            timestep=timestep,
            intrinsic_freqs=np.full(_N_LEGS, self._intrinsic_freq_hz, dtype=np.float64),
            intrinsic_amps=np.ones(_N_LEGS, dtype=np.float64),
            coupling_weights=TRIPOD_COUPLING_WEIGHTS,
            phase_biases=TRIPOD_PHASE_BIASES,
            convergence_coefs=np.full(_N_LEGS, convergence_coef, dtype=np.float64),
            seed=seed,
        )

    @property
    def cpg(self) -> CPGNetwork:
        return self._cpg

    def reset(self, *, seed: int | None = None) -> None:
        self._cpg.reset(seed=seed)

    def act(
        self,
        obs: FlyObservation,
        command: SteeringCommand | None = None,
    ) -> FlyAction:
        del obs
        command = NEUTRAL_COMMAND if command is None else command

        amps, freqs = _drive_for(command, self._intrinsic_freq_hz)
        self._cpg.set_drive(amps, freqs)
        self._cpg.step()

        phases = self._cpg.curr_phases
        magnitudes = self._cpg.curr_magnitudes
        gait = self._gait

        joints = np.empty((_N_LEGS, 7), dtype=np.float64)
        adhesion = np.empty((_N_LEGS,), dtype=np.int8)
        for leg_idx in range(_N_LEGS):
            phase = phases[leg_idx] % TWO_PI
            wave = sample_leg(gait, leg_idx, phase)
            neutral = gait.neutral_pos[leg_idx]
            joints[leg_idx] = neutral + magnitudes[leg_idx] * (wave - neutral)
            in_swing = gait.swing_start[leg_idx] < phase < gait.swing_end[leg_idx]
            adhesion[leg_idx] = 0 if in_swing else 1

        return FlyAction(joints=joints.ravel(), adhesion=adhesion)


def _drive_for(
    command: SteeringCommand,
    intrinsic_freq_hz: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Map a left/right command to the six oscillator amplitudes/frequencies.

    Mirrors ``HybridTurningNMF.step``: the absolute value is the amplitude
    for the three legs on that side, and a non-positive drive flips the sign
    of that side's frequency.
    """

    left_sign = 1.0 if command.left > 0 else -1.0
    right_sign = 1.0 if command.right > 0 else -1.0
    amps = np.array([abs(command.left)] * 3 + [abs(command.right)] * 3, dtype=np.float64)
    freqs = np.array(
        [left_sign * intrinsic_freq_hz] * 3 + [right_sign * intrinsic_freq_hz] * 3,
        dtype=np.float64,
    )
    return amps, freqs

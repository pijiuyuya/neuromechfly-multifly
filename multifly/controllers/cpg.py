"""Six-oscillator central pattern generator (CPG).

Ported from FlyGym's ``flygym/examples/cpg_controller.py`` (Apache-2.0) into
a backend-agnostic NumPy class. The equations are unchanged:

``dtheta_i = 2*pi*nu_i + sum_j r_j * w_ij * sin(theta_j - theta_i - phi_ij)``
``dr_i = alpha_i * (R_i - r_i)``

The network is integrated with the same explicit Euler step as FlyGym. It does
not read or write the global NumPy RNG.
"""

from __future__ import annotations

from typing import Any

import numpy as np

TWO_PI = 2 * np.pi


def calculate_ddt(
    theta: np.ndarray,
    r: np.ndarray,
    w: np.ndarray,
    phi: np.ndarray,
    nu: np.ndarray,
    R: np.ndarray,
    alpha: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(dtheta_dt, dr_dt)`` for the CPG state.

    Parameters
    ----------
    theta, r:
        Current phases and magnitudes, shape ``(n,)``.
    w, phi:
        Coupling weights and phase biases, shape ``(n, n)``.
    nu, R, alpha:
        Intrinsic frequencies, amplitudes, and convergence coefficients,
        shape ``(n,)``.
    """

    intrinsic_term = TWO_PI * nu
    phase_diff = theta[np.newaxis, :] - theta[:, np.newaxis]
    coupling_term = (r * w * np.sin(phase_diff - phi)).sum(axis=1)
    dtheta_dt = intrinsic_term + coupling_term
    dr_dt = alpha * (R - r)
    return dtheta_dt, dr_dt


class CPGNetwork:
    """Euler-integrated network of ``n`` phase oscillators.

    The amplitudes and frequencies are updated through :meth:`set_drive`,
    which is what a turning controller does on every decision. Phases and
    magnitudes are initialized randomly (phases) and at zero (magnitudes),
    matching FlyGym.
    """

    def __init__(
        self,
        *,
        timestep: float,
        intrinsic_freqs: Any,
        intrinsic_amps: Any,
        coupling_weights: Any,
        phase_biases: Any,
        convergence_coefs: Any,
        seed: int | None = 0,
    ) -> None:
        if timestep <= 0:
            raise ValueError("timestep must be positive")

        freqs = _vector(intrinsic_freqs, "intrinsic_freqs")
        n = freqs.size
        self.timestep = float(timestep)
        self.num_cpgs = n
        self._intrinsic_freqs = freqs
        self._intrinsic_amps = _vector(intrinsic_amps, "intrinsic_amps", expected=n)
        self._coupling_weights = _matrix(coupling_weights, "coupling_weights", expected=n)
        self._phase_biases = _matrix(phase_biases, "phase_biases", expected=n)
        self._convergence_coefs = _vector(convergence_coefs, "convergence_coefs", expected=n)

        self._rng = np.random.RandomState(seed)
        self._curr_phases = np.zeros(n, dtype=np.float64)
        self._curr_magnitudes = np.zeros(n, dtype=np.float64)
        self._phase_view = _read_only_view(self._curr_phases)
        self._magnitude_view = _read_only_view(self._curr_magnitudes)
        self.reset()

    @property
    def curr_phases(self) -> np.ndarray:
        """Current phases in radians, shape ``(n,)`` (read-only view)."""

        return self._phase_view

    @property
    def curr_magnitudes(self) -> np.ndarray:
        """Current magnitudes, shape ``(n,)`` (read-only view)."""

        return self._magnitude_view

    @property
    def intrinsic_freqs(self) -> np.ndarray:
        return self._intrinsic_freqs.copy()

    @property
    def intrinsic_amps(self) -> np.ndarray:
        return self._intrinsic_amps.copy()

    @property
    def coupling_weights(self) -> np.ndarray:
        return self._coupling_weights.copy()

    @property
    def phase_biases(self) -> np.ndarray:
        return self._phase_biases.copy()

    @property
    def convergence_coefs(self) -> np.ndarray:
        return self._convergence_coefs.copy()

    def set_drive(self, intrinsic_amps: Any, intrinsic_freqs: Any) -> None:
        """Set the amplitude and frequency drive of every oscillator."""

        self._intrinsic_amps = _vector(intrinsic_amps, "intrinsic_amps", expected=self.num_cpgs)
        self._intrinsic_freqs = _vector(intrinsic_freqs, "intrinsic_freqs", expected=self.num_cpgs)

    def reset(
        self,
        *,
        init_phases: Any | None = None,
        init_magnitudes: Any | None = None,
        seed: int | None = None,
    ) -> None:
        """Reset phases and magnitudes, optionally reseeding the RNG.

        ``seed=None`` keeps the current RNG stream; passing an integer makes
        the next reset reproducible.
        """

        if seed is not None:
            self._rng = np.random.RandomState(seed)

        if init_phases is None:
            phases = self._rng.random(self.num_cpgs) * TWO_PI
        else:
            phases = _vector(init_phases, "init_phases", expected=self.num_cpgs)
        if init_magnitudes is None:
            magnitudes = np.zeros(self.num_cpgs, dtype=np.float64)
        else:
            magnitudes = _vector(init_magnitudes, "init_magnitudes", expected=self.num_cpgs)

        self._curr_phases = phases
        self._curr_magnitudes = magnitudes
        self._phase_view = _read_only_view(self._curr_phases)
        self._magnitude_view = _read_only_view(self._curr_magnitudes)

    def step(self) -> None:
        """Advance the network by one ``timestep`` with explicit Euler."""

        dtheta_dt, dr_dt = calculate_ddt(
            theta=self._curr_phases,
            r=self._curr_magnitudes,
            w=self._coupling_weights,
            phi=self._phase_biases,
            nu=self._intrinsic_freqs,
            R=self._intrinsic_amps,
            alpha=self._convergence_coefs,
        )
        self._curr_phases += dtheta_dt * self.timestep
        self._curr_magnitudes += dr_dt * self.timestep


def _vector(value: Any, name: str, *, expected: int | None = None) -> np.ndarray:
    arr = np.array(value, dtype=np.float64, copy=True)
    if arr.ndim != 1 or arr.size == 0:
        raise ValueError(f"{name} must be a non-empty 1-D array, got shape {arr.shape}")
    if expected is not None and arr.size != expected:
        raise ValueError(f"{name} must have size {expected}, got {arr.size}")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains NaN or infinity")
    return arr


def _matrix(value: Any, name: str, *, expected: int) -> np.ndarray:
    arr = np.array(value, dtype=np.float64, copy=True)
    if arr.shape != (expected, expected):
        raise ValueError(f"{name} must have shape ({expected}, {expected}), got {arr.shape}")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains NaN or infinity")
    return arr


def _read_only_view(arr: np.ndarray) -> np.ndarray:
    view = arr.view()
    view.setflags(write=False)
    return view

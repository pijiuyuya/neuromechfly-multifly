"""Replay a recorded ``states.npz`` at wall-clock speed.

Presentation-only: this module never imports MuJoCo. The scene handle is
created by the adapter layer and must expose ``show_state(qpos, qvel)``,
``is_running()`` and ``close()``.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Protocol

import numpy as np


class ReplayScene(Protocol):
    """The part of an adapter scene handle that replay needs."""

    def show_state(self, qpos: np.ndarray, qvel: np.ndarray) -> None: ...

    def is_running(self) -> bool: ...

    def close(self) -> None: ...


class ReplayViewer:
    """Play one recorded state sequence in a passive viewer.

    ``speed`` is playback speed (``1.0`` is real time) and ``fps`` caps how
    often the viewer is synced, independent of how densely the states were
    recorded. ``clock``/``sleep`` are injectable so tests can play without
    waiting in real time.
    """

    def __init__(
        self,
        states: Mapping[str, np.ndarray],
        *,
        speed: float = 1.0,
        fps: float = 60.0,
        clock: Callable[[], float] = time.perf_counter,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not np.isfinite(speed) or speed <= 0.0:
            raise ValueError("speed must be positive and finite")
        if not np.isfinite(fps) or fps <= 0.0:
            raise ValueError("fps must be positive and finite")
        try:
            t = np.asarray(states["t"], dtype=np.float64)
            qpos = np.asarray(states["qpos"], dtype=np.float64)
            qvel = np.asarray(states["qvel"], dtype=np.float64)
        except KeyError as exc:
            raise ValueError(f"states are missing key {exc}") from exc
        if t.ndim != 1 or len(t) == 0:
            raise ValueError(f"states['t'] must be a non-empty 1-D array, got {t.shape}")
        if qpos.ndim != 2 or qpos.shape[0] != len(t):
            raise ValueError(f"states['qpos'] must have shape (n_samples, nq), got {qpos.shape}")
        if qvel.ndim != 2 or qvel.shape[0] != len(t):
            raise ValueError(f"states['qvel'] must have shape (n_samples, nv), got {qvel.shape}")
        if np.any(np.diff(t) < 0.0):
            raise ValueError("states['t'] must be non-decreasing")
        if not (np.all(np.isfinite(t)) and np.all(np.isfinite(qpos)) and np.all(np.isfinite(qvel))):
            raise ValueError("states contain NaN or infinity")

        self._t = t
        self._qpos = qpos
        self._qvel = qvel
        self._speed = float(speed)
        self._fps = float(fps)
        self._clock = clock
        self._sleep = sleep
        self._scene: ReplayScene | None = None
        self._closed = True

    @property
    def duration(self) -> float:
        """Recorded duration in simulated seconds."""

        return float(self._t[-1] - self._t[0])

    @property
    def n_states(self) -> int:
        return len(self._t)

    def open(self, scene: ReplayScene) -> None:
        self._scene = scene
        self._closed = scene is None

    def play(self) -> int:
        """Show states until the recording ends or the window closes.

        Returns the number of frames drawn. The scene is not closed here;
        call :meth:`close` when done.
        """

        if self._closed or self._scene is None:
            raise RuntimeError("ReplayViewer.open(scene) must be called before play()")
        scene = self._scene
        t0 = float(self._t[0])
        frame_interval = 1.0 / (self._fps * self._speed)
        start = self._clock()
        next_draw = 0.0
        frames = 0
        for index in range(len(self._t)):
            offset = (float(self._t[index]) - t0) / self._speed
            if offset + 1e-12 < next_draw:
                continue
            self._wait(start + offset)
            if not scene.is_running():
                break
            scene.show_state(self._qpos[index], self._qvel[index])
            frames += 1
            next_draw = offset + frame_interval
        return frames

    def close(self) -> None:
        if not self._closed and self._scene is not None:
            self._scene.close()
        self._closed = True
        self._scene = None

    def _wait(self, deadline: float) -> None:
        remaining = deadline - self._clock()
        if remaining > 0.0:
            self._sleep(remaining)


__all__ = ["ReplayScene", "ReplayViewer"]

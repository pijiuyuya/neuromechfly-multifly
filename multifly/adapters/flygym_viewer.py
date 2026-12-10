"""Passive MuJoCo viewer handle, created only by the adapter layer.

``multifly.viewers.live`` never imports MuJoCo; it receives this object as
an opaque scene handle and calls ``sync`` / ``is_running`` / ``close``.

The optional odor overlay is drawn into ``Handle.user_scn``, MuJoCo's
presentation-only scene. It never writes ``mj_data`` and therefore cannot
change the physics.
"""

from __future__ import annotations

from collections.abc import Sequence

import mujoco
import mujoco.viewer
import numpy as np

from multifly.adapters.flygym_env import FlyGymEnvironment

#: Orange, slightly transparent marker for an odor source.
_ODOR_MARKER_RGBA = np.array([1.0, 0.5, 0.0, 0.6], dtype=np.float32)
#: Marker radius in mm; the arena and model use mm.
_ODOR_MARKER_RADIUS = 0.5
_ODOR_MARKER_SIZE = np.array([_ODOR_MARKER_RADIUS] * 3, dtype=np.float64)
_ODOR_MARKER_MAT = np.eye(3, dtype=np.float64).reshape(-1)


def draw_odor_markers(scene: mujoco.MjvScene, sources: Sequence[Sequence[float]]) -> None:
    """Draw one sphere per odor source into a passive viewer's user scene.

    ``ngeom`` is reset on every call so repeated syncs do not accumulate
    markers. Positions are in world millimetres.
    """

    scene.ngeom = 0
    positions = np.asarray(sources, dtype=np.float64)
    if positions.size == 0:
        return
    if positions.ndim != 2 or positions.shape[1] != 3:
        raise ValueError(f"odor sources must have shape (n, 3), got {positions.shape}")

    count = min(len(positions), int(scene.maxgeom))
    for index in range(count):
        mujoco.mjv_initGeom(
            scene.geoms[index],
            mujoco.mjtGeom.mjGEOM_SPHERE,
            _ODOR_MARKER_SIZE,
            positions[index],
            _ODOR_MARKER_MAT,
            _ODOR_MARKER_RGBA,
        )
    scene.ngeom = count


def apply_state(
    model: mujoco.MjModel,
    data: mujoco.MjData,
    qpos: np.ndarray,
    qvel: np.ndarray,
) -> None:
    """Copy a recorded state into ``data`` and recompute derived quantities.

    Replay uses this instead of ``mj_step``: it never integrates physics.
    ``mj_forward`` refreshes everything rendering depends on (cameras,
    contacts, actuator lengths).
    """

    qpos = np.asarray(qpos, dtype=np.float64)
    qvel = np.asarray(qvel, dtype=np.float64)
    if qpos.shape != (model.nq,):
        raise ValueError(f"qpos must have shape ({model.nq},), got {qpos.shape}")
    if qvel.shape != (model.nv,):
        raise ValueError(f"qvel must have shape ({model.nv},), got {qvel.shape}")
    if not np.all(np.isfinite(qpos)) or not np.all(np.isfinite(qvel)):
        raise ValueError("qpos/qvel contains NaN or infinity")
    data.qpos[:] = qpos
    data.qvel[:] = qvel
    mujoco.mj_forward(model, data)


class FlyGymScene:
    """Thin wrapper around ``mujoco.viewer.launch_passive``."""

    def __init__(
        self,
        env: FlyGymEnvironment,
        *,
        odor_sources: Sequence[Sequence[float]] = (),
    ) -> None:
        # launch_passive must be called on the main thread; the composition
        # root and the run loop both stay on the main thread.
        self._model = env.mj_model
        self._data = env.mj_data
        self._handle = mujoco.viewer.launch_passive(self._model, self._data)
        self._odor_sources = np.asarray(odor_sources, dtype=np.float64).reshape(-1, 3)
        # MuJoCo's default free camera sits 2 mm from the origin, which is
        # inside the fly spawn circle. Frame the whole arena instead.
        cam = self._handle.cam
        cam.lookat[:] = (0.0, 0.0, 1.0)
        cam.distance = 45.0
        cam.azimuth = 90.0
        cam.elevation = -35.0

    def show_state(self, qpos: np.ndarray, qvel: np.ndarray) -> None:
        """Render a recorded state without advancing the simulation."""

        apply_state(self._model, self._data, qpos, qvel)
        self.sync()

    def sync(self) -> None:
        scene = self._handle.user_scn
        if scene is not None and self._odor_sources.size:
            draw_odor_markers(scene, self._odor_sources)
        self._handle.sync()

    def is_running(self) -> bool:
        return bool(self._handle.is_running())

    def close(self) -> None:
        self._handle.close()

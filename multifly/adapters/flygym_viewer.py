"""Passive MuJoCo viewer handle, created only by the adapter layer.

``multifly.viewers.live`` never imports MuJoCo; it receives this object as
an opaque scene handle and calls ``sync`` / ``is_running`` / ``close``.
"""

from __future__ import annotations

import mujoco.viewer

from multifly.adapters.flygym_env import FlyGymEnvironment


class FlyGymScene:
    """Thin wrapper around ``mujoco.viewer.launch_passive``."""

    def __init__(self, env: FlyGymEnvironment) -> None:
        # launch_passive must be called on the main thread; the composition
        # root and the run loop both stay on the main thread.
        self._handle = mujoco.viewer.launch_passive(env.mj_model, env.mj_data)
        # MuJoCo's default free camera sits 2 mm from the origin, which is
        # inside the fly spawn circle. Frame the whole arena instead.
        cam = self._handle.cam
        cam.lookat[:] = (0.0, 0.0, 1.0)
        cam.distance = 45.0
        cam.azimuth = 90.0
        cam.elevation = -35.0

    def sync(self) -> None:
        self._handle.sync()

    def is_running(self) -> bool:
        return bool(self._handle.is_running())

    def close(self) -> None:
        self._handle.close()

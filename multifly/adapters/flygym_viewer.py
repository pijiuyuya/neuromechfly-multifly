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

    def sync(self) -> None:
        self._handle.sync()

    def is_running(self) -> bool:
        return bool(self._handle.is_running())

    def close(self) -> None:
        self._handle.close()

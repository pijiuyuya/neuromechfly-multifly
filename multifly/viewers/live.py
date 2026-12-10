"""Live, interactive viewer built on an adapter-provided scene handle."""

from __future__ import annotations

from multifly.core.contracts import SceneHandle, Snapshot


class LiveViewer:
    """Forward snapshots to the passive viewer through ``scene.sync()``.

    The handle is created by an adapter (MuJoCo lives there); this class
    only relies on the small ``sync`` / ``is_running`` / ``close`` surface.
    """

    def __init__(self) -> None:
        self._scene: SceneHandle | None = None
        self._closed = True

    def open(self, scene: SceneHandle) -> None:
        self._scene = scene
        self._closed = scene is None

    def update(self, snapshot: Snapshot, *, paused: bool) -> None:
        del snapshot, paused
        if self._closed or self._scene is None:
            return
        if not self._scene.is_running():
            self._closed = True
            return
        self._scene.sync()

    def is_running(self) -> bool:
        if self._closed or self._scene is None:
            return False
        return bool(self._scene.is_running())

    def close(self) -> None:
        if not self._closed and self._scene is not None:
            self._scene.close()
        self._closed = True
        self._scene = None

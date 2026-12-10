"""No-window viewer for CI, batch runs and benchmarks."""

from __future__ import annotations

from multifly.core.contracts import SceneHandle, Snapshot


class HeadlessViewer:
    def open(self, scene: SceneHandle) -> None:
        del scene

    def update(self, snapshot: Snapshot, *, paused: bool) -> None:
        del snapshot, paused

    def is_running(self) -> bool:
        return True

    def close(self) -> None:
        return None

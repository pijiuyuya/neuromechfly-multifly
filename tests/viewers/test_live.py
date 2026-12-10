from __future__ import annotations

import numpy as np

from multifly.core.contracts import FlyObservation, Observation, Snapshot
from multifly.viewers.headless import HeadlessViewer
from multifly.viewers.live import LiveViewer


def make_snapshot() -> Snapshot:
    obs = Observation(
        t=1e-3,
        flies=(
            FlyObservation(
                name="fly0",
                pos=np.zeros(3),
                quat=np.array([1.0, 0.0, 0.0, 0.0]),
                senses={"odor": np.zeros(4)},
            ),
        ),
        odor_sources=np.zeros((1, 3)),
    )
    return Snapshot(t=1e-3, qpos=np.zeros(1), qvel=np.zeros(1), obs=obs)


class FakeScene:
    def __init__(self, *, running: bool = True) -> None:
        self.running = running
        self.syncs = 0
        self.closed = False

    def sync(self) -> None:
        self.syncs += 1

    def is_running(self) -> bool:
        return self.running

    def close(self) -> None:
        self.closed = True


def test_live_viewer_syncs_and_closes() -> None:
    scene = FakeScene()
    viewer = LiveViewer()
    viewer.open(scene)

    viewer.update(make_snapshot(), paused=False)
    assert scene.syncs == 1
    assert viewer.is_running()

    viewer.close()
    assert scene.closed
    assert not viewer.is_running()


def test_live_viewer_goes_quiet_when_the_window_closes() -> None:
    scene = FakeScene()
    viewer = LiveViewer()
    viewer.open(scene)

    scene.running = False
    viewer.update(make_snapshot(), paused=False)

    assert scene.syncs == 0
    assert not viewer.is_running()


def test_headless_viewer_is_a_no_op() -> None:
    viewer = HeadlessViewer()
    viewer.open(None)
    viewer.update(make_snapshot(), paused=True)
    assert viewer.is_running()
    viewer.close()

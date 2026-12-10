from __future__ import annotations

import numpy as np
import pytest

from multifly.viewers.replay import ReplayViewer


class FakeScene:
    def __init__(self, *, running: bool = True, stop_after: int | None = None) -> None:
        self.running = running
        self.stop_after = stop_after
        self.frames: list[tuple[np.ndarray, np.ndarray]] = []
        self.closed = False

    def show_state(self, qpos: np.ndarray, qvel: np.ndarray) -> None:
        self.frames.append((np.array(qpos), np.array(qvel)))
        if self.stop_after is not None and len(self.frames) >= self.stop_after:
            self.running = False

    def is_running(self) -> bool:
        return self.running

    def close(self) -> None:
        self.closed = True


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_states(
    n: int = 101,
    dt: float = 0.01,
    *,
    nq: int = 2,
    nv: int = 2,
) -> dict[str, np.ndarray]:
    t = np.arange(n, dtype=np.float64) * dt
    qpos = np.stack([np.full(nq, index, dtype=np.float64) for index in range(n)])
    qvel = np.zeros((n, nv), dtype=np.float64)
    return {"t": t, "qpos": qpos, "qvel": qvel}


def make_viewer(states: dict[str, np.ndarray], **kwargs: object) -> tuple[ReplayViewer, FakeClock]:
    clock = FakeClock()
    viewer = ReplayViewer(states, clock=clock, sleep=clock.sleep, **kwargs)
    return viewer, clock


def test_play_draws_at_the_display_rate() -> None:
    states = make_states()
    scene = FakeScene()
    viewer, clock = make_viewer(states, fps=10.0)

    viewer.open(scene)
    frames = viewer.play()
    viewer.close()

    assert frames == 11  # t = 0.0, 0.1, ..., 1.0
    assert [frame[0][0] for frame in scene.frames] == pytest.approx(
        [index * 10 for index in range(11)]
    )
    np.testing.assert_allclose(scene.frames[0][1], np.zeros(2))
    assert sum(clock.sleeps) == pytest.approx(1.0)
    assert viewer.duration == pytest.approx(1.0)
    assert viewer.n_states == 101
    assert scene.closed


def test_speed_two_plays_the_same_frames_in_half_the_time() -> None:
    scene = FakeScene()
    viewer, clock = make_viewer(make_states(), fps=10.0, speed=2.0)

    viewer.open(scene)
    frames = viewer.play()

    assert frames == 11
    assert sum(clock.sleeps) == pytest.approx(0.5)


def test_play_stops_when_the_window_closes() -> None:
    scene = FakeScene(stop_after=3)
    viewer, _ = make_viewer(make_states(), fps=10.0)

    viewer.open(scene)
    frames = viewer.play()

    assert frames == 3
    assert len(scene.frames) == 3


def test_play_requires_an_open_scene() -> None:
    viewer, _ = make_viewer(make_states())
    with pytest.raises(RuntimeError, match="open"):
        viewer.play()

    viewer.open(FakeScene())
    viewer.close()
    with pytest.raises(RuntimeError, match="open"):
        viewer.play()


def test_close_is_idempotent() -> None:
    scene = FakeScene()
    viewer, _ = make_viewer(make_states())
    viewer.open(scene)

    viewer.close()
    viewer.close()

    assert scene.closed


@pytest.mark.parametrize("speed", [0.0, -1.0, float("inf")])
def test_speed_must_be_positive(speed: float) -> None:
    with pytest.raises(ValueError, match="speed"):
        ReplayViewer(make_states(), speed=speed)


@pytest.mark.parametrize("fps", [0.0, -1.0, float("nan")])
def test_fps_must_be_positive(fps: float) -> None:
    with pytest.raises(ValueError, match="fps"):
        ReplayViewer(make_states(), fps=fps)


def test_states_are_validated() -> None:
    with pytest.raises(ValueError, match="missing key"):
        ReplayViewer({"t": np.zeros(2), "qpos": np.zeros((2, 2))})

    states = make_states()
    states["qpos"] = np.zeros((3, 2))
    with pytest.raises(ValueError, match="qpos"):
        ReplayViewer(states)

    states = make_states()
    states["t"] = states["t"][::-1].copy()
    with pytest.raises(ValueError, match="non-decreasing"):
        ReplayViewer(states)

    states = make_states()
    states["qvel"][0, 0] = np.nan
    with pytest.raises(ValueError, match="NaN"):
        ReplayViewer(states)

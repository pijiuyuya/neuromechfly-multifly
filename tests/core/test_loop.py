from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pytest

from multifly.core.contracts import (
    FlyAction,
    FlyObservation,
    Observation,
    Snapshot,
)
from multifly.core.loop import Loop


def make_observation(t: float) -> Observation:
    return Observation(
        t=t,
        flies=(
            FlyObservation(
                name="fly0",
                pos=np.zeros(3),
                quat=np.array([1.0, 0.0, 0.0, 0.0]),
                odor=np.zeros(4),
            ),
        ),
        odor_sources=np.zeros((1, 3)),
    )


class FakeEnv:
    def __init__(self) -> None:
        self.fly_names = ("fly0",)
        self.reset_seed: int | None = None
        self.step_actions: list[Mapping[str, FlyAction]] = []
        self.t = 0.0
        self.obs = make_observation(0.0)

    def reset(self, *, seed: int) -> Observation:
        self.reset_seed = seed
        self.t = 0.0
        self.obs = make_observation(0.0)
        return self.obs

    def step(self, actions: Mapping[str, FlyAction]) -> Observation:
        self.step_actions.append(actions)
        self.t += 1e-4
        self.obs = make_observation(self.t)
        return self.obs

    def snapshot(self) -> Snapshot:
        return Snapshot(
            t=self.t,
            qpos=np.array([self.t]),
            qvel=np.zeros(1),
            obs=self.obs,
        )

    def close(self) -> None:
        return None


class FakeController:
    def __init__(self) -> None:
        self.acts = 0
        self.resets = 0

    def reset(self, *, seed: int | None = None) -> None:
        del seed
        self.resets += 1

    def act(self, obs: FlyObservation) -> FlyAction:
        del obs
        self.acts += 1
        return FlyAction(joints=np.zeros(42), adhesion=np.zeros(6))


class FakeViewer:
    def __init__(self, *, running: bool = True) -> None:
        self.running = running
        self.updates: list[float] = []
        self.closed = False
        self.opened_with: object = "unset"

    def open(self, scene: object) -> None:
        self.opened_with = scene

    def update(self, snapshot: Snapshot, *, paused: bool) -> None:
        del paused
        self.updates.append(snapshot.t)

    def is_running(self) -> bool:
        return self.running

    def close(self) -> None:
        self.closed = True


def test_loop_steps_controllers_and_viewer_in_order() -> None:
    env = FakeEnv()
    controller = FakeController()
    viewer = FakeViewer()
    loop = Loop(
        env,
        {"fly0": controller},
        viewer,
        timestep=1e-4,
        duration=3e-4,
        sync_every=1,
    )

    result = loop.run(seed=7)

    assert result.steps == 3
    assert result.sim_time == pytest.approx(3e-4)
    assert not result.stopped_by_viewer
    assert env.reset_seed == 7
    assert controller.resets == 1
    assert controller.acts == 3
    assert len(env.step_actions) == 3
    assert list(env.step_actions[0]) == ["fly0"]
    assert viewer.updates == pytest.approx([1e-4, 2e-4, 3e-4])
    assert viewer.closed


def test_loop_stops_when_the_viewer_is_gone() -> None:
    env = FakeEnv()
    controller = FakeController()
    viewer = FakeViewer(running=False)
    loop = Loop(
        env,
        {"fly0": controller},
        viewer,
        timestep=1e-4,
        duration=3e-4,
        sync_every=1,
    )

    result = loop.run(seed=0)

    assert result.steps == 1
    assert result.stopped_by_viewer
    assert len(env.step_actions) == 1
    assert viewer.closed


def test_loop_closes_the_viewer_when_reset_fails() -> None:
    class FailingEnv(FakeEnv):
        def reset(self, *, seed: int) -> Observation:
            raise RuntimeError("boom")

    viewer = FakeViewer()
    loop = Loop(
        FailingEnv(),
        {"fly0": FakeController()},
        viewer,
        timestep=1e-4,
        duration=1e-4,
    )

    with pytest.raises(RuntimeError, match="boom"):
        loop.run(seed=0)
    assert viewer.closed


def test_loop_rejects_mismatched_controller_keys() -> None:
    with pytest.raises(ValueError, match="controller keys"):
        Loop(
            FakeEnv(),
            {},
            FakeViewer(),
            timestep=1e-4,
            duration=1e-4,
        )

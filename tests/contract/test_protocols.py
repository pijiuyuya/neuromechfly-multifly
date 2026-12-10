from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from multifly.core.contracts import (
    Controller,
    Environment,
    FlyAction,
    FlyObservation,
    Metric,
    Observation,
    Recorder,
    RunMeta,
    Snapshot,
    SteeringCommand,
    SteeringPolicy,
    Viewer,
)


def _fly(name: str = "fly0") -> FlyObservation:
    return FlyObservation(
        name=name,
        pos=np.zeros(3),
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        senses={"odor": np.zeros(4)},
    )


def _obs() -> Observation:
    return Observation(t=0.0, flies=(_fly(),), odor_sources=np.zeros((1, 3)))


class FakeEnvironment:
    fly_names = ("fly0",)

    def __init__(self) -> None:
        self.obs = _obs()

    def reset(self, *, seed: int) -> Observation:
        return self.obs

    def step(self, actions: Mapping[str, FlyAction]) -> Observation:
        return self.obs

    def snapshot(self) -> Snapshot:
        return Snapshot(0.0, np.zeros(3), np.zeros(3), self.obs)

    def close(self) -> None:
        pass


class FakeController:
    def reset(self, *, seed: int | None = None) -> None:
        pass

    def act(
        self,
        obs: FlyObservation,
        command: SteeringCommand | None = None,
    ) -> FlyAction:
        return FlyAction(np.zeros(42), np.zeros(6))


class FakeSteering:
    def reset(self, *, seed: int | None = None) -> None:
        pass

    def command(self, obs: FlyObservation) -> SteeringCommand:
        return SteeringCommand(left=1.0, right=1.0)


class FakeViewer:
    def open(self, scene: object) -> None:
        pass

    def update(self, snapshot: Snapshot, *, paused: bool) -> None:
        pass

    def close(self) -> None:
        pass


class FakeMetric:
    name = "distance"

    def reset(self) -> None:
        pass

    def update(self, snapshot: Snapshot) -> None:
        pass

    def result(self) -> dict[str, float]:
        return {"distance": 0.0}


class FakeRecorder:
    def on_start(self, meta: RunMeta) -> None:
        pass

    def on_step(self, snapshot: Snapshot, actions: Mapping[str, FlyAction]) -> None:
        pass

    def on_end(self, summary: Mapping[str, float]) -> None:
        pass


def test_fakes_satisfy_protocols() -> None:
    assert isinstance(FakeEnvironment(), Environment)
    assert isinstance(FakeController(), Controller)
    assert isinstance(FakeSteering(), SteeringPolicy)
    assert isinstance(FakeViewer(), Viewer)
    assert isinstance(FakeMetric(), Metric)
    assert isinstance(FakeRecorder(), Recorder)


def test_non_conforming_object_is_rejected() -> None:
    assert not isinstance(object(), Environment)
    assert not isinstance(object(), Controller)

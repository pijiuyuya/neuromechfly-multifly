from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pytest

from multifly.core.contracts import (
    FlyAction,
    FlyObservation,
    Observation,
    Snapshot,
    SteeringCommand,
)
from multifly.core.loop import Loop


def make_observation(t: float, names: tuple[str, ...] = ("fly0",)) -> Observation:
    return Observation(
        t=t,
        flies=tuple(
            FlyObservation(
                name=name,
                pos=np.zeros(3),
                quat=np.array([1.0, 0.0, 0.0, 0.0]),
                senses={"odor": np.zeros(4)},
            )
            for name in names
        ),
        odor_sources=np.zeros((1, 3)),
    )


class FakeEnv:
    def __init__(self, names: tuple[str, ...] = ("fly0",)) -> None:
        self.fly_names = names
        self.reset_seed: int | None = None
        self.step_actions: list[Mapping[str, FlyAction]] = []
        self.t = 0.0
        self.obs = make_observation(0.0, names)

    def reset(self, *, seed: int) -> Observation:
        self.reset_seed = seed
        self.t = 0.0
        self.obs = make_observation(0.0, self.fly_names)
        return self.obs

    def step(self, actions: Mapping[str, FlyAction]) -> Observation:
        self.step_actions.append(actions)
        self.t += 1e-4
        self.obs = make_observation(self.t, self.fly_names)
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
        self.seeds: list[int | None] = []
        self.commands: list[SteeringCommand | None] = []

    def reset(self, *, seed: int | None = None) -> None:
        self.resets += 1
        self.seeds.append(seed)

    def act(
        self,
        obs: FlyObservation,
        command: SteeringCommand | None = None,
    ) -> FlyAction:
        del obs
        self.acts += 1
        self.commands.append(command)
        return FlyAction(joints=np.zeros(42), adhesion=np.zeros(6))


class FakePolicy:
    def __init__(self) -> None:
        self.calls = 0
        self.resets = 0
        self.seeds: list[int | None] = []
        self.seen_names: list[str] = []

    def reset(self, *, seed: int | None = None) -> None:
        self.resets += 1
        self.seeds.append(seed)

    def command(self, obs: FlyObservation) -> SteeringCommand:
        self.calls += 1
        self.seen_names.append(obs.name)
        return SteeringCommand(left=0.1 * self.calls, right=0.0)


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
    assert controller.commands == [None, None, None]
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


def test_loop_rejects_mismatched_steering_keys() -> None:
    with pytest.raises(ValueError, match="steering keys"):
        Loop(
            FakeEnv(),
            {"fly0": FakeController()},
            FakeViewer(),
            timestep=1e-4,
            duration=1e-4,
            steering={"other": FakePolicy()},
        )


@pytest.mark.parametrize("decision_every", [0, -1, 1.5])
def test_loop_rejects_invalid_decision_every(decision_every: float) -> None:
    with pytest.raises(ValueError, match="decision_every"):
        Loop(
            FakeEnv(),
            {"fly0": FakeController()},
            FakeViewer(),
            timestep=1e-4,
            duration=1e-4,
            decision_every=decision_every,
        )


def test_steering_runs_at_decision_cadence_and_is_cached() -> None:
    controller = FakeController()
    policy = FakePolicy()
    loop = Loop(
        FakeEnv(),
        {"fly0": controller},
        FakeViewer(),
        timestep=1e-4,
        duration=5e-4,
        sync_every=1,
        steering={"fly0": policy},
        decision_every=2,
    )

    loop.run(seed=3)

    assert policy.calls == 3  # steps 0, 2, 4
    assert policy.seen_names == ["fly0", "fly0", "fly0"]
    lefts = [command.left for command in controller.commands if command is not None]
    assert lefts == pytest.approx([0.1, 0.1, 0.2, 0.2, 0.3])
    assert all(command.right == 0.0 for command in controller.commands if command is not None)


def test_loop_derives_distinct_deterministic_seeds_per_fly_and_module() -> None:
    names = ("fly0", "fly1")
    controller = FakeController()
    policy = FakePolicy()
    env = FakeEnv(names)
    controllers = {name: controller for name in names}
    loop = Loop(
        env,
        controllers,
        FakeViewer(),
        timestep=1e-4,
        duration=2e-4,
        steering={name: policy for name in names},
    )

    loop.run(seed=11)
    controller_seeds = list(controller.seeds)
    policy_seeds = list(policy.seeds)

    loop.run(seed=11)
    assert controller.seeds == controller_seeds + controller_seeds
    assert policy.seeds == policy_seeds + policy_seeds

    all_seeds = controller_seeds + policy_seeds
    assert all(isinstance(value, int) for value in all_seeds)
    assert len(set(all_seeds)) == 4
    assert policy.seen_names == ["fly0", "fly1"] * 4

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pytest

from multifly.core.contracts import (
    FlyAction,
    FlyObservation,
    Observation,
    RunMeta,
    Snapshot,
    SteeringCommand,
)
from multifly.core.loop import Loop, derive_module_seeds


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

    expected = derive_module_seeds(11, names)
    assert controller_seeds == [expected["controller"][name] for name in names]
    assert policy_seeds == [expected["steering"][name] for name in names]


class FakeMetric:
    def __init__(self, name: str = "fake", value: float = 1.5) -> None:
        self.name = name
        self.value = value
        self.resets = 0
        self.updates: list[float] = []

    def reset(self) -> None:
        self.resets += 1
        self.updates = []

    def update(self, snapshot: Snapshot) -> None:
        self.updates.append(snapshot.t)

    def result(self) -> dict[str, float]:
        return {"score": self.value}


class FakeRecorder:
    def __init__(self) -> None:
        self.starts: list[RunMeta] = []
        self.steps: list[tuple[float, tuple[str, ...]]] = []
        self.ends: list[dict[str, float]] = []

    def on_start(self, meta: RunMeta) -> None:
        self.starts.append(meta)

    def on_step(self, snapshot: Snapshot, actions: Mapping[str, FlyAction]) -> None:
        self.steps.append((snapshot.t, tuple(actions)))

    def on_end(self, summary: Mapping[str, float]) -> None:
        self.ends.append(dict(summary))


def make_meta(seed: int = 0) -> RunMeta:
    return RunMeta(
        run_id="run",
        name="test",
        seed=seed,
        config_hash="sha256:x",
        git_commit="abc",
        flygym_version="2.1.0",
        mujoco_version="3.9.0",
        python_version="3.12.16",
    )


def test_loop_updates_metrics_and_recorders_at_the_completed_step_cadence() -> None:
    env = FakeEnv()
    controller = FakeController()
    viewer = FakeViewer()
    metric = FakeMetric()
    recorder = FakeRecorder()
    meta = make_meta()
    loop = Loop(
        env,
        {"fly0": controller},
        viewer,
        timestep=1e-4,
        duration=5e-4,
        sync_every=2,
        recorders=[recorder],
        metrics=[metric],
        record_every=2,
    )

    result = loop.run(seed=0, meta=meta)

    assert result.steps == 5
    assert metric.resets == 1
    assert metric.updates == pytest.approx([2e-4, 4e-4])
    assert [t for t, _ in recorder.steps] == pytest.approx([2e-4, 4e-4])
    assert all(names == ("fly0",) for _, names in recorder.steps)
    assert viewer.updates == pytest.approx([1e-4, 3e-4, 5e-4])
    assert recorder.starts == [meta]
    assert recorder.ends == [{"score": 1.5}]
    assert viewer.closed


def test_recorders_require_run_meta() -> None:
    env = FakeEnv()
    viewer = FakeViewer()
    recorder = FakeRecorder()
    loop = Loop(
        env,
        {"fly0": FakeController()},
        viewer,
        timestep=1e-4,
        duration=1e-4,
        recorders=[recorder],
    )

    with pytest.raises(ValueError, match="meta"):
        loop.run(seed=0)

    assert env.reset_seed is None
    assert recorder.starts == []


def test_loop_does_not_write_a_summary_when_a_step_fails() -> None:
    class FailingEnv(FakeEnv):
        def step(self, actions: Mapping[str, FlyAction]) -> Observation:
            raise RuntimeError("physics blew up")

    viewer = FakeViewer()
    recorder = FakeRecorder()
    metric = FakeMetric()
    loop = Loop(
        FailingEnv(),
        {"fly0": FakeController()},
        viewer,
        timestep=1e-4,
        duration=2e-4,
        recorders=[recorder],
        metrics=[metric],
        record_every=1,
    )

    with pytest.raises(RuntimeError, match="physics blew up"):
        loop.run(seed=0, meta=make_meta())

    assert recorder.starts
    assert metric.updates == []
    assert recorder.ends == []
    assert viewer.closed


def test_recording_happens_before_a_viewer_initiated_stop() -> None:
    recorder = FakeRecorder()
    loop = Loop(
        FakeEnv(),
        {"fly0": FakeController()},
        FakeViewer(running=False),
        timestep=1e-4,
        duration=3e-4,
        sync_every=1,
        recorders=[recorder],
        record_every=1,
    )

    result = loop.run(seed=0, meta=make_meta())

    assert result.stopped_by_viewer
    assert [t for t, _ in recorder.steps] == pytest.approx([1e-4])
    assert recorder.ends == [{}]


def test_duplicate_metric_keys_are_rejected() -> None:
    viewer = FakeViewer()
    loop = Loop(
        FakeEnv(),
        {"fly0": FakeController()},
        viewer,
        timestep=1e-4,
        duration=1e-4,
        metrics=[FakeMetric("a"), FakeMetric("b")],
    )

    with pytest.raises(ValueError, match="summary key"):
        loop.run(seed=0)
    assert viewer.closed


@pytest.mark.parametrize("record_every", [0, -1, 1.5])
def test_loop_rejects_invalid_record_every(record_every: float) -> None:
    with pytest.raises(ValueError, match="record_every"):
        Loop(
            FakeEnv(),
            {"fly0": FakeController()},
            FakeViewer(),
            timestep=1e-4,
            duration=1e-4,
            record_every=record_every,
        )

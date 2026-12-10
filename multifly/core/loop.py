"""Fixed-step simulation loop.

The loop is backend-agnostic: it only sees the contracts. The composition
root opens the viewer; the loop feeds it snapshots and closes it at the end.

Steering policies run at a decision cadence (``decision_every`` physics
steps), not at the physics rate. Their command is cached between decisions
and handed to every controller on every step.

Metrics and recorders are updated from the same snapshot at ``record_every``
physics steps. They run before the viewer, so a viewer-initiated stop still
records the step that closed the window.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from multifly.core.contracts import (
    Controller,
    Environment,
    Metric,
    Recorder,
    RunMeta,
    SteeringCommand,
    SteeringPolicy,
    Viewer,
)


@dataclass(frozen=True)
class LoopResult:
    steps: int
    sim_time: float
    stopped_by_viewer: bool = False


class Loop:
    def __init__(
        self,
        env: Environment,
        controllers: Mapping[str, Controller],
        viewer: Viewer,
        *,
        timestep: float,
        duration: float,
        sync_every: int = 5,
        steering: Mapping[str, SteeringPolicy] | None = None,
        decision_every: int = 1,
        recorders: Sequence[Recorder] | None = None,
        metrics: Sequence[Metric] | None = None,
        record_every: int = 1,
    ) -> None:
        if timestep <= 0:
            raise ValueError("timestep must be positive")
        if duration <= 0:
            raise ValueError("duration must be positive")
        if sync_every < 1:
            raise ValueError("sync_every must be at least 1")
        if int(record_every) != record_every or record_every < 1:
            raise ValueError("record_every must be an integer of at least 1")
        if set(controllers) != set(env.fly_names):
            raise ValueError(
                "controller keys must match fly_names; "
                f"controllers={sorted(controllers)}, fly_names={sorted(env.fly_names)}"
            )
        if int(decision_every) != decision_every or decision_every < 1:
            raise ValueError("decision_every must be an integer of at least 1")
        if steering and set(steering) != set(env.fly_names):
            raise ValueError(
                "steering keys must match fly_names; "
                f"steering={sorted(steering)}, fly_names={sorted(env.fly_names)}"
            )

        self._env = env
        self._controllers = dict(controllers)
        self._steering = dict(steering or {})
        self._viewer = viewer
        self._timestep = timestep
        self._duration = duration
        self._sync_every = sync_every
        self._decision_every = int(decision_every)
        self._recorders = tuple(recorders or ())
        self._metrics = tuple(metrics or ())
        self._record_every = int(record_every)
        self._fly_names = tuple(env.fly_names)

    def run(self, *, seed: int, meta: RunMeta | None = None) -> LoopResult:
        n_steps = int(round(self._duration / self._timestep))
        if n_steps < 1:
            raise ValueError("duration is shorter than one timestep")
        if self._recorders and meta is None:
            raise ValueError("run(meta=...) is required when recorders are configured")

        stopped = False
        steps_done = 0
        try:
            obs = self._env.reset(seed=seed)
            self._reset_modules(seed)
            for metric in self._metrics:
                metric.reset()
            if meta is not None:
                for recorder in self._recorders:
                    recorder.on_start(meta)

            commands: dict[str, SteeringCommand] = {}
            for step in range(n_steps):
                if self._steering and step % self._decision_every == 0:
                    commands = {
                        name: policy.command(obs.fly(name))
                        for name, policy in self._steering.items()
                    }

                actions = {
                    name: controller.act(obs.fly(name), command=commands.get(name))
                    for name, controller in self._controllers.items()
                }
                obs = self._env.step(actions)
                steps_done = step + 1

                record_due = bool(self._recorders or self._metrics) and (
                    (step + 1) % self._record_every == 0
                )
                viewer_due = step % self._sync_every == 0
                if record_due or viewer_due:
                    snapshot = self._env.snapshot()
                    if record_due:
                        for metric in self._metrics:
                            metric.update(snapshot)
                        for recorder in self._recorders:
                            recorder.on_step(snapshot, actions)
                    if viewer_due:
                        self._viewer.update(snapshot, paused=False)
                        if not self._viewer_running():
                            stopped = True
                            break

            summary = self._collect_summary()
            for recorder in self._recorders:
                recorder.on_end(summary)
        finally:
            self._viewer.close()

        return LoopResult(
            steps=steps_done,
            sim_time=float(obs.t),
            stopped_by_viewer=stopped,
        )

    def _collect_summary(self) -> dict[str, float]:
        summary: dict[str, float] = {}
        for metric in self._metrics:
            for key, value in metric.result().items():
                if key in summary:
                    raise ValueError(f"metric {metric.name!r} redefines summary key {key!r}")
                summary[key] = float(value)
        return summary

    def _reset_modules(self, seed: int) -> None:
        """Reset each controller and policy with a deterministic child seed.

        Controllers get the first half of the spawned sequences and policies
        the second half, both in ``fly_names`` order. The split is fixed so a
        controller's seed does not change when steering is enabled.
        """

        seeds = derive_module_seeds(seed, self._fly_names)
        for name in self._fly_names:
            self._controllers[name].reset(seed=seeds["controller"][name])
        for name, policy in self._steering.items():
            policy.reset(seed=seeds["steering"][name])

    def _viewer_running(self) -> bool:
        checker = getattr(self._viewer, "is_running", None)
        if checker is None:
            return True
        return bool(checker())


def derive_module_seeds(
    seed: int,
    fly_names: Sequence[str],
) -> dict[str, dict[str, int]]:
    """Derive the per-fly controller and steering seeds used by :meth:`Loop.run`.

    The result is recorded in ``env.json`` so a run can be reproduced and so
    replay can show the same seeds the live loop used.
    """

    names = tuple(fly_names)
    sequences = np.random.SeedSequence(seed).spawn(2 * len(names))
    return {
        "controller": {name: _derive_seed(sequences[index]) for index, name in enumerate(names)},
        "steering": {
            name: _derive_seed(sequences[len(names) + index]) for index, name in enumerate(names)
        },
    }


def _derive_seed(sequence: np.random.SeedSequence) -> int:
    """Turn one spawned sequence into a plain integer seed."""

    return int(sequence.generate_state(1, dtype=np.uint32)[0])


__all__ = ["Loop", "LoopResult", "derive_module_seeds"]

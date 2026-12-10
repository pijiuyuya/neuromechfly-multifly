"""Fixed-step simulation loop.

The loop is backend-agnostic: it only sees the contracts. The composition
root opens the viewer; the loop feeds it snapshots and closes it at the end.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from multifly.core.contracts import Controller, Environment, Viewer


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
    ) -> None:
        if timestep <= 0:
            raise ValueError("timestep must be positive")
        if duration <= 0:
            raise ValueError("duration must be positive")
        if sync_every < 1:
            raise ValueError("sync_every must be at least 1")
        if set(controllers) != set(env.fly_names):
            raise ValueError(
                "controller keys must match fly_names; "
                f"controllers={sorted(controllers)}, fly_names={sorted(env.fly_names)}"
            )
        self._env = env
        self._controllers = dict(controllers)
        self._viewer = viewer
        self._timestep = timestep
        self._duration = duration
        self._sync_every = sync_every

    def run(self, *, seed: int) -> LoopResult:
        n_steps = int(round(self._duration / self._timestep))
        if n_steps < 1:
            raise ValueError("duration is shorter than one timestep")

        stopped = False
        steps_done = 0
        try:
            obs = self._env.reset(seed=seed)
            for controller in self._controllers.values():
                controller.reset(seed=seed)

            for step in range(n_steps):
                actions = {
                    name: controller.act(obs.fly(name))
                    for name, controller in self._controllers.items()
                }
                obs = self._env.step(actions)
                steps_done = step + 1

                if step % self._sync_every == 0:
                    self._viewer.update(self._env.snapshot(), paused=False)
                    if not self._viewer_running():
                        stopped = True
                        break
        finally:
            self._viewer.close()

        return LoopResult(
            steps=steps_done,
            sim_time=float(obs.t),
            stopped_by_viewer=stopped,
        )

    def _viewer_running(self) -> bool:
        checker = getattr(self._viewer, "is_running", None)
        if checker is None:
            return True
        return bool(checker())

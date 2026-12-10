"""Composition root: config -> concrete adapter, controllers and viewer.

This is the only file in ``core`` allowed to import ``multifly.adapters``.
The imports are function-local so importing ``multifly.core.build`` stays
possible without FlyGym installed (CI runs the pure-Python tests).
"""

from __future__ import annotations

from dataclasses import dataclass

from multifly.controllers.straight_walk import StraightWalkController
from multifly.controllers.turning import TurningController
from multifly.core.config import SIM_TIMESTEP, Config
from multifly.core.contracts import Controller, Environment, SteeringPolicy, Viewer
from multifly.viewers.headless import HeadlessViewer
from multifly.viewers.live import LiveViewer


@dataclass(frozen=True)
class SimulationStack:
    env: Environment
    controllers: dict[str, Controller]
    steering: dict[str, SteeringPolicy]
    viewer: Viewer


def build(cfg: Config) -> SimulationStack:
    """Build everything needed for one run.

    The caller owns ``stack.env`` and must close it. The viewer is already
    opened by this function, because only the composition root may hand an
    adapter-owned scene handle to the presentation layer.
    """

    from multifly.adapters.flygym_env import FlyGymEnvironment

    env = FlyGymEnvironment(cfg)
    try:
        controllers = _build_controllers(cfg, env.fly_names)
        steering = _build_steering(cfg, env.fly_names)
        viewer, scene = _build_viewer(cfg, env)
        viewer.open(scene)
    except Exception:
        env.close()
        raise
    return SimulationStack(env=env, controllers=controllers, steering=steering, viewer=viewer)


def _build_controllers(cfg: Config, fly_names: tuple[str, ...]) -> dict[str, Controller]:
    from multifly.adapters.gait import load_gait_cycle

    gait = load_gait_cycle()
    if cfg.controller.type == "straight":
        return {name: StraightWalkController(gait, timestep=SIM_TIMESTEP) for name in fly_names}
    if cfg.controller.type == "turning":
        return {name: TurningController(gait, timestep=SIM_TIMESTEP) for name in fly_names}
    raise NotImplementedError(f"controller.type={cfg.controller.type!r} is not implemented")


def _build_steering(cfg: Config, fly_names: tuple[str, ...]) -> dict[str, SteeringPolicy]:
    if cfg.steering.type == "none":
        return {}
    if cfg.steering.type == "scripted":
        from multifly.steering.scripted import ScriptedSteeringPolicy

        return {
            name: ScriptedSteeringPolicy(left, right)
            for name, (left, right) in zip(fly_names, cfg.steering.commands, strict=True)
        }
    raise NotImplementedError(
        f"steering.type={cfg.steering.type!r} lands in M2; use 'none' or 'scripted'."
    )


def _build_viewer(cfg: Config, env: Environment) -> tuple[Viewer, object | None]:
    if not cfg.viewer.enabled or cfg.viewer.mode == "off":
        return HeadlessViewer(), None
    if cfg.viewer.mode == "replay":
        raise NotImplementedError("viewer.mode='replay' lands with states.npz recording")
    if cfg.viewer.overlay or cfg.viewer.follow_fly >= 0:
        raise NotImplementedError(
            "viewer.overlay and viewer.follow_fly are not implemented in M0; "
            "set overlay: [] and follow_fly: -1."
        )

    from multifly.adapters.flygym_viewer import FlyGymScene

    return LiveViewer(), FlyGymScene(env)  # type: ignore[arg-type]

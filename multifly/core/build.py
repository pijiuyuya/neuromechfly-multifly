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
    if cfg.steering.type == "odor_taxis":
        if cfg.steering.aversive_gain != 80.0:
            raise NotImplementedError(
                "steering.aversive_gain is reserved for multi-dimensional odor; "
                "M2 carries one attractive channel, so leave it at the default 80.0"
            )
        from multifly.steering.odor_taxis import OdorTaxisPolicy

        return {
            name: OdorTaxisPolicy(attractive_gain=cfg.steering.attractive_gain)
            for name in fly_names
        }
    raise NotImplementedError(f"steering.type={cfg.steering.type!r} is not implemented")


def _build_viewer(cfg: Config, env: Environment) -> tuple[Viewer, object | None]:
    if not cfg.viewer.enabled or cfg.viewer.mode == "off":
        return HeadlessViewer(), None
    if cfg.viewer.mode == "replay":
        raise ValueError(
            "viewer.mode='replay' is not a live simulation; use "
            "`python -m multifly.cli.demo --replay <run_dir>`"
        )
    if "dn" in cfg.viewer.overlay:
        raise NotImplementedError(
            "viewer.overlay='dn' needs recorded steering commands; use ['odor'] or []"
        )
    if cfg.viewer.follow_fly >= 0:
        raise NotImplementedError("viewer.follow_fly is not implemented; set follow_fly: -1")

    from multifly.adapters.flygym_viewer import FlyGymScene

    odor_sources = cfg.world.odor_sources if "odor" in cfg.viewer.overlay else ()
    return LiveViewer(), FlyGymScene(env, odor_sources=odor_sources)  # type: ignore[arg-type]


def build_replay(cfg: Config) -> tuple[Environment, object]:
    """Build an environment and a scene handle for replaying ``states.npz``.

    The caller owns both and must close the scene before the environment.
    Playback itself lives in :class:`multifly.viewers.replay.ReplayViewer`.
    """

    from multifly.adapters.flygym_env import FlyGymEnvironment
    from multifly.adapters.flygym_viewer import FlyGymScene

    env = FlyGymEnvironment(cfg)
    try:
        odor_sources = cfg.world.odor_sources if "odor" in cfg.viewer.overlay else ()
        scene = FlyGymScene(env, odor_sources=odor_sources)  # type: ignore[arg-type]
    except Exception:
        env.close()
        raise
    return env, scene

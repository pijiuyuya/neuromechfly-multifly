"""Composition root: config -> concrete adapter, controllers and viewer.

This is the only file in ``core`` allowed to import ``multifly.adapters``.
The imports are function-local so importing ``multifly.core.build`` stays
possible without FlyGym installed (CI runs the pure-Python tests).
"""

from __future__ import annotations

from dataclasses import dataclass

from multifly.controllers.straight_walk import StraightWalkController
from multifly.core.config import SIM_TIMESTEP, Config
from multifly.core.contracts import Controller, Environment, Viewer
from multifly.viewers.headless import HeadlessViewer
from multifly.viewers.live import LiveViewer


@dataclass(frozen=True)
class SimulationStack:
    env: Environment
    controllers: dict[str, Controller]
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
        viewer, scene = _build_viewer(cfg, env)
        viewer.open(scene)
    except Exception:
        env.close()
        raise
    return SimulationStack(env=env, controllers=controllers, viewer=viewer)


def _build_controllers(cfg: Config, fly_names: tuple[str, ...]) -> dict[str, Controller]:
    if cfg.controller.type != "straight":
        raise NotImplementedError(
            f"controller.type={cfg.controller.type!r} is not implemented yet; "
            "M0 supports 'straight' only."
        )

    from multifly.adapters.gait import load_gait_cycle

    gait = load_gait_cycle()
    return {name: StraightWalkController(gait, timestep=SIM_TIMESTEP) for name in fly_names}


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

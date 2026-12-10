"""FlyGym adapter: one MuJoCo world holding 2-4 independent flies.

Everything that imports FlyGym or MuJoCo lives in this layer. The rest of
the package only sees :mod:`multifly.core.contracts`.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
from dm_control.rl.control import PhysicsError
from flygym import Fly
from flygym.arena import OdorArena
from flygym.simulation import Simulation

from multifly.core.config import SIM_TIMESTEP, Config
from multifly.core.contracts import (
    FlyAction,
    FlyObservation,
    Observation,
    Snapshot,
)

#: Stretch pose keeps all legs clear of the ground at spawn (FlyGym docs).
_SPAWN_Z = 0.5


class FlyGymEnvironment:
    """Multi-fly :class:`~multifly.core.contracts.Environment` on FlyGym."""

    def __init__(self, cfg: Config) -> None:
        if cfg.world.inter_fly_collision:
            raise NotImplementedError(
                "world.inter_fly_collision=true is not implemented in M0; "
                "FlyGym fly geoms have contype/conaffinity 0 and only collide "
                "through explicit pairs."
            )
        self._cfg = cfg
        self.fly_names = tuple(f"fly{i}" for i in range(cfg.flies.n))
        self._obs_by_name: dict[str, dict] | None = None

        positions, yaws = self._spawn_poses()
        flies = [
            Fly(
                name=name,
                spawn_pos=pos,
                spawn_orientation=(0.0, 0.0, yaw),
                enable_olfaction=True,
                enable_adhesion=cfg.flies.enable_adhesion,
                draw_adhesion=False,
            )
            for name, pos, yaw in zip(self.fly_names, positions, yaws, strict=True)
        ]

        arena = OdorArena(
            odor_source=np.asarray(cfg.world.odor_sources, dtype=np.float64),
            peak_odor_intensity=np.asarray(cfg.world.peak_intensity, dtype=np.float64),
        )
        # No Camera objects: the passive viewer renders straight from MJCF.
        self._sim = Simulation(
            flies=flies,
            cameras=[],
            arena=arena,
            timestep=SIM_TIMESTEP,
        )
        self._flies = flies

    # ------------------------------------------------------------------
    # Environment protocol
    # ------------------------------------------------------------------
    def reset(self, *, seed: int) -> Observation:
        obs, _info = self._sim.reset(seed=seed)
        self._obs_by_name = obs
        return self._to_observation(obs)

    def step(self, actions: Mapping[str, FlyAction]) -> Observation:
        missing = set(self.fly_names) - set(actions)
        extra = set(actions) - set(self.fly_names)
        if missing or extra:
            raise ValueError(
                f"action keys must match fly_names; missing={sorted(missing)}, "
                f"extra={sorted(extra)}"
            )

        sim_actions = {
            name: {
                "joints": np.asarray(actions[name].joints, dtype=np.float64),
                "adhesion": np.asarray(actions[name].adhesion, dtype=np.int8),
            }
            for name in self.fly_names
        }
        try:
            obs, _reward, _terminated, _truncated, _info = self._sim.step(sim_actions)
        except PhysicsError as exc:
            raise RuntimeError(f"FlyGym physics diverged at t={self._sim.curr_time:.4f} s") from exc
        self._obs_by_name = obs
        return self._to_observation(obs)

    def snapshot(self) -> Snapshot:
        if self._obs_by_name is None:
            raise RuntimeError("snapshot() called before reset()")
        return Snapshot(
            t=self._sim.curr_time,
            qpos=np.asarray(self._sim.physics.data.qpos).copy(),
            qvel=np.asarray(self._sim.physics.data.qvel).copy(),
            obs=self._to_observation(self._obs_by_name),
        )

    def close(self) -> None:
        self._sim.close()

    # ------------------------------------------------------------------
    # Adapter-specific accessors used by the composition root and viewer
    # ------------------------------------------------------------------
    @property
    def mj_model(self):
        """Raw ``mujoco.MjModel`` pointer, for the passive viewer."""

        return self._sim.physics.model.ptr

    @property
    def mj_data(self):
        """Raw ``mujoco.MjData`` pointer, for the passive viewer."""

        return self._sim.physics.data.ptr

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _spawn_poses(self) -> tuple[list[tuple[float, float, float]], list[float]]:
        cfg = self._cfg
        n = cfg.flies.n
        source = np.asarray(cfg.world.odor_sources[0], dtype=np.float64)

        if cfg.flies.spawn == "circle":
            angles = 2 * np.pi * np.arange(n) / n
            xy = cfg.flies.radius * np.column_stack([np.cos(angles), np.sin(angles)])
        elif cfg.flies.spawn == "line":
            y = (np.arange(n) - (n - 1) / 2.0) * cfg.flies.spacing
            xy = np.column_stack([np.zeros(n), y])
        else:  # random
            rng = np.random.default_rng(cfg.run.seed)
            r = cfg.flies.radius * np.sqrt(rng.random(n))
            theta = rng.random(n) * 2 * np.pi
            xy = np.column_stack([r * np.cos(theta), r * np.sin(theta)])

        positions: list[tuple[float, float, float]] = []
        yaws: list[float] = []
        for x, y in xy:
            positions.append((float(x), float(y), _SPAWN_Z))
            # FlyGym expects spawn_orientation = heading + pi/2 around z;
            # the default (0, 0, pi/2) faces +x, where the default source is.
            heading = float(np.arctan2(source[1] - y, source[0] - x))
            yaws.append(heading + np.pi / 2)
        return positions, yaws

    def _to_observation(self, obs_by_name: dict[str, dict]) -> Observation:
        physics = self._sim.physics
        flies: list[FlyObservation] = []
        for fly in self._flies:
            obs = obs_by_name[fly.name]
            odor = np.asarray(obs["odor_intensity"], dtype=np.float64)
            if odor.ndim != 2 or odor.shape[1] != 4:
                raise RuntimeError(f"unexpected odor shape from FlyGym: {odor.shape}")
            if odor.shape[0] != 1:
                raise NotImplementedError(
                    "FlyObservation.odor is scalar per sensor; multi-dimensional "
                    "odor isn't supported yet (got shape "
                    f"{odor.shape})."
                )
            quat = np.asarray(physics.named.data.xquat[f"{fly.name}/Thorax"]).copy()
            flies.append(
                FlyObservation(
                    name=fly.name,
                    pos=np.asarray(obs["fly"][0], dtype=np.float64),
                    quat=quat,
                    odor=odor[0],
                    contact=np.asarray(obs["contact_forces"], dtype=np.float64),
                )
            )
        return Observation(
            t=float(self._sim.curr_time),
            flies=tuple(flies),
            odor_sources=np.asarray(self._cfg.world.odor_sources, dtype=np.float64),
        )

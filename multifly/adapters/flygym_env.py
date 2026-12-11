"""FlyGym 2.1.0 adapter: one MuJoCo world holding 2-4 independent flies.

Everything that imports FlyGym or MuJoCo lives in this layer. The rest of
the package only sees :mod:`multifly.core.contracts`.

The composition follows the official 2.1.0 locomotion example
(``flygym_demo.complex_terrain.common.make_locomotion_fly``): legs-only
skeleton, 42 position actuators, passive tarsus springs and optional leg
adhesion. Two pieces the old FlyGym provided are now ours: the odor field
(2.1.0 has no olfaction API) and the semantic-to-actuator joint ordering.
"""

from __future__ import annotations

from collections.abc import Mapping

import mujoco
import numpy as np
from flygym.anatomy import (
    PASSIVE_TARSAL_LINKS,
    ActuatedDOFPreset,
    AxisOrder,
    BodySegment,
    JointDOF,
    JointPreset,
    RotationAxis,
    Skeleton,
)
from flygym.compose import (
    ActuatorType,
    FlatGroundWorld,
    KinematicPosePreset,
    NeuroMechFly,
)
from flygym.simulation import Simulation
from flygym.utils.math import Rotation3D

from multifly.core.config import SIM_TIMESTEP, Config
from multifly.core.contracts import (
    FlyAction,
    FlyObservation,
    Observation,
    Snapshot,
)

#: Spawn height that settles into a standing pose (verified in ADR-0003).
_SPAWN_Z = 0.7

_LEGS = ("lf", "lm", "lh", "rf", "rm", "rh")

#: Semantic 7-DoF order per leg, matching ``FlyAction.joints``.
_DOF_SPECS = (
    ("thorax", "coxa", "pitch"),
    ("thorax", "coxa", "roll"),
    ("thorax", "coxa", "yaw"),
    ("coxa", "trochanterfemur", "pitch"),
    ("coxa", "trochanterfemur", "roll"),
    ("trochanterfemur", "tibia", "pitch"),
    ("tibia", "tarsus1", "pitch"),
)

#: ``senses["contact"]`` order: 6 legs x these 6 segments.
_CONTACT_LINKS = ("tibia", "tarsus1", "tarsus2", "tarsus3", "tarsus4", "tarsus5")

#: Legacy ``OdorArena`` sensor points as ``(body segment, offset in mm)``.
#: Offsets are copied from FlyGym 0.2.5 ``config.yaml`` (ADR-0003, decision 5).
_ODOR_SENSORS = (
    ("c_rostrum", (-0.15, 0.15, -0.15)),  # LMax
    ("c_rostrum", (-0.15, -0.15, -0.15)),  # RMax
    ("l_funiculus", (0.02, 0.0, -0.10)),  # LAntenna
    ("r_funiculus", (0.02, 0.0, -0.10)),  # RAntenna
)

ACTUATOR_COUNT = 42
LEG_COUNT = 6
DOFS_PER_LEG = 7


class FlyGymEnvironment:
    """Multi-fly :class:`~multifly.core.contracts.Environment` on FlyGym 2.1.0."""

    def __init__(self, cfg: Config) -> None:
        if cfg.world.inter_fly_collision:
            raise NotImplementedError(
                "world.inter_fly_collision=true is not implemented in M0; "
                "FlyGym fly geoms have contype/conaffinity 0 and only collide "
                "through explicit pairs."
            )
        widths = {len(row) for row in cfg.world.peak_intensity}
        if widths != {1}:
            raise NotImplementedError(
                "The odor sense is scalar per sensor; multi-dimensional "
                f"odor isn't supported yet (peak_intensity row widths {sorted(widths)})."
            )

        self._cfg = cfg
        self.fly_names = tuple(f"fly{i}" for i in range(cfg.flies.n))
        self._odor_sources = np.asarray(cfg.world.odor_sources, dtype=np.float64)
        self._peak_intensity = np.array(
            [row[0] for row in cfg.world.peak_intensity], dtype=np.float64
        )
        self._adhesion_enabled = cfg.flies.enable_adhesion

        positions, yaws = self._spawn_poses()
        flies = [
            _make_fly(name, enable_adhesion=cfg.flies.enable_adhesion) for name in self.fly_names
        ]
        world = FlatGroundWorld()
        for fly, position, yaw in zip(flies, positions, yaws, strict=True):
            world.add_fly(
                fly,
                position,
                Rotation3D(
                    format="quat",
                    values=_yaw_quaternion(yaw),
                ),
                # FlyGym 2.1.0 names the six-leg contact sensors without the
                # fly prefix, so a second fly collides on names. The explicit
                # ground-contact pairs are still added; only the shortcut
                # sensors are unavailable (ADR-0003, decision 8).
                add_ground_contact_sensors=False,
            )
        self._sim = Simulation(world, timestep=SIM_TIMESTEP)

        self._body_index = {
            name: {segment.name: index for index, segment in enumerate(fly.get_bodysegs_order())}
            for name, fly in world.fly_lookup.items()
        }
        self._thorax_index = {name: index["c_thorax"] for name, index in self._body_index.items()}
        self._contact_segments = tuple(
            BodySegment(f"{leg}_{link}") for leg in _LEGS for link in _CONTACT_LINKS
        )
        self._actuator_perm = self._build_actuator_permutations(world.fly_lookup)
        self._reset_done = False

    # ------------------------------------------------------------------
    # Environment protocol
    # ------------------------------------------------------------------
    def reset(self, *, seed: int) -> Observation:
        # FlyGym 2.1.0 resets to the compiled neutral keyframe and takes no
        # seed; the spawn layout is fixed at construction, so a repeated
        # reset is bit-identical. Controller/policy seeds are handled by the
        # loop, not here.
        del seed
        self._sim.reset()
        # mj_resetDataKeyframe restores qpos but does not compute forward
        # kinematics, so xpos/xquat would still be zero when the first
        # observation is built.
        mujoco.mj_forward(self._sim.mj_model, self._sim.mj_data)
        self._reset_done = True
        return self._to_observation()

    def step(self, actions: Mapping[str, FlyAction]) -> Observation:
        if not self._reset_done:
            raise RuntimeError("step() called before reset()")
        missing = set(self.fly_names) - set(actions)
        extra = set(actions) - set(self.fly_names)
        if missing or extra:
            raise ValueError(
                f"action keys must match fly_names; missing={sorted(missing)}, "
                f"extra={sorted(extra)}"
            )

        for name in self.fly_names:
            action = actions[name]
            ctrl = np.empty(ACTUATOR_COUNT, dtype=np.float64)
            ctrl[self._actuator_perm[name]] = action.joints
            self._sim.set_actuator_inputs(name, ActuatorType.POSITION, ctrl)
            if self._adhesion_enabled:
                self._sim.set_leg_adhesion_states(
                    name, np.asarray(action.adhesion, dtype=np.float64)
                )

        self._sim.step()

        data = self._sim.mj_data
        if not np.all(np.isfinite(data.qpos)) or not np.all(np.isfinite(data.qvel)):
            raise RuntimeError(f"FlyGym physics diverged at t={self._sim.time:.4f} s")
        return self._to_observation()

    def snapshot(self) -> Snapshot:
        if not self._reset_done:
            raise RuntimeError("snapshot() called before reset()")
        return Snapshot(
            t=float(self._sim.time),
            qpos=np.array(self._sim.mj_data.qpos, copy=True),
            qvel=np.array(self._sim.mj_data.qvel, copy=True),
            obs=self._to_observation(),
        )

    def close(self) -> None:
        self._sim.close()

    # ------------------------------------------------------------------
    # Adapter-specific accessors used by the composition root and viewer
    # ------------------------------------------------------------------
    @property
    def mj_model(self) -> mujoco.MjModel:
        """Compiled model, for the passive viewer."""

        return self._sim.mj_model

    @property
    def mj_data(self) -> mujoco.MjData:
        """Live simulation data, for the passive viewer."""

        return self._sim.mj_data

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _spawn_poses(self) -> tuple[list[tuple[float, float, float]], list[float]]:
        cfg = self._cfg
        n = cfg.flies.n
        source = np.asarray(cfg.world.odor_sources[0], dtype=np.float64)
        rng = np.random.default_rng(cfg.run.seed)

        if cfg.flies.spawn == "circle":
            angles = 2 * np.pi * np.arange(n) / n
            xy = cfg.flies.radius * np.column_stack([np.cos(angles), np.sin(angles)])
        elif cfg.flies.spawn == "line":
            y = (np.arange(n) - (n - 1) / 2.0) * cfg.flies.spacing
            xy = np.column_stack([np.zeros(n), y])
        else:  # random
            r = cfg.flies.radius * np.sqrt(rng.random(n))
            theta = rng.random(n) * 2 * np.pi
            xy = np.column_stack([r * np.cos(theta), r * np.sin(theta)])

        positions = [(float(x), float(y), _SPAWN_Z) for x, y in xy]
        if cfg.flies.heading == "random":
            # Draw after the positions so every spawn mode consumes the stream
            # in a fixed order; the same seed gives the same layout and yaws.
            yaws = [float(yaw) for yaw in rng.random(n) * 2 * np.pi]
        else:
            # Identity orientation faces world +x (ADR-0003, decision 9).
            yaws = [float(np.arctan2(source[1] - y, source[0] - x)) for x, y in xy]
        return positions, yaws

    def _build_actuator_permutations(
        self, flies: Mapping[str, NeuroMechFly]
    ) -> dict[str, np.ndarray]:
        """Map the contract's 6 x 7 joint order onto FlyGym's actuator order.

        FlyGym registers position actuators in ``get_actuated_jointdofs_order``
        order, which lists the coxa DoFs as yaw, pitch, roll. The semantic
        order (pitch, roll, yaw) is part of ``FlyAction``, so every step
        scatters the action through this permutation.
        """

        semantic = [dof for leg in _LEGS for dof in (_jointdof(leg, *spec) for spec in _DOF_SPECS)]
        permutations: dict[str, np.ndarray] = {}
        for name, fly in flies.items():
            order = fly.get_actuated_jointdofs_order(ActuatorType.POSITION)
            lookup = {dof: index for index, dof in enumerate(order)}
            if len(order) != ACTUATOR_COUNT:
                raise RuntimeError(
                    f"{name}: expected {ACTUATOR_COUNT} position actuators, got {len(order)}"
                )
            try:
                permutation = np.array([lookup[dof] for dof in semantic], dtype=np.intp)
            except KeyError as exc:
                raise RuntimeError(f"{name}: actuator order is missing {exc}") from exc
            if sorted(permutation.tolist()) != list(range(ACTUATOR_COUNT)):
                raise RuntimeError(f"{name}: actuator permutation is not a bijection")
            permutations[name] = permutation
        return permutations

    def _to_observation(self) -> Observation:
        flies: list[FlyObservation] = []
        for name in self.fly_names:
            positions = self._sim.get_body_positions(name)
            rotations = self._sim.get_body_rotations(name)
            thorax = self._thorax_index[name]
            contact = self._sim.get_bodysegment_contact_forces(
                name, list(self._contact_segments), ground_only=True
            )
            flies.append(
                FlyObservation(
                    name=name,
                    pos=positions[thorax],
                    quat=rotations[thorax],
                    senses={
                        "odor": self._odor_reading(name, positions, rotations),
                        "contact": contact,
                    },
                )
            )
        return Observation(
            t=float(self._sim.time),
            flies=tuple(flies),
            odor_sources=self._odor_sources,
        )

    def _odor_reading(self, name: str, positions: np.ndarray, rotations: np.ndarray) -> np.ndarray:
        """Legacy inverse-square odor field at the four sensor points."""

        body_index = self._body_index[name]
        points = np.empty((len(_ODOR_SENSORS), 3), dtype=np.float64)
        for sensor_index, (segment, offset) in enumerate(_ODOR_SENSORS):
            body = body_index[segment]
            points[sensor_index] = positions[body] + _quat_rotate(
                rotations[body], np.asarray(offset, dtype=np.float64)
            )
        delta = points[:, np.newaxis, :] - self._odor_sources[np.newaxis, :, :]
        distance_sq = np.einsum("ijk,ijk->ij", delta, delta)
        # Old OdorArena: intensity = sum_sources peak * distance**-2.
        return np.sum(self._peak_intensity[np.newaxis, :] / distance_sq, axis=1)


def _make_fly(name: str, *, enable_adhesion: bool) -> NeuroMechFly:
    """Official 2.1.0 locomotion recipe (see module docstring)."""

    neutral_pose = KinematicPosePreset.NEUTRAL.get_pose_by_axis_order(AxisOrder.YAW_PITCH_ROLL)
    skeleton = Skeleton(
        axis_order=AxisOrder.YAW_PITCH_ROLL,
        joint_preset=JointPreset.LEGS_ONLY,
    )
    fly = NeuroMechFly(name=name)
    fly.colorize()
    joints = fly.add_joints(
        skeleton,
        neutral_pose=neutral_pose,
        stiffness=0.05,
        damping=0.06,
    )
    for jointdof, joint in joints.items():
        if jointdof.child.link in PASSIVE_TARSAL_LINKS:
            # MuJoCo 3.7+ stores stiffness/damping as polynomial
            # coefficient arrays; the linear term is index 0.
            joint.stiffness[0] = 7.5
            joint.damping[0] = 1e-2
    actuated = skeleton.get_actuated_dofs_from_preset(ActuatedDOFPreset.LEGS_ACTIVE_ONLY)
    fly.add_actuators(
        actuated,
        ActuatorType.POSITION,
        neutral_input=neutral_pose,
        kp=45.0,
        forcerange=(-65.0, 65.0),
    )
    if enable_adhesion:
        fly.add_leg_adhesion(gain=40.0)
    return fly


def _jointdof(leg: str, parent_link: str, child_link: str, axis: str) -> JointDOF:
    parent = (
        BodySegment("c_thorax") if parent_link == "thorax" else BodySegment(f"{leg}_{parent_link}")
    )
    return JointDOF(parent, BodySegment(f"{leg}_{child_link}"), RotationAxis(axis))


def _yaw_quaternion(yaw: float) -> tuple[float, float, float, float]:
    return (float(np.cos(yaw / 2.0)), 0.0, 0.0, float(np.sin(yaw / 2.0)))


def _quat_rotate(quat: np.ndarray, vec: np.ndarray) -> np.ndarray:
    """Rotate ``vec`` by a unit ``wxyz`` quaternion."""

    w, x, y, z = quat
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return np.array(
        (
            (1.0 - 2.0 * (yy + zz)) * vec[0] + 2.0 * (xy - wz) * vec[1] + 2.0 * (xz + wy) * vec[2],
            2.0 * (xy + wz) * vec[0] + (1.0 - 2.0 * (xx + zz)) * vec[1] + 2.0 * (yz - wx) * vec[2],
            2.0 * (xz - wy) * vec[0] + 2.0 * (yz + wx) * vec[1] + (1.0 - 2.0 * (xx + yy)) * vec[2],
        ),
        dtype=np.float64,
    )

"""Stable interfaces shared by every layer.

Units are millimetres, grams, and seconds (mm-g-s). Coordinates are +x
forward, +y left, +z up. Quaternions are wxyz.

Arrays inside these frozen dataclasses are copied and marked read-only, so a
consumer cannot accidentally mutate an observation that another component is
still using. Producers should pass plain numpy arrays; the constructors take
care of validation.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

import numpy as np

CONTRACT_VERSION = "0.2.0"

#: Nominal range of one descending-nerve drive. It matches FlyGym's
#: ``HybridTurningNMF.action_space`` (``Box(-0.5, 1.5, shape=(2,))``).
MIN_DN_DRIVE = -0.5
MAX_DN_DRIVE = 1.5

#: Opaque handle owned by a simulation adapter (e.g. a FlyGym model/data pair).
SceneHandle = Any


def _frozen_array(value: Any, shape: tuple[int, ...], name: str) -> np.ndarray:
    arr = np.array(value, dtype=np.float64, copy=True)
    if arr.shape != shape:
        raise ValueError(f"{name} must have shape {shape}, got {arr.shape}")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains NaN or infinity")
    arr.setflags(write=False)
    return arr


def _frozen_int_array(value: Any, shape: tuple[int, ...], name: str) -> np.ndarray:
    arr = np.array(value, dtype=np.int8, copy=True)
    if arr.shape != shape:
        raise ValueError(f"{name} must have shape {shape}, got {arr.shape}")
    if not np.isin(arr, (0, 1)).all():
        raise ValueError(f"{name} must contain only 0 or 1")
    arr.setflags(write=False)
    return arr


@dataclass(frozen=True)
class FlyObservation:
    """One fly's state at a single decision instant.

    Attributes
    ----------
    name:
        Unique fly name, matching the key used in action mappings.
    pos:
        Thorax position in mm, shape ``(3,)``.
    quat:
        Orientation quaternion in wxyz order, shape ``(4,)``.
    odor:
        Four sensor readings ordered ``[LMax, RMax, LAntenna, RAntenna]``,
        shape ``(4,)``. One value per sensor, summed over odor sources.
    contact:
        Contact forces for the configured placements, shape ``(n, 3)``, or
        ``None`` when contact sensing is disabled.
    """

    name: str
    pos: np.ndarray
    quat: np.ndarray
    odor: np.ndarray
    contact: np.ndarray | None = None

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("FlyObservation.name must not be empty")
        object.__setattr__(self, "pos", _frozen_array(self.pos, (3,), "pos"))
        object.__setattr__(self, "quat", _frozen_array(self.quat, (4,), "quat"))
        object.__setattr__(self, "odor", _frozen_array(self.odor, (4,), "odor"))
        if self.contact is not None:
            contact = np.array(self.contact, dtype=np.float64, copy=True)
            if contact.ndim != 2 or contact.shape[1] != 3:
                raise ValueError(f"contact must have shape (n, 3), got {contact.shape}")
            if not np.all(np.isfinite(contact)):
                raise ValueError("contact contains NaN or infinity")
            contact.setflags(write=False)
            object.__setattr__(self, "contact", contact)


@dataclass(frozen=True)
class SteeringCommand:
    """One fly's descending-nerve drive for the left and right sides.

    The values use the same convention as FlyGym's ``HybridTurningNMF``: each
    side's magnitude is ``abs(value)`` and a positive value drives that side
    forward, while a non-positive value reverses its phase progression.

    Attributes
    ----------
    left, right:
        Drive for the left (LF, LM, LH) and right (RF, RM, RH) tripod,
        in ``[MIN_DN_DRIVE, MAX_DN_DRIVE]``.
    """

    left: float
    right: float

    def __post_init__(self) -> None:
        for name in ("left", "right"):
            value = float(getattr(self, name))
            if not math.isfinite(value):
                raise ValueError(f"SteeringCommand.{name} must be finite")
            if not MIN_DN_DRIVE <= value <= MAX_DN_DRIVE:
                raise ValueError(
                    f"SteeringCommand.{name} must be in "
                    f"[{MIN_DN_DRIVE}, {MAX_DN_DRIVE}], got {value}"
                )
            object.__setattr__(self, name, value)


@dataclass(frozen=True)
class FlyAction:
    """Low-level command for one fly.

    Attributes
    ----------
    joints:
        Target joint angles in radians, shape ``(42,)`` in leg-major order
        ``LF, LM, LH, RF, RM, RH`` x ``(Coxa pitch, Coxa roll, Coxa yaw,
        Femur pitch, Femur roll, Tibia pitch, Tarsus1 pitch)``. The adapter
        maps this semantic order onto FlyGym's actuator order.
    adhesion:
        Per-leg adhesion switches, shape ``(6,)`` in the same leg order.
    """

    joints: np.ndarray
    adhesion: np.ndarray

    def __post_init__(self) -> None:
        object.__setattr__(self, "joints", _frozen_array(self.joints, (42,), "joints"))
        object.__setattr__(self, "adhesion", _frozen_int_array(self.adhesion, (6,), "adhesion"))


@dataclass(frozen=True)
class Observation:
    """All flies at one decision instant, plus the world-level context."""

    t: float
    flies: tuple[FlyObservation, ...]
    odor_sources: np.ndarray

    def __post_init__(self) -> None:
        flies = tuple(self.flies)
        if not flies:
            raise ValueError("Observation.flies must not be empty")
        names = [fly.name for fly in flies]
        if len(set(names)) != len(names):
            raise ValueError(f"duplicate fly names: {names}")
        object.__setattr__(self, "flies", flies)

        sources = np.array(self.odor_sources, dtype=np.float64, copy=True)
        if sources.ndim != 2 or sources.shape[1] != 3:
            raise ValueError(f"odor_sources must have shape (n, 3), got {sources.shape}")
        if not np.all(np.isfinite(sources)):
            raise ValueError("odor_sources contains NaN or infinity")
        sources.setflags(write=False)
        object.__setattr__(self, "odor_sources", sources)

    def fly(self, name: str) -> FlyObservation:
        for fly in self.flies:
            if fly.name == name:
                return fly
        raise KeyError(f"unknown fly: {name}")


@dataclass(frozen=True)
class Snapshot:
    """Physics state plus the observation it belongs to."""

    t: float
    qpos: np.ndarray
    qvel: np.ndarray
    obs: Observation

    def __post_init__(self) -> None:
        qpos = np.array(self.qpos, dtype=np.float64, copy=True)
        qvel = np.array(self.qvel, dtype=np.float64, copy=True)
        if qpos.ndim != 1:
            raise ValueError(f"qpos must be 1-D, got shape {qpos.shape}")
        if qvel.ndim != 1:
            raise ValueError(f"qvel must be 1-D, got shape {qvel.shape}")
        if not np.all(np.isfinite(qpos)) or not np.all(np.isfinite(qvel)):
            raise ValueError("qpos/qvel contains NaN or infinity")
        qpos.setflags(write=False)
        qvel.setflags(write=False)
        object.__setattr__(self, "qpos", qpos)
        object.__setattr__(self, "qvel", qvel)


@dataclass(frozen=True)
class RunMeta:
    """Provenance recorded once at the start of a run."""

    run_id: str
    name: str
    seed: int
    config_hash: str
    git_commit: str
    flygym_version: str
    mujoco_version: str
    python_version: str
    started_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))


@runtime_checkable
class Environment(Protocol):
    """Simulation backend. The only layer allowed to import FlyGym/MuJoCo."""

    fly_names: tuple[str, ...]

    def reset(self, *, seed: int) -> Observation: ...

    def step(self, actions: Mapping[str, FlyAction]) -> Observation: ...

    def snapshot(self) -> Snapshot: ...

    def close(self) -> None: ...


@runtime_checkable
class Controller(Protocol):
    """Decides how to move: turns a steering command into joint actions."""

    def reset(self, *, seed: int | None = None) -> None: ...

    def act(
        self,
        obs: FlyObservation,
        command: SteeringCommand | None = None,
    ) -> FlyAction: ...


@runtime_checkable
class SteeringPolicy(Protocol):
    """Decides where to go: maps one fly's observation to left/right DN."""

    def reset(self, *, seed: int | None = None) -> None: ...

    def command(self, obs: FlyObservation) -> SteeringCommand: ...


@runtime_checkable
class Viewer(Protocol):
    """Read-only presentation of snapshots. Never mutates physics."""

    def open(self, scene: SceneHandle) -> None: ...

    def update(self, snapshot: Snapshot, *, paused: bool) -> None: ...

    def close(self) -> None: ...


@runtime_checkable
class Metric(Protocol):
    """Accumulates one scalar or vector result over a run."""

    name: str

    def reset(self) -> None: ...

    def update(self, snapshot: Snapshot) -> None: ...

    def result(self) -> dict[str, float]: ...


@runtime_checkable
class Recorder(Protocol):
    """Persists a run without knowing which backend produced it."""

    def on_start(self, meta: RunMeta) -> None: ...

    def on_step(self, snapshot: Snapshot, actions: Mapping[str, FlyAction]) -> None: ...

    def on_end(self, summary: Mapping[str, float]) -> None: ...


_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def check_contract_version() -> None:
    """Fail fast if the version string was edited into something unparseable."""

    if not _SEMVER.match(CONTRACT_VERSION):
        raise RuntimeError(f"invalid CONTRACT_VERSION: {CONTRACT_VERSION!r}")


__all__ = [
    "CONTRACT_VERSION",
    "MAX_DN_DRIVE",
    "MIN_DN_DRIVE",
    "Controller",
    "Environment",
    "FlyAction",
    "FlyObservation",
    "Metric",
    "Observation",
    "Recorder",
    "RunMeta",
    "SceneHandle",
    "Snapshot",
    "SteeringCommand",
    "SteeringPolicy",
    "Viewer",
    "check_contract_version",
]

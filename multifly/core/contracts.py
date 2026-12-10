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
from types import MappingProxyType
from typing import Any, Protocol, runtime_checkable

import numpy as np

CONTRACT_VERSION = "0.3.0"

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
class SenseSpec:
    """Static metadata for one reading in :attr:`FlyObservation.senses`.

    :data:`SENSE_SPECS` is the single source of truth for shape, dtype, unit,
    coordinate frame, and axis order of every sense.
    """

    key: str
    shape: tuple[int | None, ...]
    dtype: np.dtype
    unit: str
    frame: str
    axis_labels: tuple[tuple[str, ...] | None, ...]
    sample_period_s: float | None = None
    description: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.key, str) or not self.key:
            raise ValueError("SenseSpec.key must be a non-empty string")

        shape: list[int | None] = []
        for size in self.shape:
            if size is None:
                shape.append(None)
                continue
            if isinstance(size, bool) or not isinstance(size, (int, np.integer)) or size <= 0:
                raise ValueError(
                    f"SenseSpec {self.key!r} shape entries must be positive "
                    f"integers or None, got {size!r}"
                )
            shape.append(int(size))
        if not shape:
            raise ValueError(f"SenseSpec {self.key!r} must declare at least one axis")

        dtype = np.dtype(self.dtype)
        if dtype.kind not in "fiu":
            raise ValueError(f"SenseSpec {self.key!r} must use a numeric dtype, got {dtype}")
        if not isinstance(self.unit, str) or not self.unit:
            raise ValueError(f"SenseSpec {self.key!r} must declare a unit")
        if not isinstance(self.frame, str) or not self.frame:
            raise ValueError(f"SenseSpec {self.key!r} must declare a frame")

        if len(self.axis_labels) != len(shape):
            raise ValueError(
                f"SenseSpec {self.key!r} has {len(shape)} axes but "
                f"{len(self.axis_labels)} axis-label entries"
            )
        labels: list[tuple[str, ...] | None] = []
        for axis, (size, axis_labels) in enumerate(zip(shape, self.axis_labels, strict=True)):
            if axis_labels is None:
                labels.append(None)
                continue
            normalized = tuple(axis_labels)
            if any(not isinstance(label, str) for label in normalized):
                raise ValueError(f"SenseSpec {self.key!r} axis {axis} labels must be strings")
            if size is not None and len(normalized) != size:
                raise ValueError(
                    f"SenseSpec {self.key!r} axis {axis} has length {size} but "
                    f"{len(normalized)} labels"
                )
            labels.append(normalized)

        if self.sample_period_s is not None:
            period = float(self.sample_period_s)
            if not math.isfinite(period) or period <= 0.0:
                raise ValueError(
                    f"SenseSpec {self.key!r} sample_period_s must be positive and finite"
                )
            object.__setattr__(self, "sample_period_s", period)
        if not isinstance(self.description, str):
            raise ValueError(f"SenseSpec {self.key!r} description must be a string")

        object.__setattr__(self, "shape", tuple(shape))
        object.__setattr__(self, "dtype", dtype)
        object.__setattr__(self, "axis_labels", tuple(labels))


def _build_sense_specs(specs: tuple[SenseSpec, ...]) -> Mapping[str, SenseSpec]:
    registry: dict[str, SenseSpec] = {}
    for spec in specs:
        if spec.key in registry:
            raise RuntimeError(f"duplicate sense spec: {spec.key!r}")
        registry[spec.key] = spec
    return MappingProxyType(registry)


#: Every sense ``FlyObservation`` accepts. Adding a key is a minor contract
#: bump; changing an existing key's metadata or removing it is breaking.
SENSE_SPECS: Mapping[str, SenseSpec] = _build_sense_specs(
    (
        SenseSpec(
            key="odor",
            shape=(4,),
            dtype=np.dtype(np.float64),
            unit="a.u.",
            frame="sensor",
            axis_labels=(("LMax", "RMax", "LAntenna", "RAntenna"),),
            description="Odor concentration at the four chemosensors, summed over sources.",
        ),
        SenseSpec(
            key="contact",
            shape=(None, 3),
            dtype=np.dtype(np.float64),
            unit="µN",
            frame="world",
            axis_labels=(None, ("x", "y", "z")),
            description=(
                "Ground reaction force per contact segment; the FlyGym adapter "
                "orders 6 legs x (tibia, tarsus1-5)."
            ),
        ),
    )
)


def _shape_matches(actual: tuple[int, ...], expected: tuple[int | None, ...]) -> bool:
    return len(actual) == len(expected) and all(
        size is None or size == actual_size
        for size, actual_size in zip(expected, actual, strict=True)
    )


def _sense_array(value: Any, spec: SenseSpec) -> np.ndarray:
    arr = np.asarray(value)
    converted = arr.dtype != spec.dtype
    if converted:
        arr = arr.astype(spec.dtype, copy=True)
    if not _shape_matches(arr.shape, spec.shape):
        raise ValueError(f"senses[{spec.key!r}] must have shape {spec.shape}, got {arr.shape}")
    if spec.dtype.kind == "f" and not np.all(np.isfinite(arr)):
        raise ValueError(f"senses[{spec.key!r}] contains NaN or infinity")
    if arr.flags.writeable:
        if not converted:
            arr = arr.copy()
        arr.setflags(write=False)
    return arr


def _frozen_senses(value: Any) -> Mapping[str, np.ndarray]:
    if not isinstance(value, Mapping):
        raise ValueError("senses must be a mapping from sense key to array")
    frozen: dict[str, np.ndarray] = {}
    for key, reading in value.items():
        if not isinstance(key, str):
            raise ValueError(f"sense keys must be strings, got {type(key).__name__}")
        spec = SENSE_SPECS.get(key)
        if spec is None:
            known = ", ".join(sorted(SENSE_SPECS))
            raise ValueError(f"unknown sense {key!r}; known senses: {known}")
        frozen[key] = _sense_array(reading, spec)
    return MappingProxyType(frozen)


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
    senses:
        Sensory readings keyed by :data:`SENSE_SPECS`. An absent key means
        the sense is disabled. Shape, dtype, unit, frame, and axis order of
        every value are fixed by its :class:`SenseSpec`.
    """

    name: str
    pos: np.ndarray
    quat: np.ndarray
    senses: Mapping[str, np.ndarray]

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("FlyObservation.name must not be empty")
        object.__setattr__(self, "pos", _frozen_array(self.pos, (3,), "pos"))
        object.__setattr__(self, "quat", _frozen_array(self.quat, (4,), "quat"))
        object.__setattr__(self, "senses", _frozen_senses(self.senses))

    def sense(self, key: str) -> np.ndarray:
        """Return one sense, or raise ``KeyError`` naming the available keys."""

        try:
            return self.senses[key]
        except KeyError:
            available = ", ".join(sorted(self.senses)) or "<none>"
            raise KeyError(
                f"sense {key!r} is not available; available senses: {available}"
            ) from None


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
    "SENSE_SPECS",
    "Controller",
    "Environment",
    "FlyAction",
    "FlyObservation",
    "Metric",
    "Observation",
    "Recorder",
    "RunMeta",
    "SceneHandle",
    "SenseSpec",
    "Snapshot",
    "SteeringCommand",
    "SteeringPolicy",
    "Viewer",
    "check_contract_version",
]

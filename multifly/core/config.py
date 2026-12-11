"""Typed, strict configuration loaded from YAML.

``extra="forbid"`` is deliberate: a typo in a config file must fail loudly
instead of silently falling back to a default. The schema mirrors
``docs/data_format.md`` and is versioned together with the contracts.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from multifly.core.contracts import MAX_DN_DRIVE, MIN_DN_DRIVE, SENSE_SPECS

#: Run names become directory names under ``runs/``.
_RUN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")

#: Physical timestep used by the frozen FlyGym model. Changing it is an ADR.
SIM_TIMESTEP = 1e-4


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class RunSection(_Section):
    name: str = Field(default="demo", max_length=64)
    duration: float = Field(default=5.0, gt=0)
    seed: int = Field(default=0, ge=0)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        if not _RUN_NAME.fullmatch(value):
            raise ValueError(
                "run.name must start with a letter or digit and contain only "
                "letters, digits, '_', '.', or '-' (it becomes a directory name)"
            )
        return value


class WorldSection(_Section):
    arena: Literal["odor"] = "odor"
    odor_sources: list[tuple[float, float, float]] = Field(
        default_factory=lambda: [(25.0, 0.0, 1.5)]
    )
    peak_intensity: list[list[float]] = Field(default_factory=lambda: [[1.0]])
    inter_fly_collision: bool = False

    @model_validator(mode="after")
    def _check_sources(self) -> WorldSection:
        if not self.odor_sources:
            raise ValueError("world.odor_sources must not be empty")
        if len(self.odor_sources) != len(self.peak_intensity):
            raise ValueError(
                "world.odor_sources and world.peak_intensity must have the same length"
            )
        widths = {len(row) for row in self.peak_intensity}
        if len(widths) != 1 or 0 in widths:
            raise ValueError("every world.peak_intensity row must have the same non-zero length")
        return self


class FliesSection(_Section):
    # 1 is allowed for smoke tests; the design target is 2-4.
    n: int = Field(default=2, ge=1, le=4)
    spawn: Literal["line", "circle", "random"] = "circle"
    #: ``source`` aims every fly at the first odor source; ``random`` draws a
    #: uniform yaw in ``[0, 2*pi)`` from ``run.seed``.
    heading: Literal["source", "random"] = "source"
    radius: float = Field(default=10.0, gt=0)
    spacing: float = Field(default=5.0, gt=0)
    enable_adhesion: bool = True


class ControllerSection(_Section):
    type: Literal["straight", "turning"] = "straight"
    decision_interval: float = Field(default=0.05, gt=0)

    @model_validator(mode="after")
    def _check_interval(self) -> ControllerSection:
        steps = self.decision_interval / SIM_TIMESTEP
        if abs(steps - round(steps)) > 1e-9:
            raise ValueError(
                f"controller.decision_interval must be an integer multiple of {SIM_TIMESTEP:g} s"
            )
        if round(steps) < 1:
            raise ValueError("controller.decision_interval is shorter than one physics step")
        return self

    @property
    def decision_steps(self) -> int:
        """``decision_interval`` in fixed physics steps."""

        return int(round(self.decision_interval / SIM_TIMESTEP))


class SteeringSection(_Section):
    """Where each fly wants to go, and how often that is decided.

    ``commands`` is ordered by fly index and only used by ``scripted``;
    ``attractive_gain`` / ``aversive_gain`` are only used by ``odor_taxis``.
    """

    type: Literal["none", "scripted", "odor_taxis"] = "none"
    commands: list[tuple[float, float]] = Field(default_factory=list)
    attractive_gain: float = -500.0
    aversive_gain: float = 80.0

    @model_validator(mode="after")
    def _check_commands(self) -> SteeringSection:
        if self.type != "scripted" and self.commands:
            raise ValueError("steering.commands is only used when steering.type='scripted'")
        for fly_index, (left, right) in enumerate(self.commands):
            for name, value in (("left", left), ("right", right)):
                if not math.isfinite(value) or not MIN_DN_DRIVE <= value <= MAX_DN_DRIVE:
                    raise ValueError(
                        f"steering.commands[{fly_index}].{name} must be in "
                        f"[{MIN_DN_DRIVE}, {MAX_DN_DRIVE}], got {value}"
                    )
        return self


class ViewerSection(_Section):
    enabled: bool = True
    mode: Literal["live", "replay", "off"] = "live"
    sync_every: int = Field(default=5, ge=1)
    follow_fly: int = Field(default=-1, ge=-1)
    overlay: list[Literal["odor", "dn"]] = Field(default_factory=list)


class LoggingSection(_Section):
    enabled: bool = True
    interval: float = Field(default=0.05, gt=0)
    video: bool = False
    states_every: int = Field(default=10, ge=1)
    #: Sense keys copied into ``flies.jsonl``. Keep high-dimensional readings
    #: (``contact``, future ``vision``) out unless a run really needs them.
    senses: list[str] = Field(default_factory=lambda: ["odor"])

    @model_validator(mode="after")
    def _check_interval_and_senses(self) -> LoggingSection:
        steps = self.interval / SIM_TIMESTEP
        if abs(steps - round(steps)) > 1e-9:
            raise ValueError(f"logging.interval must be an integer multiple of {SIM_TIMESTEP:g} s")
        if round(steps) < 1:
            raise ValueError("logging.interval is shorter than one physics step")
        interval_steps = int(round(steps))
        states_every = int(self.states_every)
        if max(interval_steps, states_every) % min(interval_steps, states_every) != 0:
            raise ValueError(
                "logging.states_every and logging.interval_steps must divide "
                f"one another; got states_every={states_every}, "
                f"interval_steps={interval_steps}"
            )
        unknown = [key for key in self.senses if key not in SENSE_SPECS]
        if unknown:
            raise ValueError(
                f"logging.senses contains unknown keys {unknown}; "
                f"known senses: {sorted(SENSE_SPECS)}"
            )
        if len(set(self.senses)) != len(self.senses):
            raise ValueError("logging.senses must not contain duplicate keys")
        return self

    @property
    def interval_steps(self) -> int:
        """``interval`` in fixed physics steps."""

        return int(round(self.interval / SIM_TIMESTEP))


class MetricsSection(_Section):
    #: Horizontal distance to the nearest odor source that counts as arrival.
    success_radius: float = Field(default=2.0, gt=0)


class Config(_Section):
    run: RunSection = Field(default_factory=RunSection)
    world: WorldSection = Field(default_factory=WorldSection)
    flies: FliesSection = Field(default_factory=FliesSection)
    controller: ControllerSection = Field(default_factory=ControllerSection)
    steering: SteeringSection = Field(default_factory=SteeringSection)
    viewer: ViewerSection = Field(default_factory=ViewerSection)
    logging: LoggingSection = Field(default_factory=LoggingSection)
    metrics: MetricsSection = Field(default_factory=MetricsSection)

    @model_validator(mode="after")
    def _check_cross_references(self) -> Config:
        if self.viewer.follow_fly >= self.flies.n:
            raise ValueError(
                f"viewer.follow_fly={self.viewer.follow_fly} but only {self.flies.n} flies exist"
            )
        if self.steering.type != "none" and self.controller.type != "turning":
            raise ValueError(
                f"steering.type={self.steering.type!r} requires controller.type='turning'; "
                "the straight controller ignores steering commands"
            )
        if self.steering.type == "scripted" and len(self.steering.commands) != self.flies.n:
            raise ValueError(
                f"steering.commands has {len(self.steering.commands)} entries "
                f"but flies.n={self.flies.n}"
            )
        return self

    @classmethod
    def from_yaml(cls, path: str | Path) -> Config:
        with Path(path).open("r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise ValueError(f"{path}: top-level YAML value must be a mapping")
        return cls.model_validate(raw)

    def to_yaml(self, path: str | Path) -> None:
        Path(path).write_text(
            yaml.safe_dump(
                self.model_dump(mode="json"),
                allow_unicode=True,
                sort_keys=False,
            ),
            encoding="utf-8",
        )

    def fingerprint(self) -> str:
        """Stable hash of the effective config, for run manifests."""

        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_config(path: str | Path) -> Config:
    return Config.from_yaml(path)


__all__ = [
    "SIM_TIMESTEP",
    "Config",
    "ControllerSection",
    "FliesSection",
    "LoggingSection",
    "MetricsSection",
    "RunSection",
    "SteeringSection",
    "ViewerSection",
    "WorldSection",
    "load_config",
]

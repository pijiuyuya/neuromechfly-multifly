"""Write one run directory: manifest, per-fly JSONL, events and states.

The recorder follows the :class:`~multifly.core.contracts.Recorder`
protocol. It is backend-agnostic: everything it needs arrives through
``Snapshot`` values, so it runs in the pure-Python test suite.

Layout (see ``docs/data_format.md``)::

    runs/20261210_1430_m0_demo/
      config.yaml
      env.json
      flies.jsonl
      events.jsonl
      states.npz
      summary.json

``flies.jsonl`` samples at ``logging.interval``; velocities are finite
differences between consecutive samples. ``states.npz`` stores every
``logging.states_every`` physics steps for replay.
"""

from __future__ import annotations

import importlib.metadata
import json
import math
import platform
import subprocess
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from multifly.core.config import SIM_TIMESTEP, Config
from multifly.core.contracts import (
    FlyAction,
    FlyObservation,
    RunMeta,
    Snapshot,
    SteeringCommand,
    SteeringPolicy,
)
from multifly.core.loop import derive_module_seeds

_FORMAT_VERSION = 1


class CommandLog:
    """Last steering command per fly, shared with :class:`RecordingSteeringPolicy`."""

    def __init__(self) -> None:
        self._last: dict[str, tuple[float, float]] = {}

    def record(self, name: str, command: SteeringCommand) -> None:
        self._last[name] = (float(command.left), float(command.right))

    def last(self, name: str, default: tuple[float, float] = (1.0, 1.0)) -> tuple[float, float]:
        return self._last.get(name, default)


class RecordingSteeringPolicy:
    """Delegating steering policy that remembers the last command per fly."""

    def __init__(self, policy: SteeringPolicy, log: CommandLog) -> None:
        self._policy = policy
        self._log = log

    def reset(self, *, seed: int | None = None) -> None:
        self._policy.reset(seed=seed)

    def command(self, obs: FlyObservation) -> SteeringCommand:
        command = self._policy.command(obs)
        self._log.record(obs.name, command)
        return command


def make_run_dir(root: str | Path, name: str, *, now: datetime | None = None) -> Path:
    """Create ``<root>/<yyyymmdd_HHMM>_<name>``, adding ``-2``, ``-3`` on collision."""

    if not name or Path(name).name != name or name in {".", ".."}:
        raise ValueError(f"invalid run name: {name!r}")
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M")
    base = f"{stamp}_{name}"
    root = Path(root)
    candidate = root / base
    suffix = 2
    while candidate.exists():
        candidate = root / f"{base}-{suffix}"
        suffix += 1
    candidate.mkdir(parents=True)
    return candidate


def make_run_meta(cfg: Config, *, seed: int, run_dir: Path) -> RunMeta:
    """Collect provenance once, without importing FlyGym or MuJoCo."""

    return RunMeta(
        run_id=run_dir.name,
        name=cfg.run.name,
        seed=seed,
        config_hash=f"sha256:{cfg.fingerprint()}",
        git_commit=_git_commit(),
        flygym_version=_package_version("flygym"),
        mujoco_version=_package_version("mujoco"),
        python_version=platform.python_version(),
    )


class JsonlNpzRecorder:
    """Recorder for ``flies.jsonl``, ``events.jsonl``, ``states.npz`` and ``summary.json``."""

    def __init__(
        self,
        run_dir: str | Path,
        cfg: Config,
        *,
        fly_names: Sequence[str],
        command_log: CommandLog | None = None,
    ) -> None:
        self._run_dir = Path(run_dir)
        self._cfg = cfg
        self._fly_names = tuple(fly_names)
        if not self._fly_names:
            raise ValueError("fly_names must not be empty")
        self._command_log = command_log
        self._interval = float(cfg.logging.interval)
        self._states_every = int(cfg.logging.states_every)
        self._sense_keys = tuple(cfg.logging.senses)

        self._started = False
        self._closed = False
        self._summary_written = False
        self._states_written = False
        self._flies_file = None
        self._events_file = None

        self._last_t = 0.0
        self._next_log_t = self._interval
        self._states_t: list[float] = []
        self._states_qpos: list[np.ndarray] = []
        self._states_qvel: list[np.ndarray] = []
        self._previous_log: dict[str, tuple[float, np.ndarray]] = {}

    @property
    def started(self) -> bool:
        return self._started

    def on_start(self, meta: RunMeta) -> None:
        if self._started:
            raise RuntimeError("JsonlNpzRecorder.on_start called twice")
        self._started = True
        self._run_dir.mkdir(parents=True, exist_ok=True)
        self._cfg.to_yaml(self._run_dir / "config.yaml")

        manifest = {
            "format_version": _FORMAT_VERSION,
            "run_id": meta.run_id,
            "name": meta.name,
            "seed": meta.seed,
            "derived_seeds": derive_module_seeds(meta.seed, self._fly_names),
            "config_hash": meta.config_hash,
            "git_commit": meta.git_commit,
            "flygym_version": meta.flygym_version,
            "mujoco_version": meta.mujoco_version,
            "python_version": meta.python_version,
            "platform": platform.platform(terse=True),
            "started_at": meta.started_at,
        }
        (self._run_dir / "env.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        self._flies_file = (self._run_dir / "flies.jsonl").open("w", encoding="utf-8", buffering=1)
        self._events_file = (self._run_dir / "events.jsonl").open(
            "w", encoding="utf-8", buffering=1
        )
        self.log_event("run_start", {"name": meta.name, "seed": meta.seed})

    def on_step(
        self,
        snapshot: Snapshot,
        actions: Mapping[str, FlyAction],
    ) -> None:
        del actions  # Actions are not part of the M3 record.
        self._require_open()
        self._last_t = float(snapshot.t)
        step = int(round(self._last_t / SIM_TIMESTEP))
        if step % self._states_every == 0:
            self._states_t.append(self._last_t)
            self._states_qpos.append(np.array(snapshot.qpos, dtype=np.float64, copy=True))
            self._states_qvel.append(np.array(snapshot.qvel, dtype=np.float64, copy=True))

        if self._last_t + 1e-12 >= self._next_log_t:
            for fly in snapshot.obs.flies:
                self._write_fly_line(snapshot, fly)
            while self._next_log_t <= self._last_t + 1e-12:
                self._next_log_t += self._interval

    def on_end(self, summary: Mapping[str, float]) -> None:
        self._require_open()
        if self._summary_written:
            raise RuntimeError("JsonlNpzRecorder.on_end called twice")
        payload: dict[str, object] = {
            "format_version": _FORMAT_VERSION,
            "duration": self._last_t,
            "n_flies": len(self._fly_names),
        }
        for key, value in summary.items():
            number = float(value)
            payload[key] = number if math.isfinite(number) else None
        (self._run_dir / "summary.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        self._summary_written = True

    def log_event(self, event: str, payload: Mapping[str, object] | None = None) -> None:
        if not self._started:
            raise RuntimeError("log_event called before on_start")
        if self._events_file is None or self._events_file.closed:
            raise RuntimeError("log_event called after close")
        record = {
            "t": self._last_t,
            "t_wall": datetime.now(UTC).isoformat(timespec="seconds"),
            "event": event,
            "payload": dict(payload or {}),
        }
        self._events_file.write(json.dumps(record, ensure_ascii=False) + "\n")

    def close(self) -> None:
        """Write ``states.npz`` if needed, then close the text files.

        Safe to call twice. ``on_end`` normally runs first; if the loop
        raised, ``close`` still preserves whatever states were collected.
        """

        if self._closed:
            return
        self._closed = True
        if self._started:
            if not self._states_written:
                self._write_states()
            try:
                self.log_event("run_end", {"states": len(self._states_t)})
            except RuntimeError:
                pass
        for handle in (self._flies_file, self._events_file):
            if handle is not None and not handle.closed:
                handle.close()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _require_open(self) -> None:
        if not self._started:
            raise RuntimeError("recorder has not been started")
        if self._closed:
            raise RuntimeError("recorder is closed")

    def _write_fly_line(self, snapshot: Snapshot, fly: FlyObservation) -> None:
        assert self._flies_file is not None
        t = float(snapshot.t)
        position = np.asarray(fly.pos, dtype=np.float64)
        previous = self._previous_log.get(fly.name)
        if previous is None:
            velocity = np.zeros(3, dtype=np.float64)
        else:
            previous_t, previous_position = previous
            dt = t - previous_t
            velocity = (
                (position - previous_position) / dt if dt > 0.0 else np.zeros(3, dtype=np.float64)
            )
        self._previous_log[fly.name] = (t, position.copy())

        sources = np.asarray(snapshot.obs.odor_sources, dtype=np.float64)
        distance = (
            float(
                np.min(
                    np.hypot(
                        sources[:, 0] - position[0],
                        sources[:, 1] - position[1],
                    )
                )
            )
            if len(sources)
            else None
        )
        senses = {
            key: np.asarray(fly.senses[key]).tolist()
            for key in self._sense_keys
            if key in fly.senses
        }
        dn = self._command_log.last(fly.name) if self._command_log is not None else (1.0, 1.0)
        record = {
            "t": t,
            "fly": fly.name,
            "pos": position.tolist(),
            "vel": velocity.tolist(),
            "heading": _heading(fly.quat),
            "senses": senses,
            "dn": [float(dn[0]), float(dn[1])],
            "dist": distance,
        }
        self._flies_file.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")

    def _write_states(self) -> None:
        qpos = (
            np.stack(self._states_qpos) if self._states_qpos else np.empty((0, 0), dtype=np.float64)
        )
        qvel = (
            np.stack(self._states_qvel) if self._states_qvel else np.empty((0, 0), dtype=np.float64)
        )
        np.savez_compressed(
            self._run_dir / "states.npz",
            t=np.asarray(self._states_t, dtype=np.float64),
            qpos=qpos,
            qvel=qvel,
        )
        self._states_written = True


def load_states(path: str | Path) -> dict[str, np.ndarray]:
    """Load ``states.npz`` and validate the arrays the replay viewer needs."""

    with np.load(Path(path)) as data:
        try:
            t = np.array(data["t"], dtype=np.float64)
            qpos = np.array(data["qpos"], dtype=np.float64)
            qvel = np.array(data["qvel"], dtype=np.float64)
        except KeyError as exc:
            raise ValueError(f"{path}: missing states key {exc}") from exc
    if t.ndim != 1 or len(t) == 0:
        raise ValueError(f"{path}: 't' must be a non-empty 1-D array, got {t.shape}")
    if qpos.ndim != 2 or qpos.shape[0] != len(t):
        raise ValueError(f"{path}: 'qpos' must have shape (n_samples, nq), got {qpos.shape}")
    if qvel.ndim != 2 or qvel.shape[0] != len(t):
        raise ValueError(f"{path}: 'qvel' must have shape (n_samples, nv), got {qvel.shape}")
    if not np.all(np.isfinite(t)) or not np.all(np.isfinite(qpos)) or not np.all(np.isfinite(qvel)):
        raise ValueError(f"{path}: states contain NaN or infinity")
    return {"t": t, "qpos": qpos, "qvel": qvel}


def _heading(quat: np.ndarray) -> float:
    """Yaw angle in radians from a wxyz quaternion."""

    w, x, y, z = quat
    return float(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _package_version(package: str) -> str:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _git_commit() -> str:
    root = Path(__file__).resolve().parents[2]
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if head.returncode != 0:
            return "unknown"
        commit = head.stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        dirty = "-dirty" if status.stdout.strip() else ""
        return f"{commit}{dirty}"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


__all__ = [
    "CommandLog",
    "JsonlNpzRecorder",
    "RecordingSteeringPolicy",
    "load_states",
    "make_run_dir",
    "make_run_meta",
]

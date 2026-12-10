from __future__ import annotations

import json
import math
from datetime import datetime

import numpy as np
import pytest

from multifly.core.config import Config
from multifly.core.contracts import (
    FlyObservation,
    Observation,
    RunMeta,
    Snapshot,
    SteeringCommand,
)
from multifly.core.loop import derive_module_seeds
from multifly.records.jsonl_npz import (
    CommandLog,
    JsonlNpzRecorder,
    RecordingSteeringPolicy,
    load_states,
    make_run_dir,
    make_run_meta,
)

SOURCES = np.array([[25.0, 0.0, 1.5]], dtype=np.float64)


def make_config(**logging: object) -> Config:
    return Config.model_validate(
        {
            "flies": {"n": 2},
            "logging": {"interval": 0.05, "states_every": 10, **logging},
        }
    )


def make_meta(seed: int = 3) -> RunMeta:
    return RunMeta(
        run_id="20261210_1430_test",
        name="test",
        seed=seed,
        config_hash="sha256:abc",
        git_commit="deadbeef",
        flygym_version="2.1.0",
        mujoco_version="3.9.0",
        python_version="3.12.16",
    )


def make_snapshot(
    t: float,
    positions: dict[str, tuple[float, float, float]],
    *,
    quats: dict[str, np.ndarray] | None = None,
    senses: dict[str, dict[str, np.ndarray]] | None = None,
) -> Snapshot:
    quats = quats or {}
    senses = senses or {}
    flies = tuple(
        FlyObservation(
            name=name,
            pos=np.array(position, dtype=np.float64),
            quat=quats.get(name, np.array([1.0, 0.0, 0.0, 0.0])),
            senses=senses.get(name, {"odor": np.zeros(4)}),
        )
        for name, position in positions.items()
    )
    return Snapshot(
        t=t,
        qpos=np.zeros(7),
        qvel=np.zeros(6),
        obs=Observation(t=t, flies=flies, odor_sources=SOURCES),
    )


def read_jsonl(path) -> list[dict]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


class DelegatingPolicy:
    def __init__(self) -> None:
        self.resets: list[int | None] = []
        self.calls = 0

    def reset(self, *, seed: int | None = None) -> None:
        self.resets.append(seed)

    def command(self, obs: FlyObservation) -> SteeringCommand:
        del obs
        self.calls += 1
        return SteeringCommand(left=0.5, right=1.5)


def test_make_run_dir_adds_collision_suffixes(tmp_path) -> None:
    now = datetime(2026, 12, 10, 14, 30)

    first = make_run_dir(tmp_path, "demo", now=now)
    second = make_run_dir(tmp_path, "demo", now=now)
    third = make_run_dir(tmp_path, "demo", now=now)

    assert first.name == "20261210_1430_demo"
    assert second.name == "20261210_1430_demo-2"
    assert third.name == "20261210_1430_demo-3"
    assert first.is_dir()


def test_make_run_dir_rejects_path_like_names(tmp_path) -> None:
    with pytest.raises(ValueError, match="invalid run name"):
        make_run_dir(tmp_path, "nested/demo")


def test_make_run_meta_records_provenance(tmp_path) -> None:
    cfg = make_config()
    cfg.run.name = "provenance"
    run_dir = tmp_path / "20261210_1430_provenance"

    meta = make_run_meta(cfg, seed=5, run_dir=run_dir)

    assert meta.run_id == run_dir.name
    assert meta.name == "provenance"
    assert meta.seed == 5
    assert meta.config_hash == f"sha256:{cfg.fingerprint()}"
    assert meta.git_commit
    assert meta.python_version.startswith("3.")


def test_command_log_keeps_the_last_command_per_fly() -> None:
    log = CommandLog()
    assert log.last("fly0") == (1.0, 1.0)

    log.record("fly0", SteeringCommand(left=0.2, right=0.9))
    log.record("fly0", SteeringCommand(left=0.7, right=0.1))

    assert log.last("fly0") == pytest.approx((0.7, 0.1))
    assert log.last("fly1", default=(0.0, 0.0)) == (0.0, 0.0)


def test_recording_policy_delegates_and_logs() -> None:
    policy = DelegatingPolicy()
    log = CommandLog()
    wrapped = RecordingSteeringPolicy(policy, log)
    obs = make_snapshot(0.0, {"fly0": (0.0, 0.0, 0.0)}).obs.fly("fly0")

    wrapped.reset(seed=9)
    command = wrapped.command(obs)

    assert policy.resets == [9]
    assert policy.calls == 1
    assert command == SteeringCommand(left=0.5, right=1.5)
    assert log.last("fly0") == pytest.approx((0.5, 1.5))


def test_recorder_writes_a_complete_run_directory(tmp_path) -> None:
    cfg = make_config()
    log = CommandLog()
    log.record("fly0", SteeringCommand(left=0.8, right=1.2))
    recorder = JsonlNpzRecorder(tmp_path, cfg, fly_names=("fly0", "fly1"), command_log=log)

    recorder.on_start(make_meta())
    recorder.on_step(
        make_snapshot(
            0.05,
            {"fly0": (0.0, 0.0, 0.3), "fly1": (1.0, 0.0, 0.3)},
        ),
        {},
    )
    recorder.on_step(
        make_snapshot(
            0.10,
            {"fly0": (0.5, 0.0, 0.3), "fly1": (1.0, 0.0, 0.3)},
        ),
        {},
    )
    recorder.on_end({"success_rate": 1.0, "time_to_source.fly1": math.nan})
    recorder.close()

    for name in (
        "config.yaml",
        "env.json",
        "flies.jsonl",
        "events.jsonl",
        "states.npz",
        "summary.json",
    ):
        assert (tmp_path / name).is_file(), name

    manifest = json.loads((tmp_path / "env.json").read_text(encoding="utf-8"))
    assert manifest["run_id"] == "20261210_1430_test"
    assert manifest["seed"] == 3
    assert manifest["derived_seeds"] == derive_module_seeds(3, ("fly0", "fly1"))
    assert manifest["config_hash"] == "sha256:abc"
    assert Config.from_yaml(tmp_path / "config.yaml") == cfg

    rows = read_jsonl(tmp_path / "flies.jsonl")
    assert [row["fly"] for row in rows] == ["fly0", "fly1", "fly0", "fly1"]

    first = rows[0]
    assert first["t"] == pytest.approx(0.05)
    assert first["pos"] == pytest.approx([0.0, 0.0, 0.3])
    assert first["vel"] == pytest.approx([0.0, 0.0, 0.0])
    assert first["heading"] == pytest.approx(0.0)
    assert first["senses"] == {"odor": [0.0, 0.0, 0.0, 0.0]}
    assert first["dn"] == pytest.approx([0.8, 1.2])
    assert first["dist"] == pytest.approx(25.0)
    assert rows[1]["dn"] == pytest.approx([1.0, 1.0])
    assert rows[2]["vel"] == pytest.approx([10.0, 0.0, 0.0])

    states = np.load(tmp_path / "states.npz")
    np.testing.assert_allclose(states["t"], [0.05, 0.10])
    assert states["qpos"].shape == (2, 7)
    assert states["qvel"].shape == (2, 6)

    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["format_version"] == 1
    assert summary["duration"] == pytest.approx(0.1)
    assert summary["n_flies"] == 2
    assert summary["success_rate"] == pytest.approx(1.0)
    assert summary["time_to_source.fly1"] is None

    events = read_jsonl(tmp_path / "events.jsonl")
    assert [event["event"] for event in events] == ["run_start", "run_end"]
    assert events[0]["payload"] == {"name": "test", "seed": 3}
    assert events[-1]["payload"] == {"states": 2}


def test_states_are_sampled_at_the_configured_cadence(tmp_path) -> None:
    cfg = make_config(states_every=100)
    recorder = JsonlNpzRecorder(tmp_path, cfg, fly_names=("fly0",))
    recorder.on_start(make_meta())
    recorder.on_step(make_snapshot(0.001, {"fly0": (0.0, 0.0, 0.0)}), {})
    recorder.on_step(make_snapshot(0.010, {"fly0": (0.0, 0.0, 0.0)}), {})
    recorder.close()

    states = np.load(tmp_path / "states.npz")
    np.testing.assert_allclose(states["t"], [0.010])


def test_senses_follow_the_configured_subset(tmp_path) -> None:
    cfg = make_config(senses=["odor"])
    recorder = JsonlNpzRecorder(tmp_path, cfg, fly_names=("fly0",))
    senses = {"odor": np.ones(4), "contact": np.zeros((36, 3))}
    recorder.on_start(make_meta())
    recorder.on_step(
        make_snapshot(
            0.05,
            {"fly0": (0.0, 0.0, 0.0)},
            senses={"fly0": senses},
        ),
        {},
    )
    recorder.close()

    assert read_jsonl(tmp_path / "flies.jsonl")[0]["senses"] == {"odor": [1.0, 1.0, 1.0, 1.0]}


def test_contact_can_be_requested_explicitly(tmp_path) -> None:
    cfg = make_config(senses=["odor", "contact"])
    recorder = JsonlNpzRecorder(tmp_path, cfg, fly_names=("fly0",))
    senses = {"odor": np.ones(4), "contact": np.zeros((2, 3))}
    recorder.on_start(make_meta())
    recorder.on_step(
        make_snapshot(0.05, {"fly0": (0.0, 0.0, 0.0)}, senses={"fly0": senses}),
        {},
    )
    recorder.close()

    assert "contact" in read_jsonl(tmp_path / "flies.jsonl")[0]["senses"]


def test_heading_is_the_yaw_angle(tmp_path) -> None:
    cfg = make_config()
    recorder = JsonlNpzRecorder(tmp_path, cfg, fly_names=("fly0",))
    half = np.pi / 4.0
    quat = np.array([np.cos(half), 0.0, 0.0, np.sin(half)])
    recorder.on_start(make_meta())
    recorder.on_step(
        make_snapshot(0.05, {"fly0": (0.0, 0.0, 0.0)}, quats={"fly0": quat}),
        {},
    )
    recorder.close()

    assert read_jsonl(tmp_path / "flies.jsonl")[0]["heading"] == pytest.approx(np.pi / 2)


def test_close_without_on_end_keeps_states_and_events(tmp_path) -> None:
    recorder = JsonlNpzRecorder(tmp_path, make_config(), fly_names=("fly0",))
    recorder.on_start(make_meta())
    recorder.on_step(make_snapshot(0.05, {"fly0": (0.0, 0.0, 0.0)}), {})
    recorder.close()

    assert (tmp_path / "states.npz").is_file()
    assert not (tmp_path / "summary.json").exists()
    assert read_jsonl(tmp_path / "events.jsonl")[-1]["event"] == "run_end"


def test_close_is_idempotent(tmp_path) -> None:
    recorder = JsonlNpzRecorder(tmp_path, make_config(), fly_names=("fly0",))
    recorder.on_start(make_meta())
    recorder.close()
    recorder.close()

    assert recorder.started
    assert (tmp_path / "states.npz").is_file()


def test_start_and_end_cannot_run_twice(tmp_path) -> None:
    recorder = JsonlNpzRecorder(tmp_path, make_config(), fly_names=("fly0",))
    recorder.on_start(make_meta())
    with pytest.raises(RuntimeError, match="on_start"):
        recorder.on_start(make_meta())

    recorder.on_end({})
    with pytest.raises(RuntimeError, match="on_end"):
        recorder.on_end({})
    recorder.close()


def test_log_event_requires_a_started_recorder(tmp_path) -> None:
    recorder = JsonlNpzRecorder(tmp_path, make_config(), fly_names=("fly0",))
    with pytest.raises(RuntimeError, match="before on_start"):
        recorder.log_event("boom")


def test_recorder_requires_at_least_one_fly(tmp_path) -> None:
    with pytest.raises(ValueError, match="fly_names"):
        JsonlNpzRecorder(tmp_path, make_config(), fly_names=())


def test_load_states_round_trips_and_validates(tmp_path) -> None:
    path = tmp_path / "states.npz"
    np.savez_compressed(
        path,
        t=np.array([0.0, 0.1]),
        qpos=np.zeros((2, 7)),
        qvel=np.zeros((2, 6)),
    )
    states = load_states(path)
    np.testing.assert_allclose(states["t"], [0.0, 0.1])

    np.savez_compressed(path, t=np.array([]), qpos=np.zeros((0, 7)), qvel=np.zeros((0, 6)))
    with pytest.raises(ValueError, match="non-empty"):
        load_states(path)

    np.savez_compressed(path, t=np.array([0.0]), qpos=np.zeros((2, 7)), qvel=np.zeros((2, 6)))
    with pytest.raises(ValueError, match="qpos"):
        load_states(path)

    np.savez_compressed(path, t=np.array([0.0]), qpos=np.zeros((1, 7)), qvel=np.zeros((1, 6)))
    data = dict(np.load(path))
    data["t"] = np.array([np.nan])
    np.savez_compressed(path, **data)
    with pytest.raises(ValueError, match="NaN"):
        load_states(path)

"""M3 end-to-end: a short real-physics run writes a complete run directory.

The scripted two-fly config keeps the physics deterministic and cheap; the
point of this test is the recording pipeline, not locomotion.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from multifly.core.config import SIM_TIMESTEP, Config, load_config
from multifly.core.loop import Loop, derive_module_seeds
from multifly.metrics.basic import BasicMetrics
from multifly.records.jsonl_npz import (
    CommandLog,
    JsonlNpzRecorder,
    RecordingSteeringPolicy,
    load_states,
    make_run_meta,
)
from multifly.viewers.replay import ReplayViewer

pytestmark = [pytest.mark.slow, pytest.mark.sim]

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / "configs" / "m1_turning_n2.yaml"
DURATION = 0.05


def _run_and_record(tmp_path: Path) -> tuple[Path, Config, list[str], dict[str, float]]:
    pytest.importorskip("flygym")
    from multifly.core.build import build

    cfg = load_config(CONFIG)
    cfg.run.duration = DURATION
    cfg.viewer.enabled = False
    cfg.viewer.mode = "off"

    stack = build(cfg)
    recorder = None
    try:
        names = list(stack.env.fly_names)
        run_dir = tmp_path / "run"
        run_dir.mkdir()
        command_log = CommandLog()
        steering = {
            name: RecordingSteeringPolicy(policy, command_log)
            for name, policy in stack.steering.items()
        }
        recorder = JsonlNpzRecorder(
            run_dir,
            cfg,
            fly_names=names,
            command_log=command_log,
        )
        metrics = BasicMetrics(cfg.metrics.success_radius)
        loop = Loop(
            stack.env,
            stack.controllers,
            stack.viewer,
            timestep=SIM_TIMESTEP,
            duration=DURATION,
            sync_every=cfg.viewer.sync_every,
            steering=steering,
            recorders=[recorder],
            metrics=[metrics],
            record_every=min(cfg.logging.interval_steps, cfg.logging.states_every),
        )
        loop.run(
            seed=cfg.run.seed,
            meta=make_run_meta(cfg, seed=cfg.run.seed, run_dir=run_dir),
        )
        summary = metrics.result()
    finally:
        if recorder is not None:
            recorder.close()
        stack.env.close()

    return run_dir, cfg, names, summary


@pytest.fixture(scope="module")
def recorded_run(tmp_path_factory) -> tuple[Path, Config, list[str], dict[str, float]]:
    return _run_and_record(tmp_path_factory.mktemp("m3"))


def test_the_run_directory_contains_every_artifact(recorded_run) -> None:
    run_dir, _, _, _ = recorded_run
    for name in (
        "config.yaml",
        "env.json",
        "flies.jsonl",
        "events.jsonl",
        "states.npz",
        "summary.json",
    ):
        assert (run_dir / name).is_file(), name


def test_states_cover_the_recorded_duration(recorded_run) -> None:
    run_dir, cfg, _, _ = recorded_run
    states = load_states(run_dir / "states.npz")

    assert len(states["t"]) == int(round(DURATION / SIM_TIMESTEP)) // cfg.logging.states_every
    np.testing.assert_allclose(states["t"][0], cfg.logging.states_every * SIM_TIMESTEP)
    np.testing.assert_allclose(states["t"][-1], DURATION)
    assert states["qpos"].shape[0] == len(states["t"])
    assert states["qvel"].shape[0] == len(states["t"])


def test_jsonl_rows_carry_positions_senses_and_commands(recorded_run) -> None:
    run_dir, cfg, names, _ = recorded_run
    rows = [
        json.loads(line)
        for line in (run_dir / "flies.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    assert [row["fly"] for row in rows] == names
    assert all(row["t"] == pytest.approx(DURATION) for row in rows)
    for row, command in zip(rows, cfg.steering.commands, strict=True):
        assert len(row["pos"]) == 3 and len(row["vel"]) == 3
        assert set(row["senses"]) == {"odor"}
        assert len(row["senses"]["odor"]) == 4
        assert row["dn"] == pytest.approx(list(command))
        assert row["dist"] > cfg.metrics.success_radius


def test_summary_and_manifest_are_consistent(recorded_run) -> None:
    run_dir, cfg, names, summary = recorded_run
    payload = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    manifest = json.loads((run_dir / "env.json").read_text(encoding="utf-8"))

    assert payload["success_rate"] == pytest.approx(summary["success_rate"])
    assert payload["n_flies"] == len(names)
    assert payload["time_to_source.fly0"] is None
    assert manifest["derived_seeds"] == derive_module_seeds(cfg.run.seed, names)
    assert Config.from_yaml(run_dir / "config.yaml") == cfg


def test_the_recorded_states_can_be_replayed(recorded_run) -> None:
    run_dir, _, _, _ = recorded_run
    states = load_states(run_dir / "states.npz")

    viewer = ReplayViewer(states)

    assert viewer.duration == pytest.approx(DURATION - 0.001)
    assert viewer.n_states == len(states["t"])

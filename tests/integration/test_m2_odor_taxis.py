"""M2 end-to-end: shipped odor-taxis config -> build -> real physics.

``configs/m2_n4.yaml`` drives four flies with ``OdorTaxisPolicy``. The
spawn yaw already points each fly at the source, and the policy keeps them
walking towards it as small left/right asymmetries appear.

FlyGym 2.1.0's ``Simulation.reset`` is deterministic (the spawn layout is
fixed at construction and every reset restores the same keyframe), so
resetting once to capture the initial state and then letting ``Loop.run``
reset again is safe.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

from multifly.core.config import SIM_TIMESTEP, load_config
from multifly.core.contracts import SteeringCommand
from multifly.core.loop import Loop

pytestmark = [pytest.mark.slow, pytest.mark.sim]

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / "configs" / "m2_n4.yaml"
DURATION = 0.2


@dataclass(frozen=True)
class FlyRun:
    initial_distance: float
    final_distance: float
    initial_odor: float
    final_odor: float
    pos: np.ndarray
    command: SteeringCommand


def _run_odor_demo() -> dict[str, FlyRun]:
    pytest.importorskip("flygym")
    from multifly.core.build import build
    from multifly.steering.odor_taxis import OdorTaxisPolicy

    cfg = load_config(CONFIG)
    cfg.run.duration = DURATION
    cfg.viewer.enabled = False
    cfg.viewer.mode = "off"
    source = np.asarray(cfg.world.odor_sources[0], dtype=np.float64)

    stack = build(cfg)
    try:
        assert all(isinstance(policy, OdorTaxisPolicy) for policy in stack.steering.values())
        initial_obs = stack.env.reset(seed=cfg.run.seed)
        initial = {
            fly.name: (
                float(np.linalg.norm(fly.pos[:2] - source[:2])),
                float(np.sum(fly.senses["odor"])),
            )
            for fly in initial_obs.flies
        }

        loop = Loop(
            stack.env,
            stack.controllers,
            stack.viewer,
            timestep=SIM_TIMESTEP,
            duration=DURATION,
            sync_every=cfg.viewer.sync_every,
            steering=stack.steering,
            decision_every=cfg.controller.decision_steps,
        )
        loop.run(seed=cfg.run.seed)
        final_obs = stack.env.snapshot().obs

        result: dict[str, FlyRun] = {}
        for fly in final_obs.flies:
            distance, odor = initial[fly.name]
            result[fly.name] = FlyRun(
                initial_distance=distance,
                final_distance=float(np.linalg.norm(fly.pos[:2] - source[:2])),
                initial_odor=odor,
                final_odor=float(np.sum(fly.senses["odor"])),
                pos=np.array(fly.pos, copy=True),
                command=stack.steering[fly.name].command(fly),
            )
        return result
    finally:
        stack.env.close()


@pytest.fixture(scope="module")
def odor_run() -> dict[str, FlyRun]:
    return _run_odor_demo()


def test_all_flies_move_towards_the_source(odor_run: dict[str, FlyRun]) -> None:
    for name, sample in odor_run.items():
        assert sample.final_distance < sample.initial_distance - 0.5, name


def test_odor_reading_increases_as_flies_approach(odor_run: dict[str, FlyRun]) -> None:
    for name, sample in odor_run.items():
        assert sample.final_odor > sample.initial_odor, name


def test_the_policy_produces_asymmetric_drive(odor_run: dict[str, FlyRun]) -> None:
    asymmetries = [abs(sample.command.left - sample.command.right) for sample in odor_run.values()]
    assert max(asymmetries) > 0.05


def test_the_same_seed_reproduces_the_same_trajectory(odor_run: dict[str, FlyRun]) -> None:
    second = _run_odor_demo()

    for name, sample in odor_run.items():
        np.testing.assert_allclose(sample.pos, second[name].pos, atol=1e-6, err_msg=name)

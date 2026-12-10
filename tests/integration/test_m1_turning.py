"""M1 end-to-end: shipped turning config -> build -> real physics.

``configs/m1_turning_n2.yaml`` drives two flies with opposite scripted
commands. FlyGym 2.1.0's ``Simulation.reset`` is deterministic (the spawn
layout is fixed at construction and every reset restores the same keyframe),
so resetting once to capture the initial heading and then letting
``Loop.run`` reset again to the same state is safe.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from multifly.core.config import SIM_TIMESTEP, load_config
from multifly.core.loop import Loop

pytestmark = [pytest.mark.slow, pytest.mark.sim]

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / "configs" / "m1_turning_n2.yaml"
DURATION = 0.5


def _yaw(quat: np.ndarray) -> float:
    w, x, y, z = quat
    return float(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


def _wrap(angle: float) -> float:
    return (angle + np.pi) % (2 * np.pi) - np.pi


def _run_turning_demo() -> dict[str, float]:
    pytest.importorskip("flygym")
    from multifly.core.build import build

    cfg = load_config(CONFIG)
    cfg.run.duration = DURATION
    cfg.viewer.enabled = False
    cfg.viewer.mode = "off"

    stack = build(cfg)
    try:
        initial = {
            name: _yaw(stack.env.reset(seed=cfg.run.seed).fly(name).quat)
            for name in stack.env.fly_names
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
        final = stack.env.snapshot().obs
    finally:
        stack.env.close()

    return {
        name: float(np.degrees(_wrap(_yaw(final.fly(name).quat) - initial[name])))
        for name in stack.env.fly_names
    }


@pytest.fixture(scope="module")
def turn_changes() -> dict[str, float]:
    return _run_turning_demo()


def test_two_flies_turn_in_opposite_directions(turn_changes: dict[str, float]) -> None:
    assert turn_changes["fly0"] < -10.0
    assert turn_changes["fly1"] > 10.0
    assert turn_changes["fly0"] * turn_changes["fly1"] < 0.0


def test_the_same_seed_reproduces_the_same_turn(turn_changes: dict[str, float]) -> None:
    second = _run_turning_demo()

    for name in turn_changes:
        assert turn_changes[name] == pytest.approx(second[name], abs=1e-6)


def test_odor_taxis_is_explicitly_not_implemented() -> None:
    pytest.importorskip("flygym")
    from multifly.core.build import build

    cfg = load_config(REPO_ROOT / "configs" / "m2_n4.yaml")
    cfg.viewer.enabled = False
    cfg.viewer.mode = "off"

    with pytest.raises(NotImplementedError, match="odor_taxis"):
        build(cfg)

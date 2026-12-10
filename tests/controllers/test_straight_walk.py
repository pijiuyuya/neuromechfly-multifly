from __future__ import annotations

import numpy as np
import pytest

from multifly.controllers.straight_walk import StraightWalkController
from multifly.core.contracts import FlyObservation, SteeringCommand
from multifly.core.gait import GaitCycle


def make_gait(samples: int = 4, frequency_hz: float = 1.0) -> GaitCycle:
    phases = np.linspace(0.0, 2 * np.pi, samples, endpoint=False)
    angles = np.zeros((6, 7, samples), dtype=np.float64)
    # Encode the sample index in leg 0's first joint so interpolation and
    # wrapping are easy to assert.
    angles[0, 0, :] = np.arange(samples, dtype=np.float64)
    return GaitCycle(
        legs=("LF", "LM", "LH", "RF", "RM", "RH"),
        phases=phases,
        neutral_pos=np.zeros((6, 7)),
        joint_angles=angles,
        swing_start=np.full(6, np.pi / 2),
        swing_end=np.full(6, 3 * np.pi / 2),
        phase_offsets=np.array([0.0, np.pi, 0.0, np.pi, 0.0, np.pi]),
        frequency_hz=frequency_hz,
    )


def make_obs() -> FlyObservation:
    return FlyObservation(
        name="fly0",
        pos=np.zeros(3),
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        senses={"odor": np.zeros(4)},
    )


def test_action_shapes_and_adhesion_values() -> None:
    controller = StraightWalkController(make_gait(), timestep=0.25)
    action = controller.act(make_obs())
    assert action.joints.shape == (42,)
    assert action.adhesion.shape == (6,)
    assert set(np.unique(action.adhesion)).issubset({0, 1})


def test_phase_advances_and_wraps() -> None:
    controller = StraightWalkController(make_gait(), timestep=0.25)
    obs = make_obs()

    first = controller.act(obs)
    assert controller.phase == pytest.approx(np.pi / 2)
    assert first.joints[0] == pytest.approx(1.0)

    second = controller.act(obs)
    assert controller.phase == pytest.approx(np.pi)
    assert second.joints[0] == pytest.approx(2.0)

    controller.act(obs)
    fourth = controller.act(obs)
    assert controller.phase == pytest.approx(0.0)
    assert fourth.joints[0] == pytest.approx(0.0)


def test_adhesion_is_off_inside_the_swing_window() -> None:
    controller = StraightWalkController(make_gait(), timestep=0.25)
    obs = make_obs()

    stance = controller.act(obs)  # phase pi/2, right at the boundary
    assert stance.adhesion[0] == 1
    swing = controller.act(obs)  # phase pi
    assert swing.adhesion[0] == 0


def test_reset_restores_the_initial_phase() -> None:
    controller = StraightWalkController(make_gait(), timestep=0.25)
    controller.act(make_obs())
    controller.reset(seed=1)
    assert controller.phase == pytest.approx(0.0)


def test_two_controllers_with_the_same_gait_are_deterministic() -> None:
    gait = make_gait()
    a = StraightWalkController(gait, timestep=1e-4)
    b = StraightWalkController(gait, timestep=1e-4)
    for _ in range(5):
        np.testing.assert_allclose(a.act(make_obs()).joints, b.act(make_obs()).joints)


def test_straight_walker_ignores_a_steering_command() -> None:
    gait = make_gait()
    a = StraightWalkController(gait, timestep=0.25)
    b = StraightWalkController(gait, timestep=0.25)
    command = SteeringCommand(left=1.5, right=0.5)
    for _ in range(3):
        plain = a.act(make_obs())
        steered = b.act(make_obs(), command=command)
        np.testing.assert_allclose(plain.joints, steered.joints)
        np.testing.assert_array_equal(plain.adhesion, steered.adhesion)


def test_invalid_gait_shape_is_rejected() -> None:
    with pytest.raises(ValueError, match="neutral_pos"):
        GaitCycle(
            legs=("LF", "LM", "LH", "RF", "RM", "RH"),
            phases=np.array([0.0, 1.0]),
            neutral_pos=np.zeros((6, 6)),
            joint_angles=np.zeros((6, 7, 2)),
            swing_start=np.zeros(6),
            swing_end=np.ones(6),
            phase_offsets=np.zeros(6),
        )
    with pytest.raises(ValueError, match="joint_angles"):
        GaitCycle(
            legs=("LF", "LM", "LH", "RF", "RM", "RH"),
            phases=np.array([0.0, 1.0]),
            neutral_pos=np.zeros((6, 7)),
            joint_angles=np.zeros((6, 7, 3)),
            swing_start=np.zeros(6),
            swing_end=np.ones(6),
            phase_offsets=np.zeros(6),
        )

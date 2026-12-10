from __future__ import annotations

import numpy as np
import pytest

from multifly.controllers.straight_walk import GaitCycle
from multifly.controllers.turning import TurningController
from multifly.core.contracts import FlyObservation, SteeringCommand

LEGS = ("LF", "LM", "LH", "RF", "RM", "RH")


def make_gait(samples: int = 720) -> GaitCycle:
    phases = np.linspace(0.0, 2 * np.pi, samples, endpoint=False)
    neutral = np.full((6, 7), 0.2)
    scales = 0.1 * (1 + np.arange(7))
    joint_angles = neutral[:, :, None] + scales[None, :, None] * np.sin(phases)[None, None, :]
    return GaitCycle(
        legs=LEGS,
        phases=phases,
        neutral_pos=neutral,
        joint_angles=joint_angles,
        swing_start=np.full(6, np.pi / 2),
        swing_end=np.full(6, 3 * np.pi / 2),
        phase_offsets=np.array([0.0, np.pi, 0.0, np.pi, 0.0, np.pi]),
        frequency_hz=12.0,
    )


def make_obs() -> FlyObservation:
    return FlyObservation(
        name="fly0",
        pos=np.zeros(3),
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        odor=np.zeros(4),
    )


def make_controller(
    *,
    timestep: float = 1e-4,
    intrinsic_freq_hz: float = 12.0,
    convergence_coef: float = 20.0,
) -> TurningController:
    return TurningController(
        make_gait(),
        timestep=timestep,
        intrinsic_freq_hz=intrinsic_freq_hz,
        convergence_coef=convergence_coef,
    )


def test_positive_drive_maps_to_amplitudes_and_forward_frequencies() -> None:
    controller = make_controller()
    controller.reset(seed=1)

    controller.act(make_obs(), SteeringCommand(left=1.5, right=0.5))

    np.testing.assert_allclose(controller.cpg.intrinsic_amps, [1.5] * 3 + [0.5] * 3)
    np.testing.assert_allclose(controller.cpg.intrinsic_freqs, [12.0] * 6)


def test_non_positive_drive_reverses_that_side() -> None:
    controller = make_controller()
    controller.reset(seed=1)

    controller.act(make_obs(), SteeringCommand(left=-0.5, right=0.0))

    np.testing.assert_allclose(controller.cpg.intrinsic_amps, [0.5] * 3 + [0.0] * 3)
    np.testing.assert_allclose(controller.cpg.intrinsic_freqs, [-12.0] * 6)


def test_missing_command_means_neutral_straight_drive() -> None:
    controller = make_controller()
    controller.reset(seed=1)

    controller.act(make_obs())

    np.testing.assert_allclose(controller.cpg.intrinsic_amps, [1.0] * 6)
    np.testing.assert_allclose(controller.cpg.intrinsic_freqs, [12.0] * 6)


def test_zero_magnitude_reproduces_the_neutral_pose() -> None:
    controller = make_controller(intrinsic_freq_hz=0.0, convergence_coef=0.0)
    controller.cpg.reset(
        init_phases=np.zeros(6),
        init_magnitudes=np.zeros(6),
    )

    action = controller.act(make_obs(), SteeringCommand(left=1.0, right=1.0))

    np.testing.assert_allclose(action.joints, make_gait().neutral_pos.ravel(), atol=1e-12)
    np.testing.assert_array_equal(action.adhesion, np.ones(6, dtype=np.int8))


def test_joint_angles_scale_the_wave_around_neutral() -> None:
    controller = make_controller(intrinsic_freq_hz=0.0, convergence_coef=0.0)
    controller.cpg.reset(
        init_phases=np.full(6, np.pi / 2),
        init_magnitudes=np.full(6, 0.5),
    )

    action = controller.act(make_obs(), SteeringCommand(left=1.0, right=1.0))

    neutral = make_gait().neutral_pos
    scales = 0.1 * (1 + np.arange(7))
    expected = neutral + 0.5 * scales[None, :]
    np.testing.assert_allclose(action.joints.reshape(6, 7), expected, atol=1e-9)


def test_adhesion_follows_the_swing_window() -> None:
    controller = make_controller(intrinsic_freq_hz=0.0, convergence_coef=0.0)
    controller.cpg.reset(
        init_phases=np.full(6, np.pi),
        init_magnitudes=np.zeros(6),
    )
    swing = controller.act(make_obs(), SteeringCommand(left=1.0, right=1.0))
    np.testing.assert_array_equal(swing.adhesion, np.zeros(6, dtype=np.int8))

    controller.cpg.reset(
        init_phases=np.zeros(6),
        init_magnitudes=np.zeros(6),
    )
    stance = controller.act(make_obs(), SteeringCommand(left=1.0, right=1.0))
    np.testing.assert_array_equal(stance.adhesion, np.ones(6, dtype=np.int8))


def test_seeded_controllers_are_deterministic() -> None:
    a = make_controller()
    b = make_controller()
    a.reset(seed=99)
    b.reset(seed=99)
    command = SteeringCommand(left=1.2, right=0.4)

    for _ in range(20):
        action_a = a.act(make_obs(), command)
        action_b = b.act(make_obs(), command)
        np.testing.assert_array_equal(action_a.joints, action_b.joints)
        np.testing.assert_array_equal(action_a.adhesion, action_b.adhesion)


def test_different_seeds_produce_different_trajectories() -> None:
    a = make_controller()
    b = make_controller()
    a.reset(seed=1)
    b.reset(seed=2)

    action_a = a.act(make_obs(), SteeringCommand(left=1.0, right=1.0))
    action_b = b.act(make_obs(), SteeringCommand(left=1.0, right=1.0))

    assert not np.allclose(action_a.joints, action_b.joints)


def test_golden_trajectory() -> None:
    controller = make_controller()
    controller.reset(seed=123)
    command = SteeringCommand(left=1.2, right=0.4)
    action = None
    for _ in range(10):
        action = controller.act(make_obs(), command)

    assert action is not None
    expected_joints = np.array(
        [
            0.19770194088140283,
            0.19540388176280568,
            0.1931058226442085,
            0.19080776352561135,
            0.18850970440701417,
            0.18621164528841702,
            0.18391358616981984,
            0.2022705438038996,
            0.2045410876077992,
            0.2068116314116988,
            0.2090821752155984,
            0.211352719019498,
            0.2136232628233976,
            0.2158938066272972,
            0.20237266091345146,
            0.2047453218269029,
            0.20711798274035434,
            0.20949064365380576,
            0.21186330456725722,
            0.21423596548070867,
            0.2166086263941601,
            0.19969286570764724,
            0.1993857314152945,
            0.19907859712294174,
            0.19877146283058897,
            0.19846432853823623,
            0.19815719424588346,
            0.1978500599535307,
            0.19921252643802248,
            0.19842505287604492,
            0.1976375793140674,
            0.19685010575208983,
            0.1960626321901123,
            0.19527515862813474,
            0.1944876850661572,
            0.20031441342937223,
            0.20062882685874442,
            0.20094324028811664,
            0.20125765371748885,
            0.20157206714686107,
            0.20188648057623326,
            0.20220089400560548,
        ]
    )
    np.testing.assert_allclose(action.joints, expected_joints, rtol=0, atol=1e-12)
    np.testing.assert_array_equal(action.adhesion, np.array([0, 0, 1, 0, 0, 0], dtype=np.int8))


def test_invalid_parameters_are_rejected() -> None:
    gait = make_gait()
    with pytest.raises(ValueError, match="timestep"):
        TurningController(gait, timestep=0.0)
    with pytest.raises(ValueError, match="intrinsic_freq_hz"):
        TurningController(gait, timestep=1e-4, intrinsic_freq_hz=np.nan)
    with pytest.raises(ValueError, match="convergence_coef"):
        TurningController(gait, timestep=1e-4, convergence_coef=-1.0)

from __future__ import annotations

import numpy as np
import pytest

from multifly.controllers.cpg import CPGNetwork, calculate_ddt


def make_network(
    n: int = 2,
    *,
    timestep: float = 1e-3,
    seed: int = 0,
    alpha: float = 20.0,
) -> CPGNetwork:
    return CPGNetwork(
        timestep=timestep,
        intrinsic_freqs=np.ones(n),
        intrinsic_amps=np.ones(n),
        coupling_weights=np.zeros((n, n)),
        phase_biases=np.zeros((n, n)),
        convergence_coefs=np.full(n, alpha),
        seed=seed,
    )


def test_single_oscillator_uses_one_euler_step() -> None:
    cpg = make_network(1)
    cpg.reset(init_phases=[0.0], init_magnitudes=[0.0])

    cpg.step()

    assert cpg.curr_phases[0] == pytest.approx(2 * np.pi * 1e-3)
    assert cpg.curr_magnitudes[0] == pytest.approx(20.0 * 1e-3)


def test_uncoupled_oscillators_advance_independently() -> None:
    cpg = CPGNetwork(
        timestep=1e-3,
        intrinsic_freqs=[1.0, 2.0],
        intrinsic_amps=[1.0, 1.0],
        coupling_weights=np.zeros((2, 2)),
        phase_biases=np.zeros((2, 2)),
        convergence_coefs=np.zeros(2),
        seed=0,
    )
    cpg.reset(init_phases=[0.0, 0.0], init_magnitudes=[1.0, 1.0])

    cpg.step()

    np.testing.assert_allclose(cpg.curr_phases, [2 * np.pi * 1e-3, 4 * np.pi * 1e-3])


def test_coupling_pulls_phases_toward_the_phase_bias() -> None:
    cpg = CPGNetwork(
        timestep=1e-3,
        intrinsic_freqs=[1.0, 1.0],
        intrinsic_amps=[1.0, 1.0],
        coupling_weights=np.array([[0.0, 10.0], [10.0, 0.0]]),
        phase_biases=np.array([[0.0, np.pi], [np.pi, 0.0]]),
        convergence_coefs=np.zeros(2),
        seed=0,
    )
    cpg.reset(init_phases=[0.0, 0.1], init_magnitudes=[1.0, 1.0])

    cpg.step()

    assert cpg.curr_phases[1] - cpg.curr_phases[0] > 0.1


def test_calculate_ddt_matches_a_manual_single_oscillator() -> None:
    dtheta, dr = calculate_ddt(
        theta=np.array([0.0]),
        r=np.array([0.0]),
        w=np.zeros((1, 1)),
        phi=np.zeros((1, 1)),
        nu=np.array([2.0]),
        R=np.array([1.0]),
        alpha=np.array([3.0]),
    )
    np.testing.assert_allclose(dtheta, [4 * np.pi])
    np.testing.assert_allclose(dr, [3.0])


def test_reset_with_the_same_seed_reproduces_phases() -> None:
    a = make_network(6)
    b = make_network(6)

    a.reset(seed=5)
    b.reset(seed=5)

    np.testing.assert_array_equal(a.curr_phases, b.curr_phases)
    a.reset(seed=6)
    assert not np.array_equal(a.curr_phases, b.curr_phases)


def test_reset_does_not_touch_the_global_numpy_rng() -> None:
    cpg = make_network(6)
    np.random.seed(123)
    before = np.random.get_state()

    cpg.reset(seed=7)

    after = np.random.get_state()
    assert before[0] == after[0]
    np.testing.assert_array_equal(before[1], after[1])
    assert before[2:] == after[2:]


def test_phase_and_magnitude_views_are_read_only_and_live() -> None:
    cpg = make_network(1)
    cpg.reset(init_phases=[0.0], init_magnitudes=[0.0])
    phases = cpg.curr_phases

    with pytest.raises(ValueError, match="read-only"):
        phases[0] = 1.0

    cpg.step()
    assert phases[0] == pytest.approx(2 * np.pi * 1e-3)


def test_set_drive_replaces_both_vectors() -> None:
    cpg = make_network(3, alpha=0.0)
    cpg.set_drive([0.5, 0.5, 0.5], [-12.0, -12.0, -12.0])
    np.testing.assert_allclose(cpg.intrinsic_amps, [0.5, 0.5, 0.5])
    np.testing.assert_allclose(cpg.intrinsic_freqs, [-12.0, -12.0, -12.0])


def test_set_drive_rejects_wrong_shapes() -> None:
    cpg = make_network(3)
    with pytest.raises(ValueError, match="intrinsic_amps"):
        cpg.set_drive([1.0, 1.0], [12.0, 12.0, 12.0])
    with pytest.raises(ValueError, match="intrinsic_freqs"):
        cpg.set_drive([1.0, 1.0, 1.0], [12.0])


def test_invalid_parameters_are_rejected() -> None:
    with pytest.raises(ValueError, match="timestep"):
        CPGNetwork(
            timestep=0.0,
            intrinsic_freqs=[1.0],
            intrinsic_amps=[1.0],
            coupling_weights=[[0.0]],
            phase_biases=[[0.0]],
            convergence_coefs=[1.0],
        )
    with pytest.raises(ValueError, match="coupling_weights"):
        CPGNetwork(
            timestep=1e-4,
            intrinsic_freqs=[1.0, 1.0],
            intrinsic_amps=[1.0, 1.0],
            coupling_weights=np.zeros((3, 3)),
            phase_biases=np.zeros((2, 2)),
            convergence_coefs=[1.0, 1.0],
        )
    with pytest.raises(ValueError, match="NaN or infinity"):
        CPGNetwork(
            timestep=1e-4,
            intrinsic_freqs=[np.nan],
            intrinsic_amps=[1.0],
            coupling_weights=[[0.0]],
            phase_biases=[[0.0]],
            convergence_coefs=[1.0],
        )

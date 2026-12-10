from __future__ import annotations

from importlib.resources import files

import numpy as np
import pytest

pytestmark = [pytest.mark.slow, pytest.mark.sim]

_LEGS = ("lf", "lm", "lh", "rf", "rm", "rh")


def _gait(**kwargs):
    # Imported lazily so the pure-Python CI job can collect this module
    # without the `sim` extras (scipy/FlyGym).
    pytest.importorskip("scipy")
    from multifly.adapters.gait import load_gait_cycle

    return load_gait_cycle(**kwargs)


def _asset():
    resource = files("multifly.adapters").joinpath("assets", "single_steps_v2.npz")
    with resource.open("rb") as fh, np.load(fh, allow_pickle=False) as data:
        return (
            np.asarray(data["phase"]),
            np.asarray(data["joint_angles"]),
            np.asarray(data["swing_fraction"]),
        )


def test_metadata_shapes_and_leg_order() -> None:
    gait = _gait(samples=720)

    assert gait.legs == _LEGS
    assert gait.phases.shape == (720,)
    assert gait.phases[0] == pytest.approx(0.0)
    assert np.all(np.diff(gait.phases) > 0)
    assert gait.phases[-1] < 2 * np.pi
    assert gait.neutral_pos.shape == (6, 7)
    assert gait.joint_angles.shape == (6, 7, 720)
    assert gait.frequency_hz == pytest.approx(12.0)


def test_sampled_points_match_a_periodic_spline_of_the_asset() -> None:
    pytest.importorskip("scipy")
    from scipy.interpolate import CubicSpline

    gait = _gait(samples=720)
    phase_grid, angles, _ = _asset()

    for leg_idx in range(6):
        spline = CubicSpline(phase_grid, angles[leg_idx], axis=1, bc_type="periodic")
        np.testing.assert_allclose(gait.neutral_pos[leg_idx], spline(np.pi), rtol=0.0, atol=1e-12)
        for sample_idx in (0, 123, 359, 360, 719):
            np.testing.assert_allclose(
                gait.joint_angles[leg_idx, :, sample_idx],
                spline(gait.phases[sample_idx]),
                rtol=0.0,
                atol=1e-12,
            )


def test_swing_windows_and_tripod_offsets() -> None:
    gait = _gait(samples=64)
    _, _, swing_fraction = _asset()

    np.testing.assert_allclose(gait.swing_start, 0.0)
    np.testing.assert_allclose(gait.swing_end, 2 * np.pi * swing_fraction)
    np.testing.assert_allclose(gait.phase_offsets, np.array([0.0, np.pi, 0.0, np.pi, 0.0, np.pi]))
    assert np.all(gait.swing_end > gait.swing_start)
    assert np.all(gait.swing_end < 2 * np.pi)


def test_rejects_too_few_samples() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        _gait(samples=1)


def test_different_sample_counts_agree_at_shared_phases() -> None:
    coarse = _gait(samples=45)
    fine = _gait(samples=720)

    # phases[k] = 2*pi*k/n, so coarse phase k equals fine phase 16*k.
    for k in (0, 10, 22, 44):
        np.testing.assert_allclose(
            coarse.joint_angles[:, :, k],
            fine.joint_angles[:, :, 16 * k],
            rtol=0.0,
            atol=1e-12,
        )

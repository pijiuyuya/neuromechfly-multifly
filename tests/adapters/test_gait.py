from __future__ import annotations

import numpy as np
import pytest

from multifly.adapters.gait import load_gait_cycle

pytestmark = [pytest.mark.slow, pytest.mark.sim]


def test_neutral_pos_reconstructs_any_magnitude_from_the_stored_wave() -> None:
    gait = load_gait_cycle(samples=720)

    from flygym.examples.common import PreprogrammedSteps

    steps = PreprogrammedSteps()
    assert gait.neutral_pos.shape == (6, 7)

    for leg_idx, leg in enumerate(gait.legs):
        np.testing.assert_allclose(
            gait.neutral_pos[leg_idx],
            np.ravel(steps.neutral_pos[leg]),
        )
        for sample_idx in (0, 123, 719):
            phase = float(gait.phases[sample_idx])
            wave = gait.joint_angles[leg_idx, :, sample_idx]
            for magnitude in (0.0, 0.3, 1.0, 1.5):
                reconstructed = gait.neutral_pos[leg_idx] + magnitude * (
                    wave - gait.neutral_pos[leg_idx]
                )
                expected = steps.get_joint_angles(leg, phase, magnitude=magnitude)
                np.testing.assert_allclose(reconstructed, expected, atol=1e-12)

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from multifly.core.contracts import FlyObservation, SteeringCommand, SteeringPolicy
from multifly.steering.odor_taxis import OdorTaxisPolicy


def make_obs(odor: list[float]) -> FlyObservation:
    return FlyObservation(
        name="fly0",
        pos=np.zeros(3),
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        senses={"odor": np.asarray(odor, dtype=np.float64)},
    )


def make_policy(gain: float = -500.0) -> OdorTaxisPolicy:
    return OdorTaxisPolicy(attractive_gain=gain)


def test_equal_odor_on_both_sides_drives_straight() -> None:
    command = make_policy().command(make_obs([1.0, 1.0, 1.0, 1.0]))

    assert command == SteeringCommand(left=1.0, right=1.0)


def test_more_odor_on_the_left_reduces_the_left_drive() -> None:
    # Left = (2 + 9*2)/10 = 2.0, right = (0.5 + 9*0.5)/10 = 0.5: saturated.
    command = make_policy().command(make_obs([2.0, 0.5, 2.0, 0.5]))

    assert command.right == 1.0
    assert command.left == pytest.approx(0.2)
    assert command.left < command.right


def test_more_odor_on_the_right_reduces_the_right_drive() -> None:
    command = make_policy().command(make_obs([0.5, 2.0, 0.5, 2.0]))

    assert command.left == 1.0
    assert command.right == pytest.approx(0.2)
    assert command.right < command.left


def test_antennae_dominate_when_palps_point_the_other_way() -> None:
    # Palps alone would be symmetric; the 9:1 antennae weighting breaks the tie.
    command = make_policy().command(make_obs([1.0, 0.0, 0.0, 1.0]))

    assert command.left == 1.0
    assert command.right == pytest.approx(0.2)


def test_positive_gain_reverses_the_response() -> None:
    command = make_policy(gain=500.0).command(make_obs([2.0, 0.5, 2.0, 0.5]))

    assert command.left == 1.0
    assert command.right == pytest.approx(0.2)


def test_zero_odor_is_straight() -> None:
    assert make_policy().command(make_obs([0.0, 0.0, 0.0, 0.0])) == SteeringCommand(1.0, 1.0)


@pytest.mark.parametrize(
    ("odor", "gain", "expected_left"),
    [
        ([0.6, 0.4, 0.8, 0.2], -1.0, 0.3203897044791263),
        ([0.5, 0.4, 0.6, 0.3], -1.0, 0.7048722111180175),
    ],
)
def test_golden_commands(odor: list[float], gain: float, expected_left: float) -> None:
    command = make_policy(gain=gain).command(make_obs(odor))

    assert command.left == pytest.approx(expected_left, rel=0.0, abs=1e-12)
    assert command.right == 1.0


def test_reset_does_not_change_the_policy() -> None:
    policy = make_policy()
    first = policy.command(make_obs([0.5, 0.2, 0.4, 0.1]))

    policy.reset(seed=123)

    assert policy.command(make_obs([0.5, 0.2, 0.4, 0.1])) == first


@pytest.mark.parametrize(
    "odor",
    [
        [np.inf, 0.0, 0.0, 0.0],
        [np.nan, 0.0, 0.0, 0.0],
    ],
)
def test_non_finite_odor_is_treated_as_straight(odor: list[float]) -> None:
    obs = SimpleNamespace(senses={"odor": np.asarray(odor, dtype=np.float64)})

    assert make_policy().command(obs) == SteeringCommand(1.0, 1.0)  # type: ignore[arg-type]


@pytest.mark.parametrize("gain", [np.nan, np.inf, -np.inf])
def test_non_finite_gain_is_rejected(gain: float) -> None:
    with pytest.raises(ValueError, match="attractive_gain"):
        OdorTaxisPolicy(attractive_gain=gain)


def test_satisfies_the_steering_policy_protocol() -> None:
    assert isinstance(make_policy(), SteeringPolicy)

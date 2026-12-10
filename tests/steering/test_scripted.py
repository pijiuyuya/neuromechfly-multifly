from __future__ import annotations

import pytest

from multifly.core.contracts import SteeringCommand
from multifly.steering.scripted import ScriptedSteeringPolicy


def test_the_same_command_is_returned_on_every_call() -> None:
    policy = ScriptedSteeringPolicy(left=1.2, right=0.4)
    sentinel = object()

    first = policy.command(sentinel)  # type: ignore[arg-type]
    second = policy.command(sentinel)  # type: ignore[arg-type]

    assert first == SteeringCommand(left=1.2, right=0.4)
    assert first is second


def test_reset_with_a_seed_is_a_noop() -> None:
    policy = ScriptedSteeringPolicy(left=0.5, right=1.5)
    policy.reset(seed=42)
    assert policy.command(None) == SteeringCommand(left=0.5, right=1.5)  # type: ignore[arg-type]


def test_fixed_command_exposes_the_configured_value() -> None:
    policy = ScriptedSteeringPolicy(left=1.0, right=0.5)
    assert policy.fixed_command == SteeringCommand(left=1.0, right=0.5)


@pytest.mark.parametrize(
    ("left", "right"),
    [(-0.6, 1.0), (1.0, 1.6), (float("nan"), 1.0)],
)
def test_out_of_range_commands_are_rejected(left: float, right: float) -> None:
    with pytest.raises(ValueError):
        ScriptedSteeringPolicy(left=left, right=right)

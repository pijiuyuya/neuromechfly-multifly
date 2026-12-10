"""Steering policy that replays one fixed left/right drive.

Used by the M1 demo and integration tests to exercise the turning controller
without an odor model. The observation and the derived seed are ignored, so
two flies with different scripted commands turn independently.
"""

from __future__ import annotations

from multifly.core.contracts import FlyObservation, SteeringCommand


class ScriptedSteeringPolicy:
    """Always return the same steering command.

    Parameters
    ----------
    left, right:
        Descending-nerve drive for the left and right sides. They are
        validated by :class:`~multifly.core.contracts.SteeringCommand` on
        construction, so an out-of-range value fails from the config loader.
    """

    def __init__(self, left: float, right: float) -> None:
        self._command = SteeringCommand(left=left, right=right)

    @property
    def fixed_command(self) -> SteeringCommand:
        """The command returned on every call."""

        return self._command

    def reset(self, *, seed: int | None = None) -> None:
        del seed

    def command(self, obs: FlyObservation) -> SteeringCommand:
        del obs
        return self._command

"""Odor-taxis steering policy (M2).

Ported from FlyGym v1.2.1, ``flygym/examples/olfaction/simple_odor_taxis.py``
(lines 128-155). The upstream example combines an attractive and an aversive
odor channel; the M2 observation carries one scalar per sensor, so only the
attractive branch has data here.

The contract's sensor order is ``[LMax, RMax, LAntenna, RAntenna]``. The
official weights put one tenth of the attractive signal on the maxillary
palps and nine tenths on the antennae.
"""

from __future__ import annotations

import math

from multifly.core.contracts import FlyObservation, SteeringCommand

#: Relative weights of maxillary palps and antennae in the official example.
_PALP_WEIGHT = 1.0
_ANTENNA_WEIGHT = 9.0
_WEIGHT_SUM = _PALP_WEIGHT + _ANTENNA_WEIGHT

#: The official controller removes at most 80% of one side's drive.
_MAX_MODULATION = 0.8

_STRAIGHT = SteeringCommand(left=1.0, right=1.0)


class OdorTaxisPolicy:
    """Map four odor sensor readings to a left/right descending-nerve drive.

    Parameters
    ----------
    attractive_gain:
        Gain applied to the normalized left/right concentration difference.
        The upstream default is ``-500``: with that sign, more odor on the
        left reduces the left drive, so the fly turns towards the source.
        A positive gain reverses the response.

    Notes
    -----
    The upstream law also has an aversive channel. M2 has one odor dimension
    (see :class:`~multifly.core.contracts.FlyObservation`), so there is no
    aversive reading to feed it; adding one requires a contract change.
    """

    def __init__(self, *, attractive_gain: float = -500.0) -> None:
        gain = float(attractive_gain)
        if not math.isfinite(gain):
            raise ValueError("attractive_gain must be finite")
        self._attractive_gain = gain

    @property
    def attractive_gain(self) -> float:
        """The configured gain."""

        return self._attractive_gain

    def reset(self, *, seed: int | None = None) -> None:
        # The policy is stateless; the loop still calls reset for every
        # SteeringPolicy, so accept and ignore the derived seed.
        del seed

    def command(self, obs: FlyObservation) -> SteeringCommand:
        """Return the drive for one fly at one decision instant."""

        odor = obs.senses["odor"]
        left = (_PALP_WEIGHT * odor[0] + _ANTENNA_WEIGHT * odor[2]) / _WEIGHT_SUM
        right = (_PALP_WEIGHT * odor[1] + _ANTENNA_WEIGHT * odor[3]) / _WEIGHT_SUM

        mean = 0.5 * (left + right)
        if not math.isfinite(left) or not math.isfinite(right) or mean <= 0.0:
            # No usable odor signal (or a sensor exactly at the source).
            # Keep walking straight instead of propagating NaN/inf.
            return _STRAIGHT

        bias = self._attractive_gain * (left - right) / mean
        if not math.isfinite(bias):
            return _STRAIGHT

        # Official nonlinearity: preserve the sign while saturating quickly.
        magnitude = math.tanh(bias * bias)
        if bias > 0.0:
            return SteeringCommand(left=1.0, right=1.0 - _MAX_MODULATION * magnitude)
        if bias < 0.0:
            return SteeringCommand(left=1.0 - _MAX_MODULATION * magnitude, right=1.0)
        return _STRAIGHT

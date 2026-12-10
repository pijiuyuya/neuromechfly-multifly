"""Basic run metrics: success rate, time to source, and path length.

All distances are measured horizontally (xy), because a fly walks on the
ground and the odor sources sit above it. ``time_to_source`` is the first
snapshot time at which a fly is within ``success_radius`` of any source;
a fly that never arrives keeps ``NaN`` so JSON writers can emit ``null``.
"""

from __future__ import annotations

import math

import numpy as np

from multifly.core.contracts import Snapshot


class BasicMetrics:
    """One :class:`~multifly.core.contracts.Metric` covering the M3 basics.

    ``result()`` returns protocol-compatible scalar values. Per-fly entries
    use dotted keys (``time_to_source.fly0``) so the mapping stays
    ``dict[str, float]`` while ``summary.json`` keeps one value per fly.
    """

    name = "basic"

    def __init__(self, success_radius: float) -> None:
        if not math.isfinite(success_radius) or success_radius <= 0.0:
            raise ValueError("success_radius must be positive and finite")
        self._success_radius = float(success_radius)
        self.reset()

    def reset(self) -> None:
        self._fly_names: tuple[str, ...] = ()
        self._previous: dict[str, np.ndarray] = {}
        self._path_length: dict[str, float] = {}
        self._time_to_source: dict[str, float] = {}

    def update(self, snapshot: Snapshot) -> None:
        names = tuple(fly.name for fly in snapshot.obs.flies)
        if not self._fly_names:
            self._fly_names = names
            self._path_length = {name: 0.0 for name in names}
            self._time_to_source = {name: math.nan for name in names}
        elif names != self._fly_names:
            raise ValueError(f"fly names changed during a run: {self._fly_names} -> {names}")

        sources = np.asarray(snapshot.obs.odor_sources, dtype=np.float64)
        for fly in snapshot.obs.flies:
            position = np.asarray(fly.pos, dtype=np.float64)
            previous = self._previous.get(fly.name)
            if previous is not None:
                delta = position[:2] - previous[:2]
                self._path_length[fly.name] += float(np.hypot(delta[0], delta[1]))
            self._previous[fly.name] = position.copy()

            if math.isnan(self._time_to_source[fly.name]) and len(sources):
                distances = np.hypot(
                    sources[:, 0] - position[0],
                    sources[:, 1] - position[1],
                )
                if float(np.min(distances)) <= self._success_radius:
                    self._time_to_source[fly.name] = float(snapshot.t)

    def result(self) -> dict[str, float]:
        results: dict[str, float] = {}
        reached = 0
        for name in self._fly_names:
            arrival = self._time_to_source[name]
            results[f"time_to_source.{name}"] = arrival
            results[f"path_length.{name}"] = self._path_length[name]
            if math.isfinite(arrival):
                reached += 1
        results["success_rate"] = reached / len(self._fly_names) if self._fly_names else math.nan
        return results


__all__ = ["BasicMetrics"]

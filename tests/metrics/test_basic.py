from __future__ import annotations

import math

import numpy as np
import pytest

from multifly.core.contracts import FlyObservation, Observation, Snapshot
from multifly.metrics.basic import BasicMetrics


def make_snapshot(
    t: float,
    positions: dict[str, tuple[float, float, float]],
    sources: tuple[tuple[float, float, float], ...] = ((2.0, 0.0, 0.0),),
) -> Snapshot:
    flies = tuple(
        FlyObservation(
            name=name,
            pos=np.array(position, dtype=np.float64),
            quat=np.array([1.0, 0.0, 0.0, 0.0]),
            senses={"odor": np.zeros(4)},
        )
        for name, position in positions.items()
    )
    return Snapshot(
        t=t,
        qpos=np.zeros(7),
        qvel=np.zeros(6),
        obs=Observation(
            t=t,
            flies=flies,
            odor_sources=np.asarray(sources, dtype=np.float64).reshape(-1, 3),
        ),
    )


def test_time_to_source_is_the_first_arrival() -> None:
    metrics = BasicMetrics(success_radius=0.2)
    metrics.update(make_snapshot(0.1, {"fly0": (3.0, 0.0, 0.0)}))
    metrics.update(make_snapshot(0.2, {"fly0": (2.1, 0.0, 0.0)}))
    metrics.update(make_snapshot(0.3, {"fly0": (2.05, 0.0, 0.0)}))
    metrics.update(make_snapshot(0.4, {"fly0": (2.0, 0.0, 0.0)}))

    result = metrics.result()

    assert result["time_to_source.fly0"] == pytest.approx(0.2)
    assert result["success_rate"] == pytest.approx(1.0)


def test_path_length_is_horizontal_only() -> None:
    metrics = BasicMetrics(success_radius=0.1)
    metrics.update(make_snapshot(0.0, {"fly0": (0.0, 0.0, 0.0)}, sources=()))
    metrics.update(make_snapshot(0.1, {"fly0": (3.0, 4.0, 0.0)}, sources=()))
    metrics.update(make_snapshot(0.2, {"fly0": (3.0, 4.0, 5.0)}, sources=()))

    assert metrics.result()["path_length.fly0"] == pytest.approx(5.0)


def test_unreached_flies_stay_nan_and_lower_the_success_rate() -> None:
    metrics = BasicMetrics(success_radius=1.0)
    metrics.update(
        make_snapshot(
            0.1,
            {"fly0": (1.0, 0.0, 0.0), "fly1": (20.0, 0.0, 0.0)},
        )
    )

    result = metrics.result()

    assert result["time_to_source.fly0"] == pytest.approx(0.1)
    assert math.isnan(result["time_to_source.fly1"])
    assert result["success_rate"] == pytest.approx(0.5)


def test_no_sources_means_nobody_arrives() -> None:
    metrics = BasicMetrics(success_radius=1.0)
    metrics.update(make_snapshot(0.1, {"fly0": (0.0, 0.0, 0.0)}, sources=()))

    result = metrics.result()

    assert math.isnan(result["time_to_source.fly0"])
    assert result["success_rate"] == 0.0


def test_result_before_any_update_reports_nan_success() -> None:
    assert math.isnan(BasicMetrics(success_radius=1.0).result()["success_rate"])


def test_reset_clears_accumulated_state() -> None:
    metrics = BasicMetrics(success_radius=0.1)
    metrics.update(make_snapshot(0.1, {"fly0": (5.0, 0.0, 0.0)}, sources=()))
    metrics.reset()
    metrics.update(make_snapshot(0.2, {"fly0": (0.0, 0.0, 0.0)}, sources=()))

    assert metrics.result()["path_length.fly0"] == pytest.approx(0.0)


def test_the_fly_set_must_not_change() -> None:
    metrics = BasicMetrics(success_radius=1.0)
    metrics.update(make_snapshot(0.1, {"fly0": (0.0, 0.0, 0.0)}))

    with pytest.raises(ValueError, match="fly names changed"):
        metrics.update(make_snapshot(0.2, {"fly0": (0.0, 0.0, 0.0), "fly1": (0.0, 0.0, 0.0)}))


@pytest.mark.parametrize("radius", [0.0, -1.0, math.inf, math.nan])
def test_success_radius_must_be_positive_and_finite(radius: float) -> None:
    with pytest.raises(ValueError, match="success_radius"):
        BasicMetrics(success_radius=radius)

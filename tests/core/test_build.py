"""Composition-root tests that stay runnable without FlyGym installed.

``_build_steering`` only imports domain-layer policies, so this file runs in
the pure-Python CI job.
"""

from __future__ import annotations

import pytest

from multifly.core.build import _build_steering, _build_viewer
from multifly.core.config import Config
from multifly.steering.odor_taxis import OdorTaxisPolicy
from multifly.steering.scripted import ScriptedSteeringPolicy


def _config(**steering: object) -> Config:
    return Config.model_validate(
        {
            "controller": {"type": "turning"},
            "steering": steering,
        }
    )


def test_odor_taxis_builds_one_independent_policy_per_fly() -> None:
    cfg = _config(type="odor_taxis", attractive_gain=-500.0)

    policies = _build_steering(cfg, ("fly0", "fly1"))

    assert tuple(policies) == ("fly0", "fly1")
    assert all(isinstance(policy, OdorTaxisPolicy) for policy in policies.values())
    assert policies["fly0"] is not policies["fly1"]


def test_odor_taxis_rejects_a_non_default_aversive_gain() -> None:
    cfg = _config(type="odor_taxis", aversive_gain=81.0)

    with pytest.raises(NotImplementedError, match="aversive_gain"):
        _build_steering(cfg, ("fly0",))


def test_scripted_still_builds_one_policy_per_fly() -> None:
    cfg = _config(type="scripted", commands=[[1.2, 0.4], [0.4, 1.2]])

    policies = _build_steering(cfg, ("fly0", "fly1"))

    assert tuple(policies) == ("fly0", "fly1")
    assert all(isinstance(policy, ScriptedSteeringPolicy) for policy in policies.values())


def test_none_builds_no_policy() -> None:
    assert _build_steering(_config(type="none"), ("fly0", "fly1")) == {}


def test_a_live_build_points_replay_at_the_cli_flag() -> None:
    cfg = Config.model_validate({"viewer": {"enabled": True, "mode": "replay"}})

    with pytest.raises(ValueError, match="--replay"):
        _build_viewer(cfg, env=None)  # type: ignore[arg-type]


def test_a_disabled_viewer_is_headless() -> None:
    cfg = Config.model_validate({"viewer": {"enabled": False, "mode": "live"}})

    viewer, scene = _build_viewer(cfg, env=None)  # type: ignore[arg-type]

    assert scene is None
    assert viewer.is_running()

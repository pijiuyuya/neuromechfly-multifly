from __future__ import annotations

from dataclasses import FrozenInstanceError
from types import MappingProxyType

import numpy as np
import pytest

from multifly.core.contracts import (
    CONTRACT_VERSION,
    SENSE_SPECS,
    FlyAction,
    FlyObservation,
    Observation,
    SenseSpec,
    Snapshot,
    SteeringCommand,
    check_contract_version,
)


def make_fly(name: str = "fly0") -> FlyObservation:
    return FlyObservation(
        name=name,
        pos=np.array([1.0, 2.0, 0.3]),
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        senses={"odor": np.array([0.5, 0.4, 0.2, 0.1])},
    )


def make_obs() -> Observation:
    return Observation(
        t=0.0,
        flies=(make_fly("fly0"), make_fly("fly1")),
        odor_sources=np.array([[25.0, 0.0, 1.5]]),
    )


def test_contract_version_is_semver() -> None:
    check_contract_version()
    assert CONTRACT_VERSION.count(".") == 2


def test_sense_specs_registry_is_consistent() -> None:
    assert isinstance(SENSE_SPECS, MappingProxyType)
    for key, spec in SENSE_SPECS.items():
        assert spec.key == key
        assert spec.shape
        assert spec.dtype.kind in "fiu"
        assert spec.unit
        assert spec.frame
        assert len(spec.axis_labels) == len(spec.shape)
    with pytest.raises(TypeError):
        SENSE_SPECS["vision"] = SENSE_SPECS["odor"]  # type: ignore[index]


def test_odor_axis_order_is_fixed() -> None:
    assert SENSE_SPECS["odor"].axis_labels == (("LMax", "RMax", "LAntenna", "RAntenna"),)


def test_sense_spec_rejects_bad_metadata() -> None:
    with pytest.raises(ValueError, match="shape"):
        SenseSpec(
            key="bad",
            shape=(0,),
            dtype=np.float64,
            unit="a.u.",
            frame="sensor",
            axis_labels=(None,),
        )
    with pytest.raises(ValueError, match="axis-label"):
        SenseSpec(
            key="bad",
            shape=(3,),
            dtype=np.float64,
            unit="a.u.",
            frame="sensor",
            axis_labels=(),
        )
    with pytest.raises(ValueError, match="labels"):
        SenseSpec(
            key="bad",
            shape=(3,),
            dtype=np.float64,
            unit="a.u.",
            frame="sensor",
            axis_labels=(("x", "y"),),
        )
    with pytest.raises(ValueError, match="sample_period_s"):
        SenseSpec(
            key="bad",
            shape=(3,),
            dtype=np.float64,
            unit="a.u.",
            frame="sensor",
            axis_labels=(None,),
            sample_period_s=0.0,
        )


def test_fly_observation_copies_and_freezes_arrays() -> None:
    source = np.array([1.0, 2.0, 0.3])
    fly = FlyObservation(
        name="fly0",
        pos=source,
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        senses={"odor": np.zeros(4)},
    )
    source[0] = 99.0
    assert fly.pos[0] == 1.0
    with pytest.raises(ValueError, match="read-only"):
        fly.pos[0] = 0.0


def test_fly_observation_rejects_bad_shapes() -> None:
    with pytest.raises(ValueError, match="shape"):
        FlyObservation(
            name="fly0",
            pos=np.zeros(2),
            quat=np.array([1.0, 0.0, 0.0, 0.0]),
            senses={"odor": np.zeros(4)},
        )
    with pytest.raises(ValueError, match="shape"):
        FlyObservation(
            name="fly0",
            pos=np.zeros(3),
            quat=np.zeros(3),
            senses={"odor": np.zeros(4)},
        )
    with pytest.raises(ValueError, match="shape"):
        FlyObservation(
            name="fly0",
            pos=np.zeros(3),
            quat=np.array([1.0, 0.0, 0.0, 0.0]),
            senses={"odor": np.zeros(3)},
        )


def test_fly_observation_rejects_non_finite_values() -> None:
    with pytest.raises(ValueError, match="NaN or infinity"):
        FlyObservation(
            name="fly0",
            pos=np.array([1.0, np.nan, 0.0]),
            quat=np.array([1.0, 0.0, 0.0, 0.0]),
            senses={"odor": np.zeros(4)},
        )
    with pytest.raises(ValueError, match="NaN or infinity"):
        FlyObservation(
            name="fly0",
            pos=np.zeros(3),
            quat=np.array([1.0, 0.0, 0.0, 0.0]),
            senses={"odor": np.array([0.0, np.inf, 0.0, 0.0])},
        )


def test_fly_observation_rejects_unknown_sense_keys() -> None:
    with pytest.raises(ValueError, match="unknown sense 'vision'"):
        FlyObservation(
            name="fly0",
            pos=np.zeros(3),
            quat=np.array([1.0, 0.0, 0.0, 0.0]),
            senses={"vision": np.zeros((2, 721, 2))},
        )


def test_fly_observation_requires_a_mapping_of_arrays() -> None:
    with pytest.raises(ValueError, match="mapping"):
        FlyObservation(
            name="fly0",
            pos=np.zeros(3),
            quat=np.array([1.0, 0.0, 0.0, 0.0]),
            senses=[("odor", np.zeros(4))],  # type: ignore[arg-type]
        )


def test_fly_observation_freezes_the_senses_mapping() -> None:
    fly = make_fly()
    with pytest.raises(TypeError):
        fly.senses["wind"] = np.zeros(3)  # type: ignore[index]


def test_fly_observation_copies_writable_sense_arrays() -> None:
    odor = np.zeros(4)
    fly = FlyObservation(
        name="fly0",
        pos=np.zeros(3),
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        senses={"odor": odor},
    )
    odor[0] = 99.0
    assert fly.senses["odor"][0] == 0.0
    with pytest.raises(ValueError, match="read-only"):
        fly.senses["odor"][0] = 1.0


def test_fly_observation_keeps_read_only_sense_arrays_by_reference() -> None:
    odor = np.zeros(4)
    odor.setflags(write=False)
    fly = FlyObservation(
        name="fly0",
        pos=np.zeros(3),
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        senses={"odor": odor},
    )
    assert fly.senses["odor"] is odor


def test_fly_observation_coerces_to_the_spec_dtype() -> None:
    fly = FlyObservation(
        name="fly0",
        pos=np.zeros(3),
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        senses={"odor": np.zeros(4, dtype=np.float32)},
    )
    assert fly.senses["odor"].dtype == np.float64


def test_contact_accepts_any_leading_length() -> None:
    fly = FlyObservation(
        name="fly0",
        pos=np.zeros(3),
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        senses={"contact": np.zeros((36, 3))},
    )
    assert fly.senses["contact"].shape == (36, 3)
    with pytest.raises(ValueError, match="shape"):
        FlyObservation(
            name="fly0",
            pos=np.zeros(3),
            quat=np.array([1.0, 0.0, 0.0, 0.0]),
            senses={"contact": np.zeros((36, 2))},
        )


def test_empty_senses_is_allowed() -> None:
    fly = FlyObservation(
        name="fly0",
        pos=np.zeros(3),
        quat=np.array([1.0, 0.0, 0.0, 0.0]),
        senses={},
    )
    assert dict(fly.senses) == {}


def test_sense_helper_reports_available_keys() -> None:
    fly = make_fly()
    np.testing.assert_array_equal(fly.sense("odor"), [0.5, 0.4, 0.2, 0.1])
    with pytest.raises(KeyError, match="available senses: odor"):
        fly.sense("wind")


def test_fly_observation_is_frozen() -> None:
    fly = make_fly()
    with pytest.raises(FrozenInstanceError):
        fly.name = "other"


def test_steering_command_accepts_the_official_range() -> None:
    command = SteeringCommand(left=-0.5, right=1.5)
    assert command.left == -0.5
    assert command.right == 1.5
    assert isinstance(command.left, float)


@pytest.mark.parametrize("value", [-0.5001, 1.5001, np.nan, np.inf, -np.inf])
def test_steering_command_rejects_out_of_range_or_non_finite(value: float) -> None:
    with pytest.raises(ValueError, match="SteeringCommand"):
        SteeringCommand(left=value, right=1.0)
    with pytest.raises(ValueError, match="SteeringCommand"):
        SteeringCommand(left=1.0, right=value)


def test_steering_command_is_frozen() -> None:
    command = SteeringCommand(left=1.0, right=0.5)
    with pytest.raises(FrozenInstanceError):
        command.left = 0.0


def test_fly_action_validates_joint_and_adhesion_counts() -> None:
    action = FlyAction(joints=np.zeros(42), adhesion=np.ones(6))
    assert action.adhesion.dtype == np.int8
    with pytest.raises(ValueError, match="shape"):
        FlyAction(joints=np.zeros(41), adhesion=np.ones(6))
    with pytest.raises(ValueError, match="shape"):
        FlyAction(joints=np.zeros(42), adhesion=np.ones(5))


def test_fly_action_rejects_non_binary_adhesion() -> None:
    with pytest.raises(ValueError, match="0 or 1"):
        FlyAction(joints=np.zeros(42), adhesion=np.full(6, 2))


def test_observation_rejects_duplicate_names() -> None:
    with pytest.raises(ValueError, match="duplicate fly names"):
        Observation(
            t=0.0,
            flies=(make_fly("same"), make_fly("same")),
            odor_sources=np.array([[1.0, 0.0, 0.0]]),
        )


def test_observation_fly_lookup() -> None:
    obs = make_obs()
    assert obs.fly("fly1").name == "fly1"
    with pytest.raises(KeyError):
        obs.fly("missing")


def test_snapshot_validates_vectors() -> None:
    obs = make_obs()
    snap = Snapshot(t=0.0, qpos=np.zeros(10), qvel=np.zeros(9), obs=obs)
    assert snap.qpos.flags.writeable is False
    with pytest.raises(ValueError, match="1-D"):
        Snapshot(t=0.0, qpos=np.zeros((2, 2)), qvel=np.zeros(9), obs=obs)

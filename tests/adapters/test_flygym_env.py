from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

from multifly.core.config import SIM_TIMESTEP, Config

if TYPE_CHECKING:
    from multifly.adapters.flygym_env import FlyGymEnvironment

pytestmark = [pytest.mark.slow, pytest.mark.sim]


def _make_env(**overrides) -> FlyGymEnvironment:
    payload = {
        "run": {"duration": 2e-4},
        "flies": {"n": 2},
        "viewer": {"enabled": False, "mode": "off"},
    }
    payload.update(overrides)
    cfg = Config.model_validate(payload)

    from multifly.adapters.flygym_env import FlyGymEnvironment

    return FlyGymEnvironment(cfg)


def _controllers(env):
    from multifly.adapters.gait import load_gait_cycle
    from multifly.controllers.straight_walk import StraightWalkController

    gait = load_gait_cycle(samples=64)
    return {name: StraightWalkController(gait, timestep=SIM_TIMESTEP) for name in env.fly_names}


@pytest.mark.parametrize("n_flies", [2, 4])
def test_multi_fly_reset_step_and_snapshot(n_flies: int) -> None:
    pytest.importorskip("flygym")

    env = _make_env(flies={"n": n_flies})
    try:
        obs = env.reset(seed=0)
        assert len(obs.flies) == n_flies
        assert [fly.name for fly in obs.flies] == list(env.fly_names)
        for fly in obs.flies:
            assert fly.pos.shape == (3,)
            assert fly.quat.shape == (4,)
            assert np.linalg.norm(fly.quat) == pytest.approx(1.0)
            assert set(fly.senses) == {"odor", "contact"}
            assert fly.senses["odor"].shape == (4,)
            assert fly.senses["contact"].shape == (36, 3)

        controllers = _controllers(env)
        for _ in range(2):
            actions = {name: controllers[name].act(obs.fly(name)) for name in env.fly_names}
            obs = env.step(actions)

        snapshot = env.snapshot()
        assert snapshot.t == pytest.approx(obs.t)
        assert snapshot.t == pytest.approx(2 * SIM_TIMESTEP)
        assert snapshot.qpos.ndim == 1
        assert snapshot.qvel.ndim == 1
        assert len(snapshot.obs.flies) == n_flies

        # Two resets from the same construction must be bit-identical.
        first_qpos = snapshot.qpos.copy()
        first_pos = obs.fly("fly0").pos.copy()
        for controller in controllers.values():
            controller.reset()
        obs = env.reset(seed=0)
        for _ in range(2):
            actions = {name: controllers[name].act(obs.fly(name)) for name in env.fly_names}
            obs = env.step(actions)
        np.testing.assert_array_equal(env.snapshot().qpos, first_qpos)
        np.testing.assert_array_equal(obs.fly("fly0").pos, first_pos)
    finally:
        env.close()


def test_odor_matches_independent_inverse_square_model() -> None:
    pytest.importorskip("flygym")
    from scipy.spatial.transform import Rotation

    source = np.array([15.0, 5.0, 3.0])
    peak = 2.5
    env = _make_env(world={"odor_sources": [source.tolist()], "peak_intensity": [[peak]]})
    try:
        obs = env.reset(seed=0)
        fly = env._sim.world.fly_lookup["fly0"]
        names = [segment.name for segment in fly.get_bodysegs_order()]
        positions = env._sim.get_body_positions("fly0")
        rotations = env._sim.get_body_rotations("fly0")

        sensors = (
            ("c_rostrum", (-0.15, 0.15, -0.15)),
            ("c_rostrum", (-0.15, -0.15, -0.15)),
            ("l_funiculus", (0.02, 0.0, -0.10)),
            ("r_funiculus", (0.02, 0.0, -0.10)),
        )
        expected = np.empty(4)
        for index, (segment, offset) in enumerate(sensors):
            body = names.index(segment)
            # scipy's Rotation wants xyzw; get_body_rotations returns wxyz.
            w, x, y, z = rotations[body]
            world_offset = Rotation.from_quat([x, y, z, w]).apply(offset)
            point = positions[body] + world_offset
            expected[index] = peak / np.sum((point - source) ** 2)

        np.testing.assert_allclose(obs.fly("fly0").senses["odor"], expected, rtol=1e-10)
    finally:
        env.close()


def test_adhesion_disabled_still_steps() -> None:
    pytest.importorskip("flygym")

    env = _make_env(flies={"n": 2, "enable_adhesion": False})
    try:
        obs = env.reset(seed=0)
        controllers = _controllers(env)
        for _ in range(5):
            actions = {name: controllers[name].act(obs.fly(name)) for name in env.fly_names}
            obs = env.step(actions)
        assert obs.t == pytest.approx(5 * SIM_TIMESTEP)
        for name in env.fly_names:
            assert env._sim.world.fly_lookup[name].leg_to_adhesionactuator == {}
    finally:
        env.close()


def test_ground_contact_sensors_are_not_added() -> None:
    pytest.importorskip("flygym")

    # FlyGym 2.1.0 names these sensors without the fly prefix, so adding them
    # for two flies fails at compile time (ADR-0003, decision 8).
    env = _make_env(flies={"n": 2})
    try:
        assert env._sim.world.legpos_to_groundcontactsensors_by_fly is None
    finally:
        env.close()


def test_inter_fly_collision_is_explicitly_unsupported() -> None:
    pytest.importorskip("flygym")
    from multifly.adapters.flygym_env import FlyGymEnvironment

    cfg = Config.model_validate({"world": {"inter_fly_collision": True}})
    with pytest.raises(NotImplementedError, match="inter_fly_collision"):
        FlyGymEnvironment(cfg)


def test_multi_dimensional_odor_is_explicitly_unsupported() -> None:
    pytest.importorskip("flygym")
    from multifly.adapters.flygym_env import FlyGymEnvironment

    cfg = Config.model_validate({"world": {"peak_intensity": [[1.0, 2.0]]}})
    with pytest.raises(NotImplementedError, match="scalar per sensor"):
        FlyGymEnvironment(cfg)

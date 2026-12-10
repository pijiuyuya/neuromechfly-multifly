from __future__ import annotations

import numpy as np
import pytest

from multifly.core.config import SIM_TIMESTEP, Config

pytestmark = [pytest.mark.slow, pytest.mark.sim]


@pytest.mark.parametrize("n_flies", [2, 4])
def test_multi_fly_reset_step_and_snapshot(n_flies: int) -> None:
    pytest.importorskip("flygym")

    from multifly.adapters.flygym_env import FlyGymEnvironment
    from multifly.adapters.gait import load_gait_cycle
    from multifly.controllers.straight_walk import StraightWalkController

    cfg = Config.model_validate(
        {
            "run": {"duration": 2e-4},
            "flies": {"n": n_flies},
            "viewer": {"enabled": False, "mode": "off"},
        }
    )
    env = FlyGymEnvironment(cfg)
    try:
        obs = env.reset(seed=0)
        assert len(obs.flies) == n_flies
        assert [fly.name for fly in obs.flies] == list(env.fly_names)
        for fly in obs.flies:
            assert fly.pos.shape == (3,)
            assert fly.quat.shape == (4,)
            assert np.linalg.norm(fly.quat) == pytest.approx(1.0)
            assert fly.odor.shape == (4,)

        gait = load_gait_cycle(samples=64)
        controllers = {
            name: StraightWalkController(gait, timestep=SIM_TIMESTEP) for name in env.fly_names
        }

        for _ in range(2):
            actions = {name: controllers[name].act(obs.fly(name)) for name in env.fly_names}
            obs = env.step(actions)

        snapshot = env.snapshot()
        assert snapshot.t == pytest.approx(obs.t)
        assert snapshot.t == pytest.approx(2 * SIM_TIMESTEP)
        assert snapshot.qpos.ndim == 1
        assert snapshot.qvel.ndim == 1
        assert len(snapshot.obs.flies) == n_flies
    finally:
        env.close()


def test_inter_fly_collision_is_explicitly_unsupported() -> None:
    pytest.importorskip("flygym")
    from multifly.adapters.flygym_env import FlyGymEnvironment

    cfg = Config.model_validate({"world": {"inter_fly_collision": True}})
    with pytest.raises(NotImplementedError, match="inter_fly_collision"):
        FlyGymEnvironment(cfg)

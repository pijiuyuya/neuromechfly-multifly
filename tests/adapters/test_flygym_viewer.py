"""Tests for the adapter-side odor overlay.

These need MuJoCo but not an OpenGL context: ``mjv_initGeom`` only fills a
``MjvScene`` struct, so the drawing helper can be checked headlessly.
"""

from __future__ import annotations

import numpy as np
import pytest

pytestmark = [pytest.mark.sim]


def _scene(maxgeom: int = 4):
    pytest.importorskip("mujoco")
    import mujoco

    model = mujoco.MjModel.from_xml_string(
        "<mujoco><worldbody><geom type='sphere' size='0.1'/></worldbody></mujoco>"
    )
    return mujoco, mujoco.MjvScene(model, maxgeom=maxgeom)


def test_draw_odor_markers_populates_the_user_scene() -> None:
    mujoco, scene = _scene()
    from multifly.adapters.flygym_viewer import draw_odor_markers

    draw_odor_markers(scene, np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]))

    assert scene.ngeom == 2
    np.testing.assert_allclose(scene.geoms[0].pos, [1.0, 2.0, 3.0])
    np.testing.assert_allclose(scene.geoms[1].pos, [4.0, 5.0, 6.0])
    assert scene.geoms[0].type == mujoco.mjtGeom.mjGEOM_SPHERE


def test_repeated_draws_do_not_accumulate_markers() -> None:
    _, scene = _scene()
    from multifly.adapters.flygym_viewer import draw_odor_markers

    draw_odor_markers(scene, np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]))
    draw_odor_markers(scene, np.array([[7.0, 8.0, 9.0]]))

    assert scene.ngeom == 1
    np.testing.assert_allclose(scene.geoms[0].pos, [7.0, 8.0, 9.0])


def test_an_empty_overlay_clears_previous_markers() -> None:
    _, scene = _scene()
    from multifly.adapters.flygym_viewer import draw_odor_markers

    draw_odor_markers(scene, np.array([[1.0, 2.0, 3.0]]))
    draw_odor_markers(scene, [])

    assert scene.ngeom == 0


def test_invalid_source_shape_is_rejected() -> None:
    _, scene = _scene()
    from multifly.adapters.flygym_viewer import draw_odor_markers

    with pytest.raises(ValueError, match="shape"):
        draw_odor_markers(scene, np.zeros((2, 2)))


_FREE_BODY_XML = """
<mujoco>
  <worldbody>
    <body name="body" pos="0 0 0">
      <freejoint/>
      <geom type="sphere" size="0.1"/>
    </body>
  </worldbody>
</mujoco>
"""


def _free_body():
    mujoco = pytest.importorskip("mujoco")
    model = mujoco.MjModel.from_xml_string(_FREE_BODY_XML)
    return mujoco, model, mujoco.MjData(model)


def test_apply_state_writes_qpos_qvel_and_forward_kinematics() -> None:
    _, model, data = _free_body()
    from multifly.adapters.flygym_viewer import apply_state

    qpos = np.array([1.0, 2.0, 3.0, 1.0, 0.0, 0.0, 0.0])
    qvel = np.arange(6, dtype=np.float64)

    apply_state(model, data, qpos, qvel)

    np.testing.assert_allclose(data.qpos, qpos)
    np.testing.assert_allclose(data.qvel, qvel)
    np.testing.assert_allclose(data.xpos[1], [1.0, 2.0, 3.0])


def test_apply_state_rejects_bad_shapes_and_values() -> None:
    _, model, data = _free_body()
    from multifly.adapters.flygym_viewer import apply_state

    good_qpos = np.array([1.0, 2.0, 3.0, 1.0, 0.0, 0.0, 0.0])
    good_qvel = np.zeros(6)

    with pytest.raises(ValueError, match="qpos"):
        apply_state(model, data, np.zeros(6), good_qvel)
    with pytest.raises(ValueError, match="qvel"):
        apply_state(model, data, good_qpos, np.zeros(5))
    with pytest.raises(ValueError, match="NaN"):
        apply_state(model, data, np.full(7, np.nan), good_qvel)

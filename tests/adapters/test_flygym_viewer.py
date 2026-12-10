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

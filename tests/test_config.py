from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from multifly.core.config import Config, load_config


def test_defaults_are_valid() -> None:
    cfg = Config()
    assert cfg.flies.n == 2
    assert cfg.world.odor_sources == [(25.0, 0.0, 1.5)]
    assert cfg.controller.type == "straight"


def test_yaml_roundtrip(tmp_path: Path) -> None:
    cfg = Config()
    cfg.run.name = "roundtrip"
    cfg.flies.n = 4
    path = tmp_path / "config.yaml"
    cfg.to_yaml(path)
    loaded = Config.from_yaml(path)
    assert loaded == cfg
    assert loaded.fingerprint() == cfg.fingerprint()


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        Config.model_validate({"run": {"name": "x", "typo": 1}})


def test_mismatched_odor_source_count_is_rejected() -> None:
    with pytest.raises(ValidationError, match="same length"):
        Config.model_validate(
            {
                "world": {
                    "odor_sources": [[25.0, 0.0, 1.5], [10.0, 0.0, 1.5]],
                    "peak_intensity": [[1.0]],
                }
            }
        )


def test_decision_interval_must_be_a_whole_number_of_steps() -> None:
    with pytest.raises(ValidationError, match="integer multiple"):
        Config.model_validate({"controller": {"decision_interval": 0.00015}})


def test_follow_fly_must_exist() -> None:
    with pytest.raises(ValidationError, match="follow_fly"):
        Config.model_validate({"flies": {"n": 2}, "viewer": {"follow_fly": 2}})


def test_fingerprint_changes_with_meaningful_fields() -> None:
    a = Config()
    b = Config.model_validate({"flies": {"n": 4}})
    assert a.fingerprint() != b.fingerprint()
    assert a.fingerprint() == Config().fingerprint()


def test_yaml_top_level_must_be_mapping(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("- not\n- a\n- mapping\n", encoding="utf-8")
    with pytest.raises(ValueError, match="mapping"):
        Config.from_yaml(path)


REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ["default.yaml", "m0_n4.yaml", "m2_n4.yaml"])
def test_shipped_configs_load(name: str) -> None:
    cfg = load_config(REPO_ROOT / "configs" / name)
    assert cfg.run.name
    assert 1 <= cfg.flies.n <= 4

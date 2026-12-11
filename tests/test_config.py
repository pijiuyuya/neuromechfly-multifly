from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from multifly.core.config import Config, load_config


def test_defaults_are_valid() -> None:
    cfg = Config()
    assert cfg.flies.n == 2
    assert cfg.flies.heading == "source"
    assert cfg.world.odor_sources == [(25.0, 0.0, 1.5)]
    assert cfg.controller.type == "straight"
    assert cfg.steering.type == "none"
    assert cfg.steering.commands == []
    assert cfg.logging.enabled is True
    assert cfg.logging.interval_steps == 500
    assert cfg.logging.states_every == 10
    assert cfg.logging.senses == ["odor"]
    assert cfg.metrics.success_radius == 2.0


def test_run_name_must_be_a_safe_directory_name() -> None:
    with pytest.raises(ValidationError, match="run.name"):
        Config.model_validate({"run": {"name": "nested/demo"}})
    with pytest.raises(ValidationError, match="run.name"):
        Config.model_validate({"run": {"name": "-starts-with-dash"}})


def test_logging_interval_must_be_a_whole_number_of_steps() -> None:
    with pytest.raises(ValidationError, match="integer multiple"):
        Config.model_validate({"logging": {"interval": 0.00015}})


def test_logging_cadences_must_divide_one_another() -> None:
    with pytest.raises(ValidationError, match="divide"):
        Config.model_validate({"logging": {"interval": 0.05, "states_every": 7}})


def test_states_may_be_sparser_than_the_jsonl_interval() -> None:
    cfg = Config.model_validate({"logging": {"interval": 0.05, "states_every": 1000}})
    assert cfg.logging.states_every == 1000


def test_logging_senses_must_be_known() -> None:
    with pytest.raises(ValidationError, match="unknown keys"):
        Config.model_validate({"logging": {"senses": ["odor", "smell"]}})


def test_logging_senses_must_not_repeat() -> None:
    with pytest.raises(ValidationError, match="duplicate"):
        Config.model_validate({"logging": {"senses": ["odor", "odor"]}})


def test_logging_senses_may_be_empty() -> None:
    cfg = Config.model_validate({"logging": {"senses": []}})
    assert cfg.logging.senses == []


@pytest.mark.parametrize("radius", [0.0, -1.0])
def test_success_radius_must_be_positive(radius: float) -> None:
    with pytest.raises(ValidationError, match="success_radius"):
        Config.model_validate({"metrics": {"success_radius": radius}})


def test_decision_steps_converts_the_interval() -> None:
    assert Config().controller.decision_steps == 500
    cfg = Config.model_validate({"controller": {"decision_interval": 0.01}})
    assert cfg.controller.decision_steps == 100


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


def test_flies_heading_must_be_source_or_random() -> None:
    with pytest.raises(ValidationError, match="flies.heading"):
        Config.model_validate({"flies": {"heading": "sideways"}})


def test_follow_fly_must_exist() -> None:
    with pytest.raises(ValidationError, match="follow_fly"):
        Config.model_validate({"flies": {"n": 2}, "viewer": {"follow_fly": 2}})


def test_scripted_steering_requires_a_turning_controller() -> None:
    with pytest.raises(ValidationError, match="requires controller.type='turning'"):
        Config.model_validate(
            {
                "flies": {"n": 2},
                "steering": {"type": "scripted", "commands": [[1.0, 1.0], [1.0, 1.0]]},
            }
        )


def test_scripted_steering_needs_one_command_per_fly() -> None:
    with pytest.raises(ValidationError, match="has 1 entries"):
        Config.model_validate(
            {
                "flies": {"n": 2},
                "controller": {"type": "turning"},
                "steering": {"type": "scripted", "commands": [[1.0, 1.0]]},
            }
        )


def test_scripted_command_must_be_within_the_drive_range() -> None:
    with pytest.raises(ValidationError, match=r"steering\.commands\[0\]\.left"):
        Config.model_validate(
            {
                "flies": {"n": 1},
                "controller": {"type": "turning"},
                "steering": {"type": "scripted", "commands": [[2.0, 1.0]]},
            }
        )


def test_scripted_commands_are_rejected_for_other_types() -> None:
    with pytest.raises(ValidationError, match="only used when steering.type='scripted'"):
        Config.model_validate({"steering": {"type": "none", "commands": [[1.0, 1.0]]}})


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


@pytest.mark.parametrize(
    "name",
    ["default.yaml", "m0_n4.yaml", "m1_turning_n2.yaml", "m2_n4.yaml", "m2_n4_random.yaml"],
)
def test_shipped_configs_load(name: str) -> None:
    cfg = load_config(REPO_ROOT / "configs" / name)
    assert cfg.run.name
    assert 1 <= cfg.flies.n <= 4

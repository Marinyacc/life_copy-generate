from __future__ import annotations

import pytest

pytest.importorskip("life_copy")

from life_copy.config import load_config
from life_copy.models import Script
from life_copy.render.shot_planner import Shot, build_shots


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    return load_config()


def test_build_shots_produces_60_to_80_shots(
    config, valid_script_dict: dict
) -> None:
    script = Script.model_validate(valid_script_dict)

    shots = build_shots(script, config)

    assert config.render.min_shots <= len(shots) <= config.render.max_shots
    assert all(isinstance(shot, Shot) for shot in shots)


def test_shots_have_global_continuous_indices(
    config, valid_script_dict: dict
) -> None:
    script = Script.model_validate(valid_script_dict)

    shots = build_shots(script, config)

    assert [shot.index for shot in shots] == list(range(1, len(shots) + 1))
    assert shots[0].shot_id == "shot_001"
    assert shots[-1].shot_id == f"shot_{len(shots):03d}"


def test_each_shot_has_narration_and_image_prompt(
    config, valid_script_dict: dict
) -> None:
    script = Script.model_validate(valid_script_dict)

    shots = build_shots(script, config)

    assert all(shot.narration for shot in shots)
    assert all(shot.image_prompt for shot in shots)
    assert all(
        config.render.min_shot_narration_chars
        <= len(shot.narration)
        <= config.render.max_shot_narration_chars
        for shot in shots
    )


def test_shots_include_narration_in_image_prompt(
    config, valid_script_dict: dict
) -> None:
    script = Script.model_validate(valid_script_dict)

    shots = build_shots(script, config)

    assert all(
        shot.narration.strip("。！？；!?;，、： \n\t") in shot.image_prompt
        for shot in shots
    )
    assert len({shot.image_prompt for shot in shots}) == len(shots)


def test_shots_do_not_start_with_punctuation(
    config, valid_script_dict: dict
) -> None:
    script = Script.model_validate(valid_script_dict)

    shots = build_shots(script, config)

    leading_punctuation = "。！？；!?;，、："
    assert all(
        shot.narration[:1] not in leading_punctuation for shot in shots
    )


def test_build_shots_never_leaves_a_short_tail(
    config, valid_script_dict: dict
) -> None:
    chapters = [
        {**chapter, "narration": "旁" * 450}
        for chapter in valid_script_dict["chapters"]
    ]
    script = Script.model_validate({**valid_script_dict, "chapters": chapters})

    shots = build_shots(script, config)

    assert all(
        config.render.min_shot_narration_chars
        <= len(shot.narration)
        <= config.render.max_shot_narration_chars
        for shot in shots
    )
    assert config.render.min_shots <= len(shots) <= config.render.max_shots


def test_shot_planning_fails_when_text_cannot_fill_min_shots(
    config, valid_script_dict: dict
) -> None:
    config = config.model_copy(
        update={
            "render": config.render.model_copy(
                update={
                    "min_shots": 200,
                    "max_shots": 220,
                    "min_shot_narration_chars": 12,
                    "max_shot_narration_chars": 26,
                }
            )
        }
    )
    script = Script.model_validate(valid_script_dict)

    with pytest.raises(Exception):
        build_shots(script, config)

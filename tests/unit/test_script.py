from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("life_copy")

from life_copy.config import load_config
from life_copy.models import Chapter, Script
from life_copy.providers.copy_provider import (
    estimate_duration_seconds,
    normalize_script,
    validate_script,
)


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    return load_config()


def test_valid_script_passes_validation(valid_script_dict: dict, config) -> None:
    script = Script.model_validate(valid_script_dict)

    result = validate_script(script, config)

    assert result.valid is True
    assert result.errors == []


def test_chapter_count_outside_range_fails(valid_script_dict: dict, config) -> None:
    script = Script.model_validate(
        {**valid_script_dict, "chapters": valid_script_dict["chapters"][:2]}
    )

    result = validate_script(script, config)

    assert result.valid is False
    assert any("章节" in error or "chapter" in error.lower() for error in result.errors)


def test_short_narration_fails_validation(valid_script_dict: dict, config) -> None:
    chapters = [dict(valid_script_dict["chapters"][0], narration="太短。")]
    script = Script.model_validate({**valid_script_dict, "chapters": chapters})

    result = validate_script(script, config)

    assert result.valid is False


def test_normalize_script_sorts_and_renumbers_chapters(valid_script_dict: dict) -> None:
    chapters = list(reversed(valid_script_dict["chapters"]))
    script = Script.model_validate({**valid_script_dict, "chapters": chapters})

    normalized = normalize_script(script, "如果人生可以重来一次")

    assert [chapter.index for chapter in normalized.chapters] == [1, 2, 3]
    assert normalized.chapters[0].heading == "第一周目"
    assert normalized.video_id == "如果人生可以重来一次"


def test_normalize_script_overrides_provider_video_id(
    valid_script_dict: dict,
) -> None:
    script = Script.model_validate(valid_script_dict)

    normalized = normalize_script(script, "local-slug")

    assert normalized.video_id == "local-slug"


def test_unknown_bgm_mood_falls_back_to_calm(valid_script_dict: dict) -> None:
    chapters = [dict(valid_script_dict["chapters"][0], bgm_mood="unknown-mood")]
    script = Script.model_validate({**valid_script_dict, "chapters": chapters})

    normalized = normalize_script(script, "slug")

    assert normalized.chapters[0].bgm_mood == "calm"


def test_estimated_duration_is_within_configured_bounds(
    valid_script_dict: dict, config
) -> None:
    script = Script.model_validate(valid_script_dict)

    duration = estimate_duration_seconds(script, config)

    assert config.copy.min_duration_seconds <= duration <= config.copy.max_duration_seconds


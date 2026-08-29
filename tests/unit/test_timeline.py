from __future__ import annotations

import pytest

pytest.importorskip("life_copy")

from life_copy.config import load_config
from life_copy.render.shot_planner import Shot
from life_copy.render.timeline import build_timeline


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    return load_config()


def test_timeline_scene_order_and_duration_formula(
    valid_shot_dicts: list[dict], config
) -> None:
    shots = [Shot.model_validate(shot) for shot in valid_shot_dicts[:3]]
    durations = {
        "hook": 2.0,
        "shot_001": 6.0,
        "shot_002": 5.0,
        "shot_003": 7.0,
        "ending": 3.0,
    }

    timeline = build_timeline(shots, durations, config)

    assert [scene.kind for scene in timeline.scenes] == [
        "intro",
        "shot",
        "shot",
        "shot",
        "ending",
    ]
    assert timeline.scenes[0].duration_seconds == pytest.approx(
        max(config.render.intro_duration, 2.0 + config.render.max_tail_padding)
    )
    expected_final = sum(scene.duration_seconds for scene in timeline.scenes) - (
        (len(timeline.scenes) - 1) * config.render.transition_duration
    )
    assert timeline.final_duration_seconds == pytest.approx(expected_final)


def test_timeline_transitions_shift_scene_starts(config) -> None:
    shots = [
        Shot(
            shot_id="shot_001",
            chapter_index=1,
            index=1,
            narration="旁白一",
            image_prompt="画面一",
            bgm_mood="calm",
        )
    ]
    durations = {
        "hook": 1.0,
        "shot_001": 2.0,
        "ending": 1.0,
    }

    timeline = build_timeline(shots, durations, config)

    intro_duration = max(config.render.intro_duration, 1.0 + config.render.max_tail_padding)
    shot_duration = max(
        config.render.min_shot_duration, 2.0 + config.render.max_tail_padding
    )
    assert timeline.scenes[1].start_seconds == pytest.approx(
        intro_duration - config.render.transition_duration
    )
    assert timeline.scenes[2].start_seconds == pytest.approx(
        intro_duration
        + shot_duration
        - 2 * config.render.transition_duration
    )

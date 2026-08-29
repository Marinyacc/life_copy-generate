from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("life_copy")

from life_copy.config import load_config
from life_copy.models import Script
from life_copy.render.composer import compose
from life_copy.render.ffmpeg import probe_media
from life_copy.render.shot_planner import Shot
from life_copy.render.timeline import build_timeline


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    loaded = load_config()
    return loaded.model_copy(
        update={
            "app": loaded.app.model_copy(update={"output_dir": tmp_path / "output"}),
            "render": loaded.render.model_copy(
                update={
                    "width": 1920,
                    "height": 1080,
                    "fps": 30,
                    "video_codec": "libx264",
                    "min_shot_duration": 1.0,
                    "intro_duration": 1.0,
                    "ending_duration": 1.0,
                    "transition_duration": 0.1,
                }
            ),
        }
    )


def test_rendered_mp4_matches_output_spec(
    config,
    valid_script_dict: dict,
    valid_shot_dicts: list[dict],
    sample_image: Path,
    sample_wav: Path,
    tmp_path: Path,
) -> None:
    script = Script.model_validate(valid_script_dict)
    shots = [Shot.model_validate(shot) for shot in valid_shot_dicts[:3]]
    durations = {
        "hook": 1.0,
        "shot_001": 2.0,
        "shot_002": 2.0,
        "shot_003": 2.0,
        "ending": 1.0,
    }
    timeline = build_timeline(shots, durations, config)
    output = tmp_path / "output.mp4"

    composed = compose(timeline, script, output, config)
    media = probe_media(composed)

    assert media["video_codec"] == "h264"
    assert media["audio_codec"] == "aac"
    assert media["width"] == 1920
    assert media["height"] == 1080
    assert media["fps"] == 30
    assert media["audio_sample_rate"] == 48000
    assert media["duration_seconds"] == pytest.approx(
        timeline.final_duration_seconds, abs=0.5
    )

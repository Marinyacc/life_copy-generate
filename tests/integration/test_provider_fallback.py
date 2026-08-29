from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

pytest.importorskip("life_copy")

from life_copy.config import load_config
from life_copy.models import Script
from life_copy.pipeline.runner import Runner
from life_copy.render.shot_planner import build_shots


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    loaded = load_config()
    return loaded.model_copy(
        update={
            "app": loaded.app.model_copy(
                update={
                    "output_dir": tmp_path / "output",
                    "runs_dir": tmp_path / ".runs",
                }
            ),
            "image": loaded.image.model_copy(
                update={
                    "rate_limit_interval_seconds": 0.0,
                    "rate_limit_retry_after_seconds": 0.0,
                    "max_attempts_per_image": 3,
                }
            ),
            "render": loaded.render.model_copy(
                update={
                    "min_shot_duration": 1.0,
                    "intro_duration": 1.0,
                    "ending_duration": 1.0,
                    "transition_duration": 0.1,
                }
            ),
        }
    )


def test_copy_fallback_and_provider_retry_and_record_switch_reasons(
    config,
    valid_script_dict: dict,
    sample_image: Path,
    sample_wav: Path,
) -> None:
    base_url = config.siliconflow.base_url
    shot_count = len(
        build_shots(Script.model_validate(valid_script_dict), config)
    )

    with respx.mock as mock:
        mock.post(f"{base_url}/chat/completions").mock(
            side_effect=[
                httpx.Response(429, json={"error": {"message": "copy quota"}}),
                httpx.Response(429, json={"error": {"message": "copy quota"}}),
                httpx.Response(200, json=valid_script_dict),
            ]
        )
        image_responses = [
            httpx.Response(500, json={"error": {"message": "image server error"}})
        ]
        image_responses.extend(
            httpx.Response(
                200,
                json={
                    "images": [
                        {"url": f"https://example.com/fallback_{index:03d}.jpg"}
                    ]
                },
            )
            for index in range(1, shot_count + 1)
        )
        mock.post(f"{base_url}/images/generations").mock(
            side_effect=image_responses
        )
        mock.get(url__regex=r"https://example\.com/fallback.*\.jpg").mock(
            return_value=httpx.Response(200, content=sample_image.read_bytes())
        )
        mock.post(f"{base_url}/audio/speech").mock(
            side_effect=[
                httpx.Response(200, json={"error": {"message": "not audio"}}),
                *[
                    httpx.Response(200, content=sample_wav.read_bytes())
                    for _ in range(shot_count + 2)
                ],
            ]
        )

        result = Runner(config, run_id="20260829_001").run_topic("如果人生可以重来一次")

    assert result.status == "succeeded"
    events = (
        config.app.runs_dir / "20260829_001" / "provider_events.jsonl"
    ).read_text(encoding="utf-8")
    assert '"switch_reason": "http_429"' in events
    assert '"status": "switched"' in events
    assert '"stage": "image"' in events
    assert '"stage": "tts"' in events
    assert '"status": "failed"' in events
    assert '"status": "succeeded"' in events

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx

pytest.importorskip("life_copy")

from life_copy.config import load_config
from life_copy.models import Script
from life_copy.pipeline.runner import Runner
from life_copy.render.shot_planner import build_shots
from life_copy.slug import slugify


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
                    "cleanup_intermediates": True,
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


def _mock_siliconflow(
    config,
    mock: respx.MockRouter,
    valid_script_dict: dict,
    image_bytes: bytes,
    wav_bytes: bytes,
    shot_count: int | None = None,
) -> None:
    if shot_count is None:
        shot_count = len(
            build_shots(Script.model_validate(valid_script_dict), config)
        )
    base_url = config.siliconflow.base_url
    mock.post(f"{base_url}/chat/completions").mock(
        return_value=httpx.Response(200, json=valid_script_dict)
    )
    mock.post(f"{base_url}/images/generations").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "images": [
                        {"url": f"https://example.com/shot_{index:03d}.jpg"}
                    ]
                },
            )
            for index in range(1, shot_count + 1)
        ]
    )
    mock.get(url__regex=r"https://example\.com/shot_\d+\.jpg").mock(
        return_value=httpx.Response(200, content=image_bytes)
    )
    mock.post(f"{base_url}/audio/speech").mock(
        side_effect=[
            httpx.Response(200, content=wav_bytes)
            for _ in range(shot_count + 2)
        ]
    )


def test_short_pipeline_creates_mp4_srt_and_cleans_work_dir(
    config,
    valid_script_dict: dict,
    sample_image: Path,
    sample_wav: Path,
) -> None:
    with respx.mock as mock:
        _mock_siliconflow(
            config,
            mock,
            valid_script_dict,
            sample_image.read_bytes(),
            sample_wav.read_bytes(),
        )

        result = Runner(config, run_id="20260829_001").run_topic("如果人生可以重来一次")

    slug = slugify("如果人生可以重来一次")
    assert result.status == "succeeded"
    assert (config.app.output_dir / slug / f"{slug}.mp4").exists()
    assert (config.app.output_dir / slug / f"{slug}.srt").exists()
    assert not (config.app.runs_dir / "20260829_001" / "work" / slug).exists()


def test_pipeline_writes_manifest_succeeded(
    config,
    valid_script_dict: dict,
    sample_image: Path,
    sample_wav: Path,
) -> None:
    with respx.mock as mock:
        _mock_siliconflow(
            config,
            mock,
            valid_script_dict,
            sample_image.read_bytes(),
            sample_wav.read_bytes(),
        )
        Runner(config, run_id="20260829_001").run_topic("如果人生可以重来一次")

    manifest = config.app.runs_dir / "20260829_001" / "manifest.jsonl"
    assert manifest.exists()
    last_line = manifest.read_text(encoding="utf-8").strip().splitlines()[-1]
    record = json.loads(last_line)
    assert record["status"] == "succeeded"
    assert 60 <= record["cost"]["image_count"] <= 80

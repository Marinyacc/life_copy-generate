from __future__ import annotations

import json

import httpx
import pytest
import respx

pytest.importorskip("life_copy")

from life_copy.config import load_config
from life_copy.providers.image_provider import ImageProvider
from life_copy.render.shot_planner import Shot


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    loaded = load_config()
    return loaded.model_copy(
        update={
            "image": loaded.image.model_copy(
                update={
                    "rate_limit_interval_seconds": 0.0,
                    "rate_limit_retry_after_seconds": 0.0,
                    "max_attempts_per_image": 1,
                }
            )
        }
    )


def test_image_request_uses_image_size_field(
    config, sample_image, tmp_path
) -> None:
    shot = Shot(
        shot_id="shot_001",
        chapter_index=1,
        index=1,
        narration="旁白",
        image_prompt="时间之门",
        bgm_mood="calm",
    )
    base_url = config.siliconflow.base_url
    image_url = "https://example.com/shot_001.jpg"

    with respx.mock as mock:
        generate_route = mock.post(f"{base_url}/images/generations").mock(
            return_value=httpx.Response(
                200, json={"images": [{"url": image_url}]}
            )
        )
        download_route = mock.get(image_url).mock(
            return_value=httpx.Response(200, content=sample_image.read_bytes())
        )

        result = ImageProvider(
            config, work_dir=tmp_path / "work", seed=1234
        ).generate(shot, shot_index=1)

    request = json.loads(generate_route.calls[0].request.content)
    assert request["model"] == "Kwai-Kolors/Kolors"
    assert request["prompt"].startswith(config.image.style_prefix)
    assert "image_size" in request
    assert "size" not in request
    assert request["image_size"] == "1024x576"
    assert request["seed"] == 1234
    assert download_route.called is True
    assert result.value.exists()


def test_image_provider_rejects_invalid_download(
    config, sample_image, tmp_path
) -> None:
    shot = Shot(
        shot_id="shot_001",
        chapter_index=1,
        index=1,
        narration="旁白",
        image_prompt="时间之门",
        bgm_mood="calm",
    )
    base_url = config.siliconflow.base_url
    image_url = "https://example.com/corrupt.jpg"

    with respx.mock as mock:
        mock.post(f"{base_url}/images/generations").mock(
            return_value=httpx.Response(
                200, json={"images": [{"url": image_url}]}
            )
        )
        mock.get(image_url).mock(
            return_value=httpx.Response(200, content=b"not an image")
        )

        with pytest.raises(Exception):
            ImageProvider(
                config, work_dir=tmp_path / "work", seed=1234
            ).generate(shot, shot_index=1)


def test_image_provider_paces_successive_requests(
    config, sample_image, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = config.model_copy(
        update={
            "image": config.image.model_copy(
                update={
                    "rate_limit_interval_seconds": 0.2,
                    "max_attempts_per_image": 1,
                }
            )
        }
    )
    sleeps: list[float] = []
    monkeypatch.setattr(
        "life_copy.providers.image_provider.time.sleep",
        lambda seconds: sleeps.append(seconds),
    )
    shots = [
        Shot(
            shot_id="shot_001",
            chapter_index=1,
            index=1,
            narration="旁白",
            image_prompt="时间之门",
            bgm_mood="calm",
        ),
        Shot(
            shot_id="shot_002",
            chapter_index=1,
            index=2,
            narration="旁白二",
            image_prompt="雨夜街角",
            bgm_mood="calm",
        ),
    ]
    base_url = config.siliconflow.base_url
    urls = [
        "https://example.com/shot_001.jpg",
        "https://example.com/shot_002.jpg",
    ]

    with respx.mock as mock:
        mock.post(f"{base_url}/images/generations").mock(
            side_effect=[
                httpx.Response(200, json={"images": [{"url": urls[0]}]}),
                httpx.Response(200, json={"images": [{"url": urls[1]}]}),
            ]
        )
        mock.get(url__regex=r"https://example\.com/shot_\d+\.jpg").mock(
            return_value=httpx.Response(200, content=sample_image.read_bytes())
        )

        provider = ImageProvider(
            config, work_dir=tmp_path / "work", seed=1234
        )
        provider.generate(shots[0], shot_index=1)
        provider.generate(shots[1], shot_index=2)

    assert len(sleeps) == 1
    assert sleeps[0] == pytest.approx(0.2, abs=0.01)

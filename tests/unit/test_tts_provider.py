from __future__ import annotations

import json

import httpx
import pytest
import respx

pytest.importorskip("life_copy")

from life_copy.config import load_config
from life_copy.providers.tts_provider import TTSProvider


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    return load_config()


def test_tts_request_uses_audio_speech_and_input_field(
    config, tmp_path
) -> None:
    base_url = config.siliconflow.base_url
    wav_bytes = b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00"

    with respx.mock as mock:
        route = mock.post(f"{base_url}/audio/speech").mock(
            return_value=httpx.Response(200, content=wav_bytes)
        )

        result = TTSProvider(config, work_dir=tmp_path / "audio").synthesize(
            "这是一段旁白", "narration_shot_001"
        )

    request = json.loads(route.calls[0].request.content)
    assert request["model"] == "fishaudio/fish-speech-1.5"
    assert request["input"] == "这是一段旁白"
    assert "text" not in request
    assert request["voice"] == "fishaudio/fish-speech-1.5:benjamin"
    assert request["response_format"] == "wav"
    assert request["sample_rate"] == 44100
    assert result.value.exists()


def test_tts_provider_writes_binary_response_without_json_parsing(
    config, tmp_path
) -> None:
    base_url = config.siliconflow.base_url
    binary = b"binary-audio-content"

    with respx.mock as mock:
        mock.post(f"{base_url}/audio/speech").mock(
            return_value=httpx.Response(200, content=binary)
        )

        result = TTSProvider(config, work_dir=tmp_path / "audio").synthesize(
            "旁白", "narration_hook"
        )

    assert result.value.read_bytes() == binary

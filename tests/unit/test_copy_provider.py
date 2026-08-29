from __future__ import annotations

import json

import httpx
import pytest
import respx

pytest.importorskip("life_copy")

from life_copy.config import load_config
from life_copy.models import Script
from life_copy.providers.copy_provider import CopyProvider, extract_script_json


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    return load_config()


def test_copy_request_uses_chat_completions_and_config_model(
    config, valid_script_dict: dict
) -> None:
    base_url = config.siliconflow.base_url
    response_json = valid_script_dict

    with respx.mock as mock:
        route = mock.post(f"{base_url}/chat/completions").mock(
            return_value=httpx.Response(200, json=response_json)
        )

        result = CopyProvider(config).generate("如果人生可以重来一次")

    assert route.called is True
    request = json.loads(route.calls[0].request.content)
    assert request["model"] == "deepseek-ai/DeepSeek-V3"
    assert request["messages"][0]["role"] == "system"
    assert request["messages"][1]["content"].startswith("主题：如果人生可以重来一次")
    assert isinstance(result.value, Script)


def test_copy_provider_switches_model_on_429(
    config, valid_script_dict: dict
) -> None:
    base_url = config.siliconflow.base_url
    responses = [
        httpx.Response(429, json={"error": {"message": "TPM limit reached"}}),
        httpx.Response(200, json=valid_script_dict),
    ]

    with respx.mock as mock:
        route = mock.post(f"{base_url}/chat/completions").mock(side_effect=responses)

        result = CopyProvider(config).generate("如果人生可以重来一次")

    assert result.value is not None
    assert route.call_count == 2
    assert json.loads(route.calls[1].request.content)["model"] == (
        "Qwen/Qwen2.5-7B-Instruct"
    )
    assert result.model_switched is True
    assert "http_429" in result.switch_reason


@pytest.mark.parametrize(
    ("content", "expected_video_id"),
    [
        (json.dumps({"video_id": "direct", "title": "直接 JSON"}), "direct"),
        (
            "以下是脚本：\n```json\n"
            + json.dumps({"video_id": "blocked", "title": "代码块"})
            + "\n```",
            "blocked",
        ),
        (
            "前缀说明 " + json.dumps({"video_id": "tail", "title": "尾部 JSON"}) + " 后缀",
            "tail",
        ),
    ],
)
def test_extract_script_json_handles_common_model_outputs(
    content: str, expected_video_id: str
) -> None:
    payload = extract_script_json(content)

    assert payload["video_id"] == expected_video_id


def test_extract_script_json_raises_for_invalid_content() -> None:
    with pytest.raises(Exception):
        extract_script_json("这里没有 JSON")


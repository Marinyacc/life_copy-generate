from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("life_copy")

from life_copy.config import ConfigurationError, load_config


def test_default_config_uses_documented_model_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")

    path = tmp_path / "config.yaml"
    path.write_text("", encoding="utf-8")
    config = load_config(path)

    assert [model.name for model in config.copy.models] == [
        "deepseek-ai/DeepSeek-V3",
        "Qwen/Qwen2.5-7B-Instruct",
    ]
    assert [model.json_mode for model in config.copy.models] == [
        False,
        True,
    ]
    assert [model.name for model in config.image.models] == [
        "Kwai-Kolors/Kolors",
    ]
    assert config.image.rate_limit_interval_seconds == 30.0
    assert config.image.rate_limit_retry_after_seconds == 65.0
    assert config.image.max_attempts_per_image == 8
    assert [model.name for model in config.tts.models] == [
        "fnlp/MOSS-TTSD-v0.5",
    ]


def test_default_shot_and_image_limits_match_multishot_design(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")

    path = tmp_path / "config.yaml"
    path.write_text("", encoding="utf-8")
    config = load_config(path)

    assert config.render.min_shots == 60
    assert config.render.max_shots == 80
    assert config.render.target_shot_duration == 5.0
    assert config.render.preset == "fast"
    assert config.render.zoompan_input_scale == 1.5
    assert config.cost_limits.max_images == 80


def test_api_key_is_read_from_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SILICONFLOW_API_KEY", "env-secret")

    config = load_config()

    assert config.siliconflow.api_key == "env-secret"


def test_missing_api_key_raises_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SILICONFLOW_API_KEY", raising=False)
    monkeypatch.setattr("life_copy.config.load_dotenv", lambda: None)

    with pytest.raises(ConfigurationError, match="SILICONFLOW_API_KEY"):
        load_config()


def test_empty_copy_model_list_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    path = tmp_path / "config.yaml"
    path.write_text("copy:\n  models: []\n", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="models"):
        load_config(path)


def test_invalid_render_parameters_are_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    path = tmp_path / "config.yaml"
    path.write_text("render:\n  width: 100\n  height: 100\n  fps: 0\n", encoding="utf-8")

    with pytest.raises(ConfigurationError):
        load_config(path)

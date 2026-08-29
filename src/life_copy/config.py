from __future__ import annotations

import os
import warnings
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError, model_validator

warnings.filterwarnings(
    "ignore",
    message=r'Field name "copy" in "AppConfig" shadows an attribute',
)


class ConfigurationError(Exception):
    pass


class AppConfigModel(BaseModel):
    output_dir: Path = Path("output")
    runs_dir: Path = Path(".runs")
    run_id: str | None = None
    concurrency: int = Field(default=1, ge=1)
    ffmpeg_timeout_seconds: int = 3600
    cleanup_intermediates: bool = True
    log_level: str = "INFO"


class SiliconFlowConfig(BaseModel):
    base_url: str = "https://api.siliconflow.cn/v1"
    api_key_env: str = "SILICONFLOW_API_KEY"
    timeout_seconds: float = 300.0
    max_attempts_per_stage: int = Field(default=3, ge=1)
    backoff_base_seconds: float = 1.0
    backoff_max_seconds: float = 30.0
    api_key: str = ""


class CopyModelConfig(BaseModel):
    name: str
    cost_per_input_token: float = 0.0
    cost_per_output_token: float = 0.0
    json_mode: bool = False


class ImageModelConfig(BaseModel):
    name: str
    cost_per_image: float = 0.0


class TTSModelConfig(BaseModel):
    name: str
    voice: str | None = None
    cost_per_utf8_byte: float = 0.0


class CopyConfig(BaseModel):
    max_output_tokens: int = 4096
    temperature: float = 0.7
    min_title_chars: int = 1
    max_title_chars: int = 40
    min_hook_chars: int = 40
    max_hook_chars: int = 180
    min_heading_chars: int = 1
    max_heading_chars: int = 30
    min_chapters: int = 3
    max_chapters: int = 5
    min_narration_chars: int = 220
    max_narration_chars: int = 450
    min_image_prompt_chars: int = 40
    max_image_prompt_chars: int = 400
    min_ending_chars: int = 30
    max_ending_chars: int = 160
    min_script_chars: int = 1300
    max_script_chars: int = 2600
    min_duration_seconds: int = 300
    max_duration_seconds: int = 480
    estimated_cn_chars_per_second: float = 4.2
    required_tag: str = "人生副本"
    models: list[CopyModelConfig]


class ImageConfig(BaseModel):
    image_size: str = "1024x576"
    output_format: str = "jpeg"
    style_prefix: str = (
        "统一概念插画风格，电影级光影，16:9 横构图，画面安静、有叙事感，不要文字和边框"
    )
    download_timeout_seconds: float = 120.0
    rate_limit_interval_seconds: float = Field(default=30.0, ge=0)
    rate_limit_retry_after_seconds: float = Field(default=65.0, ge=0)
    max_attempts_per_image: int = Field(default=8, ge=1)
    max_width: int = 2048
    max_height: int = 2048
    models: list[ImageModelConfig]


class TTSConfig(BaseModel):
    response_format: str = "wav"
    sample_rate: int = 44100
    speed: float = 0.95
    gain: float = 0.0
    models: list[TTSModelConfig]


class RenderConfig(BaseModel):
    width: int = Field(default=1920, gt=0)
    height: int = Field(default=1080, gt=0)
    fps: int = Field(default=30, gt=0)
    video_codec: str = "libx264"
    audio_codec: str = "aac"
    video_crf: int = Field(default=18, ge=0)
    pixel_format: str = "yuv420p"
    audio_sample_rate: int = Field(default=48000, gt=0)
    audio_bitrate: str = "192k"
    preset: str = "fast"
    target_shot_duration: float = 5.0
    min_shot_duration: float = 4.0
    max_shot_duration: float = 6.0
    max_tail_padding: float = 0.5
    transition_duration: float = 0.4
    intro_duration: float = 3.0
    ending_duration: float = 4.0
    subtitle_font: str = "C:/Windows/Fonts/msyh.ttc"
    subtitle_font_size: int = 52
    subtitle_margin_v: str = "8%"
    subtitle_max_chars_per_line: int = 18
    bgm_dir: str = "assets/bgm"
    bgm_duck_level_db: float = -20
    zoompan_max_zoom: float = 1.06
    zoompan_input_scale: float = Field(default=1.5, ge=1.0, le=3.0)
    ken_burns_min_duration: float = 5.0
    min_shots: int = 60
    max_shots: int = 80
    min_shot_narration_chars: int = 12
    max_shot_narration_chars: int = 30


class CostLimits(BaseModel):
    max_copy_tokens: int = 6000
    max_images: int = 80
    max_tts_chars: int = 20000


class SafetyConfig(BaseModel):
    blocked_keywords_file: Path | None = None
    block_violence: bool = True
    block_illegal: bool = True
    block_sensitive_politics: bool = True


class AppConfig(BaseModel):
    app: AppConfigModel = Field(default_factory=AppConfigModel)
    siliconflow: SiliconFlowConfig = Field(default_factory=SiliconFlowConfig)
    copy: CopyConfig
    image: ImageConfig
    tts: TTSConfig
    render: RenderConfig = Field(default_factory=RenderConfig)
    cost_limits: CostLimits = Field(default_factory=CostLimits)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)

    @model_validator(mode="after")
    def _validate_model_lists(self) -> "AppConfig":
        if not self.copy.models:
            raise ValueError("copy.models must not be empty")
        if not self.image.models:
            raise ValueError("image.models must not be empty")
        if not self.tts.models:
            raise ValueError("tts.models must not be empty")
        return self


DEFAULT_CONFIG: dict[str, Any] = {
    "copy": {
        "models": [
            {
                "name": "deepseek-ai/DeepSeek-V3",
                "cost_per_input_token": 0.0,
                "cost_per_output_token": 0.0,
            },
            {
                "name": "Qwen/Qwen2.5-7B-Instruct",
                "cost_per_input_token": 0.0,
                "cost_per_output_token": 0.0,
                "json_mode": True,
            },
        ]
    },
    "image": {
        "rate_limit_interval_seconds": 30.0,
        "rate_limit_retry_after_seconds": 65.0,
        "max_attempts_per_image": 8,
        "models": [
            {"name": "Kwai-Kolors/Kolors", "cost_per_image": 0.0},
        ]
    },
    "tts": {
        "models": [
            {
                "name": "fnlp/MOSS-TTSD-v0.5",
                "voice": "fnlp/MOSS-TTSD-v0.5:alex",
                "cost_per_utf8_byte": 0.0,
            },
        ]
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config(
    path: str | Path | None = None,
    *,
    require_api_key: bool = True,
) -> AppConfig:
    load_dotenv()
    data: dict[str, Any] = {}
    config_path: Path | None = None
    if path is not None:
        config_path = Path(path)
        if not config_path.exists():
            raise ConfigurationError(f"配置文件不存在: {config_path}")
    elif Path("config.yaml").exists():
        config_path = Path("config.yaml")
    if config_path is not None:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ConfigurationError("配置文件顶层必须是 YAML 映射")
        data = raw

    merged = _deep_merge(DEFAULT_CONFIG, data)
    try:
        config = AppConfig.model_validate(merged)
    except ValidationError as exc:
        raise ConfigurationError(f"配置校验失败: {exc}") from exc

    key = config.siliconflow.api_key_env
    api_key = os.environ.get(key, "")
    if require_api_key and not api_key:
        raise ConfigurationError(
            f"环境变量 {key} 未设置，请通过环境变量或 .env 提供 API Key"
        )
    config.siliconflow.api_key = api_key
    return config

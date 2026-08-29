from __future__ import annotations

from pathlib import Path
from typing import Any

from life_copy.config import AppConfig
from life_copy.providers.client import (
    EventLogger,
    ProviderResult,
    ProviderRetryableError,
    SiliconFlowClient,
    execute_with_fallback,
)


def prepare_tts_text(text: str) -> str:
    return text.strip()


def _format_model_input(text: str, model_name: str) -> str:
    if "MOSS-TTSD" in model_name:
        return f"[S1]{text}"
    return text


class TTSProvider:
    stage = "tts"

    def __init__(
        self,
        config: AppConfig,
        work_dir: str | Path,
        events: EventLogger | None = None,
    ) -> None:
        self.config = config
        self.work_dir = Path(work_dir)
        self.client = SiliconFlowClient(config)
        self.events = events

    def synthesize(
        self, text: str, asset_name: str
    ) -> ProviderResult[Path]:
        cleaned = prepare_tts_text(text)
        topic_slug = self.work_dir.parent.name if self.work_dir.parent.name else "topic"

        def request(model: Any) -> ProviderResult[Path]:
            input_text = _format_model_input(cleaned, model.name)
            payload: dict[str, Any] = {
                "model": model.name,
                "input": input_text,
                "response_format": self.config.tts.response_format,
                "sample_rate": self.config.tts.sample_rate,
                "speed": self.config.tts.speed,
                "gain": self.config.tts.gain,
            }
            if model.voice:
                payload["voice"] = model.voice
            response = self.client.post_json("/audio/speech", payload)
            content = response.content
            if not content:
                raise ProviderRetryableError(
                    "语音响应为空", reason="invalid_audio_response"
                )
            if content.lstrip().startswith(b"{"):
                message = "语音接口返回 JSON 错误"
                try:
                    data = response.json()
                    message = (
                        data.get("error", {}).get("message", message)
                        if isinstance(data, dict)
                        else message
                    )
                except ValueError:
                    pass
                raise ProviderRetryableError(
                    message, reason="invalid_audio_response"
                )
            target = self.work_dir / f"{asset_name}.wav"
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_suffix(target.suffix + ".part")
            try:
                part.write_bytes(content)
                part.replace(target)
            except Exception:
                part.unlink(missing_ok=True)
                raise
            return ProviderResult(
                value=target,
                model=model.name,
                cost=len(cleaned.encode("utf-8")) * model.cost_per_utf8_byte,
                tts_chars=len(cleaned),
                voice=model.voice,
            )

        return execute_with_fallback(
            self.config,
            self.config.tts.models,
            self.stage,
            topic_slug,
            self.events,
            request,
        )
